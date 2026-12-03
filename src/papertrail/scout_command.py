"""``uv run papertrail scout --brief <task.yaml> --scout agent|scripted [--mode quick|full]`` (SPEC §11).

Creates a run (intake), runs the scout and read stages, and prints the run id, the query log summary, the
source table, the evidence counts, the cost and the time. Real model calls go through the LLM gateway
(cached, budgeted); Semantic Scholar and arXiv answers come from the literature disk cache when present.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any, TextIO

from papertrail.agents.scout import ScoutError
from papertrail.llm import BudgetExceeded, LLMError, LLMGateway
from papertrail.nodes.intake import start_run
from papertrail.nodes.read import ReadError, run_read
from papertrail.nodes.scout import ScoutOptions, SessionFactory, run_scout, stage_calls
from papertrail.schemas import Evidence, Source, TaskFileError, load_task
from papertrail.store import ArchiveError, RunStore


def _cell(value: Any, width: int) -> str:
    text = "n/a" if value is None else str(value)
    return text if len(text) <= width else text[: width - 3] + "..."


def _id_label(source: Source) -> str:
    if source.source_db == "arxiv":
        return f"arXiv:{source.external_id}"
    return source.venue or (f"arXiv:{source.arxiv_id}" if source.arxiv_id else source.external_id)


def format_query_log(log: dict[str, Any]) -> list[str]:
    lines = [f"{'#':>2}  {'tool':<13} {'query / id':<52} {'filters':<22} {'results':>7}  {'cache':<5}  venue"]
    for e in log["queries"]:
        what = e["query"] or e["paper_id"] or ""
        filters = ", ".join(f"{k}={v}" for k, v in e["filters"].items() if k != "limit") or "-"
        if e["refused"]:
            results = "refused"
        elif e["error"]:
            results = "skipped" if str(e["error"]).startswith("skipped") else "error"
        else:
            results = str(e["returned"])
        cache = "-" if e["from_cache"] is None else ("yes" if e["from_cache"] else "no")
        venue = e.get("venue") or "-"
        lines.append(
            f"{e['n']:>2}  {e['tool']:<13} {_cell(what, 52):<52} {_cell(filters, 22):<22} {results:>7}  "
            f"{cache:<5}  {venue}"
        )
    return lines


def format_sources(sources: list[Source], evidence: list[Evidence], kinds: dict[str, str]) -> list[str]:
    counts: dict[str, int] = {}
    for item in evidence:
        counts[item.source_key] = counts.get(item.source_key, 0) + 1
    lines = [f"{'key':<4} {'year':<4}  {'venue / id':<30} {'kind':<10} {'abs':<3} {'ev':>2}  title / link"]
    for s in sources:
        lines.append(
            f"{s.key:<4} {_cell(s.year, 4):<4}  {_cell(_id_label(s), 30):<30} {kinds.get(s.key, '?'):<10} "
            f"{'yes' if s.abstract else 'no':<3} {counts.get(s.key, 0):>2}  {s.title}"
        )
        lines.append(f"{'':<4} {'':<4}  {'':<30} {'':<10} {'':<3} {'':>2}  {s.url}")
    return lines


def run_scout_command(
    brief_path: str | Path,
    *,
    scout: str,
    mode: str = "full",
    out: TextIO | None = None,
    err: TextIO | None = None,
    gateway: LLMGateway | None = None,
    session_factory: SessionFactory | None = None,
    chat_model: Any = None,
    runs_dir: Path | None = None,
) -> int:
    """Returns 0 on success, 1 when a stage failed (the message says which and why), 2 on a bad brief."""
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    try:
        brief, _meta = load_task(brief_path)
    except (TaskFileError, OSError) as exc:
        print(f"error: scout: cannot use the brief {brief_path}: {exc}", file=err)
        return 2
    started = time.monotonic()
    store = start_run(brief, mode=mode, runs_dir=runs_dir)  # type: ignore[arg-type]
    gateway = gateway or LLMGateway()
    print(f"Run {store.run_id} (task {brief.task_id or '-'}, mode {mode}, scout {scout})", file=out)
    print(f"Run folder: {store.root}", file=out)
    print(f"Brief: {brief.area}", file=out)
    stage = "scout"
    try:
        scout_result = run_scout(
            store,
            gateway,
            ScoutOptions(scout=scout, mode=mode),  # type: ignore[arg-type]
            session_factory=session_factory,
            chat_model=chat_model,
        )
        stage = "read"
        read_result = run_read(store, gateway)
    except (BudgetExceeded, LLMError, ScoutError, ReadError, ArchiveError) as exc:
        elapsed = time.monotonic() - started
        store.update_manifest(status="failed", duration_s=round(elapsed, 3))
        print(f"error: scout: the {stage} stage failed: {type(exc).__name__}: {exc}", file=err)
        print(
            f"The run folder keeps what was done (events.jsonl, calls.jsonl): {store.root}. Successful model "
            "calls are cached, so running the same command again repeats only what failed.",
            file=err,
        )
        return 1
    elapsed = time.monotonic() - started
    store.update_manifest(status="interrupted", duration_s=round(elapsed, 3))
    store.log_event(
        "scout_command",
        "interrupt",
        "Stopped after read: `papertrail scout` runs intake, scout and read only; step 06 continues the run "
        f"with `papertrail ideate --run-id {store.run_id}`",
    )
    _print_summary(
        store, scout_result.search_log, scout_result.sources, read_result.evidence, read_result.report, out
    )
    print(f"Time: {elapsed:.1f} s", file=out)
    return 0


def _print_summary(
    store: RunStore,
    log: dict[str, Any],
    sources: list[Source],
    evidence: list[Evidence],
    report: dict[str, Any],
    out: TextIO,
) -> None:
    print("", file=out)
    used = log["used_scout"]
    print(f"Search ({used} scout{', after the agent fell back' if log['fallback'] else ''}):", file=out)
    if log["fallback"]:
        print(f"  Agent fallback: {log['fallback']['reason']}", file=out)
    services = log["services"]
    print(f"  Semantic Scholar: {services['semantic_scholar']}; arXiv: {services['arxiv']}", file=out)
    if services["single_source_note"]:
        print(f"  {services['single_source_note']}", file=out)
    venue = log["venue"]
    if venue["target"]:
        print(f"  Venue {venue['target']}: {venue['status']}. {venue['note']}", file=out)
    agent = log.get("agent")
    if agent:
        print(
            f"  Agent: {agent['model_turns']} model turns, {agent['tool_calls_used']} of "
            f"{agent['tool_calls_budget']} tool calls, step limit {agent['recursion_limit']}"
            + (
                ", loop ended by code after the selection" if agent["stopped_by_code_after_selection"] else ""
            ),
            file=out,
        )
    if agent and log["fallback"]:
        print("  Agent queries:", file=out)
        for line in format_query_log({"queries": agent["queries"]}):
            print(f"    {line}", file=out)
        print("  Scripted scout queries:", file=out)
    for line in format_query_log(log):
        print(f"    {line}", file=out)
    print(f"  Candidates in the store: {log['candidates']}", file=out)
    selection = log["selection"]
    composition = ", ".join(f"{n} {k}" for k, n in selection["composition"].items() if n)
    attempts = len(selection["attempts"])
    print("", file=out)
    print(f"Selected {len(sources)} sources ({composition}; selection attempts: {attempts}):", file=out)
    kinds = {p["key"]: p["kind"] for p in selection["papers"]}
    for line in format_sources(sources, evidence, kinds):
        print(f"  {line}", file=out)
    if selection["note"]:
        print(f"  Note from the {used} scout: {selection['note']}", file=out)
    for warning in selection["warnings"]:
        print(f"  Warning: {warning}", file=out)
    totals = report["totals"]
    reasons = (
        ", ".join(f"{reason} {n}" for reason, n in sorted(totals["dropped_by_reason"].items())) or "none"
    )
    print("", file=out)
    print(
        f"Evidence: {totals['kept']} kept (all verbatim: {totals['all_kept_verbatim']}), {totals['dropped']} "
        f"dropped ({reasons}); {totals['with_abstract']} of {totals['sources']} sources had an abstract; "
        f"{totals['kept_per_source_with_abstract']} kept per source with an abstract",
        file=out,
    )
    scout_calls = stage_calls(store, "scout")
    read_calls = stage_calls(store, "read")

    def cost_line(name: str, calls: list) -> str:
        cached = sum(c.cache_hit for c in calls)
        return f"{name} ${sum(c.cost_usd for c in calls):.6f} ({len(calls)} calls, {cached} from the cache)"

    total = sum(c.cost_usd for c in scout_calls + read_calls)
    print(
        f"Cost: {cost_line('scout', scout_calls)}; {cost_line('read', read_calls)}; total ${total:.6f}",
        file=out,
    )
