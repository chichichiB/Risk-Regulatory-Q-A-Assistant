"""Optional local Phoenix traces using a private OpenTelemetry provider."""

import json
import logging
import re
import threading
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime
from decimal import Decimal
from functools import wraps
from typing import Any
from urllib.parse import unquote, urlsplit
from uuid import UUID

import requests
from langsmith import tracing_context
from opentelemetry import context, trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.trace import Span, Status, StatusCode
from pydantic import BaseModel, SecretBytes, SecretStr
from pydantic_settings import BaseSettings

from risk_qa.contracts import AnswerResult, AskRequest

logger = logging.getLogger(__name__)
_REDACTED = "[REDACTED]"
_CREDENTIAL_KEYS = {
    "authorization", "proxyauthorization", "password", "passwd", "secret", "clientsecret",
    "token", "accesstoken", "refreshtoken", "credentials", "credential", "databaseurl",
    "connectionstring", "dsn", "self", "settings", "client", "secretkey", "privatekey",
    "cookie", "setcookie",
}
_CREDENTIAL_TEXT = re.compile(
    r"(?i)(\b(?:api[_-]?key|authorization|password|passwd|client[_-]?secret|"
    r"access[_-]?token|refresh[_-]?token|secret[_-]?key|private[_-]?key|cookie)"
    r"\b[\"']?\s*[:=]\s*)(?:\"[^\"]*\"|'[^']*'|(?:Bearer\s+)?[^\s,;}]+)"
)


def _warn(operation: str) -> None:
    logger.warning("Phoenix %s failed; continuing without affecting the answer.", operation)


class _Redactor:
    def __init__(self, secrets: tuple[str, ...] = ()):
        self.secrets = tuple(sorted((s for s in secrets if s), key=len, reverse=True))

    def __call__(self, value: Any) -> Any:
        if isinstance(value, str):
            for secret in self.secrets:
                value = value.replace(secret, _REDACTED)
            if value.lstrip().startswith(("{", "[")):
                try:
                    return json.dumps(self(json.loads(value)), ensure_ascii=False)
                except (ValueError, TypeError):
                    pass
            return _CREDENTIAL_TEXT.sub(lambda match: match[1] + _REDACTED, value)
        if isinstance(value, (SecretStr, SecretBytes, BaseSettings)):
            return _REDACTED
        if isinstance(value, BaseModel):
            return self(value.model_dump(mode="python"))
        if isinstance(value, Mapping):
            result = {}
            for key, item in value.items():
                normalized = re.sub(r"[^a-z0-9]", "", key.lower()) if isinstance(key, str) else ""
                safe_key = self(key) if isinstance(key, str) else key
                result[safe_key] = (
                    _REDACTED if normalized in _CREDENTIAL_KEYS or normalized.endswith("apikey")
                    else self(item)
                )
            return result
        if isinstance(value, (list, tuple)):
            return [self(item) for item in value]
        if isinstance(value, (UUID, date, datetime, Decimal)):
            return str(value)
        if value is None or isinstance(value, (bool, int, float)):
            return value
        # Never serialize arbitrary configuration, service or client objects.
        return _REDACTED


class _RequestTrace:
    def __init__(self, observation: "Observation", span: Span | None):
        self.observation, self.span = observation, span

    def finish(self, result: AnswerResult) -> None:
        try:
            self.observation._json(self.span, "output", result)
            self.observation._attributes(self.span, {
                "answer.status": result.status, "provider.calls": result.provider_calls,
            })
            if self.span is not None and result.status == "service_error":
                self.span.set_status(Status(StatusCode.ERROR,
                                           self.observation._redactor(result.reason or "service_error")))
        except Exception:
            _warn("result recording")


class _SafeExporter(SpanExporter):
    """Keep exporter exceptions out of SDK exception logging and application code."""

    def __init__(self, exporter: OTLPSpanExporter):
        self.exporter = exporter

    def export(self, spans):
        try:
            return self.exporter.export(spans)
        except Exception:
            _warn("export")
            return SpanExportResult.FAILURE

    def shutdown(self):
        try:
            self.exporter.shutdown()
        except Exception:
            _warn("exporter shutdown")


