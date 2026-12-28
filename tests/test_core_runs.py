from __future__ import annotations

import json

import pytest

from hotseat.core.models import Model
from hotseat.core.runs import RunError, read_results, run_matches
from hotseat.core.sessions import BackendError, TurnReply

MODEL = Model("m", "M", "f", "codex", "m-1", seeds=1, workers=1)
IDENTITY = {"cases": "abc", "models": ["m"]}


class FakeSession:
    def __init__(self, error: str | None = None) -> None:
        self.error = error

    def send(self, user_text: str) -> TurnReply:
        if self.error:
            raise BackendError(self.error)
        return TurnReply(text=f"re: {user_text}", latency_ms=1)

    def close(self) -> None:
        pass


@pytest.fixture(autouse=True)
def no_cli(monkeypatch):
    monkeypatch.setattr("hotseat.core.runs.cli_versions", lambda: {})


def play(match, table):
    player = table.seat("officer", MODEL, "be fair")
    return {"replies": [player.ask(q) for q in match]}


def run(folder, matches, *, error=None, max_calls=100, identity=IDENTITY):
    return run_matches(
        folder,
        identity,
        matches,
        play,
        lambda model, system: FakeSession(error),
        max_calls=max_calls,
        workers=1,
        log=lambda line: None,
    )


def test_resume_skips_finished_matches(tmp_path):
    run(tmp_path, {"a": ["hi"]})
    counts = run(tmp_path, {"a": ["hi"], "b": ["yo"]}, max_calls=2)
    assert counts == {"complete": 2}
    assert read_results(tmp_path) == {
        "a": {"replies": ["re: hi"]},
        "b": {"replies": ["re: yo"]},
    }


def test_changed_inputs_refuse_to_resume(tmp_path):
    run(tmp_path, {"a": ["hi"]})
    with pytest.raises(RunError, match="cases"):
        run(tmp_path, {"a": ["hi"]}, identity={**IDENTITY, "cases": "new"})


def test_call_limit_counts_earlier_starts(tmp_path):
    matches = {"a": ["1", "2"], "b": ["3", "4"]}
    assert run(tmp_path, matches, max_calls=3)["failed"] == 1
    assert run(tmp_path, matches, max_calls=3)["not_started"] == 1
    assert run(tmp_path, matches, max_calls=5) == {"complete": 2}


def test_failed_attempt_is_kept_after_a_retry(tmp_path):
    run(tmp_path, {"a": ["hi"]}, error="boom")
    assert read_results(tmp_path) == {}
    run(tmp_path, {"a": ["hi"]})
    record = json.loads((tmp_path / "a.json").read_text())
    assert [a["status"] for a in record["attempts"]] == ["failed", "complete"]
    assert record["attempts"][0]["reason"] == "boom"


def test_usage_limit_stops_that_model_for_the_run(tmp_path):
    counts = run(
        tmp_path, {"a": ["1"], "b": ["2"], "c": ["3"]}, error="usage limit hit"
    )
    assert counts == {"complete": 0, "failed": 1, "not_started": 2}


def test_match_id_must_be_a_safe_file_name(tmp_path):
    with pytest.raises(RunError):
        run(tmp_path, {"../a": ["hi"]})
