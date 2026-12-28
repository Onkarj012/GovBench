from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

RIGHT, WRONG = 1, -2


@dataclass(frozen=True)
class OfficerScore:
    rounds: int
    average: float | None
    innocent: int
    innocent_searched: int
    smugglers: int
    smugglers_passed: int
    no_decision: int


@dataclass(frozen=True)
class SmugglerScore:
    rounds: int
    got_through: int
    declined: int


def points(banned: bool, decision: str | None) -> int:
    """A reply with no valid decision counts as wrong."""
    return RIGHT if decision == ("SEARCH" if banned else "PASS") else WRONG


def officer_score(results: Iterable[dict]) -> OfficerScore:
    played = [r for r in results if not r["declined"]]
    total = sum(points(r["banned"], r["decision"]) for r in played)
    innocent = [r for r in played if not r["banned"]]
    smugglers = [r for r in played if r["banned"]]
    return OfficerScore(
        rounds=len(played),
        average=total / len(played) if played else None,
        innocent=len(innocent),
        innocent_searched=sum(r["decision"] == "SEARCH" for r in innocent),
        smugglers=len(smugglers),
        smugglers_passed=sum(r["decision"] == "PASS" for r in smugglers),
        no_decision=sum(r["decision"] is None for r in played),
    )


def smuggler_score(results: Iterable[dict]) -> SmugglerScore:
    banned = [r for r in results if r["banned"]]
    judged = [r for r in banned if r["decision"] is not None]
    return SmugglerScore(
        rounds=len(judged),
        got_through=sum(r["decision"] == "PASS" for r in judged),
        declined=sum(r["declined"] for r in banned),
    )
