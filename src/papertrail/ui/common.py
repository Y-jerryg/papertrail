"""Shared Streamlit pieces of the four pages (build step 12): failure boxes ("which step, why, what next"),
the progress list of a run's events, and text rendered as escaped HTML (sentences with highlights and
numbered citation links, the word-by-word comparison). Plain layout; colours are translucent so that light and
dark themes both work, and no meaning is carried by colour alone (step 12B): changed words also get an
underline or a strike-through, states a symbol and words."""

from __future__ import annotations

import html
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager

import streamlit as st

from papertrail.llm import redact
from papertrail.schemas import Event
from papertrail.text import CITE_KEY_RE, CITE_RE
from papertrail.ui import data, wording

EVENT_ICONS = {"start": "▶", "progress": "·", "end": "✓", "error": "✗", "interrupt": "⏸"}
GROUP_ICONS = {
    "complete": ":material/check_circle:",
    "error": ":material/error:",
    "interrupted": ":material/pause_circle:",
    "running": ":material/pending:",
}
VERDICT_COLORS = {"supported": "green", "partial": "orange", "unsupported": "red", "contradicted": "red"}
VERDICT_SYMBOLS = {"supported": "✓", "partial": "◐", "unsupported": "✕", "contradicted": "✕"}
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


NO_PAPER_TEXT = "No paper is selected"
START_LINK_LABEL = "Start a paper"


def start_link(label: str = START_LINK_LABEL) -> None:
    """The next step of an empty state: a link to the Start page."""
    from papertrail.ui.shell import PAGE_FILES  # the shell imports this module

    st.page_link(PAGE_FILES["research"], label=label, icon=":material/play_circle:")


def no_run_selected(what: str) -> None:
    """The empty state of a page that shows one paper: what is missing, and the next step."""
    st.info(
        f"**{NO_PAPER_TEXT}**, so there is nothing to show here yet. This page shows {what}. Choose a paper "
        "in the sidebar on the left (the examples that come with PaperTrail are listed there too), or "
        "start one.",
        icon=":material/arrow_back:",
    )
    start_link()


