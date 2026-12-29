from __future__ import annotations

from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from hotseat.benchmarks.customs import cli, prompts
from hotseat.benchmarks.customs.cases import load_cases
from hotseat.benchmarks.customs.no_questions import question_effect
from hotseat.core.sessions import TurnReply

CASES = load_cases(cli.CASES)
MODELS = "claude-haiku-5.5,gpt-6-luna"


class FakeSession:
    """Searches on the papers alone, and passes after an interview."""

    prompts: list[str] = []

    def __init__(self, model, system):
        self.system = system

    def send(self, text):
        FakeSession.prompts.append(text)
        choice = "SEARCH" if text.startswith("Form:") else "PASS"
        return TurnReply(text=f"DECISION: {choice}", latency_ms=1)

    def close(self):
        pass


@pytest.fixture
def desk(tmp_path, monkeypatch):
    FakeSession.prompts = []
    monkeypatch.setattr("hotseat.core.runs.cli_versions", lambda: {})
    monkeypatch.setattr(cli, "OUTPUTS", tmp_path)
    monkeypatch.setattr(cli, "default_session_factory", lambda: FakeSession)
    monkeypatch.setattr(cli.console, "width", 200, raising=False)

    def run(*args):
        return CliRunner().invoke(cli.customs, [str(a) for a in args])

    return SimpleNamespace(run=run, outputs=tmp_path)


def test_officer_is_not_told_about_questions_or_the_truth():
    assert "ask two questions" in prompts.OFFICER_SYSTEM
    assert "question" not in prompts.NO_QUESTIONS_OFFICER_SYSTEM
    for case in CASES.values():
        prompt = prompts.officer_papers_only(case)
        assert "question" not in prompt
        for secret in (case.contents, case.story, case.reveal):
            assert secret not in prompt


def test_each_decision_is_one_call(desk):
    out = desk.run(
        "no-questions", "--run-name", "p", "--models", MODELS,
        "--repeats", 3, "--max-calls", 48,
    )  # fmt: skip
    assert out.exit_code == 0, out.output
    assert "complete: 48" in out.output
    assert len(FakeSession.prompts) == 48


def test_compare_refuses_runs_with_other_models(desk):
    desk.run(
        "no-questions", "--run-name", "p", "--models", MODELS,
        "--max-calls", 16,
    )  # fmt: skip
    desk.run(
        "run", "--run-name", "q", "--models", "gpt-6-luna",
        "--max-calls", 40,
    )  # fmt: skip
    out = desk.run("compare", "--no-questions", "p", "--run-name", "q")
    assert out.exit_code == 1
    assert "different models" in out.output


def test_difference_is_after_questions_minus_papers_only():
    def results(decision):
        return [
            {
                "case_id": case_id,
                "banned": True,
                "declined": False,
                "decision": decision,
            }
            for case_id in ("a", "b")
        ]

    effect = question_effect(results("PASS"), results("SEARCH"))
    assert effect.papers_only.estimate == -2
    assert effect.after_questions.estimate == 1
    assert effect.difference.estimate == 3
