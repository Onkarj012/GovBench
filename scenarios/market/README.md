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
