"""Real OpenTelemetry spans, intercepted telemetry export and provider HTTP."""

import json
import threading
import time
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
from langsmith import Client, tracing_context
from langsmith.utils import tracing_is_enabled
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SpanExportResult
from pydantic import SecretStr

from risk_qa.contracts import AnswerResult, AskRequest

TRACE_ID = "0123456789abcdef0123456789abcdef"
OPENAI_KEY = "sk-observability-test-only"
DATABASE_URL = "postgresql://test:private-password@localhost/test"


def settings(**overrides):
    return SimpleNamespace(**{
        "phoenix_tracing": True, "phoenix_endpoint": "http://127.0.0.1:6006/v1/traces",
        "phoenix_project": "test-regulatory-qa", "openai_api_key": SecretStr(OPENAI_KEY),
        "database_url": DATABASE_URL, "openai_input_usd_per_million": Decimal("0.4"),
        "openai_output_usd_per_million": Decimal("1.6"), **overrides,
    })


def answer(**overrides):
    return AnswerResult(**{
        "status": "out_of_scope", "reason": "Public explanation", "corpus_release": "r1",
        "trace_id": TRACE_ID, "provider_calls": 1, **overrides,
    })


@pytest.fixture
def exported(monkeypatch):
    spans = []

    def capture(self, batch):
        spans.extend(batch)
        return SpanExportResult.SUCCESS

    monkeypatch.setattr(OTLPSpanExporter, "export", capture)
    return spans


def attrs(span):
    return dict(span.attributes or {})


@pytest.mark.parametrize("configured", [False, None])
def test_disabled_creates_no_exporter_or_langsmith_client_and_overrides_env(monkeypatch, configured):
    from risk_qa.observability import Observation

    constructions = []

    def unexpected(*args, **kwargs):
        constructions.append("client")
        raise AssertionError("Tracing is disabled")

    monkeypatch.setattr(Client, "__init__", unexpected)
    monkeypatch.setattr(OTLPSpanExporter, "__init__", unexpected)
    observation = (Observation.from_settings(settings(phoenix_tracing=False))
                   if configured is False else Observation())
    assert observation.enabled is False
    untouched = object()
    assert observation.wrap_openai(untouched) is untouched
    with tracing_context(enabled=True):
        with observation.request(TRACE_ID, AskRequest(question="OSFI controls?"), "r1") as run:
            assert tracing_is_enabled() is False
            run.finish(answer())
        assert tracing_is_enabled() is True
    observation.close()
    assert constructions == []


def test_request_and_nodes_record_public_values_and_app_trace_correlation(exported):
    from risk_qa.observability import Observation

    observation = Observation.from_settings(settings())
    assert observation.enabled
    retrieve = observation.node("retrieve", lambda state: {"evidence": "Public evidence"})
    with observation.request(TRACE_ID, AskRequest(question="OSFI controls?"), "r1") as run:
        assert retrieve({"query": "OSFI controls?"}) == {"evidence": "Public evidence"}
        run.finish(answer())
    observation.close()
    root = next(span for span in exported if span.name == "regulatory_qa_request")
    node = next(span for span in exported if span.name == "retrieve")
    assert node.parent.span_id == root.context.span_id
    assert node.context.trace_id == root.context.trace_id
    assert attrs(node)["openinference.span.kind"] == "RETRIEVER"
    assert json.loads(attrs(node)["output.value"]) == {"evidence": "Public evidence"}
    assert json.loads(attrs(root)["input.value"])["question"] == "OSFI controls?"
    assert json.loads(attrs(root)["output.value"])["status"] == "out_of_scope"
    assert attrs(root)["app.trace_id"] == TRACE_ID
    assert attrs(root)["provider.calls"] == 1
    assert root.resource.attributes["openinference.project.name"] == "test-regulatory-qa"


