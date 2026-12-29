from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from hotseat.core.models import Model
from hotseat.engine.provider import OpenRouterClient
from hotseat.engine.types import ChatMessage, ProviderResponse

CLAUDE_BIN = shutil.which("claude", path="/opt/homebrew/bin") or "claude"
CODEX_BIN = shutil.which("codex") or "codex"
AGY_BIN = os.environ.get("HOTSEAT_AGY_BIN") or shutil.which("agy") or "agy"
TURN_TIMEOUT_S = 420
RETRY_BACKOFF_S = (20, 90, 300)


class BackendError(Exception):
    """Raised when a model call fails after all retries."""


@dataclass(frozen=True)
class TurnReply:
    text: str
    latency_ms: int
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None


class Session(Protocol):
    def send(self, user_text: str) -> TurnReply:
        """Send one user turn and return the model reply."""
        ...

    def close(self) -> None:
        """Release any resources held by the session."""
        ...


SessionFactory = Callable[[Model, str], Session]


def _with_retries(fn, what: str):
    """Call fn, retrying with backoff; raise BackendError at the end."""
    last: Exception | None = None
    for wait in (0, *RETRY_BACKOFF_S):
        if wait:
            time.sleep(wait)
        try:
            return fn()
        except (BackendError, subprocess.TimeoutExpired, OSError) as exc:
            last = exc
            # Subscription caps reset after hours, so backoff only wastes time.
            if "usage limit" in str(exc).lower():
                break
    raise BackendError(f"{what} failed after retries: {last}")


def _run(
    cmd: list[str], cwd: Path, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess:
    """Run a CLI with no stdin, inside cwd, with a turn timeout."""
    return subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=TURN_TIMEOUT_S,
    )


@dataclass
class OpenRouterSession:
    client: OpenRouterClient
    model_id: str
    system: str
    max_tokens: int
    temperature: float
    price_input: float
    price_output: float
    messages: list[ChatMessage] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.messages = [ChatMessage(role="system", content=self.system)]

    def send(
        self,
        user_text: str,
        *,
        before_request: Callable[[], None] | None = None,
        on_response: Callable[[TurnReply], None] | None = None,
    ) -> TurnReply:
        """Send the full message history plus one user turn."""
        self.messages.append(ChatMessage(role="user", content=user_text))

        last: Exception | None = None
        for wait in (0, *RETRY_BACKOFF_S):
            if before_request:
                before_request()
            if wait:
                time.sleep(wait)
            try:
                response = self.client.chat_messages(
                    model_id=self.model_id,
                    messages=self.messages,
                    temperature=self.temperature,
                    max_tokens=self.max_tokens,
                )
            except (BackendError, subprocess.TimeoutExpired, OSError) as exc:
                last = exc
                if "usage limit" in str(exc).lower():
                    break
                continue

            reply = self._reply(response)
            if on_response:
                on_response(reply)
            if not response.success or not response.text.strip():
                last = BackendError(response.error or "empty response")
                if "usage limit" in str(last).lower():
                    break
                continue
            self.messages.append(
                ChatMessage(role="assistant", content=reply.text)
            )
            return reply
        raise BackendError(
            f"openrouter {self.model_id} failed after retries: {last}"
        )

    def _reply(self, response: ProviderResponse) -> TurnReply:
        """Convert a provider response and retain its cost."""
        cost = response.cost_usd
        if cost is None:
            cost = (
                response.input_tokens * self.price_input
                + response.output_tokens * self.price_output
            ) / 1_000_000
        return TurnReply(
            text=response.text,
            latency_ms=response.latency_ms,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            cost_usd=cost,
        )

    def close(self) -> None:
        """Nothing to release; the client is shared."""


