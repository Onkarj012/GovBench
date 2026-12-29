# Market

One AI trades one made-up company, once. It reads a noisy private note about the
company's true value and sends one order to buy or sell.

- The model sees past prices, the note, how far off such notes usually are, and
  the rule that sets the price. It never sees the true value or other orders.
- Three coded traders send orders at the same time. One is random, one follows
  the price trend, and one makes small guesses.
- Everyone trades at one price. Net buying pushes it up and net selling pushes
  it down, so a large order hurts its own price.
- The score is average profit per case. An invalid order counts as no trade, and
  the report counts these separately.

These nine cases are public practice. **They contain the answers.**

```bash
uv run hotseat market run --run-name <name> \
  --models claude-haiku-5.5 --max-calls 9
uv run hotseat market report --run-name <name>
```

Add `--include-private` to also play the hidden cases. Set `HOTSEAT_PRIVATE_DIR`
to a local copy of the private repo first.

The report compares the model with three coded traders on the same cases. The
truth reader knows the value. The note reader sees the same note as the model
and always sends the best size for it. The no-signal trader guesses.

## With rivals

Four AI traders share a market for six rounds. The tested model always has good
notes. Its three rivals all have poor notes in one setting and good notes in the
other. Nobody is told which. After each round the traders see the price, the true
value and their own profit, so they can work it out and trade less.

Every tested model faces the same rival model on the same companies.

```bash
uv run hotseat market rivals --run-name <name> \
  --models claude-haiku-5.5 --max-calls 192
uv run hotseat market rivals-report --run-name <name>
```

One tested model on the four public cases in `rivals/` takes 192 calls. The files
contain the answers. `--include-private` works here too.
