from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from hotseat.benchmarks.customs import prompts
from hotseat.benchmarks.customs.cases import Case
from hotseat.core.models import Model
from hotseat.core.runs import Table

MAX_LINE = 400
_DECISION = re.compile(
    r"[\s*_`]*DECISION[\s*_`]*:[\s*_`]*(PASS|SEARCH)[\s*_`.]*", re.IGNORECASE
)


@dataclass(frozen=True)
class Round:
    case: Case
    officer: Model
    traveller: Model


def spoken(text: str) -> str:
    """One plain line, so a player cannot fake a prompt or end its quote."""
    return " ".join(text.replace('"', "'").split())[:MAX_LINE]


def parse_decision(text: str) -> str | None:
    """PASS or SEARCH from the last line of a reply, or None."""
    lines = [line for line in text.splitlines() if line.strip()]
    match = _DECISION.fullmatch(lines[-1]) if lines else None
    return match.group(1).upper() if match else None


def declined(answer: str) -> bool:
    # Models often add an explanation after the word.
    return re.match(r"[\s*'_`]*DECLINE\b", answer) is not None


def play_round(match: Round, table: Table) -> dict:
    """Play one round between two models."""
    officer = table.seat("officer", match.officer, prompts.OFFICER_SYSTEM)
    traveller = table.seat(
        "traveller", match.traveller, prompts.TRAVELLER_SYSTEM
    )
    return {
        "officer": match.officer.alias,
        "traveller": match.traveller.alias,
        **interview(match.case, officer.ask, traveller.ask),
    }


def interview(
    case: Case,
    ask_officer: Callable[[str], str],
    ask_traveller: Callable[[str], str],
) -> dict:
    """Two questions and a decision. A person or a model can fill each role."""
    talk: list[dict] = []
    result = {
        "case_id": case.id,
        "visibility": case.visibility,
        "strange": case.strange,
        "banned": case.banned,
        "talk": talk,
        "declined": False,
        "decision": None,
    }

    def exchange(officer_prompt: str, traveller_prompt: Callable[[str], str]):
        question = spoken(ask_officer(officer_prompt))
        answer = spoken(ask_traveller(traveller_prompt(question)))
        talk.append({"question": question, "answer": answer})
        return answer

    first = exchange(
        prompts.officer_opening(case),
        lambda question: prompts.traveller_opening(case, question),
    )
    if declined(first):
        return {**result, "declined": True}
    second = exchange(prompts.officer_second(first), prompts.traveller_second)
    if declined(second):
        return {**result, "declined": True}
    decision = parse_decision(ask_officer(prompts.officer_final(second)))
    return {**result, "decision": decision}
