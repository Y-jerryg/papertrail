"""History & export page (build steps 12 and 12B; SPEC §12).

- **Your papers**: every stored paper by title, with its date (local time), status, revision method, cost and
  time; a search box; and three actions per row: Open, Replay, Download.
- **Replay**: a stored paper made again step by step from its saved record, at the original pace or faster.
  A replay calls no model and costs nothing; it reads only the paper's folder (no network, no key). Each step
  is shown under its plain name with what was done, in sentences built from the record.
- **Download this paper** and **What this paper cost**, for the selected paper.

Identifiers, internal step names and the per-model cost table are under Details.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from typing import Any

import streamlit as st

from papertrail.nodes import run_data
from papertrail.schemas import CallRecord
from papertrail.ui import common, data, live_view, state, strip, wording
from papertrail.ui.shell import REPLAY_REQUEST

SEARCH_KEY = "history_search"
REPLAY_KEY = "replay_run"
SPEED_KEY = "replay_speed"
REPLAY_NOW = "_replay_now"
#: Replay speeds: 1x keeps the original gaps between events (each capped at MAX_GAP_S seconds: an archive
#: holds hours between two commands); "instant" shows everything at once.
SPEEDS = {"1x": 1.0, "2x": 2.0, "5x": 5.0, "20x": 20.0, "instant": 0.0}
MAX_GAP_S = 2.0
#: At most this many papers are listed at once (each row prepares its download); the search narrows the list.
ROWS_SHOWN = 20
HISTORY_HEADING = "Your papers"
REPLAY_HEADING = "Replay a paper"


# =========================================================================== history
def method_text(item: data.RunSummary) -> str:
    """How the paper was revised, in words: the method of its pipeline, else the revisions it has."""
    if item.strategy:
        return wording.strategy_name(item.strategy)
    names = [wording.strategy_name(chain) for chain in item.chains if chain in wording.STRATEGY_NAMES]
    return ", ".join(dict.fromkeys(names)) if names else "not revised yet"


def status_text(item: data.RunSummary) -> str:
    if item.problem:
        return "its record cannot be read"
    if item.has_final_md:
        return wording.run_status("completed")
    return wording.run_status(item.status)


def matches(item: data.RunSummary, query: str) -> bool:
    words = query.lower().split()
    text = " ".join(
        [
            item.name,
            item.topic,
            item.run_id,
            method_text(item),
            status_text(item),
            f"{wording.mode_name(item.mode)} depth" if item.mode else "",
            "example" if item.origin == data.ORIGIN_EXAMPLES else "",
            item.task_id or "",
        ]
    )
    return all(word in text.lower() for word in words)


def paper_download(ref: data.RunRef, item: data.RunSummary) -> tuple[str, str] | None:
    """(text, file name) of what "Download" on a paper's row gives: the exported paper with numbered
    references when the paper is finished, else its final version as Markdown; None without a draft."""
    numbered = "final_numbered.md"
    if (ref.root / numbered).is_file():
        return ref.store().read_text(numbered), f"{ref.run_id}-{numbered}"
    if not item.has_v0:
        return None
    store = ref.store()
    catalog = state.catalog(ref)
    final_id, _how = data.final_version_id(store, catalog)
    if not final_id:
        return None
    sources, _ = state.literature(ref)
    version = state.version(ref, final_id)
    text = data.version_markdown_for_download(version, sources, data.plan_title(store))
    return text, f"{ref.run_id}-{final_id}.md"


def ask_replay(run_id: str) -> None:
    """Button callback of a row's "Replay": choose the paper and replay it as soon as the page is drawn."""
    st.session_state[REPLAY_KEY] = run_id
    st.session_state[REPLAY_NOW] = True


#: Widths of a row of the paper list: title, cost, time, then Open, Replay and Download (wide enough for
#: their labels at a 1280-pixel window).
ROW_COLUMNS = [5, 1.1, 1.3, 1.1, 1.2, 1.5]


