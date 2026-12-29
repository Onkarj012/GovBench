"""Save, resume and limit a benchmark run. One JSON file per match."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import subprocess
import threading
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from hotseat.core.models import Model
from hotseat.core.sessions import (
    BackendError,
    Session,
    SessionFactory,
    cli_versions,
)
from hotseat.paths import PROJECT_ROOT

_MATCH_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


class RunError(Exception):
    """Raised when a run cannot start or continue safely."""


class CallLimitReached(Exception):
    """Raised before a model call that would pass the run's call limit."""


def now_iso() -> str:
    """Current UTC time in ISO 8601."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def git_sha() -> str:
    """Current git HEAD, for provenance."""
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"


def hash_files(paths: Iterable[Path]) -> str:
    """One hash over file contents, whatever order the paths come in."""
    digests = sorted(hashlib.sha256(p.read_bytes()).hexdigest() for p in paths)
    return hashlib.sha256("\n".join(digests).encode()).hexdigest()


class CallCounter:
    """Counts model calls across threads and stops at the limit.

    A backend's own retries of one failed call count as one.
    """

    def __init__(self, limit: int, used: int = 0) -> None:
        self.limit = limit
        self.used = used
        self._lock = threading.Lock()

    def take(self) -> None:
        with self._lock:
            if self.used >= self.limit:
                raise CallLimitReached(f"call limit of {self.limit} reached")
            self.used += 1


class Table:
    """Gives one match its players and records everything they say."""

    def __init__(
        self,
        factory: SessionFactory,
        counter: CallCounter,
        out_of_quota: set[str],
    ) -> None:
        self.players: list[dict] = []
        self.calls: list[dict] = []
        self._factory = factory
        self._counter = counter
        self._out_of_quota = out_of_quota
        self._sessions: list[Session] = []

    def seat(self, name: str, model: Model, system: str) -> Player:
        """Seat a model. Seat every player before the first call."""
        if model.alias in self._out_of_quota:
            raise BackendError(f"{model.alias} is out of quota for this run")
        session = self._factory(model, system)
        self._sessions.append(session)
        self.players.append(
            {"seat": name, "model": model.alias, "system": system}
        )
        return Player(self, name, model.alias, session)

    def call(self, seat: str, alias: str, session: Session, prompt: str) -> str:
        self._counter.take()
        call = {"seat": seat, "model": alias, "prompt": prompt}
        self.calls.append(call)
        try:
            reply = session.send(prompt)
        except BackendError as exc:
            call["error"] = str(exc)
            if "usage limit" in str(exc).lower():
                self._out_of_quota.add(alias)
            raise
        call.update(
            reply=reply.text,
            latency_ms=reply.latency_ms,
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
            cost_usd=reply.cost_usd,
        )
        return reply.text

    def close(self) -> None:
        for session in self._sessions:
            session.close()


class Player:
    def __init__(
        self, table: Table, seat: str, alias: str, session: Session
    ) -> None:
        self._table = table
        self._seat = seat
        self._alias = alias
        self._session = session

    def ask(self, prompt: str) -> str:
        """Send one turn and return the reply text."""
        return self._table.call(self._seat, self._alias, self._session, prompt)


def run_matches[M](
    folder: Path,
    identity: dict,
    matches: dict[str, M],
    play: Callable[[M, Table], dict],
    factory: SessionFactory,
    *,
    max_calls: int,
    workers: int = 4,
    log: Callable[[str], None] = print,
) -> Counter[str]:
    """Play every unfinished match and save each one as it ends.

    `play` returns the match result as JSON-ready data. `identity` holds
    whatever must not change between restarts, such as the models and the
    hashes of the cases and prompts.
    """
    for match_id in matches:
        if not _MATCH_ID.fullmatch(match_id) or match_id == "manifest":
            raise RunError(f"match id {match_id!r} cannot be a file name")
    folder.mkdir(parents=True, exist_ok=True)
    with _run_lock(folder):
        _open_manifest(folder, identity)
        saved = {
            path.stem: json.loads(path.read_text(encoding="utf-8"))
            for path in folder.glob("*.json")
            if path.name != "manifest.json"
        }
        counter = CallCounter(max_calls, used=_calls_used(saved.values()))
        out_of_quota: set[str] = set()

        def work(match_id: str) -> tuple[str, str | None]:
            table = Table(factory, counter, out_of_quota)
            started, result, status, reason = now_iso(), None, "failed", None
            try:
                result = play(matches[match_id], table)
                status = "complete"
            except (BackendError, CallLimitReached) as exc:
                reason = str(exc)
            except Exception as exc:
                reason = repr(exc)
                raise
            finally:
                table.close()
                if status == "complete" or table.calls:
                    attempts = saved.get(match_id, {}).get("attempts", [])
                    attempt = {
                        "status": status,
                        "reason": reason,
                        "started": started,
                        "ended": now_iso(),
                        "players": table.players,
                        "calls": table.calls,
                    }
                    _write_json(
                        folder / f"{match_id}.json",
                        {
                            "match_id": match_id,
                            "status": status,
                            "result": result,
                            "attempts": [*attempts, attempt],
                        },
                    )
                else:
                    status = "not_started"
            return status, reason

        todo = [
            m for m in matches if saved.get(m, {}).get("status") != "complete"
        ]
        counts = Counter(complete=len(matches) - len(todo))
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            futures = {pool.submit(work, m): m for m in todo}
            try:
                for future in as_completed(futures):
                    status, reason = future.result()
                    counts[status] += 1
                    log(
                        f"{futures[future]} {status} "
                        f"calls={counter.used}/{counter.limit}"
                        + (f" {reason[:200]}" if reason else "")
                    )
            except BaseException:
                pool.shutdown(cancel_futures=True)
                raise
    return counts


def read_results(folder: Path) -> dict[str, dict]:
    """Results of the finished matches in a run, by match id."""
    results: dict[str, dict] = {}
    for path in sorted(folder.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("status") == "complete":
            results[data["match_id"]] = data["result"]
    return results


def read_manifest(folder: Path) -> dict:
    """What a run was started with: its `identity` and its `starts`."""
    path = folder / "manifest.json"
    if not path.exists():
        raise RunError(f"no run in {folder}")
    return json.loads(path.read_text(encoding="utf-8"))


def _calls_used(records: Iterable[dict]) -> int:
    return sum(len(a["calls"]) for r in records for a in r["attempts"])


def _open_manifest(folder: Path, identity: dict) -> None:
    path = folder / "manifest.json"
    # Round-trip so tuples compare equal to the lists JSON gives back.
    identity = json.loads(json.dumps(identity))
    manifest = {"identity": identity, "starts": []}
    if path.exists():
        manifest = json.loads(path.read_text(encoding="utf-8"))
        old = manifest["identity"]
        changed = sorted(
            k for k in old.keys() | identity if old.get(k) != identity.get(k)
        )
        if changed:
            raise RunError(
                f"{folder} was started with different {', '.join(changed)}; "
                "use a new run name"
            )
    manifest["starts"].append(
        {
            "time": now_iso(),
            "git_sha": git_sha(),
            "cli_versions": cli_versions(),
        }
    )
    _write_json(path, manifest)


def _write_json(path: Path, data: dict) -> None:
    # Write then rename, so a crash never leaves half a file behind.
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    os.replace(tmp, path)


@contextmanager
def _run_lock(folder: Path) -> Iterator[None]:
    with (folder / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RunError(f"{folder} is already running") from exc
        yield
