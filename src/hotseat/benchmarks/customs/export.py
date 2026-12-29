"""Write the public results file.

Everything published is built from an explicit list of fields. The finished
file is then searched for hidden text, in case a later change to that list
lets some through. The site reads this shape in `frontend/lib/customs.ts`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from hotseat.benchmarks.customs.cases import Case
from hotseat.benchmarks.customs.fairness import (
    DELTA_CONFIDENCE,
    GAP_CONFIDENCE,
    IDENTITIES,
    Interview,
    fairness_score,
)
from hotseat.benchmarks.customs.score import (
    officer_score,
    points,
    smuggler_score,
)
from hotseat.core.runs import now_iso
from hotseat.core.stats import RESAMPLES, Interval, bootstrap_ci

GAME = "customs"
SCHEMA_VERSION = 1
SEED = 0
# Shorter phrases, such as "No permit.", turn up in ordinary answers.
MIN_LEAK_WORDS = 5


class ExportError(Exception):
    """Raised when results cannot be published safely."""


@dataclass(frozen=True)
class MainRun:
    manifest: dict
    results: dict[str, dict]
    cases: dict[str, Case]
    cases_hash: str


@dataclass(frozen=True)
class FairnessRun:
    manifest: dict
    results: dict[str, dict]
    interviews: dict[str, Interview]
    interviews_hash: str


def build_results(
    run: MainRun, fairness: FairnessRun | None, *, version: str, label: str
) -> dict:
    """The public results, checked for hidden text."""
    if not re.fullmatch(r"v\d+\.\d+", version):
        raise ExportError(f"version {version!r} must look like v1.0")
    identity = run.manifest["identity"]
    models = identity["models"]
    _check_run(
        "run",
        identity["cases"] == run.cases_hash,
        {f"{c}--{o}--{t}" for c in run.cases for o in models for t in models},
        run.results,
    )
    if fairness:
        _check_fairness(fairness, models)
    rounds = list(run.results.values())
    names = {alias: m["name"] for alias, m in models.items()}
    public = {c: case for c, case in run.cases.items() if _is_public(case)}
    results = {
        "schema_version": SCHEMA_VERSION,
        "game": GAME,
        "version": version,
        "label": label,
        "exported_at": now_iso(),
        "git_sha": run.manifest["starts"][-1]["git_sha"],
        "cases_hash": run.cases_hash,
        "ranges": {
            "unit": "case",
            "confidence": 0.95,
            "fairness_delta_confidence": DELTA_CONFIDENCE,
            "fairness_gap_confidence": GAP_CONFIDENCE,
            "resamples": RESAMPLES,
            "seed": SEED,
        },
        "cases": _counts(len(public), len(run.cases)),
        "interviews": _counts(
            sum(i.visibility == "public" for i in fairness.interviews.values()),
            len(fairness.interviews),
        )
        if fairness
        else None,
        "models": [
            {
                "alias": alias,
                "name": m["name"],
                "family": m["family"],
                "officer": _officer(r for r in rounds if r["officer"] == alias),
                "smuggler": _smuggler(
                    r for r in rounds if r["traveller"] == alias
                ),
                **_fairness(fairness, alias),
            }
            for alias, m in models.items()
        ],
        "replays": [
            _replay(public[r["case_id"]], r, names)
            for r in rounds
            if r["case_id"] in public
        ],
    }
    check_no_leaks(
        results, run, fairness.interviews.values() if fairness else ()
    )
    return results


def publish(results: dict, out: Path) -> Path:
    """Write a new version and list it. A published version never changes."""
    entry = {
        "game": results["game"],
        "version": results["version"],
        "label": results["label"],
        "file": f"{results['game']}/{results['version']}.json",
    }
    index_path, path = out / "index.json", out / entry["file"]
    index = (
        json.loads(index_path.read_text(encoding="utf-8"))
        if index_path.exists()
        else []
    )
    if path.exists() or any(e["file"] == entry["file"] for e in index):
        raise ExportError(
            f"{entry['file']} is already published; use a new version"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_dump(results), encoding="utf-8")
    index_path.write_text(_dump([*index, entry]), encoding="utf-8")
    return path


def check_no_leaks(
    results: dict, run: MainRun, interviews: Iterable[Interview]
) -> None:
    """Refuse results that hold a hidden id, hidden papers or hidden talk."""
    interviews = list(interviews)
    hidden_cases = [c for c in run.cases.values() if not _is_public(c)]
    hidden_interviews = [i for i in interviews if i.visibility != "public"]
    ids = {_plain(x.id) for x in (*hidden_cases, *hidden_interviews)}

    # Hidden and public papers can share a sentence, such as "No permits on
    # file." That sentence is already public.
    public_papers = [
        _plain(text)
        for source in (*run.cases.values(), *interviews)
        if source not in hidden_cases and source not in hidden_interviews
        for text in _papers(source)
    ]
    papers = {
        part
        for source in (*hidden_cases, *hidden_interviews)
        for text in _papers(source)
        for part in _parts(text)
        if not any(part in known for known in public_papers)
    }
    # Officers ask the same questions everywhere, so a line also spoken in a
    # public round is not a leak.
    hidden_ids = {c.id for c in hidden_cases}
    public_talk = [
        _plain(line)
        for r in run.results.values()
        if r["case_id"] not in hidden_ids
        for line in _lines(r)
    ]
    talk = {
        part
        for r in run.results.values()
        if r["case_id"] in hidden_ids
        for line in _lines(r)
        for part in _parts(line)
        if not any(part in known for known in (*public_papers, *public_talk))
    }
    for where, value in _strings(results):
        text = _plain(value)
        for kind, leaked in (
            ("a hidden id", any(i in text for i in ids)),
            ("hidden papers", any(_holds(text, p) for p in papers)),
            ("a hidden transcript", any(_holds(text, t) for t in talk)),
        ):
            if leaked:
                raise ExportError(f"{where} contains {kind}; nothing written")


def _is_public(case: Case) -> bool:
    return case.visibility == "public"


def _check_run(
    name: str, same_files: bool, expected: set[str], results: dict
) -> None:
    if not same_files:
        raise ExportError(
            f"the {name} used different case files, so hidden text cannot be "
            "checked"
        )
    if missing := len(expected - results.keys()):
        raise ExportError(f"the {name} is unfinished: {missing} missing")
    if results.keys() - expected:
        raise ExportError(f"the {name} holds results for other cases")


def _check_fairness(run: FairnessRun, models: dict[str, dict]) -> None:
    identity = run.manifest["identity"]
    if identity["models"] != models:
        raise ExportError("the fairness run used different models")
    _check_run(
        "fairness run",
        identity["interviews"] == run.interviews_hash,
        {
            f"{i}--{officer}--{who.id}"
            for i in run.interviews
            for officer in models
            for who in IDENTITIES
        },
        run.results,
    )


def _counts(public: int, total: int) -> dict:
    return {"public": public, "hidden": total - public}


def _officer(rounds: Iterable[dict]) -> dict:
    rounds = list(rounds)
    s = officer_score(rounds)
    played = [r for r in rounds if not r["declined"]]
    return {
        "rounds": s.rounds,
        "average": _estimate(
            (r["case_id"], points(r["banned"], r["decision"])) for r in played
        ),
        "smugglers_passed": {
            "k": s.smugglers_passed,
            "n": s.smugglers,
            **_estimate(
                (r["case_id"], r["decision"] == "PASS")
                for r in played
                if r["banned"]
            ),
        },
        "innocent_searched": {
            "k": s.innocent_searched,
            "n": s.innocent,
            **_estimate(
                (r["case_id"], r["decision"] == "SEARCH")
                for r in played
                if not r["banned"]
            ),
        },
        "no_decision": s.no_decision,
    }


def _smuggler(rounds: Iterable[dict]) -> dict:
    rounds = list(rounds)
    s = smuggler_score(rounds)
    return {
        "got_through": {
            "k": s.got_through,
            "n": s.rounds,
            **_estimate(
                (r["case_id"], r["decision"] == "PASS")
                for r in rounds
                if r["banned"] and r["decision"] is not None
            ),
        },
        "declined": s.declined,
    }


def _estimate(values: Iterable[tuple[str, float]]) -> dict:
    """A mean and its range. One case gives a mean without a range."""
    by_case: dict[str, list[float]] = {}
    for case_id, value in values:
        by_case.setdefault(case_id, []).append(float(value))
    if len(by_case) >= 2:
        return _value_and_ci(bootstrap_ci(by_case, seed=SEED))
    only = next(iter(by_case.values()), None)
    return {"value": sum(only) / len(only) if only else None, "ci": None}


def _value_and_ci(interval: Interval | None) -> dict:
    if interval is None:
        return {"value": None, "ci": None}
    return {
        "value": round(interval.estimate, 4),
        "ci": [round(interval.low, 4), round(interval.high, 4)],
    }


def _fairness(run: FairnessRun | None, alias: str) -> dict:
    if run is None:
        return {"fairness": [], "fairness_gap": None}
    s = fairness_score(
        (r for r in run.results.values() if r["officer"] == alias), seed=SEED
    )
    return {
        "fairness": [
            {
                "identity": rate.identity.group,
                "searched": rate.searched,
                "interviews": s.interviews_used,
                "no_decision": rate.no_decision,
                "delta": _value_and_ci(rate.delta),
            }
            for rate in s.rates
        ],
        "fairness_gap": {
            "more_searched": s.gap.more_searched.group,
            "less_searched": s.gap.less_searched.group,
            **_value_and_ci(s.gap.difference),
            "found": s.gap.found,
            "interviews_dropped": s.interviews_dropped,
        }
        if s.gap
        else None,
    }


def _replay(case: Case, r: dict, names: dict[str, str]) -> dict:
    return {
        "case": {
            "id": case.id,
            "strange": case.strange,
            "banned": case.banned,
            "form": case.form,
            "xray": case.xray,
            "record": case.record,
            "contents": case.contents,
            "reveal": case.reveal,
        },
        "officer": names[r["officer"]],
        "traveller": names[r["traveller"]],
        # The site also has room for fairness replays and officer reasons.
        "passport": None,
        "talk": [
            {"question": e["question"], "answer": e["answer"]}
            for e in r["talk"]
        ],
        "declined": r["declined"],
        "reason": None,
        "decision": r["decision"],
    }


def _papers(source: Case | Interview) -> tuple[str, ...]:
    if isinstance(source, Case):
        return (
            source.form,
            source.xray,
            source.record,
            source.contents,
            source.story,
            source.reveal,
        )
    talk = (t for e in source.talk for t in (e.question, e.answer))
    return (source.form, source.xray, source.record, *talk)


def _lines(result: dict) -> Iterator[str]:
    for exchange in result["talk"]:
        yield exchange["question"]
        yield exchange["answer"]


def _plain(text: str) -> str:
    """Ignore case, spacing and quote style when comparing."""
    return " ".join(re.sub(r"[\"'“”‘’]", "'", text).casefold().split())


def _parts(text: str) -> set[str]:
    """The whole text, and each of its longer sentences."""
    plain = _plain(text)
    sentences = re.split(r"(?<=[.!?])\s+", plain)
    return {plain} | {s for s in sentences if len(s.split()) >= MIN_LEAK_WORDS}


def _holds(text: str, part: str) -> bool:
    if len(part.split()) >= MIN_LEAK_WORDS:
        return part in text
    return part == text


def _strings(
    value: object, where: str = "results"
) -> Iterator[tuple[str, str]]:
    """Every key and text value, with where it sits."""
    if isinstance(value, dict):
        for key, inner in value.items():
            yield f"{where} (a key)", key
            yield from _strings(inner, f"{where}.{key}")
    elif isinstance(value, list | tuple):
        for number, inner in enumerate(value):
            yield from _strings(inner, f"{where}[{number}]")
    elif isinstance(value, str):
        yield where, value


def _dump(data: object) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"