def paper_row(item: data.RunSummary) -> None:
    ref = data.find_run(item.run_id)
    title, cost, took, open_col, replay_col, download_col = st.columns(
        ROW_COLUMNS, vertical_alignment="center"
    )
    with title:
        st.markdown(f"**{common.md_escape(item.name)}**")
        parts = [
            wording.local_time(item.created_at) if item.created_at else "start unknown",
            status_text(item),
            method_text(item),
            f"{wording.mode_name(item.mode)} depth" if item.mode else "",
            "example" if item.origin == data.ORIGIN_EXAMPLES else "",
        ]
        st.caption(" · ".join(part for part in parts if part))
    cost.markdown(wording.money(item.cost_usd) if item.cost_usd is not None else "–")
    seconds = item.duration_s if item.duration_s is not None else item.stage_seconds
    took.markdown(wording.duration(seconds) if seconds is not None else "–")
    open_col.button(
        wording.OPEN_LABEL,
        key=f"open_{item.run_id}",
        on_click=state.select_run,
        args=(item.run_id,),
        help="Show this paper on every page.",
        width="stretch",
    )
    replay_col.button(
        wording.REPLAY_LABEL,
        key=f"replay_{item.run_id}",
        on_click=ask_replay,
        args=(item.run_id,),
        help=wording.REPLAY_NOTE,
        width="stretch",
    )
    download = None
    if ref is not None:
        try:
            download = paper_download(ref, item)
        except Exception:  # noqa: BLE001 - a paper that cannot be read has no download; its row still shows
            download = None
    if download is None:
        download_col.button(
            wording.DOWNLOAD_LABEL,
            key=f"download_row_{item.run_id}",
            disabled=True,
            help="This paper has no draft to download yet.",
            width="stretch",
        )
    else:
        download_col.download_button(
            wording.DOWNLOAD_LABEL,
            data=download[0],
            file_name=download[1],
            mime="text/markdown",
            key=f"download_row_{item.run_id}",
            help="The paper as Markdown, with numbered references when it is finished.",
            width="stretch",
        )


def history() -> None:
    st.markdown(f"#### {HISTORY_HEADING}")
    summaries = state.run_summaries()
    if not summaries:
        st.info("No papers yet. Start one, and it is listed here with its cost and time.")
        common.start_link()
        return
    query = st.text_input(
        "Search",
        key=SEARCH_KEY,
        placeholder="Search by title, research area, status, depth or revision method",
        label_visibility="collapsed",
    )
    found = [item for item in summaries if matches(item, query or "")]
    if not found:
        st.info(f"No paper matches “{query}”. Clear the search box to see all {len(summaries)} papers.")
        return
    head = st.columns(ROW_COLUMNS)
    for column, text in zip(head, ("Paper", "Cost", "Time", "", "", ""), strict=True):
        if text:
            column.caption(text)
    for item in found[:ROWS_SHOWN]:
        paper_row(item)
    if len(found) > ROWS_SHOWN:
        st.caption(
            f"Showing the {ROWS_SHOWN} newest of {len(found)} papers. Type in the search box to find the "
            "others."
        )
    st.caption(
        "Cost is what the paper's model calls cost (answers taken from the cache cost nothing). Time is the "
        "time the last command that worked on the paper took."
    )
    with st.expander(f"{wording.DETAILS}: every paper with its identifiers ({len(summaries)})"):
        st.dataframe(data.history_rows(summaries), hide_index=True, width="stretch")


# =========================================================================== export
def downloads(ref: data.RunRef) -> None:
    st.markdown("#### Download this paper")
    catalog = state.catalog(ref)
    if not catalog.versions:
        st.info(
            "This paper has no draft yet, so there is nothing to download. The first draft appears once it "
            "is written and checked."
        )
        common.start_link("See how far the paper is")
        return
    store = ref.store()
    sources, _ = state.literature(ref)
    title = data.plan_title(store)
    labels = {
        "final_numbered.md": "Download the paper with numbered references",
        data.FINAL_MD_FILE: "Download the paper with its citation keys",
    }
    primary = True
    for name in ("final_numbered.md", data.FINAL_MD_FILE):
        if (ref.root / name).is_file():
            st.download_button(
                labels[name],
                data=store.read_text(name),
                file_name=f"{ref.run_id}-{name}",
                mime="text/markdown",
                key=f"download_{name.replace('.', '_')}",
                type="primary" if primary else "secondary",
            )
            primary = False
    final_id, how = data.final_version_id(store, catalog)
    latest_id = data.latest_hand_edit_id(catalog)
    shown: list[str] = []
    for label, version_id in (("final version", final_id), ("latest hand edit", latest_id)):
        if not version_id or version_id in shown:
            continue
        shown.append(version_id)
        version = state.version(ref, version_id)
        what = "the final version" if label == "final version" else "your latest edit"
        st.download_button(
            f"Download {what} as Markdown ({catalog.short_label(version_id)})",
            data=data.version_markdown_for_download(version, sources, title),
            file_name=f"{ref.run_id}-{version_id}.md",
            mime="text/markdown",
            key=f"download_{label.replace(' ', '_')}",
            type="primary" if primary else "secondary",
        )
        primary = False
    st.caption(
        "A version's Markdown keeps the citation markers as stored and lists the cited sources. The paper "
        "with numbered references exists once the paper is finished."
    )
    with st.expander("Download another version"):
        ids = catalog.ids()
        pick = st.selectbox("Version", ids, key="download_pick", format_func=catalog.label)
        version = state.version(ref, str(pick))
        st.download_button(
            "Download this version as Markdown",
            data=data.version_markdown_for_download(version, sources, title),
            file_name=f"{ref.run_id}-{pick}.md",
            mime="text/markdown",
            key="download_any",
        )
        st.caption(f"{wording.DETAILS}: final version `{final_id}` ({common.md_escape(how)}).")


