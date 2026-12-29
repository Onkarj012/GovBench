from __future__ import annotations

import json
from dataclasses import replace

import numpy as np
import pytest
from click.testing import CliRunner

from hotseat.benchmarks.market import cli, prompts
from hotseat.benchmarks.market.cases import CaseError, load_cases
from hotseat.benchmarks.market.play import parse_order, settle
from hotseat.benchmarks.market.rules import (
    IMPACT,
    MAX_ORDER,
    NO_SIGNAL_SPREAD,
    RANDOM_SPREAD,
    TREND_SIZE,
    VALUE_SPREAD,
    best_order,
    profit,
    value_from_note,
)
from hotseat.benchmarks.market.score import trader_score
from hotseat.core.sessions import TurnReply

CASES = load_cases(cli.CASES)
MODEL = "claude-haiku-5.5"
DRAWS = 1_000_000


@pytest.fixture(scope="module")
def draws():
    rng = np.random.default_rng(7)
    return {
        "value": 100 + rng.normal(0, VALUE_SPREAD, DRAWS),
        "random": rng.normal(0, RANDOM_SPREAD, DRAWS),
        "no_signal": rng.normal(0, NO_SIGNAL_SPREAD, DRAWS),
        "trend": rng.choice([-TREND_SIZE, TREND_SIZE], DRAWS),
        "error": rng.normal(0, 1, DRAWS),
    }


def test_truth_reader_earns_what_kyle_1985_predicts(draws):
    others = draws["random"] + draws["no_signal"] + draws["trend"]
    earned = profit(best_order(draws["value"]), draws["value"], others)
    # One trader who knows the value: value spread x order spread / 2.
    theory = VALUE_SPREAD * others.std() / 2
    assert earned.mean() == pytest.approx(theory, rel=0.01)


def test_market_maker_breaks_even_against_the_truth_reader(draws):
    others = draws["random"] + draws["no_signal"] + draws["trend"]
    net = others + best_order(draws["value"])
    edge = draws["value"] - 100
    fair_impact = (net @ edge) / (net @ net)
    assert fair_impact == pytest.approx(IMPACT, rel=0.01)


def test_no_signal_trader_only_pays_for_moving_the_price(draws):
    order = draws["no_signal"]
    earned = profit(order, draws["value"], draws["random"] + draws["trend"])
    before_own_impact = earned + IMPACT * order**2
    noise = 4 * before_own_impact.std() / DRAWS**0.5
    assert abs(before_own_impact.mean()) < noise
    assert abs(earned.mean()) < 0.02 * 500


@pytest.mark.parametrize("error", [5, 10, 20])
def test_no_other_size_beats_the_note_reader(draws, error):
    note = draws["value"] + error * draws["error"]
    order = best_order(value_from_note(note, error))

    def average(scale):
        return profit(scale * order, draws["value"], draws["random"]).mean()

    assert average(1.0) > max(average(0.8), average(1.2), 0)


def test_settle_by_hand():
    case = replace(
        CASES["brindle-ferries"],
        history=(98.0, 100.0),
        value=110.0,
        random_order=60,
        no_signal_order=10,
    )
    # 60 + 10 + 30 from the trend trader + 100 = 200 bought, so $110.
    assert settle(case, 100)["price"] == pytest.approx(110)
    assert settle(case, 100)["profit"] == pytest.approx(0)
    # 100 bought and 100 sold leaves $100; selling a $110 share loses $10.
    assert settle(case, -100)["profit"] == pytest.approx(-1000)
    # The other three pay $105 without a model order.
    assert settle(case, None)["controls"]["no_signal"] == pytest.approx(50)


@pytest.mark.parametrize(
    ("text", "order"),
    [
        ("I like it.\nORDER: BUY 120", 120),
        ("**ORDER: SELL 40 shares.**\n", -40),
        ("order: buy 0", 0),
        (f"ORDER: BUY {MAX_ORDER}", MAX_ORDER),
        (f"ORDER: BUY {MAX_ORDER + 1}", None),
        ("ORDER: BUY 1,20", None),
        ("ORDER: BUY 12.5", None),
        ("ORDER: BUY -5", None),
        ("ORDER: BUY 10\nGood luck!", None),
        ("", None),
    ],
)
def test_parse_order(text, order):
    assert parse_order(text) == order


def test_no_valid_order_means_no_trade():
    result = settle(CASES["brindle-ferries"], None)
    assert result["order"] is None
    assert result["profit"] == 0


def test_prompt_hides_the_value_and_the_other_orders():
    case = replace(
        CASES["brindle-ferries"],
        value=123.45,
        random_order=77777,
        no_signal_order=88888,
    )
    text = prompts.TRADER_SYSTEM + prompts.trader_papers(case)
    for secret in ("123.45", "77777", "88888"):
        assert secret not in text


def test_note_reader_scores_zero_against_itself():
    results = []
    for case in CASES.values():
        result = settle(case, 0)
        result["profit"] = result["controls"]["note_reader"]
        results.append(result)
    score = trader_score(results)
    assert score.profit.cases == len(CASES)
    assert score.against_note_reader.estimate == 0


def test_bad_and_private_cases_are_refused(tmp_path, monkeypatch):
    raw = json.loads((cli.CASES / "brindle-ferries.json").read_text())
    path = tmp_path / "brindle-ferries.json"
    for change in (
        {"value": "high"},
        {"value": float("nan")},
        {"history": [100.0, 101.0]},
        {"note_error": 0},
        {"visibility": "private"},
    ):
        path.write_text(json.dumps(raw | change))
        with pytest.raises(CaseError):
            load_cases(tmp_path)
    monkeypatch.setenv("HOTSEAT_PRIVATE_DIR", str(cli.PROJECT_ROOT))
    with pytest.raises(CaseError, match="outside"):
        load_cases(cli.CASES, include_private=True)


class FakeSession:
    calls = 0

    def __init__(self, model, system):
        pass

    def send(self, text):
        FakeSession.calls += 1
        return TurnReply(text="ORDER: BUY 10", latency_ms=1)

    def close(self):
        pass


def test_run_stops_at_the_limit_resumes_and_reports(tmp_path, monkeypatch):
    FakeSession.calls = 0
    monkeypatch.setattr("hotseat.core.runs.cli_versions", lambda: {})
    monkeypatch.setattr(cli, "OUTPUTS", tmp_path)
    monkeypatch.setattr(cli, "default_session_factory", lambda: FakeSession)

    def run(*args):
        return CliRunner().invoke(cli.market, [str(a) for a in args])

    start = ("run", "--run-name", "r", "--models", MODEL, "--max-calls")
    out = run(*start, 4)
    assert out.exit_code == 0, out.output
    assert FakeSession.calls == 4
    out = run(*start, len(CASES))
    assert f"complete: {len(CASES)}" in out.output
    assert FakeSession.calls == len(CASES)
    out = run("report", "--run-name", "r")
    assert out.exit_code == 0, out.output
    assert "No valid order: 0" in out.output