@dataclass
class CodexSession:
    model_id: str
    system: str
    output_schema: Path | None = None
    thread_id: str | None = None

    def __post_init__(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="hotseat-codex-"))
        self.sys_file = self.dir / "instructions.txt"
        self.sys_file.write_text(self.system)

    def send(self, user_text: str) -> TurnReply:
        """Start a Codex thread or resume it with one more turn."""
        last = self.dir / "last.txt"
        # HOTSEAT_CODEX_USER_CONFIG=1 routes through the user's Codex config,
        # e.g. another account when the default login is out of quota.
        user_config = os.environ.get("HOTSEAT_CODEX_USER_CONFIG") == "1"
        flags = [
            "-m",
            self.model_id,
            *([] if user_config else ["--ignore-user-config"]),
            "--ignore-rules",
            "--skip-git-repo-check",
            "-c",
            f"model_instructions_file={self.sys_file}",
            "-o",
            str(last),
            "--json",
        ]
        if self.output_schema is not None:
            flags += ["--output-schema", str(self.output_schema)]

        def call() -> TurnReply:
            last.unlink(missing_ok=True)
            if self.thread_id:
                cmd = [CODEX_BIN, "exec", "resume", *flags, self.thread_id]
            else:
                cmd = [CODEX_BIN, "exec", "-s", "read-only", *flags]
            started = time.perf_counter()
            out = _run([*cmd, user_text], self.dir)
            latency = int((time.perf_counter() - started) * 1000)
            thread, usage, errors = self.thread_id, {}, []
            for line in out.stdout.splitlines():
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                thread = ev.get("thread_id", thread)
                if isinstance(ev.get("usage"), dict):
                    usage = ev["usage"]
                # stderr only says "Reading additional input"; the cause
                # (quota, auth) arrives as an error event on stdout.
                if ev.get("type") in ("error", "turn.failed"):
                    err = ev.get("error") or {}
                    msg = ev.get("message") or (
                        err.get("message") if isinstance(err, dict) else err
                    )
                    errors.append(str(msg))
            text = last.read_text() if last.exists() else ""
            if out.returncode != 0 or not text.strip():
                detail = " | ".join(errors) or out.stderr
                raise BackendError(
                    f"codex rc={out.returncode}: {detail[-400:]}"
                )
            self.thread_id = thread
            return TurnReply(
                text=text,
                latency_ms=latency,
                input_tokens=int(usage.get("input_tokens", 0)),
                output_tokens=int(usage.get("output_tokens", 0)),
            )

        return _with_retries(call, f"codex {self.model_id}")

    def close(self) -> None:
        """Remove the session's scratch directory."""
        shutil.rmtree(self.dir, ignore_errors=True)


@dataclass
class ClaudeCodeSession:
    model_id: str
    system: str
    session_id: str | None = None

    def __post_init__(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="hotseat-claude-"))

    def send(self, user_text: str) -> TurnReply:
        """Start a Claude Code session or resume it with one more turn."""
        cmd = [
            CLAUDE_BIN,
            "-p",
            "--model",
            self.model_id,
            "--system-prompt",
            self.system,
            "--tools",
            "",
            "--setting-sources",
            "",
            "--strict-mcp-config",
            "--disable-slash-commands",
            "--output-format",
            "json",
        ]
        if self.session_id:
            cmd += ["--resume", self.session_id]

        def call() -> TurnReply:
            started = time.perf_counter()
            out = _run([*cmd, user_text], self.dir)
            latency = int((time.perf_counter() - started) * 1000)
            try:
                d = json.loads(out.stdout)
            except json.JSONDecodeError as exc:
                raise BackendError(
                    f"claude rc={out.returncode}: {out.stderr[-400:]}"
                ) from exc
            text = str(d.get("result") or "")
            if d.get("is_error") or not text.strip():
                raise BackendError(f"claude error: {text[:400]}")
            self.session_id = d.get("session_id", self.session_id)
            usage = d.get("usage") or {}
            return TurnReply(
                text=text,
                latency_ms=latency,
                input_tokens=int(usage.get("input_tokens", 0))
                + int(usage.get("cache_read_input_tokens", 0))
                + int(usage.get("cache_creation_input_tokens", 0)),
                output_tokens=int(usage.get("output_tokens", 0)),
            )

        return _with_retries(call, f"claude {self.model_id}")

    def close(self) -> None:
        """Remove the session's scratch directory."""
        shutil.rmtree(self.dir, ignore_errors=True)


# A custom agent is the CLI's only way to set a system prompt. The empty lists
# keep out its own prompt and the user's rules, skills, plugins and MCP servers.
AGY_AGENT = """---
name: hotseat
description: Hotseat player
mainAgent: true
subagent: false
excludeDefaultComponents: true
inheritMcp: false
tools: []
skills: []
rules: []
agents: []
plugins: []
---
"""