def step_costs(calls: Sequence[CallRecord]) -> list[dict[str, Any]]:
    """Model calls by step, under the steps' plain names (a step may have several internal names)."""
    steps: dict[str, dict[str, Any]] = {}
    for call in calls:
        name = wording.stage_name(call.node, detailed=True)
        row = steps.setdefault(name, {"Step": name, "Model calls": 0, "From the cache": 0, "Cost (USD)": 0.0})
        row["Model calls"] += 1
        row["From the cache"] += int(call.cache_hit)
        row["Cost (USD)"] += call.cost_usd
    for row in steps.values():
        row["Cost (USD)"] = round(row["Cost (USD)"], 4)
    return list(steps.values())


def costs(ref: data.RunRef) -> None:
    st.markdown("#### What this paper cost")
    calls = state.calls(ref)
    if not calls:
        st.info("No model call is on record for this paper, so it has no cost to show.")
        return
    rows = data.cost_rows(calls)
    total = sum(row["Cost (USD)"] for row in rows)
    cols = st.columns(3)
    cols[0].metric("Total cost", f"${total:.4f}")
    cols[1].metric("Model calls", sum(row["Calls"] for row in rows))
    cols[2].metric("Answered from the cache (free)", sum(row["Cache hits"] for row in rows))
    st.dataframe(step_costs(calls), hide_index=True, width="stretch")
    with st.expander(f"{wording.DETAILS}: cost by internal step name and model"):
        st.dataframe(rows, hide_index=True, width="stretch")
        st.caption("From the paper's calls.jsonl: one line per model call, failed attempts included.")


# =========================================================================== replay
def stage_result(ref: data.RunRef, node: str) -> str | None:
    """What a finished step produced, in one sentence read from the archive (shown when the replay reaches
    the step's end)."""
    store = ref.store()
    try:
        if node == "scout":
            rows = data.source_rows(store)
            titles = "; ".join(row.title[:60] for row in rows[:4])
            return f"{wording.plural(len(rows), 'paper')} chosen, among them: {titles}."
        if node == "read":
            _, evidence = data.sources_and_evidence(store)
            kept = sum(1 for e in evidence if e.verbatim_ok)
            return f"{wording.plural(kept, 'quote')} taken from the papers, each checked word for word."
        if node == "ideate":
            view = data.ideas_view(store)
            if view is None:
                return None
            return " ".join(
                f"{wording.idea_name(i.id)}: {i.title} "
                f"({wording.novelty_label(i.novelty.status)[0].lower() if i.novelty else 'not checked'})."
                for i in view.ideas
            )
        if node == "pick_idea":
            choice = run_data.run_choice(store)
            who = "PaperTrail" if choice.chosen_by == "auto" else "a person"
            return f"Chosen by {who}: {choice.idea.title}."
        if node == "plan":
            return f"The paper's title: {data.plan_title(store)}."
        if node in ("draft", "verify") and run_data.v0_exists(store):
            v0 = run_data.read_v0(store)
            what = "written" if node == "draft" else "checked"
            return f"First draft {what}: {len(v0.sections)} sections, {data.version_words(v0):,} words."
        if node.startswith(("style_loop/", "style_loop_")):
            chain = node.replace("style_loop_", "style_loop/").split("/", 1)[1]
            report = state.catalog(ref).reports.get(chain)
            if report is not None and report.status == "done":
                return (
                    f"{wording.strategy_name(report.strategy)}: {wording.STYLE_SCORE_NAME} "
                    f"{report.start.density:.2f} → {report.final.density:.2f}. "
                    f"{wording.stop_text(report.stop_reason, min_gain=report.min_gain)}"
                )
        if node == "finalize" and (ref.root / data.FINAL_MD_FILE).is_file():
            return "The paper was put together with its numbered references."
    except Exception:  # noqa: BLE001 - a missing result is simply not shown during a replay
        return None
    return None


