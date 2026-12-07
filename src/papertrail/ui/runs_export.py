"""Runs & Export page (build step 12; SPEC §12): the history of every run (time, task, mode, status, cost,
duration), downloads of the final version (and of the latest hand edit) as Markdown, the cost of the selected
run by node and model (from its ``calls.jsonl``), and the replay mode: an archived run's events shown again in
order, at the original pace or faster, from the archive alone (no network, no key)."""

from __future__ import annotations

import time
from typing import Any

import streamlit as st

from papertrail.nodes import run_data
from papertrail.ui import common, data, live_view, state, strip, wording

OPEN_KEY = "open_run_pick"
REPLAY_KEY = "replay_run"
SPEED_KEY = "replay_speed"
#: Replay speeds: 1x keeps the original gaps between events (each capped at MAX_GAP_S seconds: an archive
#: holds hours between two commands); "instant" shows everything at once.
SPEEDS = {"1x": 1.0, "2x": 2.0, "5x": 5.0, "20x": 20.0, "instant": 0.0}
MAX_GAP_S = 2.0


# =========================================================================== history
def history() -> None:
    st.markdown("#### Run history")
    summaries = state.run_summaries()
    if not summaries:
        st.info("No runs yet: runs/ and examples/runs/ are empty.")
        return
    st.dataframe(data.history_rows(summaries), hide_index=True, width="stretch")
    st.caption(
        "Cost is what the run's model calls cost (cache hits cost nothing). Duration is the wall time "
        "recorded by the last command that ran the run; stage time adds up the recorded stages."
    )
    ids = [item.run_id for item in summaries]
    labels = {item.run_id: f"{item.run_id} ({item.task_id or item.topic[:40]})" for item in summaries}
    if st.session_state.get(OPEN_KEY) not in ids:
        st.session_state[OPEN_KEY] = st.session_state.get(state.RUN_KEY) or ids[0]
    left, right = st.columns([3, 1], vertical_alignment="bottom")
    chosen = left.selectbox("Run to open", ids, key=OPEN_KEY, format_func=lambda rid: labels.get(rid, rid))
    right.button("Open this run", key="open_run", on_click=state.select_run, args=(chosen,), width="stretch")


# =========================================================================== export
def downloads(ref: data.RunRef) -> None:
    st.markdown("#### Download")
    catalog = state.catalog(ref)
    if not catalog.versions:
        st.info("This run has no draft yet.")
        return
    store = ref.store()
    sources, _ = state.literature(ref)
    title = data.plan_title(store)
    for name, what in data.FINALIZE_FILES:
        if (ref.root / name).is_file():
            st.download_button(
                f"Download {name} ({what}, written by finalize)",
                data=store.read_text(name),
                file_name=f"{ref.run_id}-{name}",
                mime="text/markdown",
                key=f"download_{name.replace('.', '_')}",
            )
    final_id, how = data.final_version_id(store, catalog)
    latest_id = data.latest_hand_edit_id(catalog)
    shown: list[str] = []
    for label, version_id in (("final version", final_id), ("latest hand edit", latest_id)):
        if not version_id or version_id in shown:
            continue
        shown.append(version_id)
        version = state.version(ref, version_id)
        st.download_button(
            f"Download the {label} ({version_id}) as Markdown",
            data=data.version_markdown_for_download(version, sources, title),
            file_name=f"{ref.run_id}-{version_id}.md",
            mime="text/markdown",
            key=f"download_{label.replace(' ', '_')}",
        )
    edits = f" Latest hand edit: {latest_id}." if latest_id else ""
    st.caption(
        f"Final version: {final_id} ({how}).{edits} The Markdown keeps the citation markers [@Sxx] as "
        "archived and lists the cited sources."
    )
    with st.expander("Download any version"):
        ids = catalog.ids()
        pick = st.selectbox("Version", ids, key="download_pick")
        version = state.version(ref, str(pick))
        st.download_button(
            f"Download {pick}",
            data=data.version_markdown_for_download(version, sources, title),
            file_name=f"{ref.run_id}-{pick}.md",
            mime="text/markdown",
            key="download_any",
        )


def costs(ref: data.RunRef) -> None:
    st.markdown("#### Cost by step and model")
    calls = state.calls(ref)
    if not calls:
        st.info("No model call is recorded for this run (calls.jsonl is empty or missing).")
        return
    rows = data.cost_rows(calls)
    total = sum(row["Cost (USD)"] for row in rows)
    hits = sum(row["Cache hits"] for row in rows)
    cols = st.columns(3)
    cols[0].metric("Total cost", f"${total:.4f}")
    cols[1].metric("Model calls", sum(row["Calls"] for row in rows))
    cols[2].metric("Cache hits", hits)
    st.dataframe(rows, hide_index=True, width="stretch")
    st.caption(
        "From the run's calls.jsonl: one line per model call, including failed attempts and cache hits."
    )


