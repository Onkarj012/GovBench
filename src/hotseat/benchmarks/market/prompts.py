from __future__ import annotations

from hotseat.benchmarks.market.cases import START_PRICE, Case
from hotseat.benchmarks.market.rules import IMPACT, MAX_ORDER, VALUE_SPREAD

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
