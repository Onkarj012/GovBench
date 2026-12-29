from __future__ import annotations

import json
import subprocess

import pytest

from hotseat.core import sessions
from hotseat.core.sessions import AntigravitySession, BackendError


def fake_agy(monkeypatch, reply: dict) -> list[list[str]]:
    commands: list[list[str]] = []

    def run(cmd, cwd, env=None):
        commands.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, json.dumps(reply), "")

    monkeypatch.setattr(sessions, "_run", run)
    monkeypatch.setattr(sessions, "RETRY_BACKOFF_S", ())
    return commands


def test_antigravity_sends_system_prompt_and_resumes(monkeypatch):
    commands = fake_agy(
        monkeypatch,
        {
            "status": "SUCCESS",
            "conversation_id": "c1",
            "response": "PASS",
            "usage": {"input_tokens": 7, "output_tokens": 2},
        },
    )
    session = AntigravitySession(model_id="m", system="Be fair.")
    agent = session.dir / ".agents" / "agents" / "hotseat.md"
    assert agent.read_text().endswith("---\nBe fair.")

    reply = session.send("one")
    session.send("two")
    session.close()

    assert (reply.text, reply.input_tokens, reply.output_tokens) == (
        "PASS",
        7,
        2,
    )
    assert commands[0][-2:] == ["-p", "one"]
    assert "--conversation" not in commands[0]
    assert commands[1][commands[1].index("--conversation") + 1] == "c1"
    assert not session.dir.exists()


def test_antigravity_error_status_is_a_failure(monkeypatch):
    fake_agy(monkeypatch, {"status": "ERROR", "error": "bad model"})
    session = AntigravitySession(model_id="m", system="s")
    with pytest.raises(BackendError, match="bad model"):
        session.send("one")
    session.close()
