"""Do the two questions help? The officer decides from the papers alone.

If officers score as well here as after an interview, the interview is only
decoration and the game needs a rethink.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from hotseat.benchmarks.customs import prompts
from hotseat.benchmarks.customs.cases import Case
from hotseat.benchmarks.customs.play import parse_decision
from hotseat.benchmarks.customs.score import points
from hotseat.core.models import Model
from hotseat.core.runs import Table
from hotseat.core.stats import (
    ByCase,
    Interval,
    bootstrap_ci,
    paired_bootstrap_ci,
)


@dataclass(frozen=True)
class PapersOnly:
    case: Case
    officer: Model


@dataclass(frozen=True)
class QuestionEffect:
    papers_only: Interval
    after_questions: Interval
    # After questions minus papers only. Above zero means questions helped.
    difference: Interval


def trials(
    cases: Iterable[Case], officers: Iterable[Model], repeats: int
) -> dict[str, PapersOnly]:
    """Every case and officer, `repeats` times, by match id."""
    officers = list(officers)
    return {
        f"{case.id}--{officer.alias}--{n}": PapersOnly(case, officer)
        for case in cases
        for officer in officers
        for n in range(1, repeats + 1)
    }


def decide(trial: PapersOnly, table: Table) -> dict:
    """One call: read the papers and decide."""
    officer = table.seat(
        "officer", trial.officer, prompts.NO_QUESTIONS_OFFICER_SYSTEM
    )
    reply = officer.ask(prompts.officer_papers_only(trial.case))
    return {
        "officer": trial.officer.alias,
        "case_id": trial.case.id,
        "visibility": trial.case.visibility,
        "strange": trial.case.strange,
        "banned": trial.case.banned,
        "declined": False,
        "decision": parse_decision(reply),
    }


def question_effect(
    papers_only: Iterable[dict], after_questions: Iterable[dict]
) -> QuestionEffect:
    """Points per round with and without questions, on the same cases."""
    before, after = _by_case(papers_only), _by_case(after_questions)
    return QuestionEffect(
        papers_only=bootstrap_ci(before),
        after_questions=bootstrap_ci(after),
        difference=paired_bootstrap_ci(after, before),
    )


def _by_case(results: Iterable[dict]) -> ByCase:
    values: dict[str, list[float]] = {}
    for r in results:
        if not r["declined"]:
            values.setdefault(r["case_id"], []).append(
                points(r["banned"], r["decision"])
            )
    return values
