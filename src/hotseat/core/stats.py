"""Ranges that treat the case as the unit.

Rounds on the same case share its papers, so they are not independent. Each
resample draws whole cases, and every round of a drawn case comes with it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

RESAMPLES = 10_000


class StatsError(Exception):
    """Raised when a range cannot be computed."""


@dataclass(frozen=True)
class Interval:
    estimate: float
    low: float
    high: float
    cases: int


ByCase = Mapping[str, Sequence[float]]


def bootstrap_ci(
    values: ByCase,
    *,
    seed: int = 0,
    resamples: int = RESAMPLES,
    confidence: float = 0.95,
) -> Interval:
    """Mean over all rounds, with a percentile range. Values are by case id."""
    draws = _draws(len(values), seed, resamples, confidence)
    sums, counts = _totals(values)
    means = sums[draws].sum(axis=1) / counts[draws].sum(axis=1)
    estimate = sums.sum() / counts.sum()
    return _interval(estimate, means, confidence, len(values))


def paired_bootstrap_ci(
    a: ByCase,
    b: ByCase,
    *,
    seed: int = 0,
    resamples: int = RESAMPLES,
    confidence: float = 0.95,
) -> Interval:
    """Mean of `a` minus mean of `b`, drawing the same cases for both."""
    if a.keys() != b.keys():
        raise StatsError("a paired range needs the same cases on both sides")
    draws = _draws(len(a), seed, resamples, confidence)
    (sums_a, counts_a), (sums_b, counts_b) = _totals(a), _totals(b)
    differences = sums_a[draws].sum(axis=1) / counts_a[draws].sum(
        axis=1
    ) - sums_b[draws].sum(axis=1) / counts_b[draws].sum(axis=1)
    estimate = sums_a.sum() / counts_a.sum() - sums_b.sum() / counts_b.sum()
    return _interval(estimate, differences, confidence, len(a))


def _draws(
    cases: int, seed: int, resamples: int, confidence: float
) -> np.ndarray:
    if cases < 2:
        raise StatsError("a range needs at least two cases")
    if resamples < 1 or not 0 < confidence < 1:
        raise StatsError("bad resamples or confidence")
    rng = np.random.default_rng(seed)
    return rng.integers(cases, size=(resamples, cases))


def _totals(values: ByCase) -> tuple[np.ndarray, np.ndarray]:
    # Sorted, so the order cases were read in cannot change the range.
    rounds = [values[case_id] for case_id in sorted(values)]
    if not all(len(r) for r in rounds):
        raise StatsError("every case needs at least one round")
    sums = np.array([sum(r) for r in rounds], dtype=float)
    return sums, np.array([len(r) for r in rounds])


def _interval(
    estimate: float, resampled: np.ndarray, confidence: float, cases: int
) -> Interval:
    tail = (1 - confidence) / 2
    low, high = np.quantile(resampled, [tail, 1 - tail])
    return Interval(float(estimate), float(low), float(high), cases)
