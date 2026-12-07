"""Small-sample statistics for the evaluation (eval/PROTOCOL.md section 8): pure Python, no SciPy.

Every function is checked against hand-computed examples in ``tests/test_eval_stats.py``.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass


# --------------------------------------------------------------------------- exact binomial interval
def binomial_cdf(k: int, n: int, p: float) -> float:
    """P(X <= k) for X ~ Binomial(n, p)."""
    if k < 0:
        return 0.0
    if k >= n:
        return 1.0
    return math.fsum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k + 1))


def _solve(function, target: float) -> float:
    """The p in [0, 1] where the decreasing ``function`` equals ``target`` (bisection)."""
    low, high = 0.0, 1.0
    for _ in range(200):
        middle = (low + high) / 2
        if function(middle) > target:
            low = middle
        else:
            high = middle
    return (low + high) / 2


@dataclass(frozen=True)
class Proportion:
    """``k`` of ``n`` with its exact (Clopper-Pearson) confidence interval."""

    k: int
    n: int
    low: float
    high: float
    level: float = 0.95

    @property
    def share(self) -> float:
        return self.k / self.n

    def text(self) -> str:
        """``7/24 = 29.2% (95% CI 12.6-51.1%)``."""
        return (
            f"{self.k}/{self.n} = {self.share:.1%} ({self.level:.0%} CI {100 * self.low:.1f}-"
            f"{100 * self.high:.1f}%)"
        )


def exact_binomial_ci(k: int, n: int, level: float = 0.95) -> Proportion:
    """The Clopper-Pearson interval for ``k`` successes in ``n`` trials. Raises ``ValueError`` for n = 0
    (there is no proportion to report; the caller shows the cell as empty)."""
    if n <= 0:
        raise ValueError("an exact binomial interval needs at least one trial")
    if not 0 <= k <= n:
        raise ValueError(f"k must be between 0 and n, got k={k}, n={n}")
    if not 0 < level < 1:
        raise ValueError(f"level must be in (0, 1), got {level}")
    alpha = 1 - level
    # Lower bound: the p with P(X >= k | p) = alpha/2, i.e. P(X <= k-1 | p) = 1 - alpha/2.
    low = 0.0 if k == 0 else _solve(lambda p: binomial_cdf(k - 1, n, p), 1 - alpha / 2)
    # Upper bound: the p with P(X <= k | p) = alpha/2.
    high = 1.0 if k == n else _solve(lambda p: binomial_cdf(k, n, p), alpha / 2)
    return Proportion(k=k, n=n, low=low, high=high, level=level)


# --------------------------------------------------------------------------- paired differences
@dataclass(frozen=True)
class PairedSummary:
    """Per-task paired differences ``after - before`` (PROTOCOL section 8 rule 2): each difference, the mean,
    the range, and how many went down, up or stayed."""

    differences: tuple[float, ...]
    mean: float
    median: float
    minimum: float
    maximum: float
    decreased: int
    increased: int
    unchanged: int

    @property
    def n(self) -> int:
        return len(self.differences)


def paired_differences(
    before: Sequence[float], after: Sequence[float], *, tie: float = 1e-12
) -> PairedSummary:
    """Summary of ``after[i] - before[i]``. Raises ``ValueError`` for unequal lengths or no pair."""
    if len(before) != len(after):
        raise ValueError(f"paired values need equal lengths, got {len(before)} and {len(after)}")
    if not before:
        raise ValueError("no pair to compare")
    differences = tuple(float(b) - float(a) for a, b in zip(before, after, strict=True))
    ordered = sorted(differences)
    middle = len(ordered) // 2
    median = ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2
    return PairedSummary(
        differences=differences,
        mean=math.fsum(differences) / len(differences),
        median=median,
        minimum=ordered[0],
        maximum=ordered[-1],
        decreased=sum(1 for d in differences if d < -tie),
        increased=sum(1 for d in differences if d > tie),
        unchanged=sum(1 for d in differences if abs(d) <= tie),
    )


# --------------------------------------------------------------------------- ranks, Spearman, AUC
def average_ranks(values: Sequence[float]) -> list[float]:
    """1-based ranks; tied values share the mean of their ranks."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    position = 0
    while position < len(order):
        end = position
        while end + 1 < len(order) and values[order[end + 1]] == values[order[position]]:
            end += 1
        shared = (position + end) / 2 + 1
        for index in order[position : end + 1]:
            ranks[index] = shared
        position = end + 1
    return ranks


def spearman(x: Sequence[float], y: Sequence[float]) -> float | None:
    """Spearman's rank correlation (Pearson correlation of the average ranks). None when it is not defined:
    fewer than 2 pairs, or one of the two variables is constant."""
    if len(x) != len(y):
        raise ValueError(f"paired values need equal lengths, got {len(x)} and {len(y)}")
    if len(x) < 2:
        return None
    rank_x, rank_y = average_ranks(x), average_ranks(y)
    mean_x, mean_y = math.fsum(rank_x) / len(x), math.fsum(rank_y) / len(y)
    covariance = math.fsum((a - mean_x) * (b - mean_y) for a, b in zip(rank_x, rank_y, strict=True))
    spread_x = math.fsum((a - mean_x) ** 2 for a in rank_x)
    spread_y = math.fsum((b - mean_y) ** 2 for b in rank_y)
    if spread_x == 0 or spread_y == 0:
        return None
    return covariance / math.sqrt(spread_x * spread_y)


def auc(positives: Sequence[float], negatives: Sequence[float]) -> float | None:
    """The probability that a random positive scores higher than a random negative, ties counting one half
    (Mann-Whitney U / (n_pos x n_neg)). None when either group is empty."""
    if not positives or not negatives:
        return None
    wins = 0.0
    for positive in positives:
        for negative in negatives:
            if positive > negative:
                wins += 1.0
            elif positive == negative:
                wins += 0.5
    return wins / (len(positives) * len(negatives))


def mean_and_range(values: Sequence[float]) -> tuple[float, float, float] | None:
    """(mean, min, max), or None for no values (PROTOCOL section 8 rule 1: means and ranges, no tests)."""
    if not values:
        return None
    return math.fsum(values) / len(values), min(values), max(values)


__all__ = [
    "PairedSummary",
    "Proportion",
    "auc",
    "average_ranks",
    "binomial_cdf",
    "exact_binomial_ci",
    "mean_and_range",
    "paired_differences",
    "spearman",
]
