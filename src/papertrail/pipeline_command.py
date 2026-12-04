"""``uv run papertrail run`` and ``uv run papertrail resume`` (SPEC §11; build step 11).

``run --brief <file> --mode quick|full [--strategy O|H] [--auto] [--run-id <id>] [--max-rounds N]`` creates a
run (or, with ``--run-id``, continues an existing run made from the same brief and mode) and drives the
LangGraph pipeline (:mod:`papertrail.graph`) to its end. ``resume --run-id <id>`` continues a run with the
settings it recorded in ``pipeline.json``: every finished stage is reused from the archive and nothing is paid
twice.

When ``pick_idea`` pauses for a person, the question is asked in the terminal only when standard input is an
interactive terminal; otherwise, and with ``--auto``, the --auto rule picks the idea from the start, so the
command never waits for input that cannot come (D-079). While it runs, the command prints one line when a
step starts and one when it ends; at the end it prints the per-step table of time and cost, the totals, where
the final draft is, why the revision loop stopped, and the measured time and cost against the mode's targets.

Exit codes: 0 the pipeline completed; 1 a step failed (the message says which step, why, and the exact resume
command); 2 unusable input (brief, run id, settings) or no choice given at the prompt; 130 stopped with
Ctrl+C.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, TextIO

from papertrail import config
from papertrail.graph import (
    NODE_STEP,
    STEPS,
    PipelineDeps,
    PipelineError,
    PipelineSettings,
    answer_command,
    compile_graph,
    continue_pipeline,
    pending_interrupt,
    read_pipeline,
    resume_hint,
    start_pipeline,
    thread_config,
)
from papertrail.ideate_command import ChoiceNotGiven, print_candidates, terminal_decider
from papertrail.nodes import run_data
from papertrail.nodes.finalize import REPORT_FILE
from papertrail.nodes.pick_idea import NoIdeaPicked, choice_request
from papertrail.schemas import Event, TaskFileError, load_task
from papertrail.store import ArchiveError, RunStore

NOT_INTERACTIVE = "standard input is not an interactive terminal"


def event_printer(out: TextIO) -> Callable[[Event], None]:
    """Prints the node shell's events while the pipeline runs: the start line, then the end, error or
    waiting line indented below it."""

    def show(event: Event) -> None:
        if event.type == "start":
            print(f"[{event.data.get('step', '?')}/{STEPS}] {event.message}", file=out, flush=True)
        else:
            print(f"       {event.message}", file=out, flush=True)

    return show


def _is_interactive(stdin: TextIO, interactive: bool | None) -> bool:
    if interactive is not None:
        return interactive
    return bool(getattr(stdin, "isatty", lambda: False)())


def _ask(store: RunStore, stdin: TextIO, out: TextIO) -> str | None:
    """The candidates and the terminal question (the same prompt as `papertrail ideate`); None when no
    usable answer came (end of input, "q", three unusable answers)."""
    request = choice_request(store)
    report = store.read_json("ideation_report.json") if store.exists("ideation_report.json") else {}
    novelty = store.read_json("novelty.json") if store.exists("novelty.json") else {}
    print("", file=out)
    print("The pipeline waits for a choice of idea:", file=out)
    print_candidates(list(request.ideas), run_data.run_sources(store), report, novelty, out)
    print("", file=out)
    pick = request.auto
    print(f"--auto rule: {pick.idea_id or 'no pick'}, {pick.reason}", file=out)
    try:
        answer = terminal_decider(stdin, out)(request)
    except ChoiceNotGiven as exc:
        print(f"No choice was made: {exc}.", file=out)
        return None
    return answer.idea_id


def _failure(
    store: RunStore, graph: Any, run_config: dict[str, Any], exc: BaseException, err: TextIO
) -> None:
    snapshot = graph.get_state(run_config)
    node = snapshot.next[0] if snapshot.next else "unknown"
    step = NODE_STEP.get(node, "?")
    print(f"error: run: step {step} of {STEPS} ({node}) failed: {type(exc).__name__}: {exc}", file=err)
    if isinstance(exc, NoIdeaPicked):
        print(
            "The --auto rule picked no idea. Change the research direction (edit the brief and start a new "
            f"run), or pick one yourself with `uv run papertrail ideate --run-id {store.run_id} --choice N` "
            "and then resume.",
            file=err,
        )
    print(
        f"Finished steps stay in {store.root}; successful model calls are cached, so resuming repeats only "
        f"what failed. Resume with: {resume_hint(store.run_id)}",
        file=err,
    )


def _table(nodes: dict[str, dict[str, Any]], out: TextIO) -> None:
    print(
        f"  {'step':<5} {'node':<13} {'status':<7} {'time':>9} {'cost':>11} {'calls':>6} {'cached':>7}",
        file=out,
    )
    for name, record in sorted(nodes.items(), key=lambda item: item[1].get("step", 0)):
        cost_text = "$" + format(float(record.get("cost_usd", 0.0)), ".6f")
        print(
            f"  {record.get('step', '?'):<5} {name:<13} {record.get('status', '?'):<7} "
            f"{float(record.get('duration_s', 0.0)):>7.1f} s {cost_text:>11} "
            f"{int(record.get('model_calls', 0)):>6} {int(record.get('cache_hits', 0)):>7}",
            file=out,
        )
    seconds = sum(float(r.get("duration_s", 0.0)) for r in nodes.values())
    cost = sum(float(r.get("cost_usd", 0.0)) for r in nodes.values())
    calls = sum(int(r.get("model_calls", 0)) for r in nodes.values())
    cached = sum(int(r.get("cache_hits", 0)) for r in nodes.values())
    print(
        f"  {'total':<27} {seconds:>7.1f} s {'$' + format(cost, '.6f'):>11} {calls:>6} {cached:>7}", file=out
    )


def _summary(store: RunStore, values: dict[str, Any], started: float, out: TextIO) -> None:
    nodes = values.get("nodes") or {}
    print("", file=out)
    print(f"Steps of this invocation (run {store.run_id}):", file=out)
    _table(nodes, out)
    report = store.read_json(REPORT_FILE) if store.exists(REPORT_FILE) else {}
    pipeline = read_pipeline(store)
    attempts = pipeline.get("attempts", [])
    manifest = store.read_manifest()
    node_seconds = sum(
        float(record.get("duration_s", 0.0)) for item in attempts for record in item.get("nodes", {}).values()
    )
    print(
        f"Run total: ${manifest.cost_usd:.6f} for every model call of the run; {node_seconds / 60:.2f} min "
        f"of step time over {len(attempts)} attempt(s); this command took {time.monotonic() - started:.1f} s",
        file=out,
    )
    final_id = values.get("final_version_id") or report.get("final_version_id")
    print(
        f"Final version: {final_id} (chain {values.get('chain')}, strategy {values.get('strategy')}); stop "
        f"reason {report.get('stop_reason')}: {report.get('stop_explanation')}",
        file=out,
    )
    print(f"Final draft: {store.path(values.get('final_path') or 'final.md')}", file=out)
    print(
        f"Numbered version: {store.path(values.get('final_numbered_path') or 'final_numbered.md')}; report: "
        f"{store.path(REPORT_FILE)}",
        file=out,
    )
    targets = report.get("targets") or {}
    if targets:
        verdict = ", ".join(
            [
                "time met" if targets.get("time_met") else "time NOT met",
                "cost met" if targets.get("cost_met") else "cost NOT met",
            ]
        )
        print(
            f"Targets ({targets.get('mode')}): <= {targets.get('target_minutes')} min and <= "
            f"${targets.get('target_cost_usd')}; measured {targets.get('measured_minutes')} min and "
            f"${targets.get('measured_cost_usd')} (report.json, attempt(s) up to finalize): {verdict}",
            file=out,
        )


def _drive(
    store: RunStore,
    state: dict[str, Any],
    deps: PipelineDeps,
    *,
    out: TextIO,
    err: TextIO,
    stdin: TextIO,
) -> int:
    graph = compile_graph(deps)
    run_config = thread_config(store.run_id)
    started = time.monotonic()
    graph_input: Any = state
    while True:
        try:
            for _update in graph.stream(graph_input, run_config, stream_mode="updates"):
                pass  # the node shell's events are printed as they happen (deps.on_event)
        except KeyboardInterrupt:
            print(f"Stopped (Ctrl+C). Resume with: {resume_hint(store.run_id)}", file=err)
            return 130
        except Exception as exc:
            _failure(store, graph, run_config, exc, err)
            return 1
        if pending_interrupt(graph, run_config) is None:
            break
        idea_id = _ask(store, stdin, out)
        if idea_id is None:
            print(
                f"The run waits at step {NODE_STEP['pick_idea']} (pick_idea). Resume with: "
                f"{resume_hint(store.run_id)} (without an interactive terminal the --auto rule decides)",
                file=err,
            )
            return 2
        graph_input = answer_command(idea_id)
    _summary(store, graph.get_state(run_config).values, started, out)
    return 0


def _header(store: RunStore, settings: PipelineSettings, out: TextIO, *, resumed: bool) -> None:
    brief = store.read_manifest().brief
    what = "Resuming" if resumed else "Run"
    print(
        f"{what} {store.run_id} (task {brief.task_id or '-'}, mode {settings.mode}, strategy "
        f"{settings.strategy}, at most {settings.rounds} revision round(s))",
        file=out,
    )
    print(f"Run folder: {store.root}", file=out)
    print(f"Brief: {brief.area}", file=out)
    if settings.auto:
        print(f"Idea choice: the --auto rule ({settings.auto_reason or '--auto'})", file=out)
    else:
        print("Idea choice: asked in this terminal when the candidates are ready", file=out)


def run_pipeline_command(
    brief_path: str | Path,
    *,
    mode: str,
    strategy: str | None = None,
    auto: bool = False,
    run_id: str | None = None,
    max_rounds: int | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
    stdin: TextIO | None = None,
    interactive: bool | None = None,
    deps: PipelineDeps | None = None,
) -> int:
    """``papertrail run`` (module docstring)."""
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    stdin = sys.stdin if stdin is None else stdin
    try:
        brief, _meta = load_task(brief_path)
    except (TaskFileError, OSError) as exc:
        print(f"error: run: cannot use the brief {brief_path}: {exc}", file=err)
        return 2
    tty = _is_interactive(stdin, interactive)
    reason = "--auto" if auto else (None if tty else NOT_INTERACTIVE)
    try:
        settings = PipelineSettings(
            mode=mode,
            strategy=strategy or config.style_strategy(),
            auto=auto or not tty,
            max_rounds=max_rounds,
            auto_reason=reason,
        )
    except (PipelineError, ValueError) as exc:
        print(f"error: run: {exc}", file=err)
        return 2
    deps = deps or PipelineDeps(on_event=event_printer(out))
    if deps.on_event is None:
        deps = replace(deps, on_event=event_printer(out))
    if run_id is not None:
        try:
            existing = RunStore.open(run_id, runs_dir=deps.runs_dir)
        except ArchiveError as exc:
            print(f"error: run: {exc}", file=err)
            return 2
        manifest = existing.read_manifest()
        if manifest.brief != brief:
            print(
                f"error: run: run {run_id} was made from another brief; use the brief it was made from or "
                "start a new run without --run-id",
                file=err,
            )
            return 2
        try:
            store, state = continue_pipeline(run_id, settings, runs_dir=deps.runs_dir, command="run --run-id")
        except PipelineError as exc:
            print(f"error: run: {exc}", file=err)
            return 2
        _header(store, settings, out, resumed=True)
    else:
        store, state = start_pipeline(brief, settings, runs_dir=deps.runs_dir)
        _header(store, settings, out, resumed=False)
    return _drive(store, dict(state), deps, out=out, err=err, stdin=stdin)


def resume_pipeline_command(
    run_id: str,
    *,
    out: TextIO | None = None,
    err: TextIO | None = None,
    stdin: TextIO | None = None,
    interactive: bool | None = None,
    deps: PipelineDeps | None = None,
) -> int:
    """``papertrail resume --run-id <id>`` (module docstring)."""
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    stdin = sys.stdin if stdin is None else stdin
    deps = deps or PipelineDeps(on_event=event_printer(out))
    if deps.on_event is None:
        deps = replace(deps, on_event=event_printer(out))
    try:
        store = RunStore.open(run_id, runs_dir=deps.runs_dir)
        recorded = read_pipeline(store).get("settings")
        settings = (
            PipelineSettings.from_dict(recorded)
            if recorded
            else PipelineSettings(mode=store.read_manifest().mode, strategy=config.style_strategy())
        )
        if not settings.auto and not _is_interactive(stdin, interactive):
            settings = replace(settings, auto=True, auto_reason=NOT_INTERACTIVE)
        store, state = continue_pipeline(run_id, settings, runs_dir=deps.runs_dir, command="resume")
    except (ArchiveError, PipelineError, ValueError) as exc:
        print(f"error: resume: {exc}", file=err)
        return 2
    _header(store, settings, out, resumed=True)
    return _drive(store, dict(state), deps, out=out, err=err, stdin=stdin)


__all__ = ["event_printer", "resume_pipeline_command", "run_pipeline_command"]
