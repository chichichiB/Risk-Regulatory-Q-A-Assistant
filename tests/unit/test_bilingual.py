import json
from pathlib import Path

import pytest

from risk_qa.contracts import AskRequest, CorpusManifest, InputValidationError
from risk_qa.corpus import load_manifest
from risk_qa.embeddings import Embedder
from risk_qa.tokenization import TokenLimits

BASELINE = Path("corpus/releases/fa82be6139b9eb4af71bce55/manifest.json")


def test_explicit_response_language_reaches_every_model_stage():
    from tests.unit.test_agent import ScriptedLLM, service

    llm = ScriptedLLM()
    result = service(llm).answer(AskRequest(
        question="What does OSFI require?", response_language="fr"))
    assert result.status == "answered"
    assert len(llm.calls) == 4
    for _, messages in llm.calls:
        assert json.loads(messages[1]["content"])["response_language"] == "fr"


@pytest.mark.parametrize("failure", ["date", "provider", "evidence"])
def test_explicit_french_local_failures_keep_status_and_call_bounds(failure):
    from datetime import date

    from risk_qa.contracts import AskRequest
    from tests.unit.test_agent import ScriptedLLM, service

    llm = ScriptedLLM(fail=failure == "provider")
    svc = service(llm)
    if failure == "evidence":
        svc.retriever.search = lambda *args: []
    result = svc.answer(AskRequest(question="OSFI risk?", response_language="fr",
                                  as_of=date(2020, 1, 1) if failure == "date" else None))
    expected = {"date": ("ambiguous_version", "Ce corpus", 0),
                "provider": ("service_error", "Une dépendance", 1),
                "evidence": ("insufficient_evidence", "Les documents", 2)}
    status, prefix, calls = expected[failure]
    assert result.status == status
    assert result.reason.startswith(prefix)
    assert result.provider_calls == calls


def test_unready_api_can_return_french_without_calling_service():
    from fastapi import Response

    from risk_qa.api import create_app
    from risk_qa.contracts import AskRequest
    from tests.unit.test_api import FakeService

    svc = FakeService()
    svc.available = False
    endpoint = next(r.endpoint for r in create_app(svc).routes if r.path == "/ask")
    response = Response()
    result = endpoint(AskRequest(question="Risk?", response_language="fr"), response)
    assert response.status_code == 503
    assert result.reason == "Le service n'est pas prêt ; consultez /ready."
    assert svc.calls == 0


def test_sparse_french_accents_and_regulatory_identifiers_are_preserved():
    from risk_qa.sparse import tokenize

    assert tokenize("Sécurité élevée B-13 3.4.5") == ["sécurité", "élevée", "b-13", "3.4.5"]
    assert tokenize("se\u0301curite\u0301") == ["sécurité"]


def test_corpus_accepts_six_unique_sources_and_keeps_old_release_readable():
    old = load_manifest(BASELINE)
    source = old.sources[2].model_copy(update={"doc_id": "osfi-b13-fr", "language": "fr"})
    payload = old.model_dump()
    payload["sources"] = [*old.sources, source]
    assert len(CorpusManifest.model_validate(payload).sources) == 6
    for invalid in [[], [*old.sources, old.sources[0]]]:
        with pytest.raises(ValueError, match="unique"):
            CorpusManifest.model_validate({**payload, "sources": invalid})


class RecordingModel:
    max_seq_length = 512

    def __init__(self):
        self.inputs = []

    def encode(self, texts, **kwargs):
        self.inputs.extend(texts)
        return [[1.0] + [0.0] * 383 for _ in texts]


class Limits:
    def validate_query(self, text):
        pass

    def count(self, text):
        return len(text.split())

    def validate_embedding(self, text, maximum=512):
        if len(text.split()) > maximum:
            raise InputValidationError("Embedding input exceeds model limit")


def test_multilingual_embedding_uses_distinct_query_and_passage_prefixes():
    model = RecordingModel()
    encoder = Embedder(model, Limits(), model_id="intfloat/multilingual-e5-small")
    encoder.encode_query("Que prévoit le BSIF ?")
    encoder.encode_passages(["L’institution protège ses données.", "The institution protects data."])
    assert model.inputs == ["query: Que prévoit le BSIF ?",
                            "passage: L’institution protège ses données.",
                            "passage: The institution protects data."]


def test_prefixed_embedding_input_cannot_be_silently_truncated():
    model = RecordingModel()
    model.max_seq_length = 4
    encoder = Embedder(model, Limits(), model_id="intfloat/multilingual-e5-small")
    with pytest.raises(InputValidationError, match="limit"):
        encoder.encode_passages(["un deux trois quatre"])
    assert model.inputs == []


def test_embedding_limit_counts_special_tokens():
    class Tokenizer:
        model_max_length = 6

        def encode(self, text, **kwargs):
            assert kwargs.get("truncation") is False
            return [0] * (len(text.split()) + 2)

    limits = TokenLimits.__new__(TokenLimits)
    limits.tokenizers = [Tokenizer(), Tokenizer()]
    with pytest.raises(InputValidationError):
        limits.validate_embedding("passage: un deux trois quatre", 512)


def test_unknown_embedding_model_is_rejected():
    with pytest.raises(ValueError, match="Unsupported embedding"):
        Embedder(RecordingModel(), Limits(), model_id="unconfigured/model")


def test_freeze_extension_preserves_old_provenance_and_french_language(tmp_path):
    from risk_qa.corpus import file_hash
    from scripts.prepare_corpus import build_sources

    old = load_manifest(BASELINE)
    # Synthetic PDFs keep this test offline and independent of ignored local assets.
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.write(tmp_path / "new-fr.pdf")
    config = [{"id": "new-fr", "title": "Texte français", "authority": "OSFI",
               "source_url": "https://example.org/fr", "pdf_url": "https://example.org/fr.pdf",
               "language": "fr", "published_at": "2022-07-31"}]
    added = build_sources(config, tmp_path, previous=None)
    assert added[0].language == "fr"
    assert added[0].published_at == "2022-07-31"
    assert added[0].sha256 == file_hash(tmp_path / "new-fr.pdf")
    old = old.model_copy(update={"sources": [s.model_copy(update={
        "sha256": added[0].sha256, "page_count": 1,
    }) for s in old.sources]})
    for source in old.sources:
        config.insert(0, {"id": source.doc_id, "title": source.title,
                          "authority": source.authority, "source_url": source.source_url,
                          "pdf_url": source.pdf_url, "language": source.language})
    import shutil

    for source in old.sources:
        shutil.copyfile(tmp_path / "new-fr.pdf", tmp_path / f"{source.doc_id}.pdf")
    extended = build_sources(config, tmp_path, previous=old)
    assert {s.doc_id: s for s in extended if s.doc_id != "new-fr"} == {s.doc_id: s for s in old.sources}


def test_ingestion_rejects_wrong_model_revisions(tmp_path):
    from scripts.ingest import validate_model_revisions

    manifest = load_manifest(BASELINE)
    path = tmp_path / "models.json"
    path.write_text(json.dumps({"embedding": {"id": "x", "revision": "wrong"}}))
    with pytest.raises(ValueError, match="Model revisions"):
        validate_model_revisions(manifest, path)