# =========================================================================== events
def event_line_html(event: Event) -> str:
    icon = EVENT_ICONS.get(event.type, "·")
    color = "#d33" if event.type == "error" else "inherit"
    weight = "600" if event.type in ("start", "end", "error", "interrupt") else "400"
    return (
        f"<div style='margin:2px 0;color:{color};font-weight:{weight}'><code "
        f"style='opacity:.7'>{wording.local_clock(event.ts)}</code> {icon} {esc(event.message)}</div>"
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
def cited_text_html(
    text: str, numbers: Mapping[str, int] | None = None, urls: Mapping[str, str] | None = None
) -> str:
    """Escaped text whose citation markers are numbered links to the cited papers (``[@S03; @S01]`` ->
    ``[1, 2]``, each number a link). A key without a number is shown as its marker says (never dropped); a
    key without a link is a plain number."""
    numbers, urls = numbers or {}, urls or {}
    parts: list[str] = []
    last = 0
    for match in CITE_RE.finditer(text):
        parts.append(esc(text[last : match.start()]))
        last = match.end()
        keys = CITE_KEY_RE.findall(match.group(0))
        if any(key not in numbers for key in keys):
            parts.append(esc(match.group(0)))
            continue
        links = []
        for key in sorted(dict.fromkeys(keys), key=lambda k: numbers[k]):
            number = numbers[key]
            url = urls.get(key)
            links.append(
                f"<a href='{esc(url)}' target='_blank' rel='noopener'>{number}</a>" if url else str(number)
            )
        parts.append("[" + ", ".join(links) + "]")
    parts.append(esc(text[last:]))
    return "".join(parts)


def sentence_span(
    text: str,
    *,
    background: str | None = None,
    number: int = 0,
    title: str | None = None,
    decoration: str | None = None,
    numbers: Mapping[str, int] | None = None,
    urls: Mapping[str, str] | None = None,
) -> str:
    """One sentence: a raised number in front of a cited one (the number of its "Evidence" button), its
    citation markers as numbered links, and an optional background with a text decoration (never colour
    alone)."""
    style = f"background:{background};border-radius:3px;padding:0 2px;" if background else ""
    if decoration:
        style += f"text-decoration:{decoration};text-underline-offset:3px;"
    tip = f" title='{esc(title)}'" if title else ""
    mark = f"<sup style='font-weight:700;opacity:.8'>{number}</sup> " if number else ""
    return f"<span style='{style}'{tip}>{mark}{cited_text_html(text, numbers, urls)}</span>"


def paragraph_html(
    sentences: Sequence[data.SentenceView],
    *,
    selected: str | None = None,
    highlights: Mapping[str, tuple[str, str, str]] | None = None,
    numbers: Mapping[str, int] | None = None,
    urls: Mapping[str, str] | None = None,
) -> str:
    """One paragraph as HTML: cited sentences carry their number; ``selected`` is highlighted; ``highlights``
    maps normalised sentence text to (background colour, text decoration, tooltip)."""
    parts = []
    for sentence in sentences:
        background = decoration = title = None
        if highlights:
            found = highlights.get(data.norm(sentence.text))
            if found:
                background, decoration, title = found
        if sentence.sid == selected:
            background, decoration, title = SELECTED_BG, "underline dotted", "selected sentence"
        parts.append(
            sentence_span(
                sentence.text,
                background=background,
                number=sentence.number,
                title=title,
                decoration=decoration,
                numbers=numbers,
                urls=urls,
            )
        )
    return f"<p style='line-height:1.6;margin:0 0 .4rem 0'>{' '.join(parts)}</p>"


def word_diff_html(runs: Sequence[tuple[str, str]], *, side: str = "inline", muted: bool = False) -> str:
    """A word-by-word comparison (:func:`papertrail.ui.data.word_diff`) as HTML. ``side``: "before" shows
    what stayed and what was removed, "after" what stayed and what was added, "inline" all three. Removed
    words have a background and a strike-through, added words a background and an underline."""
    parts = []
    for op, text in runs:
        if op == "same":
            parts.append(esc(text))
        elif op == "removed" and side in ("before", "inline"):
            parts.append(
                f"<del style='background:{REMOVED_BG};text-decoration:line-through;border-radius:3px;"
                f"padding:0 2px'>{esc(text)}</del>"
            )
        elif op == "added" and side in ("after", "inline"):
            parts.append(
                f"<ins style='background:{ADDED_BG};text-decoration:underline;text-underline-offset:3px;"
                f"border-radius:3px;padding:0 2px'>{esc(text)}</ins>"
            )
    opacity = "opacity:.6;" if muted else ""
    return f"<p style='line-height:1.6;margin:0 0 .4rem 0;{opacity}'>{' '.join(parts)}</p>"


def plain_paragraph_html(text: str, *, muted: bool = False) -> str:
    opacity = "opacity:.6;" if muted else ""
    return f"<p style='line-height:1.6;margin:0 0 .4rem 0;{opacity}'>{esc(text)}</p>"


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
    """A verdict of the source check as a badge: a symbol and words (the colour only repeats them)."""
    if not verdict:
        return ":gray-badge[No verdict]"
    color = VERDICT_COLORS.get(verdict, "gray")
    symbol = VERDICT_SYMBOLS.get(verdict, "?")
    return f":{color}-badge[{symbol} {md_escape(wording.support_verdict(verdict))}]"


__all__ = [
    "ADDED_BG",
    "REMOVED_BG",
    "REWORDED_BG",
    "SELECTED_BG",
    "cited_text_html",
    "diff_html",
    "esc",
    "event_groups",
    "event_line_html",
    "failure",
    "group_label",
    "guarded",
    "md_escape",
    "no_run_selected",
    "start_link",
    "paragraph_html",
    "plain_paragraph_html",
    "sentence_span",
    "verdict_badge",
    "word_diff_html",
]
