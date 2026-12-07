"""``papertrail eval run`` (STEP_13 item 4; eval/PROTOCOL.md section 3; eval/EXPERIMENTS.md E3).

For every task of a split it runs the arms asked for:

- ``B0``: the baseline (:mod:`papertrail.evalkit.baseline`), a run of its own, with the citation screen;
- ``v0``: the system run up to the frozen v0 (intake, scout, read, ideate, the --auto rule's idea, plan,
  draft, verify), in full mode, with the same stage functions the pipeline's nodes call;
- ``G``, ``O``, ``H``, ``R``: one revision chain each, all from that same v0
  (:func:`papertrail.nodes.style_loop.run_revision_chain`, rounds from ``config.EVAL_ARM_ROUNDS``, chain
  folder named after the arm).

What was run is recorded in ``eval/results/<split>/runs.json`` (task -> run ids, per-arm status, numbers of
this invocation). Running the command again reuses everything that finished: stages and chains are reused by
their own input hashes, so nothing is paid twice. An arm that fails is recorded as failed with its reason and
the other arms still run; a failed arm or task counts as a failure in every table (PROTOCOL section 8 rule
7). A strategy the installed code does not know (e.g. R before step 09C is merged) fails that arm with the
runner's own message: it is never skipped silently.

The per-run spending cap applies to the system run with all its chains (one run id); when it is reached the
remaining arms of that task fail with the gateway's message, and a later invocation continues.
"""

from __future__ import annotations

import json
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TextIO

from papertrail import config
from papertrail.evalkit import baseline as baseline_mod
from papertrail.evalkit.tasks import EvalInputError, TaskFile, load_split, resolve_arms
from papertrail.graph import PipelineDeps
from papertrail.llm import BudgetExceeded, LLMError
from papertrail.nodes import run_data
from papertrail.nodes.draft import run_draft
from papertrail.nodes.ideate import run_ideate
from papertrail.nodes.intake import run_intake
from papertrail.nodes.pick_idea import auto_decider, run_pick_idea
from papertrail.nodes.plan import run_plan
from papertrail.nodes.read import run_read
from papertrail.nodes.scout import (
    ScoutOptions,
    default_session_factory,
    run_scout,
    session_factory_after_outage,
)
from papertrail.nodes.style_loop import run_revision_chain
from papertrail.nodes.verify import run_verify
from papertrail.schemas import CallRecord, utc_now
from papertrail.store import (
    CALLS_FILE,
    ArchiveError,
    RunStore,
    append_failure_once,
    atomic_write_bytes,
    to_plain,
)
from papertrail.tools.literature import LiteratureError

STATE_FILE = "runs.json"
CITATION_TABLES_DIR = "baseline_citations"
V0_STAGES = ("intake", "scout", "read", "ideate", "pick_idea", "plan", "draft", "verify")


@dataclass
class EvalDeps:
    """What ``eval run`` needs besides the split: the pipeline's dependencies (gateway, literature session
    factory, stage options; tests pass FakeLLM-backed ones), the searchers of the baseline's citation screen
    (None: the real services), and where the task files and the pre-registration are (None: the project's)."""

    pipeline: PipelineDeps = field(default_factory=PipelineDeps)
    searchers: Mapping[str, baseline_mod.Searcher] | None = None
    citation_check: bool = True
    tasks_dir: Path | None = None
    preregistration: Path | None = None


# =========================================================================== state file
def state_path(split: str) -> Path:
    return config.eval_results_dir(split) / STATE_FILE