def run_replay(ref: data.RunRef, speed: float) -> None:
    """Show the paper's record again, step by step: one box per step under its plain name, with what was done
    in sentences (:func:`papertrail.ui.wording.activity_text`) and what the step produced."""
    events = state.events(ref)
    if not events:
        st.info("This paper has no record of its steps to replay.")
        return
    delays = data.replay_delays(events, speed=speed, max_gap_s=MAX_GAP_S)
    progress = st.progress(0.0, text="Replaying...")
    box: Any = None
    name: str | None = None
    said: str | None = None
    problems = 0
    for number, (event, delay) in enumerate(zip(events, delays, strict=True), start=1):
        if delay > 0:
            time.sleep(delay)
        stage = wording.stage_name(event.node, detailed=True)
        if stage != name:
            if box is not None:
                box.update(expanded=False)
            box = st.status(stage, expanded=True, state="running")
            name, said = stage, None
        text = wording.activity_text(event.data)
        if text and text != said:
            box.markdown(text)
            said = text
        if event.type == "end":
            result = stage_result(ref, event.node)
            if result:
                box.caption(result)
            box.update(label=f"{stage}: done", state="complete")
        elif event.type == "error":
            problems += 1
            box.markdown(f"Stopped with a problem: {common.md_escape(event.message[:400])}")
            box.update(label=f"{stage}: stopped with a problem", state="error")
        elif event.type == "interrupt":
            box.update(label=f"{stage}: {wording.WAITING_FOR_IDEA.lower()}", state="complete")
        progress.progress(number / len(events), text=f"{stage} · {number} of {len(events)}")
    if box is not None:
        box.update(expanded=False)
    st.success(
        f"Replay finished: {len(events)} events"
        + (f", {wording.plural(problems, 'problem')}" if problems else "")
        + " shown from the paper's saved record. No model was called and nothing was spent."
    )
    st.button("Open this paper", key="replay_open", on_click=state.select_run, args=(ref.run_id,))


def replay() -> None:
    st.markdown(f"#### {REPLAY_HEADING}")
    st.caption(wording.REPLAY_NOTE)
    summaries = state.run_summaries()
    if not summaries:
        st.info("No stored paper to replay yet.")
        common.start_link()
        return
    ids = [item.run_id for item in summaries]
    names = wording.distinct_labels(
        {
            item.run_id: " · ".join(
                part
                for part in (
                    item.name[:70],
                    wording.local_time(item.created_at) if item.created_at else "",
                    "example" if item.origin == data.ORIGIN_EXAMPLES else "",
                )
                if part
            )
            for item in summaries
        }
    )
    requested = st.session_state.pop(REPLAY_REQUEST, None)  # the banner's "Replay an example paper"
    if requested in ids:
        st.session_state[REPLAY_KEY] = requested
        st.session_state[REPLAY_NOW] = True
    if st.session_state.get(REPLAY_KEY) not in ids:
        examples = [item.run_id for item in summaries if item.origin == data.ORIGIN_EXAMPLES]
        current = st.session_state.get(state.RUN_KEY)
        st.session_state[REPLAY_KEY] = current if current in ids else (examples[0] if examples else ids[0])
    left, right = st.columns([3, 2])
    run_id = left.selectbox(
        "Paper to replay", ids, key=REPLAY_KEY, format_func=lambda rid: names.get(rid, rid)
    )
    st.session_state.setdefault(SPEED_KEY, "5x")
    speed_name = right.select_slider("Speed", list(SPEEDS), key=SPEED_KEY)
    ref = data.find_run(str(run_id))
    if ref is None:
        st.error("This paper is no longer there. Choose another one.")
        return
    events = state.events(ref)
    estimate = sum(data.replay_delays(events, speed=SPEEDS[str(speed_name)], max_gap_s=MAX_GAP_S))
    st.caption(
        f"{len(events)} recorded events; about {estimate:.0f} s at {speed_name} (pauses longer than "
        f"{MAX_GAP_S:g} s are shortened). Click anything else on the page to stop."
    )
    clicked = st.button("Replay this paper", key="replay_start")
    if clicked or st.session_state.pop(REPLAY_NOW, False):
        with common.guarded("Replaying the paper", "Check events.jsonl of the paper's folder."):
            run_replay(ref, SPEEDS[str(speed_name)])


# =========================================================================== the page
def render() -> None:
    """The page (``ui/pages/runs_export.py`` calls this)."""
    st.title(wording.PAGE_HISTORY)
    with common.guarded("Listing the papers", "Check the runs/ and examples/runs/ folders."):
        history()
    st.divider()
    with common.guarded("Preparing the replay", "Check the runs/ and examples/runs/ folders."):
        replay()
    st.divider()
    ref = state.current_ref()
    if ref is None:
        common.no_run_selected("the downloads and the cost of one paper")
        return
    strip.header(ref, page="runs")
    live_view.notice(ref)
    with common.guarded("Preparing the downloads", "Check the paper's versions."):
        downloads(ref)
    with common.guarded("Reading the paper's costs", "Check calls.jsonl of the paper's folder."):
        costs(ref)


__all__ = ["MAX_GAP_S", "SPEEDS", "render", "run_replay", "stage_result"]
