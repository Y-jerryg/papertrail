"""The seam between the archive views (build step 12, part A) and live runs (part B).

Part A builds every page from the run archives. Live runs (start a run from the brief form, stream its
progress, answer the pick-idea interrupt, continue a failed or interrupted run from its breakpoint) go through
the LangGraph graph of build step 11 (``papertrail.graph``), which part B wires in here. Until then
:data:`LIVE_RUNS_WIRED` is False: the pages disable their Start, Choose and Continue buttons and say why, and
every function below raises :class:`LiveRunsUnavailable`. Nothing here pretends to run anything.

What part B implements (the pages already call these names):

- :func:`start_run`: create the run (``RunStore``), run the graph with ``stream(..., stream_mode="updates")``
  under thread id = run id and pass every new archived event to ``on_event`` (the page writes it into a status
  container); return the run id. Stops at the pick-idea interrupt unless ``auto`` is set.
- :func:`pending_choice`: for a run waiting at pick_idea (``get_state(...).interrupts``), the ids of the ideas
  that may be chosen; None when the run is not waiting.
- :func:`choose_idea`: resume the graph with the chosen idea id (``Command(resume=...)``) and stream on.
- :func:`resume_run`: continue a failed or interrupted run from its breakpoint (the step 11 ``resume`` path).

The compiled graph and its checkpointer belong in ``st.cache_resource`` (one per app process).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from papertrail.schemas import Brief, Event, RunMode

#: Part B sets this to True once the functions below drive the step 11 graph.
LIVE_RUNS_WIRED = False
NOT_WIRED = (
    "Live runs from the browser are not connected yet: this build shows archived runs only. The pipeline "
    "graph (build step 11) is wired into the pages in step 12 part B. Until then, start runs from the "
    "command line and open them here."
)


class LiveRunsUnavailable(RuntimeError):
    """A live action was asked for, but live runs are not wired into the UI (or cannot run now)."""


@dataclass(frozen=True)
class LiveStatus:
    """Whether the live buttons work, and the reason shown under them when they do not."""

    available: bool
    reason: str


@dataclass(frozen=True)
class StartRequest:
    """What the Start button sends: the checked brief, the run mode and the second-half strategy (O or H)."""

    brief: Brief
    mode: RunMode
    strategy: str
    auto: bool = False


EventSink = Callable[[Event], None]


def live_status(missing_keys: list[str]) -> LiveStatus:
    """Whether live actions are possible now: wired (part B) and every provider key present."""
    if not LIVE_RUNS_WIRED:
        return LiveStatus(False, NOT_WIRED)
    if missing_keys:
        return LiveStatus(
            False,
            f"Live runs need {', '.join(missing_keys)}: add it to .env and restart the app. Archived "
            "runs and replay work without it.",
        )
    return LiveStatus(True, "")


def start_run(request: StartRequest, *, on_event: EventSink) -> str:
    """Start a run of the whole pipeline and stream its events (part B). Returns the run id."""
    raise LiveRunsUnavailable(NOT_WIRED)


def pending_choice(run_id: str) -> list[str] | None:
    """The idea ids a run waiting at pick_idea may continue with; None when it is not waiting (part B)."""
    raise LiveRunsUnavailable(NOT_WIRED)


def choose_idea(run_id: str, idea_id: str, *, on_event: EventSink) -> None:
    """Answer the pick-idea interrupt of a run and stream the rest of the run (part B)."""
    raise LiveRunsUnavailable(NOT_WIRED)


def resume_run(run_id: str, *, on_event: EventSink) -> None:
    """Continue a failed or interrupted run from its breakpoint (part B)."""
    raise LiveRunsUnavailable(NOT_WIRED)


__all__ = [
    "LIVE_RUNS_WIRED",
    "NOT_WIRED",
    "EventSink",
    "LiveRunsUnavailable",
    "LiveStatus",
    "StartRequest",
    "choose_idea",
    "live_status",
    "pending_choice",
    "resume_run",
    "start_run",
]
