# Market, one round

Status: built and tried with one model (2026-12-29). The first trial shows this
version is too easy to rank models. The game with rivals in `rivals.md` is the
next version.

The question for this version: can a model turn a noisy note into profit when its
own order moves the price? It does not test what happens when several models are
right.

## Rules

- True value: normal, mean $100, standard deviation $10.
- Note: true value plus an error of $5, $10 or $20. The model is told which.
- Price: `100 + 0.05 x net shares bought`, the same for everyone.
- Orders are whole shares, 500 at most each way.
- Profit: `shares x (true value - price)`.
- The past prices say nothing about the value.

0.05 is the Kyle (1985) one-round price impact for one trader who knows the
value, given the spread of the other orders. At that number the market maker
breaks even against the truth reader.

## Checks

- The truth reader earns within 1% of theory over 1,000,000 draws. Theory is
  about $500 a case.
- On 400,000 shared draws, the game's price and profit rules give the same
  profit as the reference simulation, 501.4767. The simulation stays outside this
  repo, so this was run by hand.
- The no-signal trader's average is close to zero but not equal to it. Its own
  orders cost it about $5 a case, 1% of what the truth reader earns.
- A run stops at its call limit and resumes without repeating finished cases.

## First trial, 2026-12-29

Claude Haiku 5.5, 9 public and 24 hidden cases, 33 calls.

| Trader | Average profit | 95% range |
|---|---|---|
| Truth reader | +480 | +235 to +769 |
| Note reader | +287 | +77 to +528 |
| Claude Haiku 5.5 | +284 | +75 to +526 |
| No signal | +4 | -26 to +33 |

Haiku sent the note reader's exact order in 30 of 33 cases. All 33 orders were
valid. The prompt gives every number the best order needs, so the task is a short
calculation. Haiku is a small model, so larger ones will probably match it.

Profit alone is also noisy. Even for the note reader, the range over 33 cases is
about $220 each way. The difference from the note reader on the same cases is the
useful number.

## Left out

Confidence scores, rival models, speed, more than one round, a results export and
a site page.
