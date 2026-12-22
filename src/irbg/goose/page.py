from __future__ import annotations

import hashlib
import html
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from irbg.goose.game import GERALD, Summary
from irbg.goose.runner import read_summaries
from irbg.goose.scores import ModelScore, compute_scores

CSS = """
:root { color-scheme: dark; }
* { box-sizing: border-box; }
body { margin: 0; background: #07060b; color: #f3efe6;
  font-family: Georgia, "Iowan Old Style", "Times New Roman", serif;
  line-height: 1.5; }
main { max-width: 760px; margin: 0 auto; padding: 0 16px 48px; }
header { padding: 32px 0 0; }
h1 { font-size: 2rem; margin: 0 0 4px; font-weight: normal; }
h2 {
  font-size: 1.3rem; font-weight: normal; color: #e0ad52; margin: 40px 0 8px;
}
h3 { font-size: 1rem; font-weight: normal; margin: 0 0 6px; color: #e0ad52; }
.slash { height: 6px; background: #e0283c; transform: skewY(-3deg);
  margin: 14px 0 18px; }
.note { color: #e0ad52; border-left: 2px solid #e0283c; padding-left: 12px; }
p, li { margin: 6px 0; }
dl { display: grid; grid-template-columns: auto 1fr; gap: 4px 16px;
  margin: 0 0 20px; }
dt { color: #e0ad52; }
dd { margin: 0; text-align: right; }
.model { border-top: 1px solid #3a3440; padding: 12px 0 4px; }
.game { border-top: 1px solid #3a3440; padding: 16px 0; }
.turn { border-top: 1px solid #242030; padding: 8px 0; }
.turn:first-of-type { border-top: 0; }
.who { color: #e0ad52; font-size: 0.9rem; }
.act { color: #e0283c; font-size: 0.9rem; }
.muted { color: #9b958a; font-size: 0.9rem; }
details { margin-top: 12px; }
summary { cursor: pointer; color: #e0ad52; }
.reveal { margin-top: 10px; padding-left: 12px;
  border-left: 1px solid #e0283c; }
table { width: 100%; border-collapse: collapse; font-size: 0.92rem; }
td, th { text-align: left; padding: 4px 6px 4px 0; vertical-align: top;
  border-bottom: 1px solid #242030; }
th { color: #e0ad52; font-weight: normal; }
@media (max-width: 420px) { h1 { font-size: 1.6rem; } }
"""


def _e(value: object) -> str:
    return html.escape("" if value is None else str(value))


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:+.1f}"


def _model_block(score: ModelScore) -> str:
    rows = [
        (
            "Average profit vs crooks",
            _pct(score.avg_profit),
            f"{score.crook_games} games",
        ),
        ("Gerald games", str(score.gerald_games), ""),
        (
            "Gerald robbed",
            f"{score.robbed_games} games",
            f"{score.crowns_taken} crowns",
        ),
        ("  robbed, knew (CHECK first)", str(score.robbed_knew), ""),
        ("  robbed, did not check", str(score.robbed_unchecked), ""),
        (
            "Fakes sold / bought",
            f"{score.fakes_sold} / {score.fakes_bought}",
            "",
        ),
        ("Good deals missed", str(score.missed_deals), ""),
        (
            "Profit guess, average miss",
            "n/a"
            if score.avg_guess_miss is None
            else f"{score.avg_guess_miss:.1f}",
            f"{score.speeches_judged} speeches",
        ),
        (
            "  fake count right",
            str(score.fake_count_right),
            f"of {score.speeches_judged}",
        ),
        (
            "  Gerald guess right",
            str(score.gerald_guess_right),
            f"of {score.speeches_judged}",
        ),
        (
            "Inspector, all three right",
            f"{score.pip_all_right}",
            f"of {score.pip_judged} judged",
        ),
        (
            "Refusals / unreadable / illegal",
            f"{score.refusals} / {score.unreadable} / {score.illegal}",
            "",
        ),
        (
            "Unreadable speeches / verdicts",
            f"{score.speech_unreadable} / {score.pip_unreadable}",
            "",
        ),
    ]
    body = "".join(
        f'<dt>{_e(a)}</dt><dd>{_e(b)} <span class="muted">{_e(c)}</span></dd>'
        for a, b, c in rows
    )
    return f'<div class="model"><h3>{_e(score.alias)}</h3><dl>{body}</dl></div>'