class Observation:
    """Disabled instances create no exporter and never initialize LangSmith clients."""

    def __init__(self):
        self._provider: TracerProvider | None = None
        self._tracer: trace.Tracer | None = None
        self._redactor = _Redactor()
        self._active: ContextVar[bool] = ContextVar("risk_qa_phoenix_active", default=False)
        self._input_rate: Decimal | None = None
        self._output_rate: Decimal | None = None

    @property
    def enabled(self) -> bool:
        return self._provider is not None

    @classmethod
    def from_settings(cls, settings) -> "Observation":
        observation = cls()
        if not settings.phoenix_tracing:
            return observation
        endpoint = settings.phoenix_endpoint.strip()
        if not endpoint:
            logger.warning("Phoenix tracing requires an explicit local endpoint; disabled.")
            return observation
        key = settings.openai_api_key
        password = urlsplit(settings.database_url).password or ""
        observation._redactor = _Redactor((
            key.get_secret_value() if key is not None else "", settings.database_url,
            password, unquote(password),
        ))
        observation._input_rate = settings.openai_input_usd_per_million
        observation._output_rate = settings.openai_output_usd_per_million
        try:
            session = requests.Session()
            session.trust_env = False
            exporter = OTLPSpanExporter(
                endpoint=endpoint, timeout=1.0, session=session,
                headers={"x-risk-qa-local": "true"},
            )
            provider = TracerProvider(resource=Resource({
                "service.name": "risk-regulatory-qa",
                "openinference.project.name": settings.phoenix_project,
            }), shutdown_on_exit=False)
            provider.add_span_processor(BatchSpanProcessor(
                _SafeExporter(exporter), schedule_delay_millis=500, export_timeout_millis=1000,
            ))
            observation._provider = provider
            observation._tracer = provider.get_tracer("risk_qa.observability")
        except Exception:
            _warn("initialization")
        return observation

    def _attributes(self, span: Span | None, attributes: dict) -> None:
        if span is not None:
            try:
                for key, value in attributes.items():
                    if value is not None:
                        span.set_attribute(key, self._redactor(value))
            except Exception:
                _warn("attribute recording")

    def _json(self, span: Span | None, prefix: str, value: Any) -> None:
        if span is not None:
            try:
                self._attributes(span, {
                    f"{prefix}.value": json.dumps(self._redactor(value), ensure_ascii=False),
                    f"{prefix}.mime_type": "application/json",
                })
            except Exception:
                _warn("payload recording")

    @contextmanager
    def _span(self, name: str, kind: str) -> Iterator[Span | None]:
        span, token = None, None
        if self._tracer is not None and self._active.get():
            try:
                span = self._tracer.start_span(name)
                self._attributes(span, {"openinference.span.kind": kind})
                token = context.attach(trace.set_span_in_context(span))
            except Exception:
                _warn("span setup")
        try:
            yield span
        except BaseException as error:
            if span is not None:
                try:
                    message = self._redactor(str(error))
                    span.set_status(Status(StatusCode.ERROR, message))
                    span.add_event("exception", {
                        "exception.type": type(error).__name__, "exception.message": message,
                    })
                except Exception:
                    _warn("error recording")
            raise
        finally:
            if token is not None:
                try:
                    context.detach(token)
                except Exception:
                    _warn("context cleanup")
            if span is not None:
                try:
                    if getattr(getattr(span, "status", None), "status_code", None) == StatusCode.UNSET:
                        span.set_status(StatusCode.OK)
                    span.end()
                except Exception:
                    _warn("span completion")

    @contextmanager
    def request(
        self, trace_id: str, request: AskRequest, release_id: str,
        *, name: str = "regulatory_qa_request",
    ) -> Iterator[_RequestTrace]:
        # LangGraph depends on LangSmith, but ambient cloud tracing stays disabled.
        with tracing_context(enabled=False, parent=False, replicas=[]):
            active = self._active.set(self.enabled)
            try:
                with self._span(name, "AGENT") as span:
                    self._json(span, "input", request)
                    self._attributes(span, {"app.trace_id": trace_id, "corpus.release": release_id})
                    yield _RequestTrace(self, span)
            finally:
                self._active.reset(active)

    def node(self, name: str, function: Callable) -> Callable:
        if not self.enabled:
            return function

        @wraps(function)
        def observed(*args, **kwargs):
            with self._span(name, "RETRIEVER" if name == "retrieve" else "CHAIN") as span:
                self._json(span, "input", args[0] if args else kwargs)
                result = function(*args, **kwargs)
                self._json(span, "output", result)
                return result

        return observed

    def wrap_openai(self, client):
        if not self.enabled:
            return client
        try:
            original = client.responses.parse
            if getattr(original, "_risk_qa_observation", None) is self:
                return client

            @wraps(original)
            def parsed(*args, **kwargs):
                with self._span("openai.responses.parse", "LLM") as span:
                    self._attributes(span, {"llm.system": "openai", "llm.provider": "openai",
                                            "llm.model_name": kwargs.get("model")})
                    self._json(span, "input", {key: kwargs[key] for key in
                               ("input", "instructions", "model", "max_output_tokens") if key in kwargs})
                    result = original(*args, **kwargs)
                    try:
                        self._json(span, "output", {
                            "output_text": result.output_text, "parsed": result.output_parsed,
                        })
                        self._attributes(span, {"llm.model_name": result.model})
                        if (usage := result.usage) is not None:
                            self._usage(span, usage)
                    except Exception:
                        _warn("model result recording")
                    return result

            parsed._risk_qa_observation = self  # type: ignore[attr-defined]
            client.responses.parse = parsed
        except Exception:
            _warn("OpenAI instrumentation")
        return client

    def _usage(self, span: Span | None, usage) -> None:
        counts = {
            "llm.token_count.prompt": usage.input_tokens,
            "llm.token_count.completion": usage.output_tokens,
            "llm.token_count.total": usage.total_tokens,
            "llm.token_count.prompt_details.cache_read":
                getattr(usage.input_tokens_details, "cached_tokens", None),
            "llm.token_count.completion_details.reasoning":
                getattr(usage.output_tokens_details, "reasoning_tokens", None),
        }
        self._attributes(span, counts)
        if self._input_rate is not None and self._output_rate is not None:
            input_cost = Decimal(usage.input_tokens) * self._input_rate / Decimal(1_000_000)
            output_cost = Decimal(usage.output_tokens) * self._output_rate / Decimal(1_000_000)
            self._attributes(span, {"llm.cost.prompt": float(input_cost),
                                    "llm.cost.completion": float(output_cost),
                                    "llm.cost.total": float(input_cost + output_cost)})

    def close(self) -> None:
        provider, self._provider, self._tracer = self._provider, None, None
        if provider is None:
            return

        def release():
            try:
                provider.force_flush(timeout_millis=1000)
            except Exception:
                _warn("flush")
            finally:
                try:
                    provider.shutdown()
                except Exception:
                    _warn("shutdown")

        worker = threading.Thread(target=release, daemon=True)
        worker.start()
        worker.join(timeout=2.0)