def test_graph_and_raw_responses_parse_record_nested_usage_cost_without_paid_call(exported):
    from langgraph.graph import END, START, StateGraph
    from openai import OpenAI

    from risk_qa.llm import RouteDecision
    from risk_qa.observability import Observation

    calls = []

    def provider(request):
        calls.append(request)
        return httpx.Response(200, json={
            "id": "resp_fixture", "object": "response", "created_at": 1700000000,
            "model": "gpt-4.1-mini", "status": "completed", "error": None,
            "incomplete_details": None, "parallel_tool_calls": True,
            "tool_choice": "auto", "tools": [], "temperature": 1.0, "top_p": 1.0,
            "output": [{"id": "msg_fixture", "type": "message", "role": "assistant",
                        "status": "completed", "content": [{"type": "output_text",
                        "annotations": [], "text": json.dumps({"status": "out_of_scope",
                        "authority": None, "reason": "Public explanation"})}]}],
            "usage": {"input_tokens": 30, "output_tokens": 12, "total_tokens": 42,
                      "input_tokens_details": {"cached_tokens": 5},
                      "output_tokens_details": {"reasoning_tokens": 2}},
        })

    observation = Observation.from_settings(settings())
    raw = OpenAI(api_key=OPENAI_KEY, http_client=httpx.Client(
        transport=httpx.MockTransport(provider)))
    wrapped = observation.wrap_openai(raw)

    def route(state):
        parsed = wrapped.responses.parse(
            model="gpt-4.1-mini", input=state["question"], text_format=RouteDecision)
        assert isinstance(parsed.output_parsed, RouteDecision)
        return {"status": parsed.output_parsed.status}

    graph = StateGraph(dict)
    graph.add_node("route", observation.node("route", route))
    graph.add_edge(START, "route")
    graph.add_edge("route", END)
    with observation.request(TRACE_ID, AskRequest(question="OSFI controls?"), "r1") as run:
        assert graph.compile().invoke({"question": "OSFI controls?"})["status"] == "out_of_scope"
        run.finish(answer())
    observation.close()
    raw.close()
    root = next(span for span in exported if span.name == "regulatory_qa_request")
    node = next(span for span in exported if span.name == "route")
    llm = next(span for span in exported if span.name == "openai.responses.parse")
    assert node.parent.span_id == root.context.span_id
    assert llm.parent.span_id == node.context.span_id
    values = attrs(llm)
    assert values["openinference.span.kind"] == "LLM"
    assert values["llm.model_name"] == "gpt-4.1-mini"
    assert values["llm.token_count.prompt"] == 30
    assert values["llm.token_count.completion"] == 12
    assert values["llm.token_count.total"] == 42
    assert values["llm.token_count.prompt_details.cache_read"] == 5
    assert values["llm.token_count.completion_details.reasoning"] == 2
    assert values["llm.cost.total"] == pytest.approx(0.0000312)
    assert len(calls) == 1


def test_exports_redact_secrets_configuration_and_credential_fields_without_mutation(exported):
    from risk_qa.observability import Observation

    observation = Observation.from_settings(settings())
    payload = {"evidence": "Public regulatory evidence", "config_object": settings(),
               "json": json.dumps({"secret_key": "private-secret-key"}),
               "headers": {"Authorization": "Bearer private-auth", "Cookie": "private-cookie"}}
    retrieve = observation.node("retrieve", lambda state: state)
    with observation.request(
        TRACE_ID, AskRequest(question=f"Public question {OPENAI_KEY} {DATABASE_URL}"), "r1",
    ) as run:
        assert retrieve(payload) is payload
        run.finish(answer(reason=f"Public answer {OPENAI_KEY} private-password"))
    observation.close()
    serialized = json.dumps([attrs(span) for span in exported])
    assert "Public regulatory evidence" in serialized
    assert "Public answer" in serialized
    for secret in [OPENAI_KEY, DATABASE_URL, "private-password", "private-secret-key",
                   "private-auth", "private-cookie"]:
        assert secret not in serialized
    assert payload["headers"]["Cookie"] == "private-cookie"


def test_business_errors_propagate_once_and_export_only_redacted_error(exported):
    from risk_qa.observability import Observation

    observation = Observation.from_settings(settings())
    calls = []

    def failure(state):
        calls.append(state)
        raise ValueError(f"business failure {OPENAI_KEY}")

    with pytest.raises(ValueError, match="business failure"):
        with observation.request(TRACE_ID, AskRequest(question="Public question"), "r1"):
            observation.node("route", failure)("once")
    observation.close()
    assert calls == ["once"]
    errors = json.dumps([{"status": span.status.description,
                          "events": [dict(event.attributes or {}) for event in span.events]}
                         for span in exported])
    assert "business failure" in errors
    assert OPENAI_KEY not in errors