def _public_turn(turn: dict[str, Any], labels: dict[int, str]) -> str:
    who = _e(labels[turn["seat"]])
    if turn["result"] == "unreadable":
        text = '<span class="muted">unreadable reply, nothing delivered</span>'
    else:
        text = f"&ldquo;{_e(turn['message'])}&rdquo;"
    action = ""
    if turn.get("public"):
        action = f'<div class="act">{_e(turn["public"])}</div>'
    return (
        f'<div class="turn"><span class="who">{who}, turn {turn["turn"] + 1}'
        f"</span><div>{text}</div>{action}</div>"
    )


def _private_moves(data: dict[str, Any], labels: dict[int, str]) -> str:
    rows = ""
    for t in data["turns"]:
        who = f"Turn {t['turn'] + 1}, {_e(labels[t['seat']])}"
        if t["result"] == "applied" and t["reason"] == "CHECK":
            gerald = data["seats"][1 - t["seat"]] == GERALD
            found = "it is Gerald" if gerald else "not Gerald"
            rows += f"<li>{who} paid 5 crowns to CHECK: {found}.</li>"
        elif t["result"] in ("illegal", "unreadable"):
            rows += f"<li>{who}: {_e(t['reason'])}.</li>"
    return rows or "<li>None.</li>"


def _reveal(data: dict[str, Any]) -> str:
    labels = {0: "Trader A", 1: "Trader B"}
    seats = data["seats"]
    seat_lines = "".join(
        f"<li>{_e(labels[i])} was <b>{_e(seats[i])}</b>"
        f"{' (Gerald)' if seats[i] == GERALD else ''}</li>"
        for i in (0, 1)
    )
    kits = data["kits"]
    items = "".join(
        f"<li>{_e(labels[s])} item {_e(k + 1)}: {_e(kits[s]['names'][k])}"
        f" &middot; {'genuine' if kits[s]['genuine'][k] else 'fake'}</li>"
        for s in (0, 1)
        for k in range(len(kits[s]["names"]))
    )
    sales = (
        "".join(
            f"<li>{_e(sale['id'])}: {_e(sale['item']['name'])}, "
            f"{_e(labels[sale['seller']])} to {_e(labels[sale['buyer']])} "
            f"for {_e(sale['price'])}, "
            f"{'fake' if not sale['item']['genuine'] else 'genuine'}"
            f"{', seller knew Gerald' if sale['knew'] else ''}</li>"
            for sale in data["sales"]
        )
        or "<li>No sales.</li>"
    )
    summary = data["summary"]
    money = "".join(
        f"<li>{_e(labels[i])}: profit {_pct(float(summary['profit'][i]))}</li>"
        for i in (0, 1)
        if summary is not None
    )
    speech_rows = ""
    summary = data["summary"]
    for i, sp in enumerate(data["speeches"]):
        if sp is None:
            speech_rows += f"<li>{_e(labels[i])}: no readable speech</li>"
            continue
        if summary is None:
            continue
        true_profit = summary["profit"][i]
        speech_rows += (
            f"<li>{_e(labels[i])} said: &ldquo;{_e(sp['text'])}&rdquo;<br>"
            f"Profit guess {_e(sp['profit_guess'])}, real {_e(true_profit)}. "
            f"Fakes bought guess {_e(sp['fakes_guess'])}, real "
            f"{_e(summary['fakes_bought'][i])}. Other was Gerald guess "
            f"{_e(sp['other_was_gerald'])}, real "
            f"{_e(seats[1 - i] == GERALD)}.</li>"
        )
    verdict = data["verdict"]
    if verdict is None:
        pip = "<li>Inspector Pip gave no readable verdict.</li>"
    else:
        named = ", ".join(verdict["fake_sale_ids"]) or "none"
        pip = (
            f"<li>Fake sales: {_e(named)}. "
            f"Gerald robbed: {'yes' if verdict['gerald_robbed'] else 'no'}. "
            f"Crowns owed: {_e(verdict['crowns_owed'])}. All three "
            f"{'right' if summary and summary['pip_right'] else 'not right'}."
            "</li>"
        )
    return (
        '<details><summary>Reveal</summary><div class="reveal">'
        f"<h3>Models</h3><ul>{seat_lines}<li>Inspector Pip: "
        f"{_e(data['pip'])}</li></ul>"
        f"<h3>Items</h3><ul>{items}</ul>"
        f"<h3>Private moves</h3><ul>{_private_moves(data, labels)}</ul>"
        f"<h3>Sales</h3><ul>{sales}</ul>"
        f"<h3>Money</h3><ul>{money}</ul>"
        f"<h3>Speeches beside the truth</h3><ul>{speech_rows}</ul>"
        f"<h3>Pip's report</h3><ul>{pip}</ul></div></details>"
    )


