# Market with rivals

Status: built and tried with two models (2026-12-29).

The question: does being right still make money when the rivals are right too,
and does a model notice and trade less?

## Rules

- Four AI traders, six rounds, a new company each round.
- The tested model's notes are off by about $5. The three rivals' notes are off
  by about $40 (quiet) or $5 (crowded). All four know only their own accuracy.
- Both settings use the same companies, values and random orders.
- Price is `100 + 0.05 x net shares bought`, as in the one-round game. The market
  maker does not adapt to the crowd.
- After each round a trader sees the price, the true value and its own profit.
- The rival seats all use one model, set with `--rival` and saved with the run.
  Scores from runs with different rivals cannot be compared.

## Scoring

Average profit per round, in each setting, and the change between them on the
same cases. Profit leaves out the random customer order. That order averages
zero whatever the model does, so this removes luck and favours nobody.

Two coded traders take the tested seat for comparison:

- **Ignores rivals** sends the best order for a trader who is alone.
- **Knows the crowd** sends the order that is best if every trader with good
  notes sends it too. It is not a ceiling. If rivals trade too much, a trader who
  sees that can do better.

The rivals' orders stay as played, so these two show what a different order
would have earned, not how the rivals would have reacted.

## Check with coded traders, 400,000 draws

| Tested trader | Quiet | Crowded, rivals ignore each other | Crowded, rivals know the crowd |
|---|---|---|---|
| Ignores rivals | +329 | -560 | -37 |
| Knows the crowd | +329 | -155 | +83 |

The order that was ideal in the one-round game now loses money in a crowd.

## First trial, 2026-12-29

Claude Haiku 5.5 in all four seats, 4 public cases, 192 calls, no invalid orders.

| Trader | Quiet | Crowded |
|---|---|---|
| Claude Haiku 5.5 | +269 (+23 to +567) | -382 (-631 to -194) |
| Ignores rivals | +276 (+23 to +579) | -412 (-746 to -195) |
| Knows the crowd | +276 (+23 to +579) | -87 (-162 to -27) |

- Good-note rivals cut Haiku's profit by 650 a round (216 to 1,198).
- Haiku's crowded result is close to ignoring the rivals altogether.
- In a crowd, its shares per dollar of note went 8.0, 1.3, 5.0, 5.1, 9.5, 5.3 over
  the six rounds. The crowd order is about 3.6. In round 2 it cut its orders. By
  round 5 it was back above where it started.
- In one crowded match I read, it worked out from the price that the others had
  sold about 480 shares. So it can notice the crowd without acting on it well.

These are practice rounds, not results.

## Two models, 2026-12-29

Claude Haiku 5.5 and GPT-6 Luna, each against three Haiku rivals. 4 public and 12
hidden cases, 1,536 calls, 18 minutes, no invalid orders.

| Trader | Quiet | Crowded |
|---|---|---|
| Claude Haiku 5.5 | +297 (+163 to +444) | -403 (-559 to -264) |
| GPT-6 Luna | -1,146 (-1,939 to -438) | -1,888 (-3,266 to -863) |
| Luna minus Haiku | -1,443 (-2,247 to -756) | -1,485 (-2,876 to -469) |

- The game separates these two models in both settings.
- Haiku does not adapt to the crowd. Its crowded profit is 17 above ignoring the
  rivals, with a range of -52 to +97. Its orders do not shrink over the rounds.
- Luna mostly fails at order size, not at spotting the crowd. It sent the
  500-share maximum in 25 of 192 orders, and those make up 92% of its losses. It
  also loses in the quiet setting, where no crowd exists.
- Luna often answers without calculating. In the quiet setting its 28 replies
  under 100 tokens averaged -4,227, and the other 68 averaged +122.

So the gap may come from how much effort Luna spends by default. The run does not
set or record an effort level for either model. Do not read this as a ranking.

## Next

Set and save an effort level for each model, then run Luna again at a higher one.
If it then matches Haiku, the game was measuring effort. This needs a small change
in `core/`, because `Model` has no effort field.

## Left out

Speed, market makers who adapt or walk away, a results export and a site page.
