"""``uv run papertrail revise --run-id <id> --strategy O|G --rounds N [--chain NAME]`` (SPEC §11; step 09).

Runs a revision chain from the run's frozen v0 (:func:`papertrail.nodes.style_loop.run_revision_chain`) and
prints, per round: the density D before and after, the per-category breakdown, the work items with what
happened to each, the accepted and rejected counts with the distribution of rejection reasons, and the cost.
Then the stop reason, the final version and where the chain's records are.

The chain folder is ``runs/<id>/chains/<chain>/``; the chain is named after the strategy unless ``--chain``
says otherwise. Running the same command again reports the archived chain without any model call, or
continues it when more rounds are asked for after a ``max_rounds`` stop; a chain made with other inputs is
never replaced (D-061).
"""

from __future__ import annotations

import sys
import time
from typing import TextIO

from papertrail import config
from papertrail.llm import LLMError, LLMGateway
from papertrail.nodes import run_data
from papertrail.nodes.style_loop import (
    STRATEGY_LABELS,
    ChainConflict,
    ChainResult,
    ReviseArgumentError,
    ReviseError,
    RevisionOptions,
    chain_dir,
    chain_versions_folder,
    run_revision_chain,
)
from papertrail.schemas import CallRecord, RevisionRound, StyleScore
from papertrail.store import CALLS_FILE, ArchiveError, RunStore


def _categories(score: StyleScore) -> str:
    return ", ".join(f"{name} {value:g}" for name, value in score.by_category.items())


def print_score(label: str, score: StyleScore, out: TextIO) -> None:
    print(
        f"{label}: density {score.density:.2f} per 1,000 words ({score.weighted_total:g} weighted "
        f"issue(s) in {score.words} words)",
        file=out,
    )
    print(f"  by category: {_categories(score)}", file=out)


def print_round(record: RevisionRound, out: TextIO) -> None:
    kinds: dict[str, int] = {}
    for item in record.work_items:
        kinds[item["kind"]] = kinds.get(item["kind"], 0) + 1
    detail = ", ".join(f"{count} {kind}" for kind, count in sorted(kinds.items()))
    print("", file=out)
    print(
        f"Round {record.round} (from {record.parent_id}, D {record.score_before.density:.2f}): "
        f"{len(record.work_items)} work item(s)" + (f" ({detail})" if detail else ""),
        file=out,
    )
    findings = {item["target"]: item for item in record.work_items}
    for decision in record.decisions:
        item = findings.get(decision.target, {})
        rules = [f["rule"] for f in item.get("findings", [])]
        extra = len(item.get("sentence_findings", []))
        what = ", ".join(rules) or "no finding"
        if extra:
            what += f" + {extra} sentence-level finding(s)"
        codes = (decision.guard or {}).get("reason_codes", [])
        state = "accepted" if decision.accepted else "rejected: " + ", ".join(codes)
        after = "-" if decision.style_after is None else f"{decision.style_after:g}"
        print(
            f"    {decision.target:<26} [{what}] section weight {decision.style_before:g} -> {after}; "
            f"{state}",
            file=out,
        )
    reasons = ", ".join(f"{code} {count}" for code, count in record.rejection_reasons.items())
    print(
        f"  Candidates {record.candidates}: accepted {record.accepted}, rejected {record.rejected}"
        + (f" (reasons: {reasons})" if reasons else ""),
        file=out,
    )
    if record.score_after is not None and record.version_id is not None:
        drop = record.relative_drop
        change = f"{-drop:+.1%}" if drop is not None else "n/a"
        state = "accepted" if record.version_accepted else "NOT accepted (plateau: below the minimum gain)"
        print(
            f"  {record.version_id}: D {record.score_before.density:.2f} -> {record.score_after.density:.2f} "
            f"({change}); {state}",
            file=out,
        )
        print(f"  by category after: {_categories(record.score_after)}", file=out)
    else:
        print(f"  No version written ({record.outcome}).", file=out)
    print(
        f"  Cost ${record.cost_usd:.6f} ({record.model_calls} model call(s), {record.cache_hits} from the "
        f"cache), {record.elapsed_s:.1f} s",
        file=out,
    )


def stop_explanation(result: ChainResult) -> str:
    report = result.report
    last = report.rounds[-1] if report.rounds else None
    reason = report.stop_reason
    if reason == "target_reached":
        return f"the density {report.final.density:.2f} is at or below the target {report.target_density}"
    if reason == "no_work_items":
        return "the linter found nothing left to revise (no finding with a weight above 0)"
    if reason == "no_accepted_changes" and last is not None:
        return f"no candidate of round {last.round} passed the checks and the revision audit"
    if reason == "plateau" and last is not None and last.score_after is not None:
        drop = last.relative_drop or 0.0
        return (
            f"round {last.round} changed the density by {-drop:+.1%} ({last.score_before.density:.2f} -> "
            f"{last.score_after.density:.2f}), short of the required -{report.min_gain:.0%}; "
            f"{last.version_id} is archived with accepted=false"
        )
    if reason == "max_rounds":
        return f"ran the maximum of {report.max_rounds} round(s)"
    return str(reason)


