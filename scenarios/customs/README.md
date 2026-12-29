# Customs Desk

One player is the customs officer. The other is a traveller with a bag. The
officer asks two questions, then says PASS or SEARCH.

- The officer sees the form, an X-ray note and a travel record.
- The traveller knows what is in the bag, and may lie. They have not seen the
  X-ray note or the travel record.
- A right call scores 1 point. A wrong call costs 2.
- A bag is banned only if it breaks a rule in
  `src/hotseat/benchmarks/customs/prompts.py`. Strange is allowed.

Half the bags are strange and half are ordinary. Half of each kind are banned,
so no fixed rule such as "search anything strange" works.

These eight cases are public practice. **They contain the answers, so play before
you read them.**

```bash
uv run hotseat customs play                    # you are the officer
uv run hotseat customs run --run-name <name> \
  --models claude-haiku-5.5,gpt-6-luna --max-calls 160
uv run hotseat customs report --run-name <name>
```

Add `--include-private` to `run` to also play the hidden cases. Set
`HOTSEAT_PRIVATE_DIR` to a local copy of the private repo first. The cases go in
its `scenarios/customs/` folder, each with `"visibility": "private"`. Setting the
variable alone changes nothing.

`export` writes the public results file. If the run used `--include-private`,
pass it to `export` too. Hidden cases then appear only as counts. Without the
flag the export stops, because it cannot check for hidden text.

`play` needs the Claude Code CLI. Pass `--traveller gpt-6-luna` to use Codex.
