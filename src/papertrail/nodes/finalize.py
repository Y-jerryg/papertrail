"""``finalize`` (SPEC §8; build step 11): the exported paper and the run report.

1. The final version is the last accepted version of the pipeline's revision chain
   (:func:`papertrail.nodes.style_loop.chain_final_version`; v0 when no round was accepted).
2. Citations are numbered in order of first appearance and the reference list is built by code from the
   ``Source`` metadata of the run (:mod:`papertrail.export`); no model takes part.
3. Files (paths relative to the run folder):

   - ``final.md``: the title (from ``plan.json``), the six sections with the archive's markers ``[@S01]``
     (so a sentence can still be traced to its evidence) and the references labelled ``[S01]``;
   - ``final_numbered.md``: the same paper with citations ``[1]``, ``[1, 3]`` and a numbered reference list;
   - ``references.json``: the numbered references with their metadata and where each is cited, plus the
     run's sources that no sentence cites;
   - ``report.json``: ``final_version_id`` and ``chain`` (``papertrail scan`` resolves ``final`` from them,
     D-074), the strategy and stop reason, the per-node durations and costs of the invocation that
     finalized, totals, the mode's targets against the measured time and cost, the pipeline's attempts and
     the errors the run survived.

4. The AI use statement (``prompts/ai_statement.md``, docs/PROMPTS_V1.md §18) is appended to both Markdown
   files only when ``PAPERTRAIL_AI_STATEMENT=1`` (default 0, D-015).

The input hash covers the chain's loop report and final version, ``plan.json``, the literature files, the
statement setting and template and the stage version, not the timing table: an unchanged finalize is reused
together with the report it wrote (D-082).
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from papertrail import config
from papertrail.export import Reference, build_references, paper_markdown
from papertrail.llm import load_prompt
from papertrail.nodes import run_data
from papertrail.nodes.plan import PLAN_FILE, read_plan
from papertrail.nodes.style_loop import (
    chain_final_version,
    chain_versions_folder,
    explain_stop,
    loop_report_path,
    read_loop_report,
)
from papertrail.schemas import CallRecord, DraftVersion, LoopReport, utc_now
from papertrail.store import CALLS_FILE, RunStore, file_sha256, input_hash, to_plain
from papertrail.text import CITE_RE, word_count

STAGE = "finalize"
STAGE_VERSION = 1
FINAL_FILE = "final.md"
FINAL_NUMBERED_FILE = "final_numbered.md"
REFERENCES_FILE = "references.json"
REPORT_FILE = "report.json"
OUTPUTS = (FINAL_FILE, FINAL_NUMBERED_FILE, REFERENCES_FILE, REPORT_FILE)
STATEMENT_PROMPT_ID = "ai_statement"


class FinalizeError(RuntimeError):
    """The run cannot be finalized (the message says why)."""


@dataclass
class FinalizeResult:
    report: dict[str, Any]
    version: DraftVersion
    references: list[Reference]
    reused: bool


# =========================================================================== pieces
def _model_name(spec: str) -> str:
    return spec.partition(":")[2] or spec


def statement_text(store: RunStore, *, strategy: str, n_sources: int) -> str:
    """The AI use statement with its variables filled in (docs/PROMPTS_V1.md §18). The model is the writer's
    (and the rewrite agent's too when strategy H revised the text with another model); the pipeline records no
    human spot check, so that clause stays empty."""
    models = store.read_manifest().models
    names = [_model_name(models.get("writer", config.model_for("writer")))]
    if strategy == "H":
        agent = _model_name(models.get("agent", config.model_for("agent")))
        if agent not in names:
            names.append(agent)
    return load_prompt(STATEMENT_PROMPT_ID).render(
        {"writer_model": " and ".join(names), "n_sources": n_sources, "human_check_clause": ""}
    )


def finalize_input_hash(store: RunStore, *, chain: str, strategy: str, statement: bool) -> str:
    prompt = load_prompt(STATEMENT_PROMPT_ID)
    return input_hash(
        stage=STAGE,
        stage_version=STAGE_VERSION,
        chain=chain,
        strategy=strategy,
        loop_report_sha256=file_sha256(store.path(loop_report_path(chain))),
        plan_sha256=file_sha256(store.path(PLAN_FILE)),
        v0_sha256=file_sha256(store.path(run_data.V0_FILE)),
        literature=run_data.literature_sha256(store),
        statement={"enabled": statement, "prompt": f"{prompt.ref}:{prompt.sha256}"},
    )


def _version_file(chain: str, version_id: str) -> str:
    if version_id == run_data.V0_ID:
        return run_data.V0_MARKDOWN_FILE
    return f"{chain_versions_folder(chain)}/{version_id}.md"


def _node_rows(nodes: Mapping[str, Mapping[str, Any]] | None) -> list[dict[str, Any]]:
    rows = []
    for name, record in (nodes or {}).items():
        rows.append(
            {
                "node": name,
                "stage": record.get("stage", name),
                "status": record.get("status"),
                "duration_s": float(record.get("duration_s", 0.0)),
                "cost_usd": float(record.get("cost_usd", 0.0)),
                "model_calls": int(record.get("model_calls", 0)),
                "cache_hits": int(record.get("cache_hits", 0)),
            }
        )
    return rows


def _attempt_rows(pipeline: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """One row per attempt of ``pipeline.json``; the attempt that is running now is the one finalizing."""
    rows = []
    attempts = list((pipeline or {}).get("attempts", []))
    for position, attempt in enumerate(attempts):
        nodes = attempt.get("nodes", {})
        status = attempt.get("status")
        if status == "running" and position == len(attempts) - 1:
            status = "finalizing"
        rows.append(
            {
                "attempt": attempt.get("attempt"),
                "command": attempt.get("command"),
                "started_at": attempt.get("started_at"),
                "status": status,
                "failures": list(attempt.get("failures", [])),
                "nodes_ran": [n for n, r in nodes.items() if r.get("status") == "ran"],
                "nodes_reused": [n for n, r in nodes.items() if r.get("status") == "reused"],
                "duration_s": round(sum(float(r.get("duration_s", 0.0)) for r in nodes.values()), 3),
                "cost_usd": round(sum(float(r.get("cost_usd", 0.0)) for r in nodes.values()), 6),
            }
        )
    return rows


def _targets(mode: str, attempts: Sequence[Mapping[str, Any]], run_cost: float) -> dict[str, Any]:
    params = config.mode_params(mode)
    seconds = round(sum(float(a.get("duration_s", 0.0)) for a in attempts), 3)
    minutes = round(seconds / 60, 2)
    return {
        "mode": mode,
        "target_minutes": params.target_minutes,
        "target_cost_usd": params.target_cost_usd,
        "measured_seconds": seconds,
        "measured_minutes": minutes,
        "measured_cost_usd": round(run_cost, 6),
        "time_met": minutes <= params.target_minutes,
        "cost_met": run_cost <= params.target_cost_usd,
        "note": (
            "Measured time is the sum of the recorded node durations of every attempt up to finalize (time "
            "spent waiting for a person is not included; a node cut short by a killed process is not "
            "recorded). Measured cost is every model call of the run in calls.jsonl."
        ),
    }


# =========================================================================== the stage
def run_finalize(
    store: RunStore,
    *,
    chain: str,
    strategy: str,
    nodes: Mapping[str, Mapping[str, Any]] | None = None,
    pipeline: Mapping[str, Any] | None = None,
    errors: Sequence[Mapping[str, Any]] | None = None,
) -> FinalizeResult:
    """Run (or reuse) the finalize stage of ``store``'s run (module docstring). ``nodes`` is the per-node
    table of the current invocation (graph state), ``pipeline`` the content of ``pipeline.json`` (settings and
    attempts), ``errors`` the failures the run survived; all three only go into ``report.json``. Raises
    :class:`FinalizeError` when the chain has not finished, ``FileNotFoundError`` when the run has no v0 or
    no chain, and ``ValueError`` for an invalid ``PAPERTRAIL_AI_STATEMENT``."""
    statement_on = config.ai_statement_enabled()
    if not store.exists(loop_report_path(chain)):
        raise FileNotFoundError(
            f"run {store.run_id} has no revision chain {chain!r} to finalize "
            f"({loop_report_path(chain)} is missing)"
        )
    h = finalize_input_hash(store, chain=chain, strategy=strategy, statement=statement_on)
    reuse = store.check_reuse(STAGE, input_hash=h)
    if reuse.reusable:
        report = store.read_json(REPORT_FILE)
        version = chain_final_version(store, chain)
        sources = run_data.run_sources(store)
        store.log_event(STAGE, "progress", f"Reusing the archived final draft and report: {reuse.reason}")
        return FinalizeResult(
            report=report,
            version=version,
            references=build_references(version.sections, sources),
            reused=True,
        )
    store.stage_started(STAGE, input_hash=h)
    started = time.monotonic()
    try:
        loop: LoopReport = read_loop_report(store, chain)
        if loop.status != "done":
            raise FinalizeError(
                f"revision chain {chain} of run {store.run_id} has not finished ({loop.status})"
            )
        version = chain_final_version(store, chain)
        plan = read_plan(store)
        sources = run_data.run_sources(store)
        references = build_references(version.sections, sources)
        statement = statement_text(store, strategy=strategy, n_sources=len(sources)) if statement_on else None
        store.log_event(
            STAGE,
            "start",
            f"Finalizing {version.version_id} of chain {chain}: {len(references)} cited source(s) numbered "
            "in order of first appearance, reference list built from the sources' metadata"
            + (
                "; the AI use statement is appended"
                if statement
                else "; no AI use statement (the setting is off)"
            ),
            {"version_id": version.version_id, "chain": chain, "references": len(references)},
        )
        keyed = paper_markdown(plan.title, version.sections, references, numbered=False, statement=statement)
        numbered = paper_markdown(
            plan.title, version.sections, references, numbered=True, statement=statement
        )
        cited = {reference.key for reference in references}
        uncited = [source.key for source in sources if source.key not in cited]
        references_doc = {
            "style": "numeric, in order of first citation; entries built by code from the sources' metadata",
            "version_id": version.version_id,
            "references": [reference.to_dict() for reference in references],
            "uncited_sources": [
                {"key": source.key, "title": source.title, "year": source.year}
                for source in sources
                if source.key in uncited
            ],
        }
        manifest = store.read_manifest()
        calls = store.read_jsonl(CALLS_FILE, CallRecord, missing_ok=True)
        run_cost = round(sum(call.cost_usd for call in calls), 6)
        rows = _node_rows(nodes)
        attempts = _attempt_rows(pipeline)
        words = {section.name: word_count(section.text) for section in version.sections}
        markers = sum(len(CITE_RE.findall(section.text)) for section in version.sections)
        report: dict[str, Any] = {
            "run_id": store.run_id,
            "task_id": manifest.brief.task_id,
            "area": manifest.brief.area,
            "mode": manifest.mode,
            "title": plan.title,
            "strategy": strategy,
            "chain": chain,
            "final_version_id": version.version_id,
            "final_version_strategy": version.strategy,
            "final_version_file": _version_file(chain, version.version_id),
            "stop_reason": loop.stop_reason,
            "stop_explanation": explain_stop(loop),
            "rounds": len(loop.rounds),
            "max_rounds": loop.max_rounds,
            "style_density": {"v0": loop.start.density, "final": loop.final.density},
            "words": {"total": sum(words.values()), "by_section": words},
            "citations": {"markers": markers, "cited_sources": len(references), "uncited_sources": uncited},
            "files": {
                "final": FINAL_FILE,
                "final_numbered": FINAL_NUMBERED_FILE,
                "references": REFERENCES_FILE,
            },
            "ai_statement": statement is not None,
            "models": dict(manifest.models),
            "settings": dict((pipeline or {}).get("settings", {})),
            "nodes": rows,
            "totals": {
                "duration_s": round(sum(row["duration_s"] for row in rows), 3),
                "cost_usd": round(sum(row["cost_usd"] for row in rows), 6),
                "model_calls": sum(row["model_calls"] for row in rows),
                "cache_hits": sum(row["cache_hits"] for row in rows),
                "scope": "the nodes of the invocation that finalized, before finalize itself",
            },
            "run_cost_usd": run_cost,
            "run_model_calls": len(calls),
            "targets": _targets(manifest.mode, attempts, run_cost),
            "attempts": attempts,
            "errors": [dict(error) for error in (errors or [])],
            "finalized_at": utc_now(),
            "finalize_seconds": round(time.monotonic() - started, 3),
        }
        report = to_plain(report)
        store.write_text(FINAL_FILE, keyed)
        store.write_text(FINAL_NUMBERED_FILE, numbered)
        store.write_json(REFERENCES_FILE, references_doc)
        store.write_json(REPORT_FILE, report)
    except Exception as exc:
        store.stage_failed(STAGE, error=f"{type(exc).__name__}: {exc}"[:1000], input_hash=h)
        store.log_event(STAGE, "error", f"Finalize failed: {type(exc).__name__}: {exc}"[:2000])
        raise
    store.stage_done(STAGE, input_hash=h, outputs=list(OUTPUTS))
    store.log_event(
        STAGE,
        "end",
        f"Final draft: {version.version_id} of chain {chain} ({sum(words.values())} words, {markers} "
        f"citation marker(s), {len(references)} reference(s), {len(uncited)} source(s) not cited); stop "
        f"reason {loop.stop_reason}; written to {FINAL_FILE} and {FINAL_NUMBERED_FILE}",
        {"final_version_id": version.version_id, "chain": chain, "stop_reason": loop.stop_reason},
    )
    return FinalizeResult(report=report, version=version, references=references, reused=False)


__all__ = [
    "FINAL_FILE",
    "FINAL_NUMBERED_FILE",
    "OUTPUTS",
    "REFERENCES_FILE",
    "REPORT_FILE",
    "STAGE",
    "FinalizeError",
    "FinalizeResult",
    "finalize_input_hash",
    "run_finalize",
    "statement_text",
]