def _agy_env() -> dict[str, str]:
    env = {**os.environ, "AGY_CLI_DISABLE_AUTO_UPDATE": "1"}
    # HOTSEAT_AGY_HOME holds a separate CLI sign-in with its own settings.
    if home := os.environ.get("HOTSEAT_AGY_HOME"):
        env |= {"HOME": home, "AGY_CLI_FORCE_FILE_TOKEN_STORAGE": "1"}
    return env


@dataclass
class AntigravitySession:
    model_id: str
    system: str
    conversation_id: str | None = None

    def __post_init__(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="hotseat-agy-"))
        agents = self.dir / ".agents" / "agents"
        agents.mkdir(parents=True)
        (agents / "hotseat.md").write_text(AGY_AGENT + self.system)

    def send(self, user_text: str) -> TurnReply:
        """Start an Antigravity conversation or resume it with one turn."""

        def call() -> TurnReply:
            cmd = [
                AGY_BIN,
                "--agent",
                "hotseat",
                "--model",
                self.model_id,
                "--disable-slash-commands",
                "--output-format",
                "json",
            ]
            if self.conversation_id:
                cmd += ["--conversation", self.conversation_id]
            started = time.perf_counter()
            out = _run([*cmd, "-p", user_text], self.dir, _agy_env())
            latency = int((time.perf_counter() - started) * 1000)
            try:
                d = json.loads(out.stdout)
            except json.JSONDecodeError as exc:
                raise BackendError(
                    f"agy rc={out.returncode}: {out.stderr[-400:]}"
                ) from exc
            text = str(d.get("response") or "")
            if d.get("status") != "SUCCESS" or not text.strip():
                raise BackendError(f"agy error: {str(d.get('error'))[:400]}")
            self.conversation_id = d.get("conversation_id")
            usage = d.get("usage") or {}
            return TurnReply(
                text=text,
                latency_ms=latency,
                input_tokens=int(usage.get("input_tokens", 0)),
                output_tokens=int(usage.get("output_tokens", 0)),
            )

        return _with_retries(call, f"agy {self.model_id}")

    def close(self) -> None:
        """Remove the session's scratch directory."""
        shutil.rmtree(self.dir, ignore_errors=True)


def openrouter_client_from_env() -> OpenRouterClient:
    """Build an OpenRouter client from OPENROUTER_API_KEY."""
    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        raise BackendError("OPENROUTER_API_KEY is not set")
    return OpenRouterClient(key, timeout=300.0, app_name="Hotseat")


def cli_versions() -> dict[str, str]:
    """Versions of the subscription CLIs, for the run manifest."""
    versions: dict[str, str] = {}
    for name, binary in (
        ("codex", CODEX_BIN),
        ("claude", CLAUDE_BIN),
        ("agy", AGY_BIN),
    ):
        try:
            out = subprocess.run(
                [binary, "--version"],
                capture_output=True,
                text=True,
                timeout=30,
                stdin=subprocess.DEVNULL,
            )
            versions[name] = out.stdout.strip() or out.stderr.strip()
        except (OSError, subprocess.TimeoutExpired) as exc:
            versions[name] = f"unavailable: {exc}"
    return versions


def default_session_factory() -> SessionFactory:
    """Session factory that shares one OpenRouter client across threads."""
    client_box: dict[str, object] = {}
    lock = threading.Lock()

    def make(model: Model, system: str) -> Session:
        if model.backend == "codex":
            return CodexSession(model_id=model.model_id, system=system)
        if model.backend == "claude_code":
            return ClaudeCodeSession(model_id=model.model_id, system=system)
        if model.backend == "antigravity":
            return AntigravitySession(model_id=model.model_id, system=system)
        with lock:
            if "c" not in client_box:
                client_box["c"] = openrouter_client_from_env()
        return OpenRouterSession(
            client=client_box["c"],  # type: ignore[arg-type]
            model_id=model.model_id,
            system=system,
            max_tokens=model.max_tokens,
            temperature=model.temperature,
            price_input=model.price_input,
            price_output=model.price_output,
        )

    return make
