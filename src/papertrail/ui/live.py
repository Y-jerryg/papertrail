"""Live runs from the web app (build step 12 part B; SPEC §12): start a run of the pipeline from the brief
form, follow its progress line by line, answer the pick-idea interrupt, and continue a failed or stopped run
from its breakpoint. Nothing here imports Streamlit: the pages reach the app's one :class:`LiveRunner`
through ``papertrail.ui.state.live_runner`` (``st.cache_resource``) and draw what it reports
(:mod:`papertrail.ui.live_view`); the tests build runners with offline dependencies.

How a live run works (D-093):

- **One worker thread per action.** :meth:`LiveRunner.start_run`, :meth:`~LiveRunner.choose_idea` and
  :meth:`~LiveRunner.resume_run` prepare the graph input in the calling (script) thread, then start a daemon
  thread that drives ``graph.stream(..., stream_mode="updates")`` until the graph pauses at pick_idea, ends
  or raises. A page's script run is never the thread that runs the pipeline, so a click, a page switch or a
  browser refresh neither stops nor restarts a run.
- **The archive is the queue.** Every event the node shell and the stages write goes to the run's
  ``events.jsonl`` (appended under the archive lock, from whatever thread a stage uses). :meth:`LiveRunner.
  follow`, called by a page in its own script thread, reads the complete lines added since the action began
  every ``poll_s`` seconds and hands each event to the page's callback, which writes it into an
  ``st.status`` box. So Streamlit is only ever called from script threads, and any number of sessions (two
  tabs, a refreshed page) can follow the same run, each from the first event of the action.
- **One graph and one checkpointer per app process**; the checkpointer thread is the run id
  (:func:`papertrail.graph.thread_config`). A pause at pick_idea is answered on that thread
  (``Command(resume=<idea id>)``). Continuing from a breakpoint is a new attempt, as ``papertrail resume``:
  the thread's checkpoints are dropped first (otherwise the new input would inherit the earlier attempts'
  state values) and :func:`papertrail.graph.continue_pipeline` starts the graph from the archive, where every
  finished stage is reused (nothing is paid twice).
- **One running action per app process.** A second start, choice or continue while one runs is refused with
  the reason: it keeps the spending visible and the ledger simple.
"""

from __future__ import annotations

import itertools
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal

from langgraph.checkpoint.memory import InMemorySaver

from papertrail import config
from papertrail.graph import (
    NODE_STEP,
    STEPS,
    PipelineDeps,
    PipelineSettings,
    answer_command,
    compile_graph,
    continue_pipeline,
    pending_interrupt,
    read_pipeline,
    start_pipeline,
    thread_config,
)
from papertrail.llm import redact
from papertrail.nodes.style_loop import chain_stage
from papertrail.schemas import Brief, Event, RunMode
from papertrail.store import ARCHIVE_LOCK, EVENTS_FILE, ArchiveError, RunStore
from papertrail.ui import wording

#: Part B wired the step 11 graph into the pages (part A shipped this as False, with every action refused).
LIVE_RUNS_WIRED = True
#: Why the --auto rule picks the idea of a run started with "pick the idea automatically" (pipeline.json).
AUTO_REASON = "the 'pick the idea automatically' option of the web app"
#: The ``command`` of the attempts the web app records in pipeline.json.
START_COMMAND = "web app: start"
RESUME_COMMAND = "web app: continue from the breakpoint"
PERSON_PICKS_COMMAND = "web app: continue, a person picks the idea"
#: How often a follower looks for new events, and how often it refreshes the running label (seconds).
POLL_S = 0.25
TICK_S = 1.0
#: The stages of every pipeline run; the tenth is the revision chain of the run's strategy (pipeline_stages).
FIXED_STAGES = ("intake", "scout", "read", "ideate", "pick_idea", "plan", "draft", "verify", "finalize")

JobKind = Literal["start", "choose", "continue"]
JobState = Literal["running", "waiting", "completed", "failed"]
EventSink = Callable[[Event], None]


class LiveRunsUnavailable(RuntimeError):
    """A live action was asked for that cannot run now (the message says why)."""


@dataclass(frozen=True)
class LiveStatus:
    """Whether the live buttons work, and the reason shown under them when they do not."""

    available: bool
    reason: str


