"""Live runs on the pages (build step 12 part B; D-093, D-094): the Choose and Continue requests, the status
box that follows a running action line by line, the box of the last finished action, the "Continue from the
breakpoint" buttons, and the notices for runs that are running elsewhere or stopped.

The work runs in :mod:`papertrail.ui.live` (worker threads); everything here runs in the page's script thread,
the only thread that calls Streamlit. A running action is followed on the Research page, where the brief form,
the progress and the idea cards are: the other pages show a short notice with a link to it instead of
blocking while the run goes on.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import streamlit as st

from papertrail.schemas import Event
from papertrail.store import ArchiveError
from papertrail.ui import common, data, live, state, wording
from papertrail.ui.shell import PAGE_FILES

REQUEST_KEY = "_live_request"
CONTINUE_LABEL = "Continue from the breakpoint"
PERSON_PICKS_LABEL = "Continue and choose the idea yourself"
CONTINUE_HELP = (
    "Runs the pipeline on from where it stopped, with the settings it was started with: every finished step "
    "is reused from the archive (no model call is paid twice); the failed or missing steps run now."
)
PERSON_PICKS_HELP = (
    "Runs the pipeline on without the --auto rule: the finished steps are reused and the run pauses for your "
    "choice of idea. An idea judged 'likely already done' is then recorded with the warning that the paper "
    "must not claim novelty."
)
NO_IDEA_PICKED = "NoIdeaPicked"
FOLLOW_LABEL = f"Follow it on the {wording.PAGE_START} page"


def runner() -> live.LiveRunner:
    return state.live_runner()


def status() -> live.LiveStatus:
    """Whether Start, Choose and Continue work now: every provider key present and no live action running."""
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
    """Start the action a Choose or Continue button asked for. On another page than Research, go there
    afterwards: the progress is followed on the Research page."""
    request = st.session_state.pop(REQUEST_KEY, None)
    if request is None or ref is None or request[1] != ref.run_id:
        return
    action, run_id, idea_id = request
    what = {"choose": f"Continuing with idea {idea_id}", "person_picks": PERSON_PICKS_LABEL}.get(
        action, CONTINUE_LABEL
    )
    try:
        if action == "choose":
            runner().choose_idea(run_id, str(idea_id))
        else:
            runner().resume_run(run_id, person_picks=action == "person_picks")
    except live.LiveRunsUnavailable as exc:  # refused (e.g. a second click while it runs): not a failure
        st.warning(f"**{what}: not started.** {exc}", icon=":material/block:")
        return
    except Exception as exc:  # noqa: BLE001 - every failure is shown with its reason
        common.failure(what, f"{type(exc).__name__}: {exc}", "Read the reason; the run itself is unchanged.")
        return
    finally:
        state.invalidate(ref)
    if not on_research_page:
        st.switch_page(PAGE_FILES["research"], query_params={state.RUN_PARAM: run_id})


# =========================================================================== continue from the breakpoint
def is_pipeline_stage(ref: data.RunRef, stage: str) -> bool:
    """True when continuing the pipeline would run ``stage`` again (live.pipeline_stages)."""
    try:
        return stage in live.pipeline_stages(ref.store())
    except (OSError, ValueError, ArchiveError):
        return False


def continue_next_step(run_id: str) -> str:
    """The "what to do next" of a failure that the Continue button repeats."""
    return (
        f"Press **{CONTINUE_LABEL}** below (or run `uv run papertrail resume --run-id {run_id}` in a "
        "terminal): the finished steps are reused, and the failed step and the ones after it run again."
    )


def continue_blocker(ref: data.RunRef, live_status: live.LiveStatus) -> str | None:
    """Why the Continue button of this run is off, or None when it works."""
    if ref.read_only:
        return "Example runs in examples/runs/ are read-only: copy the folder into runs/ to continue it."
    if running(ref):
        return "This run is running now; its progress is shown on the Research page."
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
    """The "Continue from the breakpoint" button (``person_picks``: the variant that drops the --auto rule,
    for a run whose rule picked no idea)."""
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
    """Research page, under the header: a run that stopped without a failed stage to show (a failure outside
    the stages, a run the archive calls running that this app does not run, a pause this app does not hold)
    gets the reason and the Continue button. Failed stages have their own boxes and buttons."""
    if ref.read_only or item.failed_stages or running(ref) or item.status is None:
        return
    if item.status == "failed":
        error = _last_error(ref) or "no error event was recorded"
        if NO_IDEA_PICKED in error:  # the --auto rule cannot pick: continuing with it would fail the same way
            common.failure(
                "The choice of idea",
                error,
                "Start a new run with a changed brief (another direction), or press "
                f"**{PERSON_PICKS_LABEL}** below: the run goes on without the --auto rule and pauses for "
                "your choice.",
            )
            continue_button(ref, live_status, key="continue_person_picks", person_picks=True)
            return
        common.failure("The pipeline", error, continue_next_step(ref.run_id))
        continue_button(ref, live_status, key="continue_run")
        return
    if item.status not in ("running", "interrupted") or runner().pending_choice(ref.run_id) is not None:
        return
    if item.status == "running":
        last = _last_event(ref)
        ago = live.duration((datetime.now(UTC) - last.ts).total_seconds()) + " ago" if last else "never"
        text = (
            "**This run is marked as running, but this app is not running it**: the app was restarted while "
            "it ran, or another process runs it (for example `papertrail run` in a terminal). Its last event "
            f"was written {ago}. If nothing else runs it, continue it from the breakpoint."
        )
    else:
        text = (
            "**This run stopped before its end** (it paused for a choice of idea, or it was stopped), and "
            "this app does not hold its paused state (the app was restarted since). Continue it from the "
            "breakpoint: the finished steps are reused, and if it still needs a choice of idea, the "
            "candidates come back with a Choose button."
        )
    st.info(text, icon=":material/pause_circle:")
    continue_button(ref, live_status, key="continue_stopped")


# =========================================================================== following
def follow(job: live.Job, slot: Any) -> None:
    """Write every event of a running action into a status box in ``slot`` as it is archived; the label names
    the current step and the time so far, refreshed every second. Returns when the action stopped."""
    with slot:
        box = st.status(live.progress_label(job, None), expanded=True, state="running")
    latest: list[Event] = []

    def show(event: Event) -> None:
        box.html(common.event_line_html(event))
        if event.data.get("scope") == "node":
            latest[:] = [event]

    def tick(current: live.Job) -> None:
        box.update(label=live.progress_label(current, latest[0] if latest else None))

    runner().follow(job, show, on_tick=tick)
    box.update(label=live.outcome_label(job), state="error" if job.state == "failed" else "complete")


def last_action(job: live.Job) -> None:
    """The box of the latest finished action on the run (collapsed): how it ended and the events it wrote."""
    events = live.job_events(job)
    with st.status(
        f"Last live action in this app. {live.outcome_label(job)}",
        expanded=False,
        state="error" if job.state == "failed" else "complete",
    ):
        st.caption(
            f"{len(events)} events written by this action. Progress, below, lists all events of the run."
        )
        if events:
            st.html("".join(common.event_line_html(event) for event in events))
    if job.state == "completed":
        st.success(
            f"**The run is complete:** final version {job.final_version_id}. Read it with its evidence on "
            "**Draft & Revise**; download it on **Runs & Export**.",
            icon=":material/task_alt:",
        )


def panel(ref: data.RunRef, slot: Any, *, drawn_live: bool) -> None:
    """Called last on the Research page: follow the run's running action into ``slot`` (a container under the
    run header, so that nothing drawn below it goes stale) until it stops, then rerun the page so that every
    section shows the new state; or show the box of its last finished action. ``drawn_live``: the sections
    above were drawn while the action ran (if it has stopped since, the page is drawn again)."""
    job = runner().job(ref.run_id)
    if job is None:
        return
    if not job.running and drawn_live:
        st.rerun()
    if job.running:
        try:
            follow(job, slot)
        except Exception as exc:  # noqa: BLE001 - the run goes on in its thread; a reload follows it again
            with slot:
                common.failure(
                    "Following the live run",
                    f"{type(exc).__name__}: {exc}",
                    "Reload the page: the run goes on in the background and the page follows it again.",
                )
            return
        state.invalidate(ref)
        st.rerun()
    with slot:
        last_action(job)


def notice(ref: data.RunRef | None) -> None:
    """Other pages than Research: say that the run is running here, with a link to its progress."""
    if ref is None:
        return
    job = runner().job(ref.run_id)
    if job is None or not job.running:
        return
    st.info(
        f"**This run is running in this app** ({job.what.lower()}, {live.duration(job.elapsed())} so far). "
        "Its live progress is on the Research page; this page shows the archive as it was when the page was "
        "drawn.",
        icon=":material/sync:",
    )
    st.page_link(PAGE_FILES["research"], label=FOLLOW_LABEL, icon=":material/play_circle:")


__all__ = [
    "CONTINUE_LABEL",
    "FOLLOW_LABEL",
    "PERSON_PICKS_LABEL",
    "REQUEST_KEY",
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
    "status",
    "stopped_run_notice",
]
