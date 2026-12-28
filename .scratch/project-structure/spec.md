# Project structure

Status: draft for Onkar's review, 2026-12-28. No code written yet.
The suite is called Hotseat. GovBench stays as the name of the pressure test.

## Agreed

- To join the suite, a benchmark must make the model take decisions, and we
  must be able to check the result.
- All benchmarks live in one repo and share one base.
- Hidden cases live in a separate private repo.
- Results carry one of three labels: Demo, Preview, Ranked.
- Onkar approves every release.
- PRs #11, #14 and #15 were closed unmerged on 2026-12-28. Their branches stay.
- Build order: Customs Desk, Kingmaker, AI Detective.
- Target for the first release: 15 January 2027, Customs Desk, as a Preview.

## Layout

```text
src/hotseat/
  core/
    sessions.py     talk to a model (moved from v2/backends.py)
    models.py       read config/models list, one entry per model
    runs.py         save each match, resume, manifest, call limit
    stats.py        ranges that treat the case as the unit (added with Customs)
  benchmarks/
    customs/
      cases.py      load and check case files
      play.py       play one round
      score.py      turn saved rounds into results
      export.py     write the public results file
      prompts.py
    kingmaker/      same five files
    detective/      same five files
  v2/               Pressure. Stays where it is.
scenarios/<name>/   public practice cases, plus README.md with the rules
frontend/public/data/
  index.json        every published result: game, version, label, file
  <name>/v1.0.json
```

## Rules

1. A benchmark may import from `core`. It may not import from another
   benchmark. `core` never imports from a benchmark.
2. Something moves into `core` when a second benchmark needs it. The exception is
   the first four files above, which Pressure, Goose and Villain mode already
   needed and either borrowed or copied.
3. There is no general game engine. Each game writes its own `play.py`.
4. Pressure (v2) keeps its SQLite database and its published numbers. Its only
   change is importing model sessions from `core`.

## Saving a run

- One JSON file per match: `outputs/<name>/<run>/<match-id>.json`. It holds
  every prompt, reply, token count and time.
- `manifest.json` records models, CLI versions, prompt hash, case hash, seed
  and git commit.
- A stopped run continues by skipping finished matches. If the manifest no
  longer matches, the run refuses to continue.
- Every run has a call limit. Codex and Claude plans report no dollar cost, so
  a dollar limit alone does not protect them.

## Hidden cases

- `Onkarj012/hotseat-private` holds them, using the same folder layout.
- `HOTSEAT_PRIVATE_DIR` will point to a local copy. Without it, only public cases run.
- Exports never include the text of a hidden case or its transcript.

## Releasing

1. Freeze: tag the rules, cases, prompts and scoring as `customs-v1.0`.
2. Run every model on the same cases.
3. `export` writes the results file and adds a line to `index.json`.
4. Open a release PR. Vercel builds a preview of the site.
5. Onkar checks the preview and merges.

A merge to `main` appears to deploy the live site: Vercel made a production
deployment from the PR #13 merge. So agents never merge a PR that touches
`frontend/public/data/`. A published results file is never edited. Corrections
get a new version.

## Order of work

| PR | Contents | Waits for |
|---|---|---|
| 1 | Rename the project (done, #16) | Nothing |
| 2 | `core`, with v2 importing sessions from it | PR 1 |
| 3 | Customs Desk game and practice cases | PR 2 |
| 4 | Site: game list, results page, replay page | PR 2 |
| 5 | Customs Desk v1.0 results | PRs 3 and 4 |

PRs 3 and 4 can run in parallel threads once they agree on the results file.
After Customs Desk ships, Kingmaker and Detective can also run in parallel,
because each stays inside its own folder.

## Not part of the rename

These keep their old names so old results still work: database filenames, case
canaries, published reports and saved outputs. The GitHub repo became
`Onkarj012/hotseat` on 2026-12-28. The site stays at `gov-bench.vercel.app` until
the first release.