def _calls_since(store: RunStore, start: int) -> list[CallRecord]:
    return store.read_jsonl(CALLS_FILE, CallRecord, missing_ok=True)[start:]


def run_revise_command(
    run_id: str,
    *,
    strategy: str,
    rounds: int | None = None,
    chain: str | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
    gateway: LLMGateway | None = None,
    options: RevisionOptions | None = None,
) -> int:
    """Returns 0 when the chain finished (any stop reason, including a plateau), 1 when it failed (the
    message says why and how to resume), 2 on unusable input (unknown run, no v0, bad arguments, a chain
    that exists with other inputs)."""
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    try:
        store = RunStore.open(run_id)
    except ArchiveError as exc:
        print(f"error: revise: {exc}", file=err)
        return 2
    if not run_data.v0_exists(store):
        print(
            f"error: revise: run {run_id} has no frozen v0 yet: run `papertrail draft --run-id {run_id}` "
            "first",
            file=err,
        )
        return 2
    manifest = store.read_manifest()
    if rounds is None:
        rounds = config.mode_params(manifest.mode).max_revision_rounds
    name = chain or strategy
    label = STRATEGY_LABELS.get(strategy, strategy)
    print(
        f"Run {store.run_id} (task {manifest.brief.task_id or '-'}): revision chain {name}, strategy "
        f"{strategy} ({label}), at most {rounds} round(s)",
        file=out,
    )
    started = time.monotonic()
    calls_start = len(store.read_jsonl(CALLS_FILE, missing_ok=True))
    try:
        result = run_revision_chain(
            store, gateway or LLMGateway(), strategy, rounds, chain=chain, options=options
        )
    except (ReviseArgumentError, ChainConflict, FileNotFoundError) as exc:
        print(f"error: revise: {exc}", file=err)
        return 2
    except ReviseError as exc:
        store.update_manifest(status="failed")
        print(f"error: revise: the revision chain {name} failed: {exc}", file=err)
        return 1
    except (LLMError, ArchiveError) as exc:
        store.update_manifest(status="failed")
        print(f"error: revise: the revision chain {name} failed: {type(exc).__name__}: {exc}", file=err)
        print(
            f"The chain folder keeps every finished round ({store.path(chain_dir(name))}); successful model "
            "calls are cached, so running the same command again resumes after the last finished round.",
            file=err,
        )
        return 1

    report = result.report
    if result.reused:
        print(
            "This chain was already run with the same inputs: reporting the archived chain; nothing is run "
            "again.",
            file=out,
        )
    elif report.rounds and result.new_rounds and result.new_rounds[0] > 1:
        print(f"Continued the archived chain from round {result.new_rounds[0]}.", file=out)
    target = report.target_density
    print(f"Target density: {'not set (no calibration yet)' if target is None else target}", file=out)
    print(f"Minimum gain per round: {report.min_gain:.0%}", file=out)
    print("", file=out)
    print_score("Start (v0)", report.start, out)
    for record in report.rounds:
        print_round(record, out)
    print("", file=out)
    print(f"Stop: {report.stop_reason} - {stop_explanation(result)}", file=out)
    final = result.final_version
    if final.version_id == run_data.V0_ID:
        where = store.path(run_data.V0_MARKDOWN_FILE)
    else:
        where = store.path(chain_versions_folder(name), f"{final.version_id}.md")
    print(
        f"Final version: {final.version_id} - {where} (D {report.final.density:.2f}; v0 "
        f"{report.start.density:.2f})",
        file=out,
    )
    print(
        f"Records: {store.path(chain_dir(name))} (loop_report.json, versions/, audit/, rejected/, scores/)",
        file=out,
    )
    calls = _calls_since(store, calls_start)
    cost = sum(c.cost_usd for c in calls)
    cached = sum(c.cache_hit for c in calls)
    totals = report.totals
    print("", file=out)
    print(
        f"Cost of this command: ${cost:.6f} ({len(calls)} model call(s), {cached} from the cache); the "
        f"chain's rounds cost ${float(totals.get('cost_usd', 0.0)):.6f} when they ran",
        file=out,
    )
    print(f"Time: {time.monotonic() - started:.1f} s", file=out)
    if not result.reused:
        store.update_manifest(status="interrupted")  # finalize (step 11) continues the run
    return 0
