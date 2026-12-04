"""Shared Streamlit pieces of the four pages (build step 12): failure boxes ("which step, why, what next"),
the progress list of a run's events, and text rendered as escaped HTML (sentences with highlights, the
side-by-side comparison). Plain layout; colours are translucent so that light and dark themes both work."""

from __future__ import annotations

import html
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager

import streamlit as st

from papertrail.llm import redact
from papertrail.schemas import Event
from papertrail.ui import data

EVENT_ICONS = {"start": "▶", "progress": "·", "end": "✓", "error": "✗", "interrupt": "⏸"}
GROUP_ICONS = {
    "complete": ":material/check_circle:",
    "error": ":material/error:",
    "interrupted": ":material/pause_circle:",
    "running": ":material/pending:",
}
VERDICT_COLORS = {"supported": "green", "partial": "orange", "unsupported": "red", "contradicted": "red"}
#: Backgrounds of highlighted text (translucent: readable on light and dark themes).
SELECTED_BG = "rgba(255, 196, 0, 0.38)"
ADDED_BG = "rgba(46, 160, 67, 0.28)"
REWORDED_BG = "rgba(56, 132, 255, 0.22)"
REMOVED_BG = "rgba(248, 81, 73, 0.22)"


def esc(text: object) -> str:
    return html.escape(str(text), quote=True)


def md_escape(text: object) -> str:
    """Text for ``st.markdown`` shown literally: Markdown markup, ``$`` (LaTeX) and brackets escaped."""
    out = str(text)
    for char in "\\`*_{}[]<>()#+-.!|$~:":
        out = out.replace(char, "\\" + char)
    return out


# =========================================================================== failures
def failure(step: str, why: object, next_step: str) -> None:
    """Show a failure as "which step, why, what to do next" (SPEC §12; step 12 item 7)."""
    reason = redact(str(why)).strip() or "no reason was given"
    st.error(
        f"**{step} failed.**\n\n**Why:** {md_escape(reason)}\n\n**What to do next:** {next_step}",
        icon=":material/error:",
    )


@contextmanager
def guarded(step: str, next_step: str) -> Iterator[None]:
    """Run a block of the page; an exception becomes a failure box instead of a traceback, and the rest of the
    page still renders. (Streamlit's own stop/rerun signals are BaseExceptions and pass through.)"""
    try:
        yield
    except Exception as exc:  # noqa: BLE001 - every failure is shown to the person, with its type
        failure(step, f"{type(exc).__name__}: {exc}", next_step)


def no_run_selected(what: str) -> None:
    st.info(
        f"Pick a run in the sidebar to see {what}. Runs come from `runs/` (made on this machine) and "
        "`examples/runs/` (example runs that come with the repository).",
        icon=":material/arrow_back:",
    )


# =========================================================================== events
def event_line_html(event: Event) -> str:
    icon = EVENT_ICONS.get(event.type, "·")
    color = "#d33" if event.type == "error" else "inherit"
    weight = "600" if event.type in ("start", "end", "error", "interrupt") else "400"
    return (
        f"<div style='margin:2px 0;color:{color};font-weight:{weight}'><code "
        f"style='opacity:.7'>{event.ts:%H:%M:%S}</code> {icon} {esc(event.message)}</div>"
    )


def group_label(group: data.EventGroup) -> str:
    headline = group.headline
    if len(headline) > 140:
        headline = headline[:137] + "..."
    return f"{group.node}: {headline} ({len(group.events)} events, {group.seconds:.0f} s)"


def event_groups(groups: Sequence[data.EventGroup], *, expanded_errors: bool = True) -> None:
    """The progress list: one collapsed block per stretch of a node's events, errors opened."""
    for group in groups:
        with st.expander(
            group_label(group),
            expanded=expanded_errors and group.state == "error",
            icon=GROUP_ICONS.get(group.state, ":material/pending:"),
        ):
            st.html("".join(event_line_html(event) for event in group.events))


# =========================================================================== text
def sentence_span(
    text: str, *, background: str | None = None, number: int = 0, title: str | None = None
) -> str:
    style = f"background:{background};border-radius:3px;padding:0 2px;" if background else ""
    tip = f" title='{esc(title)}'" if title else ""
    mark = f"<sup style='font-weight:600;opacity:.85'>[{number}]</sup>" if number else ""
    return f"<span style='{style}'{tip}>{mark}{esc(text)}</span>"


def paragraph_html(
    sentences: Sequence[data.SentenceView],
    *,
    selected: str | None = None,
    highlights: Mapping[str, tuple[str, str]] | None = None,
) -> str:
    """One paragraph as HTML: cited sentences carry their number; ``selected`` is highlighted; ``highlights``
    maps normalised sentence text to (background colour, tooltip)."""
    parts = []
    for sentence in sentences:
        background = None
        title = None
        if highlights:
            found = highlights.get(data.norm(sentence.text))
            if found:
                background, title = found
        if sentence.sid == selected:
            background, title = SELECTED_BG, "selected sentence"
        parts.append(sentence_span(sentence.text, background=background, number=sentence.number, title=title))
    return f"<p style='line-height:1.6;margin:0 0 .4rem 0'>{' '.join(parts)}</p>"


def diff_html(rows: Sequence[data.DiffRow]) -> str:
    """Side-by-side comparison by sentence: unchanged sentences greyed, removed ones red, new ones green."""
    cells = []
    for row in rows:
        if row.kind == "same":
            left = f"<td style='opacity:.5'>{esc(row.before)}</td>"
            right = f"<td style='opacity:.5'>{esc(row.after)}</td>"
        else:
            left = (
                f"<td style='background:{REMOVED_BG}'>{esc(row.before)}</td>"
                if row.before is not None
                else "<td></td>"
            )
            right = (
                f"<td style='background:{ADDED_BG}'>{esc(row.after)}</td>"
                if row.after is not None
                else "<td></td>"
            )
        cells.append(f"<tr style='vertical-align:top'>{left}{right}</tr>")
    cell = "<th style='width:50%;text-align:left'>{}</th>"
    head = "<tr>" + cell.format("Before") + cell.format("After") + "</tr>"
    return (
        "<table style='width:100%;border-collapse:separate;border-spacing:6px 4px;font-size:0.92rem'>"
        + head
        + "".join(cells)
        + "</table>"
    )


def verdict_badge(verdict: str | None) -> str:
    if not verdict:
        return ":gray-badge[no verdict]"
    color = VERDICT_COLORS.get(verdict, "gray")
    return f":{color}-badge[{md_escape(verdict)}]"


__all__ = [
    "ADDED_BG",
    "REMOVED_BG",
    "REWORDED_BG",
    "SELECTED_BG",
    "diff_html",
    "esc",
    "event_groups",
    "event_line_html",
    "failure",
    "group_label",
    "guarded",
    "md_escape",
    "no_run_selected",
    "paragraph_html",
    "sentence_span",
    "verdict_badge",
]
