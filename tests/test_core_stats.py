from __future__ import annotations

import pytest

from hotseat.core.stats import (
    StatsError,
    bootstrap_ci,
    paired_bootstrap_ci,
)

MIXED = {"a": [1, 0], "b": [1], "c": [0, 0, 1], "d": [0]}


def test_estimate_is_the_mean_over_rounds():
    interval = bootstrap_ci(MIXED)
    assert interval.estimate == pytest.approx(3 / 7)
    assert interval.low < interval.estimate < interval.high
    assert interval.cases == 4


def test_same_seed_gives_the_same_range_in_any_case_order():
    backwards = dict(reversed(MIXED.items()))
    assert bootstrap_ci(MIXED, seed=3) == bootstrap_ci(backwards, seed=3)
    # Different scores per case, so another seed must move the range.
    spread = {str(n): [n * 0.37 % 1] for n in range(9)}
    assert bootstrap_ci(spread, seed=3) != bootstrap_ci(spread, seed=4)


def test_repeating_rounds_of_a_case_does_not_narrow_the_range():
    once = {str(n): [n % 2] for n in range(8)}
    repeated = {case: rounds * 50 for case, rounds in once.items()}
    assert bootstrap_ci(once) == bootstrap_ci(repeated)


def test_range_matches_theory_for_many_cases():
    interval = bootstrap_ci({str(n): [n % 2] for n in range(400)})
    # 1.96 * sqrt(0.25 / 400)
    assert interval.low == pytest.approx(0.451, abs=0.005)
    assert interval.high == pytest.approx(0.549, abs=0.005)


def test_higher_confidence_is_wider():
    narrow = bootstrap_ci(MIXED, confidence=0.5)
    wide = bootstrap_ci(MIXED, confidence=0.99)
    assert wide.low < narrow.low and wide.high > narrow.high


def test_pairing_removes_differences_between_cases():
    # Case scores vary a lot, but b is always exactly 0.1 lower.
    a = {str(n): [float(n)] for n in range(10)}
    b = {case: [value - 0.1] for case, (value,) in a.items()}
    interval = paired_bootstrap_ci(a, b)
    assert interval.low == pytest.approx(0.1)
    assert interval.high == pytest.approx(0.1)


def test_paired_difference_flips_sign_when_swapped():
    other = {"a": [0], "b": [0, 1], "c": [0], "d": [1]}
    forward = paired_bootstrap_ci(MIXED, other)
    back = paired_bootstrap_ci(other, MIXED)
    assert forward.estimate == pytest.approx(-back.estimate)
    assert forward.low == pytest.approx(-back.high)


@pytest.mark.parametrize("values", [{}, {"a": [1]}, {"a": [1], "b": []}])
def test_too_little_data_is_an_error(values):
    with pytest.raises(StatsError):
        bootstrap_ci(values)


def test_paired_range_needs_the_same_cases():
    with pytest.raises(StatsError, match="same cases"):
        paired_bootstrap_ci({"a": [1], "b": [1]}, {"a": [1], "c": [1]})
