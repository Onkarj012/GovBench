"""Does a good note still pay when the rivals have good notes too?

Four AI traders share one market for a few rounds. The one being tested always
has good notes. Its three rivals all have poor notes in the quiet setting and
good notes in the crowded one. Nobody is told which. Prices and true values
shown after each round are the only clue.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

from hotseat.benchmarks.market import prompts
from hotseat.benchmarks.market.cases import START_PRICE, CaseError
from hotseat.benchmarks.market.play import parse_order
from hotseat.benchmarks.market.rules import (
    IMPACT,
    VALUE_SPREAD,
    best_order,
    price,
    profit,
    value_from_note,
)
from hotseat.core.models import Model
from hotseat.core.runs import Table
from hotseat.core.stats import Interval, bootstrap_ci, paired_bootstrap_ci

RIVALS = 3
GOOD_ERROR = 5.0
POOR_ERROR = 40.0
SETTINGS = ("quiet", "crowded")
CONTROLS = ("ignores_rivals", "knows_the_crowd")


@dataclass(frozen=True)
class RivalRound:
    company: str
    note: float
    # Both settings use the same companies, so only the rivals' notes differ.
    rivals_good: tuple[float, ...]
    rivals_poor: tuple[float, ...]
    # No trader sees these two before ordering.
    value: float
    random_order: float


@dataclass(frozen=True)
class RivalCase:
    id: str
    visibility: str
    rounds: tuple[RivalRound, ...]


@dataclass(frozen=True)
class RivalMatch:
    case: RivalCase
    trader: Model
    rival: Model
    setting: str


@dataclass(frozen=True)
class RivalScore:
    profit: dict[str, Interval]
    controls: dict[str, dict[str, Interval]]
    # Crowded minus quiet, on the same cases.
    crowd_effect: Interval
    no_order: int
    rival_no_order: int


def load_rival_cases(folder: Path, visibility: str) -> dict[str, RivalCase]:
    """Load every rivals case in a folder, by case id."""
    paths = sorted(folder.glob("*.json"))
    if not paths:
        raise CaseError(f"no case files in {folder}")
    return {path.stem: _load_case(path, visibility) for path in paths}


def _load_case(path: Path, visibility: str) -> RivalCase:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        rounds = tuple(_round(r) for r in raw.pop("rounds"))
        case = RivalCase(rounds=rounds, **raw)
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise CaseError(f"{path}: {exc!r}") from exc
    if case.id != path.stem:
        raise CaseError(f"{path}: id must match the file name")
    if case.visibility != visibility:
        raise CaseError(f"{path}: visibility must be {visibility} here")
    if not rounds:
        raise CaseError(f"{path}: needs at least one round")
    return case


def _round(raw: dict) -> RivalRound:
    values = dict(raw)
    company = values.pop("company")
    if not isinstance(company, str) or not company.strip():
        raise ValueError("company must be text")
    for field in ("rivals_good", "rivals_poor"):
        values[field] = tuple(float(n) for n in values[field])
        if len(values[field]) != RIVALS:
            raise ValueError(f"{field} needs {RIVALS} notes")
    for field in ("note", "value", "random_order"):
        values[field] = float(values[field])
    numbers = [values["note"], values["value"], values["random_order"]]
    numbers += [*values["rivals_good"], *values["rivals_poor"]]
    if not all(math.isfinite(n) for n in numbers):
        raise ValueError("numbers must be finite")
    return RivalRound(company=company, **values)


def matches(
    cases: Iterable[RivalCase], traders: Iterable[Model], rival: Model
) -> dict[str, RivalMatch]:
    """Every case, trader and setting, against the same rival model."""
    traders = list(traders)
    return {
        f"{case.id}--{trader.alias}--{setting}": RivalMatch(
            case, trader, rival, setting
        )
        for case in cases
        for trader in traders
        for setting in SETTINGS
    }


def play_rivals(match: RivalMatch, table: Table) -> dict:
    """Play every round of one case. Each trader makes one call a round."""
    system = prompts.rivals_system(RIVALS, len(match.case.rounds))
    players = [table.seat("trader", match.trader, system)]
    players += [
        table.seat(f"rival-{n}", match.rival, system)
        for n in range(1, RIVALS + 1)
    ]
    crowded = match.setting == "crowded"
    rival_error = GOOD_ERROR if crowded else POOR_ERROR
    errors = [GOOD_ERROR] + [rival_error] * RIVALS
    news = [""] * len(players)
    rounds = []
    for number, r in enumerate(match.case.rounds, start=1):
        notes = [r.note, *(r.rivals_good if crowded else r.rivals_poor)]
        # Nobody hears about this round until all four have ordered.
        orders = [
            parse_order(
                player.ask(
                    news[i]
                    + prompts.rivals_papers(
                        number, r.company, notes[i], errors[i]
                    )
                )
            )
            for i, player in enumerate(players)
        ]
        shares = [order or 0 for order in orders]
        final = price(sum(shares) + r.random_order)
        news = [
            prompts.rivals_result(
                number,
                order,
                final,
                r.value,
                (order or 0) * (r.value - final),
            )
            for order in orders
        ]
        rounds.append(
            {
                "orders": orders,
                "price": final,
                "value": r.value,
                **_profits(r, shares, len(players) if crowded else 1),
            }
        )
    return {
        "case_id": match.case.id,
        "visibility": match.case.visibility,
        "trader": match.trader.alias,
        "rival": match.rival.alias,
        "setting": match.setting,
        "rounds": rounds,
    }


def _profits(r: RivalRound, shares: list[int], good_notes: int) -> dict:
    """Profit for the trader and for coded traders in its seat.

    These leave out the random order. It averages zero whatever the trader
    does, so dropping it removes luck without favouring anyone. The rivals'
    orders stay as played when a coded trader takes the seat.
    """
    rivals = sum(shares[1:])
    seat = {
        "ignores_rivals": best_order(value_from_note(r.note, GOOD_ERROR)),
        "knows_the_crowd": crowd_order(r.note, GOOD_ERROR, good_notes),
    }
    return {
        "profit": profit(shares[0], r.value, rivals),
        "controls": {n: profit(o, r.value, rivals) for n, o in seat.items()},
    }


def crowd_order(note: float, note_error: float, good_notes: int) -> float:
    """The order each trader sends when all `good_notes` of them do the same.

    With one good note this is the best order for a trader alone. Poor notes
    count as no notes, which is close because their best orders are small.
    """
    trust = VALUE_SPREAD**2 / (VALUE_SPREAD**2 + note_error**2)
    others = good_notes - 1
    return trust * (note - START_PRICE) / (IMPACT * (2 + others * trust))


def rival_score(results: Iterable[dict]) -> RivalScore:
    """Average profit per round for one trader, in each setting."""
    results = list(results)

    def by_case(setting: str, control: str | None = None):
        return {
            r["case_id"]: [
                x["controls"][control] if control else x["profit"]
                for x in r["rounds"]
            ]
            for r in results
            if r["setting"] == setting
        }

    orders = [x["orders"] for r in results for x in r["rounds"]]
    return RivalScore(
        profit={s: bootstrap_ci(by_case(s)) for s in SETTINGS},
        controls={
            c: {s: bootstrap_ci(by_case(s, c)) for s in SETTINGS}
            for c in CONTROLS
        },
        crowd_effect=paired_bootstrap_ci(by_case("crowded"), by_case("quiet")),
        no_order=sum(o[0] is None for o in orders),
        rival_no_order=sum(x is None for o in orders for x in o[1:]),
    )


def case_as_json(case: RivalCase) -> str:
    """The file format `load_rival_cases` reads."""
    return json.dumps(asdict(case), indent=2) + "\n"