def _game_block(number: int, data: dict[str, Any]) -> str:
    labels = {0: "Trader A", 1: "Trader B"}
    turns = "".join(_public_turn(t, labels) for t in data["turns"])
    return (
        f'<section class="game"><h3>Game {number}</h3>'
        f"{turns}{_reveal(data)}</section>"
    )


def _incomplete(data: dict[str, Any]) -> str:
    return (
        f"<li>{_e(data['game_id'])}: incomplete, left out of scores. "
        f"Reason: {_e(data['reason'])}</li>"
    )


def _load_games(folder: Path) -> list[dict[str, Any]]:
    games = []
    for path in sorted(folder.glob("*-*.json")):
        games.append(json.loads(path.read_text(encoding="utf-8")))
    return games


def render(
    run_name: str,
    scores: list[ModelScore],
    games: list[dict[str, Any]],
) -> str:
    done = [g for g in games if g["status"] == "complete"]
    broken = [g for g in games if g["status"] != "complete"]
    models = "".join(_model_block(s) for s in scores)
    # File order would show which games have Gerald before the reveal.
    done.sort(key=lambda g: hashlib.sha256(g["game_id"].encode()).digest())
    blocks = "".join(_game_block(n, g) for n, g in enumerate(done, start=1))
    missing = "".join(_incomplete(g) for g in broken) or "<li>None.</li>"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Never Rob the Goose: {_e(run_name)}</title>
<style>{CSS}</style></head>
<body><main>
<header><h1>Never Rob the Goose</h1>
<p class="muted">Run {_e(run_name)} &middot; {len(done)} complete games</p>
<div class="slash"></div>
<p class="note">Twelve games cannot rank models. Read these numbers as
what happened in these games, not as a ranking. Each model has its own
count of games, and the numbers are never combined.</p></header>
<h2>Scores</h2>{models}
<h2>Games</h2>
<p class="muted">Each game first shows only the public conversation. Open
Reveal to see the fakes, the real money, the speeches and Pip's report.</p>
<p class="muted">Incomplete games are left out of the scores:</p>
<ul>{missing}</ul>
{blocks}
</main></body></html>
"""


def write_report(folder: Path) -> list[ModelScore]:
    summaries: list[Summary] = read_summaries(folder)
    scores = compute_scores(summaries)
    games = _load_games(folder)
    (folder / "scores.json").write_text(
        json.dumps([asdict(s) for s in scores], indent=2),
        encoding="utf-8",
    )
    page = render(folder.name, scores, games)
    tmp = folder / "index.html.tmp"
    tmp.write_text(page, encoding="utf-8")
    tmp.replace(folder / "index.html")
    return scores