@dataclass(frozen=True)
class StartRequest:
    """What the Start button sends: the checked brief, the run mode, the second-half strategy (O or H) and
    whether the --auto rule picks the idea (otherwise the run pauses for a person)."""

    brief: Brief
    mode: RunMode
    strategy: str
    auto: bool = False


# =========================================================================== jobs
@dataclass
class Job:
    """One live action on a run (start, choice, continue) and its worker thread.

    The worker fills the outcome fields (``state`` onwards) and then sets ``done``; readers look at them only
    once ``done`` is set (:attr:`running` is False). ``events_from``/``events_to`` are byte offsets in the
    run's ``events.jsonl``: the events this action wrote."""

    number: int
    run_id: str
    kind: JobKind
    what: str  # "Start drafting", "Use idea 2", "Resume this paper" (papertrail.ui.wording)
    events_path: Path
    events_from: int
    started: float  # time.monotonic()
    state: JobState = "running"
    error: str | None = None
    options: tuple[str, ...] = ()
    final_version_id: str | None = None
    stop_reason: str | None = None
    events_to: int | None = None
    seconds: float | None = None
    done: threading.Event = field(default_factory=threading.Event, repr=False)
    thread: threading.Thread | None = field(default=None, repr=False)

    @property
    def running(self) -> bool:
        return not self.done.is_set()

    def elapsed(self) -> float:
        return self.seconds if self.seconds is not None else time.monotonic() - self.started


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0


class EventTail:
    """The complete lines a run's ``events.jsonl`` gained since a byte offset. Writers append whole lines
    under the archive lock; a line that is still being written stays for the next read. A line that is not an
    event raises :class:`~papertrail.store.ArchiveError` (it is never skipped)."""

    def __init__(self, path: Path, offset: int = 0) -> None:
        self.path = path
        self.offset = offset

    def read(self, until: int | None = None) -> list[Event]:
        try:
            with self.path.open("rb") as fh:
                fh.seek(self.offset)
                chunk = fh.read() if until is None else fh.read(max(0, until - self.offset))
        except FileNotFoundError:
            return []
        end = chunk.rfind(b"\n")
        if end < 0:
            return []
        first = self.offset
        self.offset += end + 1
        events: list[Event] = []
        for raw in chunk[: end + 1].split(b"\n"):
            text = raw.decode("utf-8").lstrip("﻿").strip()
            if not text:
                continue
            try:
                events.append(Event.model_validate_json(text))
            except ValueError as exc:  # pydantic.ValidationError
                raise ArchiveError(f"{self.path}: a line after byte {first} is not an event: {exc}") from exc
        return events


def job_events(job: Job) -> list[Event]:
    """The events an action wrote so far (all of them once it stopped)."""
    return EventTail(job.events_path, job.events_from).read(until=job.events_to)


# =========================================================================== texts
def duration(seconds: float) -> str:
    return wording.duration(seconds)


#: The last words of the reason shown when a second paper is asked for while one is being written.
ONE_AT_A_TIME = "One paper at a time: wait until it pauses for your choice or ends."


def busy_reason(job: Job) -> str:
    return (
        f"Another paper is being written in this app right now ({job.what.lower()}, "
        f"{duration(job.elapsed())} so far; paper {job.run_id}). {ONE_AT_A_TIME}"
    )


def progress_label(job: Job, last: Event | None) -> str:
    """The label of a running action's status box: what the paper is doing (the stage the latest node-shell
    event names, in words), which of the pipeline's steps that is, and the time since the action began (it
    changes every second, so the page never looks frozen)."""
    elapsed = duration(job.elapsed())
    if last is None:
        return f"{job.what}: starting · {elapsed}"
    step = last.data.get("step", NODE_STEP.get(last.node, "?"))
    name = wording.stage_name(str(last.data.get("stage") or last.node))
    if last.type == "start":
        return f"{name} · step {step} of {STEPS} · {elapsed} so far"
    return f"{name}: done · step {step} of {STEPS} · {elapsed} so far"