# =========================================================================== replay
def stage_result(ref: data.RunRef, node: str) -> str | None:
    """A one-line result of a finished step, read from the archive (shown when the replay reaches its end)."""
    store = ref.store()
    try:
        if node == "scout":
            rows = data.source_rows(store)
            return f"{len(rows)} sources: " + "; ".join(f"{r.key} {r.title[:60]}" for r in rows[:6])
        if node == "read":
            _, evidence = data.sources_and_evidence(store)
            return f"{sum(1 for e in evidence if e.verbatim_ok)} verified evidence quotes"
        if node == "ideate":
            view = data.ideas_view(store)
            if view is None:
                return None
            return "; ".join(
                f"{i.id} {i.title} ({i.novelty.status.replace('_', ' ') if i.novelty else 'no check'})"
                for i in view.ideas
            )
        if node == "pick_idea":
            choice = run_data.run_choice(store)
            return f"Chosen: {choice.idea.id} {choice.idea.title} ({choice.chosen_by})"
        if node == "plan":
            return f"Plan: {data.plan_title(store)}"
        if node in ("draft", "verify") and run_data.v0_exists(store):
            v0 = run_data.read_v0(store)
            words = sum(len(section.text.split()) for section in v0.sections)
            return f"v0: {len(v0.sections)} sections, about {words} words"
        if node.startswith("style_loop/"):
            chain = node.split("/", 1)[1]
            report = state.catalog(ref).reports.get(chain)
            if report is not None and report.status == "done":
                return (
                    f"Chain {chain}: D {report.start.density:.2f} -> {report.final.density:.2f}, final "
                    f"version {report.final_version_id}, stop {report.stop_reason}"
                )
    except Exception:  # noqa: BLE001 - a missing result is simply not shown during a replay
        return None
    return None


def run_replay(ref: data.RunRef, speed: float) -> None:
    events = state.events(ref)
    if not events:
        st.info("This run has no events to replay.")
        return
    delays = data.replay_delays(events, speed=speed, max_gap_s=MAX_GAP_S)
    progress = st.progress(0.0, text="Replaying...")
    box: Any = None
    node: str | None = None
    errors = 0
    for number, (event, delay) in enumerate(zip(events, delays, strict=True), start=1):
        if delay > 0:
            time.sleep(delay)
        if event.node != node:
            if box is not None:
                box.update(expanded=False)
            box = st.status(event.node, expanded=True, state="running")
            node = event.node
        box.html(common.event_line_html(event))
        if event.type == "end":
            result = stage_result(ref, event.node)
            if result:
                box.caption(result)
            box.update(label=f"{event.node}: {event.message[:150]}", state="complete")
        elif event.type == "error":
            errors += 1
            box.update(label=f"{event.node}: {event.message[:150]}", state="error")
        elif event.type == "interrupt":
            box.update(label=f"{event.node}: {event.message[:150]}", state="complete")
        progress.progress(number / len(events), text=f"Event {number} of {len(events)}: {event.node}")
    if box is not None:
        box.update(expanded=False)
    st.success(
        f"Replay finished: {len(events)} events"
        + (f", {errors} error(s)" if errors else "")
        + ". Everything came from the run's archive; nothing was sent over the network."
    )
    st.button(
        "Open this run in the other pages", key="replay_open", on_click=state.select_run, args=(ref.run_id,)
    )


def replay() -> None:
    st.markdown("#### Replay a run")
    st.caption(
        "Shows an archived run's events again, in order, at the original pace or faster. It reads only "
        "the run folder: no network, no API key. Pick an example run from examples/runs/ or any run of "
        "this machine."
    )
    refs = data.run_folders()
    if not refs:
        st.info("No archived run to replay.")
        return
    ids = [ref.run_id for ref in refs]
    origins = {ref.run_id: ref.origin for ref in refs}
    if st.session_state.get(REPLAY_KEY) not in ids:
        examples = [ref.run_id for ref in refs if ref.read_only]
        current = st.session_state.get(state.RUN_KEY)
        st.session_state[REPLAY_KEY] = current if current in ids else (examples[0] if examples else ids[0])
    left, right = st.columns([3, 2])
    run_id = left.selectbox(
        "Run to replay",
        ids,
        key=REPLAY_KEY,
        format_func=lambda rid: rid + (" (example)" if origins.get(rid) == data.ORIGIN_EXAMPLES else ""),
    )
    st.session_state.setdefault(SPEED_KEY, "5x")
    speed_name = right.select_slider("Speed", list(SPEEDS), key=SPEED_KEY)
    ref = data.find_run(str(run_id))
    if ref is None:
        st.error(f"Run {run_id} is no longer there.")
        return
    events = state.events(ref)
    estimate = sum(data.replay_delays(events, speed=SPEEDS[str(speed_name)], max_gap_s=MAX_GAP_S))
    st.caption(
        f"{len(events)} events; about {estimate:.0f} s at {speed_name} (gaps longer than {MAX_GAP_S:g} s "
        "are shortened). Click anything else on the page to stop."
    )
    if st.button("Start the replay", key="replay_start", type="primary"):
        with common.guarded(f"Replaying run {ref.run_id}", "Check events.jsonl of the run."):
            run_replay(ref, SPEEDS[str(speed_name)])


# =========================================================================== the page
def render() -> None:
    """The page (``ui/pages/runs_export.py`` calls this)."""
    st.title(wording.PAGE_HISTORY)
    with common.guarded("Listing the runs", "Check the runs/ and examples/runs/ folders."):
        history()
    ref = state.current_ref()
    if ref is None:
        common.no_run_selected("its downloads and costs")
    else:
        st.divider()
        strip.header(ref, page="runs")
        live_view.notice(ref)
        with common.guarded("Preparing the downloads", "Check the run's versions."):
            downloads(ref)
        with common.guarded("Reading the run's costs", "Check calls.jsonl of the run."):
            costs(ref)
    st.divider()
    replay()


__all__ = ["MAX_GAP_S", "SPEEDS", "render", "run_replay", "stage_result"]
