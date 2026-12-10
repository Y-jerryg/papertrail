"""``uv run papertrail revise --run-id <id> --strategy O|G|H|R --rounds N [--chain NAME] [--keep-going]``
(SPEC §11; steps 09, 09B and 09C).

Runs a revision chain from the run's frozen v0 (:func:`papertrail.nodes.style_loop.run_revision_chain`) and
prints, per round: the density D before and after, the per-category breakdown, the work items with what
happened to each, the accepted and rejected counts with the distribution of rejection reasons, and the cost.
Then the stop reason, the final version and where the chain's records are.

Strategy H (step 09B) prints one line per body section instead: accepted or rolled back with the reasons, the
added, reworded and deleted sentences, the section's weighted style score before and after, the agent's tool
calls and turns, cost and time. After it comes a table that compares the run's O chain with the H chain on
the same v0 (full-text D, accepted share, new sentences, cost, time), read from both loop reports.

Strategy R (step 09C) prints one line per paragraph: which of its three candidates was accepted, or why none
was, then how many candidates were written and passed the deterministic checks, and the share of the
version's sentences that differ from v0. ``--keep-going`` (experiments only) runs a chain through plateaus.

The chain folder is ``runs/<id>/chains/<chain>/``; the chain is named after the strategy unless ``--chain``
says otherwise. Running the same command again reports the archived chain without any model call, or
continues it when more rounds are asked for after a ``max_rounds`` stop; a chain made with other inputs is
never replaced (D-061).
"""

from __future__ import annotations

import dataclasses
import sys
import time
from typing import Any, TextIO

from papertrail import config
from papertrail.llm import LLMError, LLMGateway
from papertrail.nodes import run_data
from papertrail.nodes.scout import stage_calls
from papertrail.nodes.style_loop import (
    STRATEGY_LABELS,
    ChainConflict,
    ChainResult,
    ReviseArgumentError,
    ReviseError,
    RevisionOptions,
    chain_dir,
    chain_stage,
    chain_versions_folder,
    explain_stop,
    loop_report_path,
    read_loop_report,
    run_revision_chain,
)
from papertrail.schemas import CallRecord, LoopReport, RevisionRound, StyleScore
from papertrail.store import CALLS_FILE, ArchiveError, RunStore, ledger_path, read_jsonl
from papertrail.tools.style_lint import DEFAULT_RULE_SET, RULE_SET_KEY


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


def _tool_counts_text(counts: dict[str, Any]) -> str:
    return ", ".join(f"{name} {count}" for name, count in sorted(counts.items())) or "none"


