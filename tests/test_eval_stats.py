"""Step 13: the statistics helpers against small examples computed by hand."""

from __future__ import annotations

import math

import pytest

from papertrail.evalkit import stats


def test_the_exact_interval_has_closed_forms_at_the_edges():
    # k = 0: the upper bound solves (1 - p)^n = 0.025, so p = 1 - 0.025^(1/n).
    zero = stats.exact_binomial_ci(0, 10)
    assert zero.low == 0.0 and zero.high == pytest.approx(1 - 0.025 ** (1 / 10), abs=1e-9)
    assert zero.high == pytest.approx(0.308497, abs=1e-6)
    # k = n: the lower bound solves p^n = 0.025.
    full = stats.exact_binomial_ci(10, 10)
    assert full.high == 1.0 and full.low == pytest.approx(0.025 ** (1 / 10), abs=1e-9)
    one = stats.exact_binomial_ci(1, 1)
    assert (one.low, one.high) == (pytest.approx(0.025, abs=1e-9), 1.0)


def test_the_exact_interval_for_one_of_two_solves_two_quadratics():
    # lower: 1 - (1 - p)^2 = 0.025  ->  p = 1 - sqrt(0.975); upper: 1 - p^2 = 0.025  ->  p = sqrt(0.975).
    ci = stats.exact_binomial_ci(1, 2)
    assert ci.low == pytest.approx(1 - math.sqrt(0.975), abs=1e-9)
    assert ci.high == pytest.approx(math.sqrt(0.975), abs=1e-9)
    assert ci.share == 0.5 and ci.text() == "1/2 = 50.0% (95% CI 1.3-98.7%)"


def test_the_exact_interval_matches_a_published_table_value():
    # Clopper-Pearson for 7 of 24 at 95%: 12.6% to 51.1% (standard tables).
    ci = stats.exact_binomial_ci(7, 24)
    assert round(100 * ci.low, 1) == 12.6 and round(100 * ci.high, 1) == 51.1


def test_the_exact_interval_refuses_no_trials_and_impossible_counts():
    with pytest.raises(ValueError, match="at least one trial"):
        stats.exact_binomial_ci(0, 0)
    with pytest.raises(ValueError, match="between 0 and n"):
        stats.exact_binomial_ci(3, 2)


def test_paired_differences_are_after_minus_before_with_direction_counts():
    summary = stats.paired_differences([10, 8, 6], [7, 8, 9])
    assert summary.differences == (-3.0, 0.0, 3.0)
    assert (summary.mean, summary.median, summary.minimum, summary.maximum) == (0.0, 0.0, -3.0, 3.0)
    assert (summary.decreased, summary.increased, summary.unchanged, summary.n) == (1, 1, 1, 3)
    even = stats.paired_differences([1, 1, 1, 1], [2, 4, 0, 3])
    assert even.median == 1.5 and even.mean == pytest.approx(1.25)
    with pytest.raises(ValueError, match="equal lengths"):
        stats.paired_differences([1], [1, 2])
    with pytest.raises(ValueError, match="no pair"):
        stats.paired_differences([], [])


def test_tied_values_share_the_mean_rank():
    assert stats.average_ranks([10, 20, 20, 30]) == [1.0, 2.5, 2.5, 4.0]
    assert stats.average_ranks([5, 5, 5]) == [2.0, 2.0, 2.0]


def test_spearman_matches_the_textbook_formula_and_handles_ties_and_constants():
    # No ties: 1 - 6 * sum(d^2) / (n (n^2 - 1)) = 1 - 6 * 2 / 60 = 0.8.
    assert stats.spearman([1, 2, 3, 4], [1, 3, 2, 4]) == pytest.approx(0.8)
    assert stats.spearman([1, 2, 3], [3, 2, 1]) == pytest.approx(-1.0)
    # Ties: ranks x = [1, 2.5, 2.5, 4], y = [1, 2, 3, 4]; covariance 4.5, spreads 4.5 and 5.
    assert stats.spearman([1, 2, 2, 3], [1, 2, 3, 4]) == pytest.approx(4.5 / math.sqrt(4.5 * 5))
    assert stats.spearman([1, 1, 1], [1, 2, 3]) is None  # a constant variable has no rank correlation
    assert stats.spearman([1], [2]) is None


def test_auc_counts_wins_and_half_wins():
    # 3 beats 1 and 2 (2); 4 beats 1 and 2 and ties with 4 (2.5); 5 beats all three (3): 7.5 of 9.
    assert stats.auc([3, 4, 5], [1, 2, 4]) == pytest.approx(7.5 / 9)
    assert stats.auc([1, 2], [3, 4]) == 0.0 and stats.auc([2, 2], [2]) == 0.5
    assert stats.auc([], [1.0]) is None and stats.auc([1.0], []) is None


def test_mean_and_range():
    assert stats.mean_and_range([2.0, 4.0, 9.0]) == (5.0, 2.0, 9.0)
    assert stats.mean_and_range([]) is None
