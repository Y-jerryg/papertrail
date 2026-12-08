"""Rank correlation between the local detectors and GPTZero over the probe table (build step 09D, level R1).

Reads ``eval/results/probe/probe.csv`` (rebuilt by ``uv run papertrail probe table``) and prints, for each
local detector, the Spearman rank correlation of its score with GPTZero's ``ai`` probability: over all probes
and over the probes without the unrevised control paragraphs. Ties get the average rank. It calls no model
and no service.

Run from the repository root:  uv run python scripts/probe_rank_correlation.py
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

TABLE = Path(__file__).resolve().parents[1] / "eval" / "results" / "probe" / "probe.csv"
DETECTORS = ("desklib-academic", "desklib-general")
CONTROL_LEVEL = "R0"


def average_ranks(values: list[float]) -> list[float]:
    """The rank of every value, 1-based; equal values share the mean of their ranks."""
    order = sorted(range(len(values)), key=values.__getitem__)
    ranks = [0.0] * len(values)
    start = 0
    while start < len(order):
        end = start
        while end + 1 < len(order) and values[order[end + 1]] == values[order[start]]:
            end += 1
        for position in range(start, end + 1):
            ranks[order[position]] = (start + end) / 2 + 1
        start = end + 1
    return ranks


def pearson(left: list[float], right: list[float]) -> float:
    mean_left = sum(left) / len(left)
    mean_right = sum(right) / len(right)
    covariance = sum((a - mean_left) * (b - mean_right) for a, b in zip(left, right, strict=True))
    spread_left = sum((a - mean_left) ** 2 for a in left)
    spread_right = sum((b - mean_right) ** 2 for b in right)
    return covariance / (spread_left * spread_right) ** 0.5


def spearman(left: list[float], right: list[float]) -> float:
    return pearson(average_ranks(left), average_ranks(right))


def local_score(row: dict[str, str], detector: str) -> float:
    match = re.search(re.escape(detector) + r"\s+([0-9.]+)", row["local_scores"])
    if match is None:
        raise SystemExit(
            f"{row['probe']}: no {detector} score in the table; run `papertrail probe scan` first"
        )
    return float(match.group(1))


def main() -> None:
    with TABLE.open(encoding="utf-8", newline="") as handle:
        rows = [row for row in csv.DictReader(handle) if row["gptzero_ai"]]
    scores = [float(row["gptzero_ai"]) for row in rows]
    high = sum(score >= 0.9 for score in scores)
    low = sum(score <= 0.5 for score in scores)
    print(f"{len(rows)} scanned probes; GPTZero ai at 0.9 or above: {high}; at 0.5 or below: {low}")
    subsets = (
        ("all scanned probes", rows),
        ("without the unrevised controls", [row for row in rows if row["level"] != CONTROL_LEVEL]),
    )
    for detector in DETECTORS:
        for label, subset in subsets:
            gptzero = [float(row["gptzero_ai"]) for row in subset]
            local = [local_score(row, detector) for row in subset]
            print(f"{detector}, {label} (n = {len(subset)}): Spearman {spearman(gptzero, local):.3f}")


if __name__ == "__main__":
    main()