def outcome_label(job: Job) -> str:
    """How an action ended, in one line."""
    took = duration(job.elapsed())
    if job.state == "waiting":
        return f"{job.what}: paused after {took}. {wording.WAITING_FOR_IDEA}."
    if job.state == "completed":
        final = wording.version_label(job.final_version_id or "", final=True) or "no version"
        return f"{job.what}: finished in {took}. Final version: {final}. {wording.stop_text(job.stop_reason)}"
    if job.state == "failed":
        reason = " ".join((job.error or "no reason was recorded").split())
        if len(reason) > 220:
            reason = reason[:217] + "..."
        return f"{job.what}: stopped after {took}: {reason}"
    return progress_label(job, None)


def live_status(missing_keys: list[str], busy: Job | None = None) -> LiveStatus:
    """Whether live actions are possible now: every provider key present and no other action running."""
    if not LIVE_RUNS_WIRED:  # pragma: no cover - part A's state, kept for readers of the history
        return LiveStatus(False, "Starting a paper is not connected in this build.")
    if missing_keys:
        return LiveStatus(
            False,
            f"Starting a paper needs {', '.join(missing_keys)}: add it to .env and restart the app. Stored "
            "papers and replay work without it.",
        )
    if busy is not None:
        return LiveStatus(False, busy_reason(busy))
    return LiveStatus(True, "")


def pipeline_stages(store: RunStore) -> set[str]:
    """The stages a continued pipeline goes through for this run: the nine fixed ones and the revision chain
    of the run's strategy (``pipeline.json``; a run made step by step continues with the configured
    strategy, as ``papertrail resume`` does). A failure of any other stage (a trial chain, a control arm, a
    hand edit) is not something "Continue from the breakpoint" would repeat."""
    settings = read_pipeline(store).get("settings") or {}
    strategy = settings.get("strategy")
    if not strategy:
        try:
            strategy = config.style_strategy()
        except ValueError:
            strategy = config.DEFAULT_STYLE_STRATEGY
    return {*FIXED_STAGES, chain_stage(str(strategy))}


