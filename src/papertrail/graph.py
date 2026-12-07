"""The PaperTrail pipeline as a LangGraph state graph (SPEC §2; build step 11).

``START -> intake -> scout -> read -> ideate -> pick_idea -> plan -> draft -> verify -> style_loop_O |
style_loop_H -> finalize -> END``: the order is the graph's edges; after ``verify`` a conditional edge sends
the run to the revision loop of its strategy (O: targeted edits, H: humanizer rewrite agent; G is a control
arm, not a pipeline strategy). Every node is a thin shell around the stage function of an earlier build step;
no business logic lives here.

The node shell (:func:`_node`), the same for every node (D-078):

1. a ``start`` event (one English sentence: which step and what it does);
2. the stage function, which checks its own archived outputs (same input hash and unchanged files: reused),
   runs, writes its files atomically and updates the manifest; the shell learns "reused" from the manifest
   (the stage record did not change);
3. an ``end`` event with the duration, the cost, the model calls and cache hits, or "reused";
4. on an exception: an ``error`` event that names the step, the reason and the resume command, the run
   marked ``failed`` in ``manifest.json`` and ``pipeline.json``, and the exception raised again (the archive
   keeps every finished step; the checkpointer keeps the state before the failed node);
5. ``pick_idea`` pauses with ``interrupt()`` unless ``auto`` is set. LangGraph runs that node again from its
   start when it resumes, so the shell writes nothing before the pause except the ``interrupt`` event and does
   not repeat the ``start`` event after it.

Two memories: the checkpointer (``InMemorySaver``, ``thread_id = run_id``) for pausing and resuming within one
process, and the run folder for everything else. A new process resumes from the archive: the stages find
their outputs and are reused, nothing is paid twice (:func:`continue_pipeline`).

``pipeline.json`` (graph bookkeeping, overwritten freely, never a stage output): the run's settings (mode,
strategy, chain, auto, max_rounds) and one record per attempt (``run`` or ``resume`` invocation) with its
status and per-node durations and costs (D-079).

Typical use (the CLI and the UI do this)::

    deps = PipelineDeps()                                 # the real gateway and literature clients
    graph = compile_graph(deps)
    store, state = start_pipeline(brief, PipelineSettings(mode="quick", strategy="O", auto=False))
    config = thread_config(store.run_id)
    for update in graph.stream(state, config, stream_mode="updates"):
        ...                                               # {"scout": {...}} per finished node
    payload = pending_interrupt(graph, config)            # the candidates when pick_idea waits
    graph.stream(Command(resume="I2"), config, stream_mode="updates")   # the person's answer
    graph.stream(None, config, stream_mode="updates")     # after an error in the same process
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Annotated, Any, Literal, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.errors import GraphInterrupt
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from papertrail import config
from papertrail.llm import LLMGateway
from papertrail.nodes import run_data
from papertrail.nodes.draft import DraftOptions, run_draft
from papertrail.nodes.finalize import FINAL_FILE, FINAL_NUMBERED_FILE, REPORT_FILE, run_finalize
from papertrail.nodes.ideate import IdeateOptions, run_ideate
from papertrail.nodes.intake import run_intake
from papertrail.nodes.pick_idea import auto_decider, interrupt_decider, run_pick_idea
from papertrail.nodes.plan import PlanOptions, run_plan
from papertrail.nodes.read import ReadOptions, run_read
from papertrail.nodes.scout import (
    ScoutOptions,
    SessionFactory,
    default_session_factory,
    run_scout,
    session_factory_after_outage,
)
from papertrail.nodes.style_loop import RevisionOptions, chain_stage, run_revision_chain
from papertrail.nodes.verify import VerifyOptions, run_verify
from papertrail.schemas import Brief, CallRecord, Event, utc_now
from papertrail.store import ARCHIVE_LOCK, CALLS_FILE, ArchiveError, RunStore, to_plain
from papertrail.text import word_count

PIPELINE_FILE = "pipeline.json"
#: Node name of the events that concern the whole pipeline (start, resume, completion).
PIPELINE_NODE = "pipeline"
ARCHITECTURE_FILE = config.REPO_ROOT / "docs" / "architecture.mmd"

#: Every node with what it does (event texts and the boxes of docs/architecture.mmd).
NODE_DESCRIPTIONS: dict[str, str] = {
    "intake": "check the brief and open the run archive",
    "scout": "search Semantic Scholar and arXiv and select the papers",
    "read": "extract verbatim evidence quotes from each paper's abstract",
    "ideate": "propose ideas from the evidence and check each one's novelty",
    "pick_idea": "a person picks one idea, or the --auto rule does",
    "plan": "plan the paper: terms, claims with their evidence, word budgets",
    "draft": "write the six sections from the plan and its evidence",
    "verify": "check citations, audit support, repair once, freeze v0",
    "style_loop_O": "strategy O: lint, targeted edits, guards and audit, repeat",
    "style_loop_H": "strategy H: humanizer rewrite agent per section, guards and audits",
    "style_loop_R": "strategy R: rewrite each paragraph from claim cards, guards, ranking and audit",
    "finalize": "number citations, build references, write final.md and report.json",
}
#: The step number of every node; a run takes one of the two revision loops, so it has STEPS steps.
NODE_STEP: dict[str, int] = {
    "intake": 1,
    "scout": 2,
    "read": 3,
    "ideate": 4,
    "pick_idea": 5,
    "plan": 6,
    "draft": 7,
    "verify": 8,
    "style_loop_O": 9,
    "style_loop_H": 9,
    "style_loop_R": 9,
    "finalize": 10,
}
STEPS = 10
STYLE_LOOP_NODES = {"O": "style_loop_O", "H": "style_loop_H", "R": "style_loop_R"}


class PipelineError(RuntimeError):
    """The pipeline cannot start or continue as asked (the message says why)."""


# =========================================================================== settings and dependencies
@dataclass(frozen=True)
class PipelineSettings:
    """What a pipeline run does, kept in ``pipeline.json``. ``max_rounds`` None: the mode's default
    (:func:`papertrail.config.pipeline_revision_rounds`); ``auto``: the --auto rule picks the idea instead of
    a person (``auto_reason`` says why, e.g. "--auto" or "standard input is not an interactive terminal")."""

    mode: str = "quick"
    strategy: str = config.DEFAULT_STYLE_STRATEGY
    auto: bool = False
    max_rounds: int | None = None
    auto_reason: str | None = None

    def __post_init__(self) -> None:
        if self.mode not in config.MODE_PARAMS:
            raise PipelineError(f"unknown mode {self.mode!r}; expected one of {sorted(config.MODE_PARAMS)}")
        if self.strategy not in config.STYLE_STRATEGIES:
            strategies = " or ".join(config.STYLE_STRATEGIES)
            raise PipelineError(
                f"unknown strategy {self.strategy!r}; the pipeline runs {strategies} "
                "(G is a control arm: use `papertrail revise --strategy G`)"
            )
        if self.max_rounds is not None:
            limit = config.HUMANIZER_MAX_ROUNDS if self.strategy == "H" else config.REVISION_MAX_ROUNDS_LIMIT
            if not 1 <= self.max_rounds <= limit:
                raise PipelineError(
                    f"--max-rounds must be between 1 and {limit} for strategy {self.strategy}, "
                    f"got {self.max_rounds}"
                )

    @property
    def chain(self) -> str:
        """The revision chain of the run: the strategy letter (``chains/O/``, ``chains/H/``)."""
        return self.strategy

    @property
    def rounds(self) -> int:
        if self.max_rounds is not None:
            return self.max_rounds
        return config.pipeline_revision_rounds(self.mode, self.strategy)

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "chain": self.chain, "rounds": self.rounds}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> PipelineSettings:
        return cls(
            mode=str(data["mode"]),
            strategy=str(data["strategy"]),
            auto=bool(data.get("auto", False)),
            max_rounds=data.get("max_rounds"),
            auto_reason=data.get("auto_reason"),
        )


@dataclass
class PipelineDeps:
    """What the nodes need besides the state: the LLM gateway, where runs live, and the stage options. The
    defaults are the real services; tests pass FakeLLM-backed gateways, offline literature sessions and
    scripted chat models. ``on_event`` is called with every event the node shell writes (the CLI prints
    them)."""

    gateway: LLMGateway = field(default_factory=LLMGateway)
    runs_dir: Path | None = None
    scout: Literal["agent", "scripted"] = "agent"
    session_factory: SessionFactory | None = None
    scout_chat_model: Any = None
    read_options: ReadOptions | None = None
    ideate_options: IdeateOptions | None = None
    plan_options: PlanOptions | None = None
    draft_options: DraftOptions | None = None
    verify_options: VerifyOptions | None = None
    revision_options: RevisionOptions | None = None
    on_event: Callable[[Event], None] | None = None


# =========================================================================== state
def _merge(left: dict[str, Any] | None, right: dict[str, Any] | None) -> dict[str, Any]:
    return {**(left or {}), **(right or {})}


class PipelineState(TypedDict, total=False):
    """The graph state: JSON values only; the run folder holds the objects, the state holds references.

    ``nodes`` collects one record per finished node of this invocation (status ran/reused, duration, cost,
    model calls, cache hits); ``errors`` lists the failed attempts of this run that are in ``pipeline.json``
    (a resumed run carries them into ``report.json``); ``s2_unavailable`` is the run-level memo of a Semantic
    Scholar outage seen by the scout (D-080)."""

    run_id: str
    attempt: int
    mode: str
    strategy: str
    chain: str
    auto: bool
    max_rounds: int
    brief: dict[str, Any]
    sources: list[str]
    evidence_items: int
    s2_unavailable: str | None
    ideas: list[str]
    idea_id: str
    plan_title: str
    draft_words: int
    v0_words: int
    current_version_id: str
    rounds: int
    stop_reason: str
    final_version_id: str
    final_path: str
    final_numbered_path: str
    report_path: str
    nodes: Annotated[dict[str, dict[str, Any]], _merge]
    errors: list[dict[str, Any]]


def thread_config(run_id: str) -> dict[str, Any]:
    """The LangGraph config of a run: the checkpointer thread is the run id."""
    return {"configurable": {"thread_id": run_id}}


# =========================================================================== pipeline.json
def read_pipeline(store: RunStore) -> dict[str, Any]:
    """``pipeline.json`` of the run, or an empty record when the run was made step by step (no pipeline)."""
    if not store.exists(PIPELINE_FILE):
        return {"run_id": store.run_id, "settings": None, "attempts": []}
    data = store.read_json(PIPELINE_FILE)
    if not isinstance(data, dict) or not isinstance(data.get("attempts"), list):
        raise ArchiveError(f"{PIPELINE_FILE} of run {store.run_id} is not a pipeline record")
    return data


def _write_pipeline(store: RunStore, data: dict[str, Any]) -> None:
    data["updated_at"] = utc_now()
    store.write_json(PIPELINE_FILE, to_plain(data))


def _update_attempt(
    store: RunStore,
    attempt: int,
    *,
    node: str | None = None,
    record: dict[str, Any] | None = None,
    failure: dict[str, Any] | None = None,
    **changes: Any,
) -> None:
    """Change fields of one attempt in ``pipeline.json``; ``node``/``record`` add a node record, ``failure``
    appends to the attempt's failures."""
    with ARCHIVE_LOCK:
        data = read_pipeline(store)
        for item in data["attempts"]:
            if item.get("attempt") == attempt:
                item.update(changes)
                if node is not None and record is not None:
                    item.setdefault("nodes", {})[node] = record
                if failure is not None:
                    item.setdefault("failures", []).append(failure)
                break
        _write_pipeline(store, data)


