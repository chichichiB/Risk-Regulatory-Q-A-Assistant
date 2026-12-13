import pytest


def test_evaluation_closes_observation_when_dataset_validation_fails(monkeypatch, tmp_path):
    from scripts import evaluate

    closed = []

    class Observer:
        def close(self):
            closed.append(True)

    monkeypatch.setattr(evaluate.Observation, "from_settings", lambda settings: Observer())

    def invalid_dataset(path):
        raise ValueError("Fixture dataset hash mismatch")

    monkeypatch.setattr(evaluate, "verify_dataset_hash", invalid_dataset)
    with pytest.raises(ValueError, match="hash mismatch"):
        evaluate.run_evaluation(tmp_path / "invalid.jsonl", "all", tmp_path / "reports")
    assert closed == [True]
