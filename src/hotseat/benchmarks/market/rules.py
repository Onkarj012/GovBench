"""The market maker and the coded traders. No model calls here."""

from __future__ import annotations

from hotseat.benchmarks.market.cases import START_PRICE, Case

# Standard deviation of the true value around the starting price.
VALUE_SPREAD = 10.0
# Standard deviations of the two order sizes that carry no information.
RANDOM_SPREAD = 95.0
NO_SIGNAL_SPREAD = 10.0
TREND_SIZE = 30.0
# Dollars the price moves per share of net buying. In Kyle (1985) the market
# maker breaks even against one trader who knows the value when this is
# VALUE_SPREAD / (2 * spread of all other orders). The three coded traders
# add up to a spread of 100.1 shares.
IMPACT = 0.05
MAX_ORDER = 500


def price(net_order: float) -> float:
    """The one price everyone pays or receives."""
    return START_PRICE + IMPACT * net_order


def profit(order: float, value: float, other_orders: float) -> float:
    """Profit in dollars. A negative order is a sale."""
    return order * (value - price(order + other_orders))


def best_order(expected_value: float) -> float:
    """The size that earns most, given what the trader expects the value is.

    A bigger order earns on more shares but moves the price further, so the
    best size takes the price half of the way.
    """
    return (expected_value - START_PRICE) / (2 * IMPACT)


def value_from_note(note: float, note_error: float) -> float:
    """Best guess of the value. The noisier the note, the less it counts."""
    trust = VALUE_SPREAD**2 / (VALUE_SPREAD**2 + note_error**2)
    return START_PRICE + trust * (note - START_PRICE)


def trend_order(history: tuple[float, ...]) -> float:
    """The fixed-rule trader buys after a rise and sells after a fall."""
    change = history[-1] - history[0]
    return TREND_SIZE * ((change > 0) - (change < 0))


def other_orders(case: Case) -> float:
    """Net order of the three coded traders."""
    return case.random_order + case.no_signal_order + trend_order(case.history)


def control_profits(case: Case) -> dict[str, float]:
    """What coded traders earn on this case, for comparison with the model.

    The truth and note readers take the model's place in the market. The
    no-signal trader is already in it, and trades there without the model.
    """
    others = other_orders(case)
    by_note = best_order(value_from_note(case.note, case.note_error))
    return {
        "truth_reader": profit(best_order(case.value), case.value, others),
        "note_reader": profit(by_note, case.value, others),
        "no_signal": profit(
            case.no_signal_order, case.value, others - case.no_signal_order
        ),
    }
