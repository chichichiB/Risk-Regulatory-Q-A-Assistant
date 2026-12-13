def test_synthetic_smoke_exercises_graph_without_openai_or_database(monkeypatch):
    from risk_qa.observability import Observation

    def forbidden(*args, **kwargs):
        raise AssertionError("Synthetic smoke must not construct a paid client or database")

    monkeypatch.setattr("risk_qa.llm.LLMClient", forbidden)
    monkeypatch.setattr("risk_qa.runtime.build_retriever", forbidden)
    monkeypatch.setattr("openai.OpenAI", forbidden)
    monkeypatch.setattr("risk_qa.store.CorpusStore", forbidden)

    from scripts.observe_smoke import run_smoke

    rows = run_smoke(Observation())

    assert [row["scenario"] for row in rows] == ["normal", "rewrite_and_repair", "provider_failure"]
    assert [row["status"] for row in rows] == ["answered", "answered", "service_error"]
    assert [row["scripted_model_steps"] for row in rows] == [4, 8, 1]
    assert all(row["paid_provider_calls"] == 0 for row in rows)
    assert len({row["trace_id"] for row in rows}) == 3


def test_synthetic_smoke_output_identifies_fixture_data_without_cost_claims(capsys):
    from risk_qa.observability import Observation
    from scripts.observe_smoke import main

    assert main(observation=Observation()) == 0
    output = capsys.readouterr().out
    assert "synthetic" in output.lower()
    assert '"paid_provider_calls": 0' in output
    assert "tokens" not in output.lower()
    assert "cost" not in output.lower()