def test_initialization_failure_disables_without_leaking_or_preventing_work(monkeypatch, caplog):
    from risk_qa.observability import Observation

    def unavailable(*args, **kwargs):
        raise RuntimeError(f"initialization failed {OPENAI_KEY}")

    monkeypatch.setattr(OTLPSpanExporter, "__init__", unavailable)
    observation = Observation.from_settings(settings())
    assert observation.enabled is False
    with observation.request(TRACE_ID, AskRequest(question="Public question"), "r1") as run:
        run.finish(answer())
    assert OPENAI_KEY not in caplog.text


@pytest.mark.parametrize("raise_error", [False, True])
def test_export_failure_never_repeats_business_work_or_logs_credentials(
    exported, monkeypatch, caplog, raise_error,
):
    from risk_qa.observability import Observation

    def unavailable(self, batch):
        if raise_error:
            raise RuntimeError(f"telemetry failure {OPENAI_KEY}")
        return SpanExportResult.FAILURE

    monkeypatch.setattr(OTLPSpanExporter, "export", unavailable)
    observation = Observation.from_settings(settings())
    calls = []
    work = observation.node("route", lambda state: calls.append(state) or "result")
    with observation.request(TRACE_ID, AskRequest(question="Public question"), "r1") as run:
        assert work("once") == "result"
        run.finish(answer())
    observation.close()
    assert calls == ["once"]
    assert OPENAI_KEY not in caplog.text


def test_named_evaluation_without_answer_ends_cleanly(exported):
    from risk_qa.observability import Observation

    observation = Observation.from_settings(settings())
    with observation.request(
        TRACE_ID, AskRequest(question="Evaluate answer"), "r1", name="evaluation_judge",
    ):
        pass
    observation.close()
    assert [span.name for span in exported] == ["evaluation_judge"]
    assert exported[0].end_time is not None


def test_close_returns_within_two_seconds_even_if_sdk_flush_blocks(exported, monkeypatch):
    from risk_qa.observability import Observation

    release = threading.Event()
    observation = Observation.from_settings(settings())
    monkeypatch.setattr(TracerProvider, "force_flush", lambda self, *a, **kw: release.wait(10))
    started = time.monotonic()
    try:
        observation.close()
        assert time.monotonic() - started < 2.3
    finally:
        release.set()


def test_service_error_result_marks_root_error_without_raising(exported):
    from opentelemetry.trace import StatusCode

    from risk_qa.observability import Observation

    observation = Observation.from_settings(settings())
    with observation.request(TRACE_ID, AskRequest(question="Public question"), "r1") as run:
        run.finish(answer(status="service_error", reason=f"dependency failure {OPENAI_KEY}"))
    observation.close()
    root = exported[0]
    assert root.status.status_code is StatusCode.ERROR
    assert root.status.description == "dependency failure [REDACTED]"
    assert attrs(root)["answer.status"] == "service_error"


def test_nested_request_stays_in_one_local_tree_and_restores_parent_context(exported):
    from opentelemetry import trace

    from risk_qa.observability import Observation

    observation = Observation.from_settings(settings())
    with observation.request("outer", AskRequest(question="Synthetic smoke"), "r1", name="smoke"):
        before = trace.get_current_span().get_span_context()
        with observation.request(TRACE_ID, AskRequest(question="Public question"), "r1"):
            pass
        assert trace.get_current_span().get_span_context() == before
    observation.close()
    root = next(span for span in exported if span.name == "smoke")
    child = next(span for span in exported if span.name == "regulatory_qa_request")
    assert child.parent.span_id == root.context.span_id
    assert child.context.trace_id == root.context.trace_id


def test_span_start_failure_does_not_skip_or_repeat_node(exported, monkeypatch, caplog):
    from opentelemetry.sdk.trace import Tracer

    from risk_qa.observability import Observation

    def unavailable(*args, **kwargs):
        raise RuntimeError(f"span failure {OPENAI_KEY}")

    observation = Observation.from_settings(settings())
    monkeypatch.setattr(Tracer, "start_span", unavailable)
    calls = []
    work = observation.node("route", lambda state: calls.append(state) or "result")
    with observation.request(TRACE_ID, AskRequest(question="Public question"), "r1") as run:
        assert work("once") == "result"
        run.finish(answer())
    observation.close()
    assert calls == ["once"]
    assert OPENAI_KEY not in caplog.text