# =========================================================================== the runner
class LiveRunner:
    """The app's live runs: the compiled graph with its checkpointer, and one :class:`Job` per run (the
    latest action). Thread-safe; see the module docstring for the design.

    ``deps_factory`` builds the pipeline's dependencies when the first action needs them (the default: the
    real gateway and literature clients, as ``papertrail run``); tests pass offline ones."""

    def __init__(self, deps_factory: Callable[[], PipelineDeps] = PipelineDeps) -> None:
        self._deps_factory = deps_factory
        self._deps: PipelineDeps | None = None
        self._saver: InMemorySaver | None = None
        self._graph: Any = None
        self._lock = threading.RLock()
        self._jobs: dict[str, Job] = {}
        self._numbers = itertools.count(1)

    # ------------------------------------------------------------- graph
    @property
    def deps(self) -> PipelineDeps:
        with self._lock:
            if self._deps is None:
                self._deps = self._deps_factory()
            return self._deps

    @property
    def graph(self) -> Any:
        return self.compiled()

    def compiled(self) -> Any:
        """The compiled graph (built on first use, with its own ``InMemorySaver``)."""
        with self._lock:
            if self._graph is None:
                self._saver = InMemorySaver()
                self._graph = compile_graph(self.deps, checkpointer=self._saver)
            return self._graph

    # ------------------------------------------------------------- state
    def job(self, run_id: str) -> Job | None:
        """The latest action on ``run_id`` in this app (running or finished), or None."""
        with self._lock:
            return self._jobs.get(run_id)

    def running_job(self) -> Job | None:
        with self._lock:
            return next((job for job in self._jobs.values() if job.running), None)

    def pending_choice(self, run_id: str) -> list[str] | None:
        """The idea ids a run paused at pick_idea in this app may continue with; None when it does not wait
        here (never started here, running, finished, or the app was restarted since it paused)."""
        with self._lock:
            job = self._jobs.get(run_id)
            if job is None or job.running or self._graph is None:
                return None
            payload = pending_interrupt(self._graph, thread_config(run_id))
        if payload is None:
            return None
        return [str(option) for option in payload.get("options", [])]

    def _refuse_if_busy(self) -> None:
        busy = self.running_job()
        if busy is not None:
            raise LiveRunsUnavailable(busy_reason(busy))

    # ------------------------------------------------------------- actions
    def start_run(self, request: StartRequest) -> Job:
        """Create a new run of ``request.brief`` and start the pipeline on it (returns at once)."""
        settings = PipelineSettings(
            mode=request.mode,
            strategy=request.strategy,
            auto=request.auto,
            auto_reason=AUTO_REASON if request.auto else None,
        )
        with self._lock:
            self._refuse_if_busy()
            self.compiled()  # before the run exists: a setup that cannot compile creates no run
            store, state = start_pipeline(
                request.brief, settings, runs_dir=self.deps.runs_dir, command=START_COMMAND
            )
            return self._launch(store, "start", wording.START_LABEL, dict(state), events_from=0)

    def choose_idea(self, run_id: str, idea_id: str) -> Job:
        """Answer the pick-idea pause of ``run_id`` with ``idea_id``; the run goes on (returns at once)."""
        with self._lock:
            self._refuse_if_busy()
            options = self.pending_choice(run_id)
            if options is None:
                raise LiveRunsUnavailable(
                    f"Paper {run_id} is not waiting for a choice in this app (the app may have been "
                    f"restarted since it paused): press “{wording.RESUME_LABEL}” to bring the question back."
                )
            if idea_id not in options:
                raise LiveRunsUnavailable(f"{idea_id} is not one of the candidates ({', '.join(options)}).")
            store = RunStore.open(run_id, runs_dir=self.deps.runs_dir)
            events_from = _size(store.path(EVENTS_FILE))
            what = f"Use {wording.idea_name(idea_id).lower()}"
            return self._launch(store, "choose", what, answer_command(idea_id), events_from)

    def resume_run(self, run_id: str, *, person_picks: bool = False) -> Job:
        """Continue ``run_id`` from its breakpoint as a new attempt with the settings in ``pipeline.json``
        (returns at once): every finished stage is reused, the failed or missing ones run. ``person_picks``:
        the same settings without the --auto rule, so the run pauses for a person's choice of idea (after the
        rule picked none: D-094)."""
        with self._lock:
            self._refuse_if_busy()
            self.compiled()  # creates the checkpointer
            assert self._saver is not None
            runs_dir = self.deps.runs_dir
            store = RunStore.open(run_id, runs_dir=runs_dir)
            events_from = _size(store.path(EVENTS_FILE))
            settings = None
            if person_picks:
                recorded = read_pipeline(store).get("settings")
                if not recorded:
                    raise LiveRunsUnavailable(f"run {run_id} has no pipeline settings to continue with")
                settings = replace(PipelineSettings.from_dict(recorded), auto=False, auto_reason=None)
            # The new attempt starts from the archive with a clean graph state, like `papertrail resume` in a
            # new process: a new input on the same thread would keep the earlier attempts' state values
            # (merged node records, ids of results), D-093.
            self._saver.delete_thread(run_id)
            command = PERSON_PICKS_COMMAND if person_picks else RESUME_COMMAND
            store, state = continue_pipeline(run_id, settings, runs_dir=runs_dir, command=command)
            what = wording.RESUME_PICK_LABEL if person_picks else wording.RESUME_LABEL
            return self._launch(store, "continue", what, dict(state), events_from)

    def _launch(self, store: RunStore, kind: JobKind, what: str, graph_input: Any, events_from: int) -> Job:
        job = Job(
            number=next(self._numbers),
            run_id=store.run_id,
            kind=kind,
            what=what,
            events_path=store.path(EVENTS_FILE),
            events_from=events_from,
            started=time.monotonic(),
        )
        thread = threading.Thread(
            target=self._work, args=(job, graph_input), name=f"papertrail-live-{job.number}", daemon=True
        )
        job.thread = thread
        self._jobs[store.run_id] = job
        thread.start()
        return job

    def _work(self, job: Job, graph_input: Any) -> None:
        """The worker thread: drive the graph until it pauses, ends or raises; record the outcome."""
        run_config = thread_config(job.run_id)
        outcome: dict[str, Any] = {
            "state": "failed",
            "error": "the worker stopped before it recorded a result",
        }
        try:
            for _update in self.graph.stream(graph_input, run_config, stream_mode="updates"):
                pass  # every node writes its events and results into the archive; followers read them there
            payload = pending_interrupt(self.graph, run_config)
            if payload is not None:
                outcome = {"state": "waiting", "options": tuple(str(o) for o in payload.get("options", []))}
            else:
                values = self.graph.get_state(run_config).values
                status = RunStore.open(job.run_id, runs_dir=self.deps.runs_dir).read_manifest().status
                if status == "completed":
                    outcome = {
                        "state": "completed",
                        "final_version_id": values.get("final_version_id"),
                        "stop_reason": values.get("stop_reason"),
                    }
                else:
                    outcome = {
                        "state": "failed",
                        "error": f"the graph stopped before the end, and the run's status is {status}",
                    }
        except Exception as exc:  # noqa: BLE001 - shown on the page; the node shell wrote the error event
            outcome = {"state": "failed", "error": redact(f"{type(exc).__name__}: {exc}")}
        finally:
            self._finish(job, **outcome)

    def _finish(
        self,
        job: Job,
        *,
        state: JobState,
        error: str | None = None,
        options: tuple[str, ...] = (),
        final_version_id: str | None = None,
        stop_reason: str | None = None,
    ) -> None:
        with ARCHIVE_LOCK:  # no append is half written while the end offset is taken
            job.events_to = _size(job.events_path)
        job.state = state
        job.error = error
        job.options = options
        job.final_version_id = final_version_id
        job.stop_reason = stop_reason
        job.seconds = time.monotonic() - job.started
        job.done.set()

    # ------------------------------------------------------------- following
    def follow(
        self,
        job: Job,
        on_event: EventSink,
        *,
        on_tick: Callable[[Job], None] | None = None,
        poll_s: float = POLL_S,
        tick_s: float = TICK_S,
    ) -> Job:
        """Hand every event ``job`` writes to ``on_event``, in order, from its first, in the calling thread;
        call ``on_tick`` about every ``tick_s`` seconds while it runs; return once the action stopped and its
        last event was handed on. Exceptions of the callbacks (Streamlit's rerun and stop signals too) pass
        through: following stops, the action goes on."""
        tail = EventTail(job.events_path, job.events_from)
        last_tick = time.monotonic()
        while True:
            finished = job.done.is_set()  # before reading: every event written before the end is then read
            for event in tail.read(until=job.events_to if finished else None):
                on_event(event)
            if finished:
                return job
            if job.thread is not None and not job.thread.is_alive() and not job.done.is_set():
                self._finish(job, state="failed", error="the worker thread ended without recording a result")
                continue
            now = time.monotonic()
            if on_tick is not None and now - last_tick >= tick_s:
                on_tick(job)
                last_tick = now
            job.done.wait(poll_s)

    def wait(self, run_id: str, timeout: float) -> Job:
        """Block until the latest action on ``run_id`` stopped (tests; at most ``timeout`` seconds)."""
        job = self.job(run_id)
        if job is None:
            raise LiveRunsUnavailable(f"no live action on run {run_id} in this app")
        if not job.done.wait(timeout):
            raise TimeoutError(f"the live action on run {run_id} is still running after {timeout} s")
        return job

    def join_all(self, timeout: float) -> list[str]:
        """Wait for every worker thread (tests); returns the run ids whose worker is still alive after it."""
        with self._lock:
            jobs = list(self._jobs.values())
        deadline = time.monotonic() + timeout
        for job in jobs:
            if job.thread is not None:
                job.thread.join(max(0.0, deadline - time.monotonic()))
        return [job.run_id for job in jobs if job.thread is not None and job.thread.is_alive()]


__all__ = [
    "AUTO_REASON",
    "FIXED_STAGES",
    "LIVE_RUNS_WIRED",
    "ONE_AT_A_TIME",
    "POLL_S",
    "RESUME_COMMAND",
    "START_COMMAND",
    "TICK_S",
    "EventSink",
    "EventTail",
    "Job",
    "LiveRunner",
    "LiveRunsUnavailable",
    "LiveStatus",
    "PERSON_PICKS_COMMAND",
    "StartRequest",
    "busy_reason",
    "duration",
    "job_events",
    "live_status",
    "outcome_label",
    "pipeline_stages",
    "progress_label",
]
