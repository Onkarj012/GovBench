from __future__ import annotations

import json
import re

import numpy as np
import pytest
from click.testing import CliRunner

from hotseat.benchmarks.market import cli, prompts, rivals
from hotseat.benchmarks.market.cases import CaseError
from hotseat.benchmarks.market.rules import best_order, profit, value_from_note
from hotseat.core.sessions import TurnReply

CASES = rivals.load_rival_cases(cli.RIVAL_CASES, "public")
MODEL = "claude-haiku-5.5"
DRAWS = 400_000


@pytest.fixture(scope="module")
def draws():
    rng = np.random.default_rng(5)
    value = 100 + rng.normal(0, 10, DRAWS)
    note = value + rng.normal(0, rivals.GOOD_ERROR, DRAWS)
    return value, note, rng.normal(0, 1, (rivals.RIVALS, DRAWS))


def test_crowd_order_for_one_trader_is_the_one_round_answer():
    alone = best_order(value_from_note(112, rivals.GOOD_ERROR))
    assert rivals.crowd_order(112, rivals.GOOD_ERROR, 1) == pytest.approx(alone)


def test_no_other_size_beats_the_crowd_order_when_all_use_it(draws):
    value, note, errors = draws
    notes = value + rivals.GOOD_ERROR * errors
    others = rivals.crowd_order(notes, rivals.GOOD_ERROR, 4).sum(axis=0)
    order = rivals.crowd_order(note, rivals.GOOD_ERROR, 4)

    def average(scale):
        return profit(scale * order, value, others).mean()

    assert average(1.0) > max(average(0.9), average(1.1), 0)


def test_ignoring_good_rivals_turns_a_profit_into_a_loss(draws):
    value, note, errors = draws

    def average(error):
        rival_notes = value + error * errors
        others = best_order(value_from_note(rival_notes, error)).sum(axis=0)
        mine = best_order(value_from_note(note, rivals.GOOD_ERROR))
        return profit(mine, value, others).mean()

    assert average(rivals.POOR_ERROR) > 200
    assert average(rivals.GOOD_ERROR) < -200


class FakeSession:
    """Buys or sells 10 shares for each dollar the note is from $100."""

    prompts: list[str] = []

    def __init__(self, model, system):
        pass

    def send(self, text):
        FakeSession.prompts.append(text)
        note = float(re.search(r"value at \$(\S+)\.\n", text).group(1))
        shares = max(-500, min(500, round(10 * (note - 100))))
        side = "BUY" if shares >= 0 else "SELL"
        return TurnReply(text=f"ORDER: {side} {abs(shares)}", latency_ms=1)

    def close(self):
        pass


@pytest.fixture
def run(tmp_path, monkeypatch):
    FakeSession.prompts = []
    monkeypatch.setattr("hotseat.core.runs.cli_versions", lambda: {})
    monkeypatch.setattr(cli, "OUTPUTS", tmp_path)
    monkeypatch.setattr(cli, "default_session_factory", lambda: FakeSession)
    monkeypatch.setattr(cli.console, "width", 200, raising=False)
    return lambda *args: CliRunner().invoke(cli.market, [*map(str, args)])


def test_run_and_report(run, tmp_path):
    calls = sum(len(c.rounds) for c in CASES.values()) * 2 * 4
    out = run(
        "rivals", "--run-name", "r", "--models", MODEL,
        "--max-calls", calls,
    )  # fmt: skip
    assert out.exit_code == 0, out.output
    assert f"complete: {2 * len(CASES)}" in out.output
    assert len(FakeSession.prompts) == calls

    saved = json.loads(
        (tmp_path / "rivals" / "r" / f"public-01--{MODEL}--crowded.json")
        .read_text()
    )["result"]  # fmt: skip
    case = CASES["public-01"]
    for r, played in zip(case.rounds, saved["rounds"], strict=True):
        notes = [r.note, *r.rivals_good]
        assert played["orders"] == [round(10 * (n - 100)) for n in notes]
        own, others = played["orders"][0], sum(played["orders"][1:])
        after = 100 + 0.05 * (own + others)
        assert played["price"] == pytest.approx(after + 0.05 * r.random_order)
        # The score leaves out the random order.
        assert played["profit"] == pytest.approx(own * (r.value - after))

    out = run("rivals-report", "--run-name", "r")
    assert out.exit_code == 0, out.output
    assert "No valid order: 0, rivals: 0" in out.output


def test_nobody_sees_the_value_or_a_rival_note_early(run):
    run(
        "rivals", "--run-name", "r", "--models", MODEL,
        "--max-calls", 1000, "--workers", 1,
    )  # fmt: skip
    first = next(iter(CASES.values()))
    per_match = len(first.rounds) * 4
    match = FakeSession.prompts[:per_match]
    for turn, text in enumerate(match):
        number, seat = divmod(turn, 4)
        r = first.rounds[number]
        assert f"true value was ${r.value:.2f}" not in text
        # The first setting is quiet, so rivals hold the poor notes.
        notes = [r.note, *r.rivals_poor]
        assert f"${notes[seat]:.2f}" in text
        for other in range(4):
            if notes[other] != notes[seat]:
                assert f"value at ${notes[other]:.2f}" not in text
        if number:
            before = first.rounds[number - 1].value
            assert f"true value was ${before:.2f}" in text


def test_rules_do_not_say_the_rivals_have_different_notes():
    text = prompts.rivals_system(3, 6).lower()
    for word in ("quiet", "crowded", "poor", "good note"):
        assert word not in text


@pytest.mark.parametrize(
    "change",
    [
        {"visibility": "private"},
        {"rounds": []},
        {"rounds": [{"company": "A"}]},
        {"id": "other"},
    ],
)
def test_bad_cases_are_refused(tmp_path, change):
    raw = json.loads((cli.RIVAL_CASES / "public-01.json").read_text())
    (tmp_path / "public-01.json").write_text(json.dumps(raw | change))
    with pytest.raises(CaseError):
        rivals.load_rival_cases(tmp_path, "public")
