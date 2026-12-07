"""Papers being written, on the pages (build step 12 part B and step 12B; D-093, D-094): the requests of the
"Use this idea" and "Resume this paper" buttons, the in-progress view that follows a running action (the
stages under their plain names with the time each took, one line for what is being done right now, and the
note that the page can be left), the box of the last finished action, and the notices for papers that run
elsewhere or stopped.

The work runs in :mod:`papertrail.ui.live` (worker threads); everything here runs in the page's script thread,
the only thread that calls Streamlit. A running action is followed on the Start page, where the stages and the
idea cards are: the other pages show a short notice with a link to it instead of blocking while the paper is
written. The events' own messages (written for the command line) are kept in a collapsed box under Details.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import streamlit as st

from papertrail.schemas import Event
from papertrail.store import ArchiveError
from papertrail.ui import common, data, live, progress, state, wording
from papertrail.ui.shell import PAGE_FILES

REQUEST_KEY = "_live_request"
CONTINUE_LABEL = wording.RESUME_LABEL
PERSON_PICKS_LABEL = wording.RESUME_PICK_LABEL
CONTINUE_HELP = (
    "Goes on from where the paper stopped, with the settings it was started with: every finished step is "
    "reused (no model call is paid for twice); the steps that failed or are missing run now."
)
PERSON_PICKS_HELP = (
    "Goes on without the automatic choice of the idea: the finished steps are reused and the paper pauses "
    "for your choice. An idea that may already exist is then recorded with the warning that the paper must "
    "not claim novelty."
)
NO_IDEA_PICKED = "NoIdeaPicked"
FOLLOW_LABEL = f"Follow it on the {wording.PAGE_START} page"
RUNNING_NOTICE = "This paper is being written in this app right now"
FINISHED_TEXT = "The paper is finished"
NOT_HELD_TEXT = "this app no longer holds its place"
STAGES_HEADING = "How far the paper is"


def runner() -> live.LiveRunner:
    return state.live_runner()


def status() -> live.LiveStatus:
    """Whether Start, Use this idea and Resume work now: every provider key present and no live action
    running."""
    return live.live_status(state.missing_keys(), runner().running_job())


def running(ref: data.RunRef) -> bool:
    job = runner().job(ref.run_id)
    return job is not None and job.running


# =========================================================================== requests
def ask(action: str, run_id: str, idea_id: str | None = None) -> None:
    """Button callback: remember the action; the page body starts it (:func:`handle_request`), so that a
    refusal is shown as a failure box in the page and the progress is drawn in its place."""
    st.session_state[REQUEST_KEY] = (action, run_id, idea_id)


def handle_request(ref: data.RunRef | None, *, on_research_page: bool) -> None:
    """Start the action a "Use this idea" or "Resume" button asked for. On another page than Start, go there
    afterwards: the progress is followed on the Start page."""
    request = st.session_state.pop(REQUEST_KEY, None)
    if request is None or ref is None or request[1] != ref.run_id:
        return
    action, run_id, idea_id = request
    what = {
        "choose": f"Going on with {wording.idea_name(str(idea_id)).lower()}",
        "person_picks": PERSON_PICKS_LABEL,
    }.get(action, CONTINUE_LABEL)
    try:
        if action == "choose":
            runner().choose_idea(run_id, str(idea_id))
        else:
            runner().resume_run(run_id, person_picks=action == "person_picks")
    except live.LiveRunsUnavailable as exc:  # refused (e.g. a second click while it runs): not a failure
        st.warning(f"**{what}: not started.** {exc}", icon=":material/block:")
        return
    except Exception as exc:  # noqa: BLE001 - every failure is shown with its reason
        common.failure(what, f"{type(exc).__name__}: {exc}", "Read the reason; the paper is unchanged.")
        return
    finally:
        state.invalidate(ref)
    if not on_research_page:
        st.switch_page(PAGE_FILES["research"], query_params={state.RUN_PARAM: run_id})


# =========================================================================== resume
def is_pipeline_stage(ref: data.RunRef, stage: str) -> bool:
    """True when resuming the paper would run ``stage`` again (live.pipeline_stages)."""
    try:
        return stage in live.pipeline_stages(ref.store())
    except (OSError, ValueError, ArchiveError):
        return False


def continue_next_step(run_id: str) -> str:
    """The "what to do next" of a failure that the Resume button repairs."""
    return (
        f"Press **{CONTINUE_LABEL}** below: the finished steps are reused, and the step that stopped and "
        f"the ones after it run again. (In a terminal: `uv run papertrail resume --run-id {run_id}`.)"
    )


def continue_blocker(ref: data.RunRef, live_status: live.LiveStatus) -> str | None:
    """Why the Resume button of this paper is off, or None when it works."""
    if ref.read_only:
        return "Example papers are read-only. Start a paper of your own to write and resume it."
    if running(ref):
        return f"This paper is being written now; its progress is on the {wording.PAGE_START} page."
    if not live_status.available:
        return live_status.reason
    return None


def continue_button(
    ref: data.RunRef,
    live_status: live.LiveStatus,
    *,
    key: str,
    note: str = "",
    person_picks: bool = False,
) -> None:
    """The "Resume this paper" button (``person_picks``: the variant that drops the automatic choice of the
    idea, for a paper whose automatic choice found no idea to pick)."""
    blocker = continue_blocker(ref, live_status)
    action = "person_picks" if person_picks else "continue"
    st.button(
        PERSON_PICKS_LABEL if person_picks else CONTINUE_LABEL,
        key=key,
        type="primary",
        icon=":material/play_arrow:",
        disabled=blocker is not None,
        help=blocker or ((PERSON_PICKS_HELP if person_picks else CONTINUE_HELP) + note),
        on_click=ask if blocker is None else None,
        args=(action, ref.run_id) if blocker is None else None,
    )
    if blocker:
        st.caption(f":material/info: {blocker}")


def _last_event(ref: data.RunRef) -> Event | None:
    events = state.events(ref)
    return events[-1] if events else None


def _last_error(ref: data.RunRef) -> str | None:
    for event in reversed(state.events(ref)):
        if event.type == "error":
            return event.message
    return None


def stopped_run_notice(ref: data.RunRef, item: data.RunSummary, live_status: live.LiveStatus) -> None:
    """Start page, under the head: a paper that stopped without a failed stage to show (a failure outside the
    stages, a paper the record calls running that this app does not run, a pause this app does not hold) gets
    the reason and the Resume button. Failed stages have their own boxes and buttons."""
    if ref.read_only or item.failed_stages or running(ref) or item.status is None:
        return
    if item.status == "failed":
        error = _last_error(ref) or "no reason was recorded"
        if NO_IDEA_PICKED in error:  # the automatic choice cannot pick: resuming with it fails the same way
            common.failure(
                wording.STAGE_NAMES["pick_idea"],
                f"none of the ideas could be picked automatically ({error})",
                "Start a new paper with a changed brief (another direction), or press "
                f"**{PERSON_PICKS_LABEL}** below: the paper goes on and pauses for your own choice.",
            )
            continue_button(ref, live_status, key="continue_person_picks", person_picks=True)
            return
        common.failure("Writing the paper", error, continue_next_step(ref.run_id))
        continue_button(ref, live_status, key="continue_run")
        return
    if item.status not in ("running", "interrupted") or runner().pending_choice(ref.run_id) is not None:
        return
    if item.status == "running":
        last = _last_event(ref)
        ago = live.duration((datetime.now(UTC) - last.ts).total_seconds()) + " ago" if last else "never"
        text = (
            "**The record says this paper is being written, but this app is not writing it**: the app was "
            "restarted while it ran, or another program is writing it (for example `papertrail run` in a "
            f"terminal). Its last sign of life was {ago}. If nothing else is writing it, resume it."
        )
    else:
        text = (
            "**This paper stopped before its end** (it paused for the choice of an idea, or it was "
            f"stopped), and {NOT_HELD_TEXT} (the app was restarted since). Resume it: the finished steps "
            "are reused, and if it still needs an idea, the ideas come back with their buttons."
        )
    st.info(text, icon=":material/pause_circle:")
    continue_button(ref, live_status, key="continue_stopped")


# =========================================================================== the in-progress view
def stage_block(lines: list[str], *, leave_note: bool, footer: str = "") -> str:
    """The in-progress view as Markdown: the heading, one line per stage, an optional line with the time,
    what is left and the cost so far, and the note that the page can be left."""
    text = f"**{STAGES_HEADING}**\n\n" + "  \n".join(lines)
    if footer:
        text += f"\n\n{footer}"
    return text + (f"\n\n{wording.LEAVE_NOTE}" if leave_note else "")


def stages(ref: data.RunRef, item: data.RunSummary, prog: progress.Progress) -> None:
    """The stages of a paper that is not being followed right now, with the time each one took. A finished
    paper keeps them folded away."""
    lines = progress.stage_lines(
        item.stages,
        progress.stage_order(prog.facts),
        waiting_idea=prog.current == 2 and prog.state == wording.STATE_WAITING and prog.facts.idea_count > 0,
        running_here=False,
    )
    if prog.facts.exportable:
        total = wording.duration(item.stage_seconds) if item.stage_seconds is not None else "time unknown"
        with st.expander(f"How long each step took ({total} in all)"):
            st.markdown("  \n".join(lines))
    else:
        st.markdown(stage_block(lines, leave_note=False))


def follow(job: live.Job, slot: Any, ref: data.RunRef) -> None:
    """Follow a running action in ``slot`` until it stops: the stages with their times (redrawn as stages
    start and end, and every second), one line for what is being done right now, and the events' own messages
    in a collapsed box whose label names the stage and the time so far (it changes every second, so the page
    never looks frozen)."""
    facts = progress.read_facts(ref)
    order = progress.stage_order(facts)
    estimate = state.estimate(facts.mode) if facts.mode else None
    with slot:
        board = st.empty()
        box = st.status(live.progress_label(job, None), expanded=False, state="running")
    latest: list[Event] = []
    doing: list[str | None] = [None]

    def draw() -> None:
        item = data.run_summary(ref)  # read again: the manifest changes as the paper is written
        lines = progress.stage_lines(
            item.stages, order, waiting_idea=False, running_here=True, now_line=doing[0]
        )
        spent = progress.rows_elapsed(item.stages)
        parts = [f"Time so far: {wording.duration(spent)}"]
        left = progress.remaining_after(spent, estimate) if estimate is not None else None
        if left:
            parts.append(left)
        if item.cost_usd is not None:
            parts.append(f"spent so far: {wording.money(item.cost_usd)}")
        board.markdown(stage_block(lines, leave_note=True, footer=" · ".join(parts)))

    def show(event: Event) -> None:
        box.html(common.event_line_html(event))
        if event.data.get("scope") == "node":
            latest[:] = [event]
            doing[0] = None  # a stage began or ended: what was being done before is over
            draw()
            return
        text = wording.activity_text(event.data)
        if text and text != doing[0]:
            doing[0] = text
            draw()

    def tick(current: live.Job) -> None:
        box.update(label=live.progress_label(current, latest[0] if latest else None))
        draw()

    draw()
    runner().follow(job, show, on_tick=tick)
    box.update(label=live.outcome_label(job), state="error" if job.state == "failed" else "complete")


def last_action(job: live.Job) -> None:
    """The box of the latest finished action on the paper (collapsed): how it ended and what it logged."""
    events = live.job_events(job)
    with st.status(
        f"{wording.LAST_ACTION_PREFIX} {live.outcome_label(job)}",
        expanded=False,
        state="error" if job.state == "failed" else "complete",
    ):
        st.caption(f"{len(events)} entries were written to the activity log by this action.")
        if events:
            st.html("".join(common.event_line_html(event) for event in events))
    if job.state == "completed":
        st.success(
            f"**{FINISHED_TEXT}.** Read it with its sources and see what the revision changed on "
            f"**{wording.PAGE_DRAFT}**; download it on **{wording.PAGE_HISTORY}**.",
            icon=":material/task_alt:",
        )


def panel(ref: data.RunRef, slot: Any, *, drawn_live: bool) -> None:
    """Called last on the Start page: follow the paper's running action into ``slot`` (a container under the
    paper's head, so that nothing drawn below it goes stale) until it stops, then rerun the page so that every
    part shows the new state; or show the box of its last finished action. ``drawn_live``: the parts above
    were drawn while the action ran (if it has stopped since, the page is drawn again)."""
    job = runner().job(ref.run_id)
    if job is None:
        return
    if not job.running and drawn_live:
        st.rerun()
    if job.running:
        try:
            follow(job, slot, ref)
        except Exception as exc:  # noqa: BLE001 - the paper goes on in its thread; a reload follows it again
            with slot:
                common.failure(
                    "Following the paper",
                    f"{type(exc).__name__}: {exc}",
                    "Reload the page: the paper goes on in the background and the page follows it again.",
                )
            return
        state.invalidate(ref)
        st.rerun()
    with slot:
        last_action(job)


def notice(ref: data.RunRef | None) -> None:
    """Other pages than Start: say that the paper is being written here, with a link to its progress."""
    if ref is None:
        return
    job = runner().job(ref.run_id)
    if job is None or not job.running:
        return
    st.info(
        f"**{RUNNING_NOTICE}** ({job.what.lower()}, {live.duration(job.elapsed())} so far). Its progress is "
        f"on the {wording.PAGE_START} page; this page shows the paper as it was when the page was drawn.",
        icon=":material/sync:",
    )
    st.page_link(PAGE_FILES["research"], label=FOLLOW_LABEL, icon=":material/play_circle:")


__all__ = [
    "CONTINUE_LABEL",
    "FINISHED_TEXT",
    "FOLLOW_LABEL",
    "NOT_HELD_TEXT",
    "PERSON_PICKS_LABEL",
    "REQUEST_KEY",
    "RUNNING_NOTICE",
    "STAGES_HEADING",
    "ask",
    "continue_blocker",
    "continue_button",
    "continue_next_step",
    "follow",
    "handle_request",
    "is_pipeline_stage",
    "last_action",
    "notice",
    "panel",
    "running",
    "runner",
    "stages",
    "status",
    "stopped_run_notice",
]
