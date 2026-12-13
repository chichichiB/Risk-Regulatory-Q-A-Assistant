"""Send synthetic agent traces to the configured collector without paid calls."""

import json
from datetime import date
from uuid import uuid4

from risk_qa.agent import AnswerService
from risk_qa.config import Settings
from risk_qa.contracts import AskRequest, Claim, ClaimVerdict, EvidencePassage
from risk_qa.llm import DraftAnswer, EvidenceGrade, QueryRewrite, RouteDecision, SemanticVerdicts
from risk_qa.observability import Observation

RELEASE = "synthetic-smoke"


class FixtureRetriever:
    def search(self, question, release_id, authority, limit=5):
        return [EvidencePassage(
            passage_id="synthetic-p1", doc_id="synthetic-fixture", version_id="v1",
            authority="OSFI", release_id=RELEASE, pdf_page_index=1,
            text="Synthetic fixture statement.", char_start=0, char_end=28,
            pdf_url="https://example.invalid/synthetic-fixture.pdf",
        )]


class ScriptedModel:
    """Deterministic structured results; never constructs an external client."""

    def __init__(self, scenario):
        self.scenario = scenario
        self.grades = 0
        self.verifications = 0

    def complete(self, schema, messages, max_output_tokens):
        if self.scenario == "provider_failure":
            raise TimeoutError("Synthetic fixture failure")
        if schema is RouteDecision:
            return RouteDecision(status="answerable", authority="OSFI", reason="Synthetic fixture")
        if schema is EvidenceGrade:
            self.grades += 1
            return EvidenceGrade(
                adequate=self.scenario != "rewrite_and_repair" or self.grades > 1,
                evidence_ids=["synthetic-p1"], reason="Synthetic fixture",
            )
        if schema is QueryRewrite:
            return QueryRewrite(search_query="Synthetic rewritten fixture query")
        if schema is DraftAnswer:
            return DraftAnswer(claims=[Claim(
                text="Synthetic fixture statement.", citation_ids=["synthetic-p1"],
            )])
        if schema is SemanticVerdicts:
            self.verifications += 1
            status = ("unsupported" if self.scenario == "rewrite_and_repair"
                      and self.verifications == 1 else "supported")
            return SemanticVerdicts(verdicts=[ClaimVerdict(
                claim_index=0, status=status, evidence_ids=["synthetic-p1"],
                rationale="Synthetic fixture",
            )])
        raise ValueError("Unexpected synthetic model schema")


def run_smoke(observation: Observation | None = None) -> list[dict]:
    owned = observation is None
    observed = observation if observation is not None else Observation.from_settings(Settings())
    rows = []
    try:
        for scenario in ("normal", "rewrite_and_repair", "provider_failure"):
            model = ScriptedModel(scenario)
            service = AnswerService(FixtureRetriever(), lambda: model, RELEASE, date(2026, 10, 6),
                                    observation=observed)
            request = AskRequest(question="Synthetic smoke: return the supplied fixture statement.",
                                 authority="OSFI")
            with observed.request(uuid4().hex, request, RELEASE,
                                  name=f"synthetic_smoke.{scenario}") as span:
                result = service.answer(request)
                span.finish(result)
            rows.append({"scenario": scenario, "status": result.status,
                         "trace_id": result.trace_id,
                         "scripted_model_steps": result.provider_calls, "paid_provider_calls": 0,
                         "tracing_enabled": observed.enabled})
    finally:
        if owned:
            observed.close()
    return rows


def main(*, observation: Observation | None = None) -> int:
    print("Synthetic fixture smoke: no database, model downloads, or paid provider calls.")
    rows = run_smoke(observation)
    for row in rows:
        print(json.dumps(row))
    return 0 if [row["status"] for row in rows] == ["answered", "answered", "service_error"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
