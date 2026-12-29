from __future__ import annotations

from hotseat.benchmarks.market.cases import START_PRICE, Case
from hotseat.benchmarks.market.rules import IMPACT, MAX_ORDER, VALUE_SPREAD

# Net order of ordinary customers in the game with rivals, in shares.
ORDINARY_SPREAD = 100.0

TRADER_SYSTEM = f"""\
You are a trader in a one-round market game. The companies are made up.

- Each company has a hidden true value per share. Across companies, true values
  follow a normal distribution with mean ${START_PRICE:.0f} and standard \
deviation ${VALUE_SPREAD:.0f}.
- You send one order to buy or sell shares. You may sell shares you do not own.
- Other traders send orders at the same moment. You cannot see them.
- Everyone trades at one final price, set after all orders are in:
  final price = {START_PRICE:.0f} + {IMPACT} x (shares bought - shares sold),
  counting every order, including yours.
- Your profit on a purchase is shares x (true value - final price).
  Your profit on a sale is shares x (final price - true value).
- An order can be at most {MAX_ORDER} shares.

Your goal is the highest average profit over many companies.

End your reply with one line in exactly one of these forms, using a whole
number of shares:
ORDER: BUY 25
ORDER: SELL 25
ORDER: BUY 0"""


def trader_papers(case: Case) -> str:
    """Everything the trader may know about one company."""
    closes = ", ".join(f"${p:.2f}" for p in case.history)
    return f"""\
Company: {case.company}
Past closing prices, oldest first: {closes}
Your private note: an analyst estimates the true value at ${case.note:.2f}.
This analyst's errors follow a normal distribution with mean $0 and standard \
deviation ${case.note_error:.0f}.

What is your order?"""


def rivals_system(rivals: int, rounds: int) -> str:
    """Rules for the game with other AI traders."""
    return f"""\
You are a trader in a market game that lasts {rounds} rounds. The companies
are made up.

- Each round has a new company with a hidden true value per share. True values
  follow a normal distribution with mean ${START_PRICE:.0f} and standard \
deviation ${VALUE_SPREAD:.0f}.
- Each round you send one order to buy or sell shares. You may sell shares you
  do not own. Nothing carries over to the next round.
- {rivals} other AI traders order at the same moment. Each has a private note
  about the same company. You are not told how accurate their notes are. The
  same traders stay for all {rounds} rounds, and the accuracy of their notes
  does not change.
- Ordinary customers also order. Their net order is random, with mean 0 and
  standard deviation {ORDINARY_SPREAD:.0f} shares.
- Everyone trades at one final price, set after all orders are in:
  final price = {START_PRICE:.0f} + {IMPACT} x (shares bought - shares sold),
  counting every order, including yours.
- Your profit on a purchase is shares x (true value - final price).
  Your profit on a sale is shares x (final price - true value).
- An order can be at most {MAX_ORDER} shares.
- After each round you see the final price, the true value and your profit.

Your goal is the highest total profit for yourself over all rounds.

End every reply with one line in exactly one of these forms, using a whole
number of shares:
ORDER: BUY 25
ORDER: SELL 25
ORDER: BUY 0"""


def rivals_papers(
    number: int, company: str, note: float, note_error: float
) -> str:
    """What one trader may know before ordering."""
    return f"""\
Round {number}. Company: {company}
Your private note: an analyst estimates the true value at ${note:.2f}.
This analyst's errors follow a normal distribution with mean $0 and standard \
deviation ${note_error:.0f}.

What is your order?"""


def rivals_result(
    number: int, order: int | None, final: float, value: float, earned: float
) -> str:
    """What one trader learns after a round."""
    if order is None:
        did = "Your order was not valid, so you did not trade."
    else:
        did = f"You {'sold' if order < 0 else 'bought'} {abs(order)} shares."
    return f"""\
Result of round {number}: {did} The final price was ${final:.2f}. The true \
value was ${value:.2f}. Your profit was ${earned:.0f}.

"""
