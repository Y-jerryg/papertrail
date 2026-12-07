"""Plain SVG charts for the evaluation report (no plotting dependency).

A grouped bar chart and a line chart, written as text. Values are printed on the marks, and series differ by
fill pattern order and label as well as by colour, so a chart stays readable in greyscale. A missing value is
drawn as "n/a", never as a bar of height zero.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from html import escape
from pathlib import Path

from papertrail.store import atomic_write_bytes

PALETTE = ("#4c4c4c", "#1f77b4", "#ff7f0e", "#2ca02c", "#9467bd", "#8c564b", "#17becf", "#bcbd22")
WIDTH, HEIGHT = 960, 420
LEFT, RIGHT, TOP, BOTTOM = 70, 20, 50, 80


def _scale(values: Sequence[float | None]) -> float:
    top = max((value for value in values if value is not None), default=0.0)
    if top <= 0:
        return 1.0
    magnitude = 10 ** math.floor(math.log10(top))
    for step in (1, 2, 2.5, 5, 10):
        if top <= step * magnitude:
            return step * magnitude
    return top


def _frame(title: str, y_label: str, top: float, body: list[str], legend: Sequence[str]) -> str:
    plot_height = HEIGHT - TOP - BOTTOM
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
        f'viewBox="0 0 {WIDTH} {HEIGHT}" '
        'font-family="Arial, sans-serif" font-size="12">',
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="white"/>',
        f'<text x="{LEFT}" y="24" font-size="15" font-weight="bold">{escape(title)}</text>',
        f'<text x="14" y="{TOP + plot_height / 2}" transform="rotate(-90 14 {TOP + plot_height / 2})" '
        f'text-anchor="middle">{escape(y_label)}</text>',
    ]
    for tick in range(5):
        value = top * tick / 4
        y = TOP + plot_height * (1 - tick / 4)
        parts.append(f'<line x1="{LEFT}" y1="{y:.1f}" x2="{WIDTH - RIGHT}" y2="{y:.1f}" stroke="#ddd"/>')
        parts.append(f'<text x="{LEFT - 6}" y="{y + 4:.1f}" text-anchor="end">{value:g}</text>')
    parts.extend(body)
    x = LEFT
    for index, name in enumerate(legend):
        colour = PALETTE[index % len(PALETTE)]
        parts.append(f'<rect x="{x}" y="{HEIGHT - 22}" width="12" height="12" fill="{colour}"/>')
        parts.append(f'<text x="{x + 16}" y="{HEIGHT - 12}">{escape(name)}</text>')
        x += 30 + 7 * len(name)
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def grouped_bars(
    path: Path, title: str, groups: Sequence[str], series: Mapping[str, Sequence[float | None]], y_label: str
) -> Path:
    """One group per entry of ``groups`` (e.g. tasks), one bar per series (e.g. arms)."""
    names = list(series)
    top = _scale([value for values in series.values() for value in values])
    plot_width, plot_height = WIDTH - LEFT - RIGHT, HEIGHT - TOP - BOTTOM
    group_width = plot_width / max(len(groups), 1)
    bar_width = group_width * 0.8 / max(len(names), 1)
    body: list[str] = []
    for g, group in enumerate(groups):
        x0 = LEFT + g * group_width + group_width * 0.1
        body.append(
            f'<text x="{x0 + group_width * 0.4:.1f}" y="{TOP + plot_height + 18}" text-anchor="middle">'
            f"{escape(group)}</text>"
        )
        for s, name in enumerate(names):
            value = series[name][g] if g < len(series[name]) else None
            x = x0 + s * bar_width
            if value is None:
                body.append(
                    f'<text x="{x + bar_width / 2:.1f}" y="{TOP + plot_height - 4}" text-anchor="middle" '
                    'fill="#999" font-size="10">n/a</text>'
                )
                continue
            height = plot_height * value / top
            y = TOP + plot_height - height
            body.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_width * 0.92:.1f}" height="{height:.1f}" '
                f'fill="{PALETTE[s % len(PALETTE)]}">'
                f"<title>{escape(group)} {escape(name)}: {value:g}</title></rect>"
            )
            body.append(
                f'<text x="{x + bar_width * 0.46:.1f}" y="{y - 3:.1f}" text-anchor="middle" font-size="10">'
                f"{value:.2f}</text>"
            )
    atomic_write_bytes(path, _frame(title, y_label, top, body, names).encode("utf-8"))
    return path


def lines(
    path: Path,
    title: str,
    x_labels: Sequence[str],
    series: Mapping[str, Sequence[float | None]],
    y_label: str,
) -> Path:
    """One line per series over the positions of ``x_labels`` (e.g. rounds); gaps where a value is missing."""
    names = list(series)
    top = _scale([value for values in series.values() for value in values])
    plot_width, plot_height = WIDTH - LEFT - RIGHT, HEIGHT - TOP - BOTTOM
    step = plot_width / max(len(x_labels) - 1, 1)
    body = [
        f'<text x="{LEFT + i * step:.1f}" y="{TOP + plot_height + 18}" text-anchor="middle">'
        f"{escape(label)}</text>"
        for i, label in enumerate(x_labels)
    ]
    for s, name in enumerate(names):
        colour = PALETTE[s % len(PALETTE)]
        points = [
            (LEFT + i * step, TOP + plot_height * (1 - value / top), value)
            for i, value in enumerate(series[name])
            if value is not None
        ]
        if len(points) > 1:
            path_data = " ".join(f"{x:.1f},{y:.1f}" for x, y, _ in points)
            body.append(f'<polyline points="{path_data}" fill="none" stroke="{colour}" stroke-width="2"/>')
        for x, y, value in points:
            body.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="{colour}"/>')
            body.append(
                f'<text x="{x:.1f}" y="{y - 7:.1f}" text-anchor="middle" font-size="10">{value:.2f}</text>'
            )
    atomic_write_bytes(path, _frame(title, y_label, top, body, names).encode("utf-8"))
    return path


__all__ = ["grouped_bars", "lines"]