def print_h_round(record: RevisionRound, out: TextIO) -> None:
    """One round of strategy H: one line per body section, then the totals (step 09B)."""
    print("", file=out)
    print(
        f"Round {record.round} (from {record.parent_id}, D {record.score_before.density:.2f}): the rewrite "
        f"agent took {record.candidates} section(s); the abstract is kept as it is",
        file=out,
    )
    for decision in record.decisions:
        guard = decision.guard or {}
        agent = guard.get("agent", {})
        new = guard.get("new_sentences", [])
        reworded = sum(1 for entry in new if entry.get("kind") == "reworded")
        deleted = len(guard.get("deleted_sentences", []))
        after = "-" if decision.style_after is None else f"{decision.style_after:g}"
        if decision.accepted:
            state = (
                f"accepted: {guard.get('added_sentences', 0)} new sentence(s), {reworded} reworded cited "
                f"sentence(s), {deleted} deleted as unsupported"
            )
        else:
            state = "ROLLED BACK, original kept: " + " | ".join(decision.reasons)
        print(f"    {decision.target:<26} {state}", file=out)
        tools = _tool_counts_text(agent.get("tool_counts", {}))
        print(
            f"    {'':<26} section weight {decision.style_before:g} -> {after}; "
            f"{agent.get('tool_calls', 0)} tool call(s) ({tools}) in "
            f"{agent.get('model_turns', 0)} model turn(s); ${float(guard.get('cost_usd', 0.0)):.4f}; "
            f"{float(guard.get('elapsed_s', 0.0)):.1f} s",
            file=out,
        )
    reasons = ", ".join(f"{code} {count}" for code, count in record.rejection_reasons.items())
    print(
        f"  Sections {record.candidates}: accepted {record.accepted}, rolled back {record.rejected}"
        + (f" (reasons: {reasons})" if reasons else ""),
        file=out,
    )
    if record.score_after is not None and record.version_id is not None:
        drop = record.relative_drop
        change = f"{-drop:+.1%}" if drop is not None else "n/a"
        print(
            f"  {record.version_id}: D {record.score_before.density:.2f} -> {record.score_after.density:.2f} "
            f"({change}); accepted (strategy H: D is recorded, not a gate)",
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


def print_r_round(record: RevisionRound, out: TextIO) -> None:
    """One round of strategy R: one line per paragraph, then the totals (step 09C)."""
    print("", file=out)
    print(
        f"Round {record.round} (from {record.parent_id}, D {record.score_before.density:.2f}): "
        f"{record.candidates} paragraph(s) rewritten from claim cards",
        file=out,
    )
    for decision in record.decisions:
        guard = decision.guard or {}
        attempts = guard.get("candidates", [])
        detail = "; ".join(
            f"{a['candidate']} {a['status']}"
            + (f" ({', '.join(a['reason_codes'])})" if a["reason_codes"] else "")
            for a in attempts
        )
        if decision.accepted:
            state = f"accepted candidate {guard.get('accepted_candidate')}"
        else:
            state = "kept as it was (" + ", ".join(guard.get("reason_codes", [])) + ")"
        print(f"    {decision.target:<18} {state}" + (f" | candidates: {detail}" if detail else ""), file=out)
    reasons = ", ".join(f"{code} {count}" for code, count in record.rejection_reasons.items())
    print(
        f"  Paragraphs {record.candidates}: accepted {record.accepted}, kept as they were {record.rejected}"
        + (f" (reasons: {reasons})" if reasons else ""),
        file=out,
    )
    print(
        f"  Candidates written {record.candidates_generated}; passed the deterministic checks "
        f"{record.candidates_passed_checks}",
        file=out,
    )
    if record.score_after is not None and record.version_id is not None:
        drop = record.relative_drop
        change = f"{-drop:+.1%}" if drop is not None else "n/a"
        state = (
            "accepted (weighted issues did not rise)"
            if record.version_accepted
            else "NOT accepted (weighted issues rose)"
        )
        print(
            f"  {record.version_id}: D {record.score_before.density:.2f} -> {record.score_after.density:.2f} "
            f"({change}); {state}",
            file=out,
        )
        print(f"  by category after: {_categories(record.score_after)}", file=out)
        if record.rewrite_ratio is not None:
            print(
                f"  Rewrite ratio: {record.rewrite_ratio:.1%} of the version's sentences equal no sentence "
                "of v0 (reported only; no decision uses it)",
                file=out,
            )
    else:
        print(f"  No version written ({record.outcome}).", file=out)
    print(
        f"  Cost ${record.cost_usd:.6f} ({record.model_calls} model call(s), {record.cache_hits} from the "
        f"cache), {record.elapsed_s:.1f} s",
        file=out,
    )


def first_run_cost(store: RunStore, stage: str) -> float:
    """What the calls behind a chain cost when they were first made: a cache hit counts with the cost of the
    first paid call with the same cache key in the global ledger (a chain replayed from another chain's cache
    costs $0 itself, e.g. the acceptance chains of steps 09 and 09B)."""
    paid: dict[str, float] = {}
    for record in read_jsonl(ledger_path(), CallRecord, missing_ok=True):
        if not record.cache_hit and record.cache_key and record.cache_key not in paid:
            paid[record.cache_key] = record.cost_usd
    total = 0.0
    for call in stage_calls(store, stage):
        total += paid.get(call.cache_key or "", 0.0) if call.cache_hit else call.cost_usd
    return round(total, 6)


def chain_summary(store: RunStore, report: LoopReport) -> dict[str, Any]:
    """The numbers of the O-vs-H table for one finished chain."""
    rounds = report.rounds
    candidates = sum(r.candidates for r in rounds)
    accepted = sum(r.accepted for r in rounds)
    added = sum(
        int((d.guard or {}).get("added_sentences", 0)) for r in rounds for d in r.decisions if d.accepted
    )
    unit = "sections" if report.strategy == "H" else "work items"
    return {
        "chain": report.chain,
        "final": report.final_version_id,
        "start": report.start.density,
        "end": report.final.density,
        "accepted": accepted,
        "candidates": candidates,
        "unit": unit,
        "added": added,
        "cost": float(report.totals.get("cost_usd", sum(r.cost_usd for r in rounds))),
        "first_cost": first_run_cost(store, chain_stage(report.chain)),
        "elapsed": float(report.totals.get("elapsed_s", sum(r.elapsed_s for r in rounds))),
        "calls": int(report.totals.get("model_calls", sum(r.model_calls for r in rounds))),
    }


def print_comparison(store: RunStore, h_report: LoopReport, out: TextIO, *, o_chain: str = "O") -> None:
    """The O-vs-H table for the same v0 (step 09B acceptance), from both chains' loop reports."""
    print("", file=out)
    if not store.exists(loop_report_path(o_chain)):
        print(
            f"O vs H: run {store.run_id} has no chain {o_chain} to compare with; run `papertrail revise "
            f"--run-id {store.run_id} --strategy O` first",
            file=out,
        )
        return
    o_report = read_loop_report(store, o_chain)
    if o_report.status != "done":
        print(f"O vs H: chain {o_chain} has not finished (status {o_report.status}); no comparison", file=out)
        return
    print(
        f"O vs H on the same v0 ({loop_report_path(o_chain)} and {loop_report_path(h_report.chain)}):",
        file=out,
    )
    header = (
        f"  {'chain':<8} {'final':<9} {'full-text D (v0 -> final)':<27} {'accepted':<22} {'new sent.':>9} "
        f"{'cost as run':>12} {'first-run cost':>15} {'time as run':>12} {'calls':>6}"
    )
    print(header, file=out)
    for summary in (chain_summary(store, o_report), chain_summary(store, h_report)):
        change = 1 - summary["end"] / summary["start"] if summary["start"] else 0.0
        d_text = f"{summary['start']:.2f} -> {summary['end']:.2f} ({-change:+.1%})"
        share = summary["accepted"] / summary["candidates"] if summary["candidates"] else 0.0
        accepted = f"{summary['accepted']}/{summary['candidates']} {summary['unit']} ({share:.0%})"
        print(
            f"  {summary['chain']:<8} {summary['final']:<9} {d_text:<27} {accepted:<22} "
            f"{summary['added']:>9} "
            f"{'$' + format(summary['cost'], '.6f'):>12} {'$' + format(summary['first_cost'], '.6f'):>15} "
            f"{summary['elapsed']:>10.1f} s {summary['calls']:>6}",
            file=out,
        )
    print(
        "  (cost as run: what the chain's own calls cost, $0 for calls served from the cache; first-run "
        "cost: the same calls priced when they were first made; time as run: the chain's own rounds)",
        file=out,
    )


def stop_explanation(result: ChainResult) -> str:
    return explain_stop(result.report)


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
    keep_going: bool = False,
    lint_rules: str | None = None,
) -> int:
    """Returns 0 when the chain finished (any stop reason, including a plateau), 1 when it failed (the
    message says why and how to resume), 2 on unusable input (unknown run, no v0, bad arguments, a chain
    that exists with other inputs). ``lint_rules`` "v2" scores and revises with style rule set v2 (the lint
    v2 experiment); None or "v1" leaves everything as it was."""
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
    if rounds is None:  # H: 1 round by default (SPEC §9 "策略 H"); R: 2 (step 09C); O, G: the mode's limit
        rounds = {
            "H": config.HUMANIZER_DEFAULT_ROUNDS,
            "R": config.REAUTHOR_DEFAULT_ROUNDS,
        }.get(strategy, config.mode_params(manifest.mode).max_revision_rounds)
    if lint_rules is not None and lint_rules != DEFAULT_RULE_SET:
        base = options or RevisionOptions()
        options = dataclasses.replace(
            base, lint_config={**(base.lint_config or {}), RULE_SET_KEY: lint_rules}
        )
    name = chain or strategy
    label = STRATEGY_LABELS.get(strategy, strategy)
    print(
        f"Run {store.run_id} (task {manifest.brief.task_id or '-'}): revision chain {name}, strategy "
        f"{strategy} ({label}), at most {rounds} round(s)"
        + ("; --keep-going: an experiment chain that does not stop at a plateau" if keep_going else ""),
        file=out,
    )
    if (
        options is not None
        and (options.lint_config or {}).get(RULE_SET_KEY, DEFAULT_RULE_SET) != DEFAULT_RULE_SET
    ):
        print(f"Style rules: {options.lint_config[RULE_SET_KEY]} (lint v2 experiment)", file=out)
    started = time.monotonic()
    calls_start = len(store.read_jsonl(CALLS_FILE, missing_ok=True))
    try:
        result = run_revision_chain(
            store,
            gateway or LLMGateway(),
            strategy,
            rounds,
            chain=chain,
            options=options,
            keep_going=keep_going,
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
    if strategy == "H":
        print(
            "Round acceptance (strategy H): the round's version is accepted when at least one section passed "
            "every check; D is recorded, not a gate (D-070)",
            file=out,
        )
    elif strategy == "R":
        print(
            "Round acceptance (strategy R): the round's version is accepted when the weighted issue count of "
            f"the full text did not rise; the chain stops when D gains less than {report.min_gain:.0%}",
            file=out,
        )
    else:
        print(f"Minimum gain per round: {report.min_gain:.0%}", file=out)
    if report.keep_going:
        print(
            "Keep going: on. A version that misses the rule is still the input of the next round; the final "
            "version is the last one that met it.",
            file=out,
        )
    print("", file=out)
    print_score("Start (v0)", report.start, out)
    for record in report.rounds:
        if strategy == "H":
            print_h_round(record, out)
        elif strategy == "R":
            print_r_round(record, out)
        else:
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
    extra = {
        "H": ", agent_traces/, agent_messages/, new_sentences/, system_prompt.md",
        "R": ", cards/, candidates/",
    }.get(strategy, "")
    print(
        f"Records: {store.path(chain_dir(name))} (loop_report.json, versions/, audit/, rejected/, scores/"
        f"{extra})",
        file=out,
    )
    if strategy == "H":
        print_comparison(store, report, out)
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