def read_state(split: str) -> dict[str, Any]:
    """``eval/results/<split>/runs.json`` (an empty state when it does not exist yet)."""
    path = state_path(split)
    if not path.is_file():
        return {"split": split, "tasks": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("split") != split:
        raise EvalInputError(f"{path} belongs to split {data.get('split')!r}, not {split!r}")
    return data


def write_state(split: str, state: dict[str, Any]) -> Path:
    state["updated_at"] = utc_now()
    path = state_path(split)
    payload = json.dumps(to_plain(state), ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    atomic_write_bytes(path, payload.encode("utf-8"))
    return path


def project_relative(path: Path) -> str:
    """The path relative to the project root (or the repository), with forward slashes, for files and
    reports that are read on another machine."""
    try:
        return path.resolve().relative_to(config.project_root()).as_posix()
    except ValueError:
        try:
            return path.resolve().relative_to(config.REPO_ROOT).as_posix()
        except ValueError:
            return path.as_posix()


# =========================================================================== one arm at a time
def _calls(store: RunStore) -> list[CallRecord]:
    return store.read_jsonl(CALLS_FILE, CallRecord, missing_ok=True)


def _error_text(exc: BaseException) -> str:
    text = f"{type(exc).__name__}: {exc}"
    if isinstance(exc, BudgetExceeded):
        text += (
            " (the per-run cap covers the system run with all its chains; raise PAPERTRAIL_RUN_BUDGET_USD "
            "for this command if the plan allows it, then run the command again: finished parts are reused)"
        )
    return " ".join(text.split())[:1200]


def _log_arm_failure(task: TaskFile, arm: str, run_id: str | None, exc: BaseException) -> None:
    infra = isinstance(exc, LLMError | LiteratureError | ArchiveError | OSError)
    append_failure_once(
        stage="eval_run",
        type="infra" if infra else "other",
        severity=2,
        summary=f"eval run: arm {arm} of task {task.task_id} failed: {_error_text(exc)}"[:900],
        detected_by="runtime",
        run_id=run_id,
        task_id=task.task_id,
        evidence_path=None,
    )


def _stage_finished_at(store: RunStore, stage: str) -> Any:
    record = store.read_manifest().stage_status.get(stage)
    return record.finished_at if record is not None and record.status == "done" else None


def advance_to_v0(
    store: RunStore,
    deps: PipelineDeps,
    stages: dict[str, Any],
    on_stage: Callable[[str, dict[str, Any]], None] | None = None,
) -> None:
    """Run (or reuse) the stages of a system run up to the frozen v0, in order, with the --auto rule picking
    the idea. ``stages`` collects one record per stage that actually ran (duration, cost, calls); a stage
    reused on a later invocation keeps its first record. Raises what the failing stage raises."""
    gateway = deps.gateway
    mode = store.read_manifest().mode
    outage: dict[str, str | None] = {"s2": stages.get("_s2_unavailable")}

    def scout() -> None:
        result = run_scout(
            store,
            gateway,
            ScoutOptions(scout=deps.scout, mode=mode),  # type: ignore[arg-type]
            session_factory=deps.session_factory,
            chat_model=deps.scout_chat_model,
        )
        outage["s2"] = (result.search_log.get("services") or {}).get("s2_error")

    def ideate() -> None:
        factory = deps.session_factory or default_session_factory
        if outage["s2"]:  # the scout found Semantic Scholar unavailable: no second back-off (D-080)
            factory = session_factory_after_outage(factory, outage["s2"], found_in="scout")
        run_ideate(store, gateway, deps.ideate_options, session_factory=factory)

    bodies: dict[str, Callable[[], Any]] = {
        "intake": lambda: run_intake(store),
        "scout": scout,
        "read": lambda: run_read(store, gateway, deps.read_options),
        "ideate": ideate,
        "pick_idea": lambda: run_pick_idea(store, auto_decider),
        "plan": lambda: run_plan(store, gateway, deps.plan_options),
        "draft": lambda: run_draft(store, gateway, deps.draft_options),
        "verify": lambda: run_verify(store, gateway, deps.verify_options),
    }
    for name in V0_STAGES:
        finished_before = _stage_finished_at(store, name)
        calls_before = len(_calls(store))
        started = time.monotonic()
        bodies[name]()
        elapsed = time.monotonic() - started
        new_calls = _calls(store)[calls_before:]
        reused = finished_before is not None and _stage_finished_at(store, name) == finished_before
        if name == "scout":
            stages["_s2_unavailable"] = outage["s2"]
        if reused and name in stages:
            if on_stage is not None:
                on_stage(name, {**stages[name], "status": "reused"})
            continue
        stages[name] = {
            "status": "reused" if reused else "ran",
            "duration_s": round(elapsed, 3),
            "cost_usd": round(sum(call.cost_usd for call in new_calls), 6),
            "model_calls": len(new_calls),
            "cache_hits": sum(call.cache_hit for call in new_calls),
        }
        if on_stage is not None:
            on_stage(name, stages[name])
    run_data.read_v0(store)  # the frozen v0 must be readable (its text hash is checked)


def _run_b0(task: TaskFile, record: dict[str, Any], deps: EvalDeps, say: Callable[[str], None]) -> None:
    runs_dir = deps.pipeline.runs_dir
    store = RunStore.open(record["run_id"], runs_dir=runs_dir) if record.get("run_id") else None
    result = baseline_mod.run_baseline(task.brief, deps.pipeline.gateway, runs_dir=runs_dir, store=store)
    record["run_id"] = result.store.run_id
    analysis = result.analysis
    record.update(
        {
            "structure": analysis["structure"],
            "sections_missing": analysis["sections_missing"],
            "words": analysis["words_total"],
            "references": len(analysis["references"]),
        }
    )
    if not result.reused:
        record["cost_usd"] = round(result.cost_usd, 6)
        record["elapsed_s"] = round(result.elapsed_s, 3)
    say(
        f"    B0  run {result.store.run_id}: {analysis['words_total']} words, structure "
        f"{analysis['structure']}, "
        f"{len(analysis['references'])} reference(s)" + (" (reused)" if result.reused else "")
    )
    if deps.citation_check:
        checked = baseline_mod.run_citation_check(result.store, searchers=deps.searchers)
        record["citation_screen"] = checked["counts"]
        counts = ", ".join(f"{name} {count}" for name, count in checked["counts"].items() if count)
        say(f"        citation screen (automatic, first pass): {counts or 'no reference'}")
    else:
        record["citation_screen"] = None
        say("        citation screen not run (--no-citation-check)")


def export_citation_table(split: str, task_id: str, store: RunStore) -> tuple[Path | None, str]:
    """Copy the baseline's citation table to ``eval/results/<split>/baseline_citations/<task>.csv`` for the
    human review (``runs/`` is not in the repository). A copy that a person started to fill in is never
    replaced; returns the path and what happened."""
    if not store.exists(baseline_mod.CITATIONS_CSV):
        return None, "no citation table in the run"
    target = config.eval_results_dir(split) / CITATION_TABLES_DIR / f"{task_id}.csv"
    text = store.read_text(baseline_mod.CITATIONS_CSV)
    if target.is_file():
        rows = baseline_mod.read_citation_rows(target)
        if any(row.get("human_verdict") or (row.get("human_notes") or "").strip() for row in rows):
            return target, "kept (a person has filled in verdicts)"
        if target.read_text(encoding="utf-8") == text:
            return target, "unchanged"
    atomic_write_bytes(target, text.encode("utf-8"))
    return target, "written"


def _run_v0(task: TaskFile, record: dict[str, Any], deps: EvalDeps, say: Callable[[str], None]) -> RunStore:
    runs_dir = deps.pipeline.runs_dir
    if record.get("run_id"):
        store = RunStore.open(record["run_id"], runs_dir=runs_dir)
        if store.read_manifest().brief != task.brief:
            raise EvalInputError(f"run {store.run_id} was made from another brief than {task.path.name}")
    else:
        store = RunStore.create(task.brief, mode=config.EVAL_RUN_MODE, runs_dir=runs_dir)  # type: ignore[arg-type]
        record["run_id"] = store.run_id
    store.update_manifest(status="running")
    stages = record.setdefault("stages", {})

    def progress(name: str, item: dict[str, Any]) -> None:
        say(
            f"        {name:<9} {item['status']:<6} {item['duration_s']:>7.1f} s  ${item['cost_usd']:.4f}  "
            f"{item['model_calls']} call(s)"
        )

    say(f"    v0  run {store.run_id}: stages up to the frozen v0 (the --auto rule picks the idea)")
    try:
        advance_to_v0(store, deps.pipeline, stages, on_stage=progress)
    except BaseException:
        store.update_manifest(status="failed")
        raise
    # As after `papertrail draft`: the run is not completed, the revision chains continue it.
    store.update_manifest(status="interrupted")
    v0 = run_data.read_v0(store)
    real = {name: item for name, item in stages.items() if not name.startswith("_")}
    # Cost: every call of the run that is not a revision chain's, from the run's own ledger (calls.jsonl), so
    # that calls of an attempt that failed half-way are counted too. Time: the stages as they first ran.
    upstream = [call for call in _calls(store) if not call.node.startswith(("style_loop", "human_edit"))]
    record["cost_usd"] = round(sum(call.cost_usd for call in upstream), 6)
    record["model_calls"] = len(upstream)
    record["elapsed_s"] = round(sum(item["duration_s"] for item in real.values()), 3)
    record["v0_sha256"] = v0.text_sha256
    say(
        f"    v0  run {store.run_id}: frozen (${record['cost_usd']:.4f}, {record['elapsed_s']:.0f} s "
        "of stage "
        "time as first run)"
    )
    return store


RESULT_KEYS = (
    "chain",
    "strategy",
    "rounds_requested",
    "rounds_run",
    "stop_reason",
    "final_version_id",
    "density_v0",
    "density_final",
    "cost_usd",
    "elapsed_s",
    "status",
    "error",
    "started_at",
    "finished_at",
)


def arm_chain(record: Mapping[str, Any], arm: str) -> str:
    """The chain folder that holds an arm's revision chain: named after the arm unless the run was started
    with ``--chains ARM=NAME`` (a rerun under changed code never replaces an archived chain)."""
    return str(record.get("chain") or arm)


def _run_chain(
    arm: str,
    store: RunStore,
    record: dict[str, Any],
    deps: EvalDeps,
    say: Callable[[str], None],
    chain: str | None = None,
) -> None:
    rounds = config.EVAL_ARM_ROUNDS[arm]
    chain = chain or arm_chain(record, arm)
    if record.get("chain") not in (None, chain) and record.get("rounds_run") is not None:
        # the arm was run before as another chain: keep that result in the record, never overwrite it
        earlier = {key: record[key] for key in RESULT_KEYS if key in record}
        record["earlier"] = [*record.get("earlier", []), earlier]
        for key in (
            "rounds_run",
            "stop_reason",
            "final_version_id",
            "density_final",
            "cost_usd",
            "elapsed_s",
        ):
            record.pop(key, None)
    record.update({"chain": chain, "strategy": arm, "rounds_requested": rounds, "run_id": store.run_id})
    result = run_revision_chain(
        store, deps.pipeline.gateway, arm, rounds, chain=chain, options=deps.pipeline.revision_options
    )
    report = result.report
    record.update(
        {
            "rounds_run": len(report.rounds),
            "stop_reason": report.stop_reason,
            "final_version_id": report.final_version_id,
            "density_v0": report.start.density,
            "density_final": report.final.density,
            "cost_usd": round(float(report.totals.get("cost_usd", 0.0)), 6),
            "elapsed_s": round(float(report.totals.get("elapsed_s", 0.0)), 3),
        }
    )
    store.update_manifest(status="interrupted")
    say(
        f"    {arm:<3} chain {chain}: {len(report.rounds)} round(s), stop {report.stop_reason}, final "
        f"{report.final_version_id}, D {report.start.density:.2f} -> {report.final.density:.2f}"
        + (" (reused)" if result.reused else "")
    )


# =========================================================================== the command
@dataclass
class EvalRunResult:
    split: str
    arms: list[str]
    state: dict[str, Any]
    failed: list[tuple[str, str, str]]  # (task, arm, error)
    state_file: Path


def _fresh_entry(task: TaskFile) -> dict[str, Any]:
    return {
        "task_file": project_relative(task.path),
        "task_sha256": task.sha256,
        "category": task.meta.category.model_dump(),
        "arms": {},
    }


def run_eval(
    split: str,
    *,
    only: Sequence[str] | None = None,
    arms: str | Sequence[str] | None = None,
    deps: EvalDeps | None = None,
    out: TextIO | None = None,
    chains: Mapping[str, str] | None = None,
) -> EvalRunResult:
    """Run the arms on every task of the split (module docstring). Raises :class:`EvalInputError` for
    unusable input (unknown split or task, no task file, unknown arm, a held-out run without pre-registered
    arms); everything that goes wrong inside an arm is recorded and returned in ``failed``."""
    out = sys.stdout if out is None else out
    deps = deps or EvalDeps()

    def say(line: str = "") -> None:
        print(line, file=out, flush=True)

    tasks = load_split(split, tasks_dir=deps.tasks_dir, only=only)
    arm_list = resolve_arms(split, arms, preregistration=deps.preregistration)
    state = read_state(split)
    failed: list[tuple[str, str, str]] = []
    say(f"Evaluation run on split {split}: {len(tasks)} task(s), arms {', '.join(arm_list)}")
    say(f"State file: {state_path(split)}")
    for task in tasks:
        entry = state["tasks"].get(task.task_id)
        if entry is not None and entry.get("task_sha256") != task.sha256:
            say(
                f"  {task.task_id}: the task file changed since its runs were made; the old runs are kept "
                "under 'superseded' and the task starts again"
            )
            old = {key: value for key, value in entry.items() if key != "superseded"}
            entry = {**_fresh_entry(task), "superseded": [*entry.get("superseded", []), old]}
        elif entry is None:
            entry = _fresh_entry(task)
        state["tasks"][task.task_id] = entry
        say("")
        say(
            f"  {task.task_id} ({task.meta.category.brief_type}, {task.meta.category.domain}): "
            f"{task.brief.area}"
        )
        system_store: RunStore | None = None
        for arm in arm_list:
            record = entry["arms"].setdefault(arm, {})
            record.update({"status": "running", "error": None, "started_at": utc_now()})
            try:
                if arm == "B0":
                    _run_b0(task, record, deps, say)
                    b0_store = RunStore.open(record["run_id"], runs_dir=deps.pipeline.runs_dir)
                    table, what = export_citation_table(split, task.task_id, b0_store)
                    if table is not None:
                        record["citation_table"] = project_relative(table)
                        say(f"        citation table for human review: {table} ({what})")
                elif arm == "v0":
                    system_store = _run_v0(task, record, deps, say)
                else:
                    if system_store is None:
                        v0_record = entry["arms"].get("v0", {})
                        if v0_record.get("status") != "done" or not v0_record.get("run_id"):
                            raise EvalInputError(
                                f"not run: the system run of {task.task_id} has no frozen v0 (see arm v0)"
                            )
                        system_store = RunStore.open(v0_record["run_id"], runs_dir=deps.pipeline.runs_dir)
                    _run_chain(arm, system_store, record, deps, say, (chains or {}).get(arm))
                record["status"] = "done"
            except KeyboardInterrupt:
                record.update({"status": "failed", "error": "stopped by the user (Ctrl+C)"})
                write_state(split, state)
                raise
            except Exception as exc:  # an arm that fails must not stop the other arms
                record.update({"status": "failed", "error": _error_text(exc)})
                failed.append((task.task_id, arm, record["error"]))
                _log_arm_failure(task, arm, record.get("run_id"), exc)
                say(f"    {arm:<3} FAILED: {record['error']}")
            record["finished_at"] = utc_now()
            write_state(split, state)
    path = write_state(split, state)
    say("")
    done = sum(
        1
        for task in tasks
        for arm in arm_list
        if state["tasks"][task.task_id]["arms"][arm]["status"] == "done"
    )
    say(f"Arms finished: {done} of {len(tasks) * len(arm_list)}; failed: {len(failed)}")
    for task_id, arm, error in failed:
        say(f"  failed: {task_id} / {arm}: {error}")
    say(f"Next: uv run papertrail eval report --split {split}")
    return EvalRunResult(split=split, arms=arm_list, state=state, failed=failed, state_file=path)


__all__ = [
    "CITATION_TABLES_DIR",
    "STATE_FILE",
    "V0_STAGES",
    "EvalDeps",
    "EvalRunResult",
    "advance_to_v0",
    "export_citation_table",
    "project_relative",
    "read_state",
    "run_eval",
    "state_path",
    "write_state",
]
