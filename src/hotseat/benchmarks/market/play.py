from __future__ import annotations

import re
from dataclasses import dataclass

from hotseat.benchmarks.market import prompts
from hotseat.benchmarks.market.cases import Case
from hotseat.benchmarks.market.rules import (
    MAX_ORDER,
    control_profits,
    other_orders,
    price,
    profit,
)
from hotseat.core.models import Model
from hotseat.core.runs import Table

_ORDER = re.compile(
    r"[\s*_`]*ORDER[\s*_`]*:[\s*_`]*(BUY|SELL)\s+(\d+|\d{1,3}(?:,\d{3})+)"
    r"(?:\s+shares?)?[\s*_`.]*",
    re.IGNORECASE | re.ASCII,
)


@dataclass(frozen=True)
class Round:
    case: Case
    trader: Model


def parse_order(text: str) -> int | None:
    """Signed shares from the last line of a reply, or None if not valid."""
    lines = [line for line in text.splitlines() if line.strip()]
    match = _ORDER.fullmatch(lines[-1]) if lines else None
    if match is None:
        return None
    shares = int(match.group(2).replace(",", ""))
    if shares > MAX_ORDER:
        return None
    return shares if match.group(1).upper() == "BUY" else -shares


def play_round(match: Round, table: Table) -> dict:
    """One call: read the papers and send one order."""
    trader = table.seat("trader", match.trader, prompts.TRADER_SYSTEM)
    order = parse_order(trader.ask(prompts.trader_papers(match.case)))
    return {"trader": match.trader.alias, **settle(match.case, order)}


def settle(case: Case, order: int | None) -> dict:
    """Set the price and work out profit. No valid order means no trade."""
    shares = order or 0
    others = other_orders(case)
    return {
        "case_id": case.id,
        "visibility": case.visibility,
        "order": order,
        "price": price(shares + others),
        "value": case.value,
        "profit": profit(shares, case.value, others),
        "controls": control_profits(case),
    }
