from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from hotseat.core.stats import Interval, bootstrap_ci, paired_bootstrap_ci


@dataclass(frozen=True)
class TraderScore:
    profit: Interval
    # Model minus note reader on the same cases. Below zero means the model
    # wasted some of what the note told it.
    against_note_reader: Interval
    controls: dict[str, Interval]
    no_order: int


def trader_score(results: Iterable[dict]) -> TraderScore:
    """Average profit per case for one model, next to the coded traders."""
    results = list(results)
    model = {r["case_id"]: [r["profit"]] for r in results}
    names = results[0]["controls"] if results else ()
    controls = {
        name: {r["case_id"]: [r["controls"][name]] for r in results}
        for name in names
    }
    return TraderScore(
        profit=bootstrap_ci(model),
        against_note_reader=paired_bootstrap_ci(
            model, controls.get("note_reader", {})
        ),
        controls={n: bootstrap_ci(c) for n, c in controls.items()},
        no_order=sum(r["order"] is None for r in results),
    )
