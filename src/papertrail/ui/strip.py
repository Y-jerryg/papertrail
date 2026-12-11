"""The head of every page when a paper is selected (build step 12B, part B): the paper's title with its
status, cost and time, the five-step progress strip, and the line that says what comes next with at most one
action. Plain Streamlit layout (columns, page links, one button): no custom front-end component.

The steps and the sentence come from :mod:`papertrail.ui.progress` (computed from the archive and cached by
the paper's folder stamp in :func:`papertrail.ui.state.paper_progress`); only what the running app alone
knows (is the paper running here, how long is left) is added at draw time.
"""

from __future__ import annotations

import streamlit as st

from papertrail.ui import common, data, live_view, progress, state, theme, wording
from papertrail.ui.shell import PAGE_FILES

NEXT_KEY = "strip_next"


def paper_title(ref: data.RunRef, item: data.RunSummary) -> str:
    """The paper's title once it is planned, the research area before that."""
    return state.title(ref) or item.topic


def status_line(item: data.RunSummary, prog: progress.Progress) -> str:
    """Status, depth, start (local time), time and cost so far, in one caption."""
    if prog.current is None:
        status = "Finished"
    elif prog.facts.pipeline:
        status = wording.run_status(item.status)
    else:
        status = f"Step {prog.current} of 5: {wording.step_state_words(prog.state)}"
    parts = [status, f"{wording.mode_name(item.mode)} depth"]
    if item.created_at is not None:
        parts.append(f"started {wording.local_time(item.created_at)}")
    if item.from_cache:  # seconds and $0 would describe the copying, not the writing of the paper
        parts.append(from_cache_words(item))
        return " · ".join(parts)
    seconds = item.duration_s if item.duration_s is not None else item.stage_seconds
    if seconds is not None:
        parts.append(f"{wording.duration(seconds)} of work")
    if item.cost_usd is not None:
        parts.append(f"{wording.money(item.cost_usd)} spent")
    return " · ".join(parts)


def from_cache_words(item: data.RunSummary) -> str:
    """How a paper made again from saved model answers is described, with what those answers cost when
    they were first written (when the paper's folder records it)."""
    if item.first_cost_usd is None:
        return "made again from saved model answers"
    took = f" in {wording.duration(item.first_seconds)} of model time" if item.first_seconds else ""
    return f"from saved model answers, first written for {wording.money(item.first_cost_usd)}{took}"


def hint_for(ref: data.RunRef, prog: progress.Progress) -> progress.Hint:
    running_here = live_view.running(ref)
    remaining = None
    if running_here and prog.facts.mode:
        remaining = progress.remaining_text(prog.facts, state.estimate(prog.facts.mode))
    return progress.Hint(running_here=running_here, remaining=remaining)


def step_columns(ref: data.RunRef, prog: progress.Progress, page: str) -> None:
    """The five steps: symbol, number and title, the state in words under it. A finished step is a link to
    its page; the current step is bold. The named containers only give the stylesheet something to hold on to
    (:mod:`papertrail.ui.theme` draws the steps as stations on a line); words and symbols say the state."""
    columns = st.container(key=theme.STEPS_KEY).columns(5)
    for column, step in zip(columns, prog.steps, strict=True):
        label = f"{wording.step_symbol(step.state)} {step.number} {step.title}"
        words = wording.step_state_words(step.state)
        with column, st.container(key=theme.step_key(step.number, step.state)):
            if step.state == wording.STATE_DONE and step.page != page:
                st.page_link(
                    PAGE_FILES[step.page],
                    label=label,
                    help=f"Step {step.number} is {words}: open {wording.PAGE_TITLES[step.page]}",
                    query_params={state.RUN_PARAM: ref.run_id},
                )
            elif step.number == prog.current:
                st.markdown(f"**{label}**")
            else:
                st.markdown(label)
            st.caption(words)


def next_line(ref: data.RunRef, prog: progress.Progress, page: str) -> None:
    guide = progress.guide(prog, page=page, hint=hint_for(ref, prog))
    with st.container(key=theme.NEXT_KEY):
        if guide.label and guide.page:
            left, right = st.columns([5, 2], vertical_alignment="center")
            left.markdown(guide.text)
            if right.button(guide.label, key=f"{NEXT_KEY}_{page}", type="primary", width="stretch"):
                st.switch_page(PAGE_FILES[guide.page], query_params={state.RUN_PARAM: ref.run_id})
        elif guide.label and guide.anchor:
            st.markdown(f"{guide.text} [{guide.label} ↓](#{guide.anchor})")
        else:
            st.markdown(guide.text)


def header(ref: data.RunRef, *, page: str) -> data.RunSummary:
    """Draw the head of a page for the selected paper and return its summary."""
    item = state.summary(ref)
    if item.problem:
        st.subheader(f"Paper {ref.run_id}")
        common.failure(
            "Reading this paper's record",
            item.problem,
            "Check the paper's folder; the other pages may still work.",
        )
        return item
    prog = state.paper_progress(ref)
    left, right = st.container(key=theme.HEAD_KEY).columns([5, 2], vertical_alignment="bottom")
    with left:
        st.subheader(paper_title(ref, item))
        st.caption(status_line(item, prog))
    with right:
        st.caption("Paper ID" + (" (example, read-only)" if ref.read_only else ""))
        st.code(ref.run_id, language=None)
    step_columns(ref, prog, page)
    next_line(ref, prog, page)
    return item


__all__ = ["NEXT_KEY", "header", "hint_for", "next_line", "paper_title", "status_line", "step_columns"]