def _mark_running(store: RunStore, attempt: int) -> None:
    """A node starts: the attempt and the run are running again (after a pause or an error in this
    process)."""
    with ARCHIVE_LOCK:
        data = read_pipeline(store)
        current = next((item for item in data["attempts"] if item.get("attempt") == attempt), None)
        if current is not None and current.get("status") != "running":
            current["status"] = "running"
            current["ended_at"] = None
            _write_pipeline(store, data)
        if store.read_manifest().status != "running":
            store.update_manifest(status="running")


def failed_attempts(data: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Every failure recorded in ``pipeline.json``: attempt, node, error, when (``PipelineState.errors`` and
    ``report.json``)."""
    return [
        {"attempt": item.get("attempt"), **failure}
        for item in data.get("attempts", [])
        for failure in item.get("failures", [])
    ]


def _new_attempt(
    store: RunStore, settings: PipelineSettings, command: str
) -> tuple[int, list[dict[str, Any]]]:
    """Record a new attempt in ``pipeline.json`` (earlier attempts that never recorded an end are marked
    ``stopped``: their process was killed or crashed); returns its number and the earlier failures."""
    with ARCHIVE_LOCK:
        data = read_pipeline(store)
        for item in data["attempts"]:
            if item.get("status") in ("running", "waiting"):
                item["status"] = "stopped"
                item["note"] = "the process ended before it recorded an end (killed, crashed or left waiting)"
        number = len(data["attempts"]) + 1
        data["run_id"] = store.run_id
        data["settings"] = settings.to_dict()
        data["attempts"].append(
            {
                "attempt": number,
                "command": command,
                "started_at": utc_now(),
                "ended_at": None,
                "status": "running",
                "settings": settings.to_dict(),
                "failures": [],
                "nodes": {},
            }
        )
        _write_pipeline(store, data)
        return number, failed_attempts(data)


def _initial_state(store: RunStore, settings: PipelineSettings, attempt: int, errors: list[dict[str, Any]]):
    return PipelineState(
        run_id=store.run_id,
        attempt=attempt,
        mode=settings.mode,
        strategy=settings.strategy,
        chain=settings.chain,
        auto=settings.auto,
        max_rounds=settings.rounds,
        nodes={},
        errors=errors,
    )


def _settings_text(settings: PipelineSettings) -> str:
    rounds = f"at most {settings.rounds} revision round(s)"
    pick = (
        f"the idea is picked by the --auto rule ({settings.auto_reason or '--auto'})"
        if settings.auto
        else "a person picks the idea"
    )
    return f"mode {settings.mode}, strategy {settings.strategy}, {rounds}; {pick}"


def start_pipeline(
    brief: Brief, settings: PipelineSettings, *, runs_dir: Path | None = None, command: str = "run"
) -> tuple[RunStore, PipelineState]:
    """Create a new run for ``brief`` (``manifest.json``, ``brief.json``; the intake node checks them), record
    the settings and the first attempt in ``pipeline.json`` and return the store with the graph's input."""
    store = RunStore.create(brief, mode=settings.mode, runs_dir=runs_dir)  # type: ignore[arg-type]
    attempt, errors = _new_attempt(store, settings, command)
    store.update_manifest(status="running")
    store.log_event(
        PIPELINE_NODE,
        "start",
        f"Pipeline started for run {store.run_id} ({_settings_text(settings)}): {STEPS} steps from the "
        "brief to final.md.",
        {"attempt": attempt, "settings": settings.to_dict(), "command": command},
    )
    return store, _initial_state(store, settings, attempt, errors)


def continue_pipeline(
    run_id: str,
    settings: PipelineSettings | None = None,
    *,
    runs_dir: Path | None = None,
    command: str = "resume",
) -> tuple[RunStore, PipelineState]:
    """Open an existing run for a new attempt (a new process: the checkpointer is empty, the archive is not).
    ``settings`` None: those in ``pipeline.json`` (or, for a run made step by step, the defaults of its mode).
    The mode always comes from the manifest. Every finished stage is reused by its node."""
    store = RunStore.open(run_id, runs_dir=runs_dir)
    manifest = store.read_manifest()
    if settings is None:
        recorded = read_pipeline(store).get("settings")
        settings = (
            PipelineSettings.from_dict(recorded)
            if recorded
            else PipelineSettings(mode=manifest.mode, strategy=config.style_strategy())
        )
    if settings.mode != manifest.mode:
        raise PipelineError(
            f"run {run_id} was created in mode {manifest.mode}; it cannot continue in mode {settings.mode}"
        )
    attempt, errors = _new_attempt(store, settings, command)
    store.update_manifest(status="running")
    done = [name for name, record in manifest.stage_status.items() if record.status == "done"]
    store.log_event(
        PIPELINE_NODE,
        "start",
        f"Pipeline resumed for run {run_id} as attempt {attempt} ({_settings_text(settings)}): "
        f"{len(done)} finished stage(s) in the archive are reused, the rest runs now.",
        {"attempt": attempt, "settings": settings.to_dict(), "command": command, "done": done},
    )
    return store, _initial_state(store, settings, attempt, errors)


# =========================================================================== the node shell
def _stage_finished_at(store: RunStore, stage: str) -> datetime | None:
    record = store.read_manifest().stage_status.get(stage)
    return record.finished_at if record is not None and record.status == "done" else None


def _calls(store: RunStore) -> list[CallRecord]:
    return store.read_jsonl(CALLS_FILE, CallRecord, missing_ok=True)


def _clip(text: str, limit: int = 900) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def resume_hint(run_id: str) -> str:
    return f"uv run papertrail resume --run-id {run_id}"


Body = Callable[[PipelineDeps, RunStore, PipelineState], dict[str, Any]]


def _node(deps: PipelineDeps, name: str, body: Body, stage_of: Callable[[PipelineState], str]):
    """The uniform shell of one node (module docstring)."""
    step = NODE_STEP[name]

    def emit(store: RunStore, event_type: str, message: str, data: dict[str, Any]) -> None:
        event = store.log_event(name, event_type, message, {"scope": "node", "step": step, **data})  # type: ignore[arg-type]
        if deps.on_event is not None:
            deps.on_event(event)

    def resumed_after_pause(store: RunStore, attempt: int) -> bool:
        """True when this node paused at interrupt() in this attempt and runs again for the answer."""
        mine = [e for e in store.read_events() if e.node == name and e.data.get("scope") == "node"]
        return bool(mine) and mine[-1].type == "interrupt" and mine[-1].data.get("attempt") == attempt

    def node(state: PipelineState) -> dict[str, Any]:
        store = RunStore.open(state["run_id"], runs_dir=deps.runs_dir)
        attempt = int(state.get("attempt", 0))
        stage = stage_of(state)
        if not resumed_after_pause(store, attempt):
            emit(
                store,
                "start",
                f"Step {step} of {STEPS} ({name}): {NODE_DESCRIPTIONS[name]}.",
                {"attempt": attempt, "stage": stage},
            )
        _mark_running(store, attempt)
        finished_before = _stage_finished_at(store, stage)
        calls_before = len(_calls(store))
        started_at = utc_now()
        started = time.monotonic()
        try:
            update = body(deps, store, state)
        except GraphInterrupt as exc:
            interrupts = exc.args[0] if exc.args else ()
            payload = interrupts[0].value if interrupts else {}
            options = list(payload.get("options", [])) if isinstance(payload, dict) else []
            auto_pick = (payload.get("auto_pick") or {}).get("idea_id") if isinstance(payload, dict) else None
            emit(
                store,
                "interrupt",
                f"Waiting for a person to pick one of {len(options)} idea(s) ({', '.join(options)}); the "
                f"--auto rule would pick {auto_pick or 'none of them'}. The run continues with the answer "
                f"(terminal, UI, or `{resume_hint(store.run_id)}`).",
                {"attempt": attempt, "options": options, "auto_pick": auto_pick},
            )
            store.update_manifest(status="interrupted")
            _update_attempt(store, attempt, status="waiting")
            raise
        except BaseException as exc:
            elapsed = time.monotonic() - started
            stopped = isinstance(exc, KeyboardInterrupt)
            why = "stopped by the user (Ctrl+C)" if stopped else f"{type(exc).__name__}: {exc}"
            emit(
                store,
                "error",
                _clip(
                    f"Step {step} ({name}) {'was stopped' if stopped else 'failed'} after {elapsed:.1f} s: "
                    f"{why}. Finished steps stay in the archive and successful model calls are cached; "
                    f"resume with `{resume_hint(store.run_id)}`.",
                    1800,
                ),
                {
                    "attempt": attempt,
                    "stage": stage,
                    "error": _clip(why, 1000),
                    "duration_s": round(elapsed, 3),
                },
            )
            store.update_manifest(status="interrupted" if stopped else "failed")
            _update_attempt(
                store,
                attempt,
                status="stopped" if stopped else "failed",
                ended_at=utc_now(),
                failure={"node": name, "error": _clip(why, 1000), "at": utc_now()},
            )
            raise
        elapsed = time.monotonic() - started
        new_calls = _calls(store)[calls_before:]
        reused = finished_before is not None and _stage_finished_at(store, stage) == finished_before
        record = {
            "stage": stage,
            "step": step,
            "status": "reused" if reused else "ran",
            "duration_s": round(elapsed, 3),
            "cost_usd": round(sum(call.cost_usd for call in new_calls), 6),
            "model_calls": len(new_calls),
            "cache_hits": sum(call.cache_hit for call in new_calls),
            "started_at": started_at.isoformat().replace("+00:00", "Z"),
        }
        if reused:
            message = (
                f"Step {step} ({name}) reused its archived results (same inputs, files unchanged): nothing "
                f"was run again ({elapsed:.1f} s)."
            )
        elif record["model_calls"]:
            message = (
                f"Step {step} ({name}) finished in {elapsed:.1f} s: ${record['cost_usd']:.4f} for "
                f"{record['model_calls']} model call(s), {record['cache_hits']} of them answered from the "
                "cache."
            )
        else:
            message = f"Step {step} ({name}) finished in {elapsed:.1f} s without any model call."
        emit(store, "end", message, {"attempt": attempt, **record, "reused": reused})
        _update_attempt(store, attempt, node=name, record=record)
        if name == "finalize":
            _completed(store, state, record, update)
        return {**update, "nodes": {name: record}}

    node.__name__ = f"{name}_node"
    return node


def _completed(store: RunStore, state: PipelineState, record: dict[str, Any], update: dict[str, Any]) -> None:
    """The pipeline reached its end: status, total duration, one closing event."""
    attempt = int(state.get("attempt", 0))
    _update_attempt(store, attempt, status="completed", ended_at=utc_now())
    data = read_pipeline(store)
    seconds = sum(
        float(node.get("duration_s", 0.0))
        for item in data.get("attempts", [])
        for node in item.get("nodes", {}).values()
    )
    manifest = store.update_manifest(status="completed", duration_s=round(seconds, 3))
    store.log_event(
        PIPELINE_NODE,
        "end",
        f"Pipeline completed: final version {update.get('final_version_id')} of chain {state.get('chain')} "
        f"(stop reason {update.get('stop_reason')}); {seconds / 60:.1f} min of node time over "
        f"{len(data.get('attempts', []))} attempt(s), ${manifest.cost_usd:.4f} spent on this run; the paper "
        f"is in {FINAL_FILE} and {FINAL_NUMBERED_FILE}, the numbers in {REPORT_FILE}.",
        {
            "attempt": attempt,
            "final_version_id": update.get("final_version_id"),
            "seconds": round(seconds, 3),
        },
    )


# =========================================================================== node bodies (thin)
def _intake(deps: PipelineDeps, store: RunStore, state: PipelineState) -> dict[str, Any]:
    brief = run_intake(store)
    return {"brief": brief.model_dump(mode="json")}


def _scout(deps: PipelineDeps, store: RunStore, state: PipelineState) -> dict[str, Any]:
    result = run_scout(
        store,
        deps.gateway,
        ScoutOptions(scout=deps.scout, mode=state["mode"]),  # type: ignore[arg-type]
        session_factory=deps.session_factory,
        chat_model=deps.scout_chat_model,
    )
    services = result.search_log.get("services") or {}
    return {"sources": [s.key for s in result.sources], "s2_unavailable": services.get("s2_error")}


def _read(deps: PipelineDeps, store: RunStore, state: PipelineState) -> dict[str, Any]:
    result = run_read(store, deps.gateway, deps.read_options)
    return {"evidence_items": len(result.evidence)}


def _ideate(deps: PipelineDeps, store: RunStore, state: PipelineState) -> dict[str, Any]:
    factory = deps.session_factory or default_session_factory
    outage = state.get("s2_unavailable")
    if outage:  # the scout found Semantic Scholar unavailable: no second back-off in this run (D-080)
        factory = session_factory_after_outage(factory, outage, found_in="scout")
    result = run_ideate(store, deps.gateway, deps.ideate_options, session_factory=factory)
    return {"ideas": [i.id for i in result.ideas], "sources": [s.key for s in run_data.run_sources(store)]}


def _pick_idea(deps: PipelineDeps, store: RunStore, state: PipelineState) -> dict[str, Any]:
    decide = auto_decider if state.get("auto") else interrupt_decider
    result = run_pick_idea(store, decide)
    return {"idea_id": result.choice.idea.id}


def _plan(deps: PipelineDeps, store: RunStore, state: PipelineState) -> dict[str, Any]:
    result = run_plan(store, deps.gateway, deps.plan_options)
    return {"plan_title": result.plan.title}


def _draft(deps: PipelineDeps, store: RunStore, state: PipelineState) -> dict[str, Any]:
    result = run_draft(store, deps.gateway, deps.draft_options)
    return {"draft_words": int(result.report.get("words_total", 0))}


def _verify(deps: PipelineDeps, store: RunStore, state: PipelineState) -> dict[str, Any]:
    result = run_verify(store, deps.gateway, deps.verify_options)
    words = sum(word_count(section.text) for section in result.v0.sections)
    return {"current_version_id": result.v0.version_id, "v0_words": words}


def _style_loop(
    deps: PipelineDeps, store: RunStore, state: PipelineState, *, strategy: str
) -> dict[str, Any]:
    if state.get("strategy") != strategy:
        raise PipelineError(f"the {strategy} loop was reached by a run of strategy {state.get('strategy')}")
    result = run_revision_chain(
        store,
        deps.gateway,
        strategy,
        int(state["max_rounds"]),
        chain=state.get("chain") or strategy,
        options=deps.revision_options,
    )
    report = result.report
    return {
        "current_version_id": report.final_version_id,
        "rounds": len(report.rounds),
        "stop_reason": report.stop_reason,
    }


def _finalize(deps: PipelineDeps, store: RunStore, state: PipelineState) -> dict[str, Any]:
    pipeline = read_pipeline(store)
    result = run_finalize(
        store,
        chain=state["chain"],
        strategy=state["strategy"],
        nodes=state.get("nodes"),
        pipeline=pipeline,
        errors=failed_attempts(pipeline),
    )
    return {
        "final_version_id": result.version.version_id,
        "stop_reason": result.report.get("stop_reason"),
        "final_path": FINAL_FILE,
        "final_numbered_path": FINAL_NUMBERED_FILE,
        "report_path": REPORT_FILE,
    }


def route_after_verify(state: PipelineState) -> str:
    """The revision loop of the run's strategy (O, H or R)."""
    strategy = state.get("strategy")
    if strategy not in STYLE_LOOP_NODES:
        raise PipelineError(f"unknown strategy {strategy!r}; the pipeline runs {', '.join(STYLE_LOOP_NODES)}")
    return str(strategy)


# =========================================================================== the graph
def build_graph(deps: PipelineDeps | None = None) -> StateGraph:
    """The uncompiled graph (nodes, edges, the strategy branch)."""
    deps = deps or PipelineDeps()

    def fixed(stage: str) -> Callable[[PipelineState], str]:
        return lambda _state: stage

    def chain_of(state: PipelineState) -> str:
        return chain_stage(str(state.get("chain") or state.get("strategy")))

    bodies: list[tuple[str, Body, Callable[[PipelineState], str]]] = [
        ("intake", _intake, fixed("intake")),
        ("scout", _scout, fixed("scout")),
        ("read", _read, fixed("read")),
        ("ideate", _ideate, fixed("ideate")),
        ("pick_idea", _pick_idea, fixed("pick_idea")),
        ("plan", _plan, fixed("plan")),
        ("draft", _draft, fixed("draft")),
        ("verify", _verify, fixed("verify")),
        ("style_loop_O", partial(_style_loop, strategy="O"), chain_of),
        ("style_loop_H", partial(_style_loop, strategy="H"), chain_of),
        ("style_loop_R", partial(_style_loop, strategy="R"), chain_of),
        ("finalize", _finalize, fixed("finalize")),
    ]
    builder = StateGraph(PipelineState)
    for name, body, stage_of in bodies:
        builder.add_node(name, _node(deps, name, body, stage_of), metadata={"does": NODE_DESCRIPTIONS[name]})
    builder.add_edge(START, "intake")
    for before, after in (
        ("intake", "scout"),
        ("scout", "read"),
        ("read", "ideate"),
        ("ideate", "pick_idea"),
        ("pick_idea", "plan"),
        ("plan", "draft"),
        ("draft", "verify"),
    ):
        builder.add_edge(before, after)
    builder.add_conditional_edges("verify", route_after_verify, dict(STYLE_LOOP_NODES))
    builder.add_edge("style_loop_O", "finalize")
    builder.add_edge("style_loop_H", "finalize")
    builder.add_edge("style_loop_R", "finalize")
    builder.add_edge("finalize", END)
    return builder


def compile_graph(deps: PipelineDeps | None = None, *, checkpointer: Any = None):
    """The compiled graph with an ``InMemorySaver`` checkpointer (pause/resume within one process)."""
    return build_graph(deps).compile(
        checkpointer=checkpointer if checkpointer is not None else InMemorySaver()
    )


def pending_interrupt(graph: Any, run_config: Mapping[str, Any]) -> dict[str, Any] | None:
    """The payload of the pending ``pick_idea`` question (``ChoiceRequest.payload()``: candidates, novelty
    verdicts, the --auto suggestion), or None when the run does not wait for a person."""
    snapshot = graph.get_state(run_config)
    if not snapshot.interrupts:
        return None
    value = snapshot.interrupts[0].value
    return value if isinstance(value, dict) else {"value": value}


def answer_command(idea_id: str) -> Command:
    """What resumes a paused run with the person's choice:
    ``graph.stream(answer_command("I2"), config, stream_mode="updates")``."""
    return Command(resume=idea_id)


def mermaid() -> str:
    """The graph as Mermaid text, drawn by the installed LangGraph (``get_graph().draw_mermaid()``)."""
    return compile_graph(PipelineDeps()).get_graph().draw_mermaid()


def write_architecture_diagram(path: Path = ARCHITECTURE_FILE) -> Path:
    """Write :func:`mermaid` to ``docs/architecture.mmd`` (LF line endings)."""
    path.write_bytes(mermaid().encode("utf-8"))
    return path


__all__ = [
    "ARCHITECTURE_FILE",
    "NODE_DESCRIPTIONS",
    "NODE_STEP",
    "PIPELINE_FILE",
    "PIPELINE_NODE",
    "STEPS",
    "PipelineDeps",
    "PipelineError",
    "PipelineSettings",
    "PipelineState",
    "answer_command",
    "build_graph",
    "compile_graph",
    "continue_pipeline",
    "failed_attempts",
    "mermaid",
    "pending_interrupt",
    "read_pipeline",
    "resume_hint",
    "route_after_verify",
    "start_pipeline",
    "thread_config",
    "write_architecture_diagram",
]
