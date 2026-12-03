"""``uv run papertrail draft --run-id <id>`` (SPEC §11; build step 07).

Continues a run whose idea has been chosen (``papertrail ideate``) up to the frozen v0: the plan, draft and
verify stages, each reused when its inputs are unchanged (cross-process resume, SPEC §5). Prints the plan, the
words of every section against its budget, the verification summary (cited sentences, audit verdicts, repaired
and deleted sentences), where v0 is, and the cost and time of the command.

Once v0 exists and the verify stage is done, the command only reports the archived result: v0 is frozen, so
nothing is run again, even if prompts or settings changed since (D-054).
"""

from __future__ import annotations

import sys
import time
from typing import Any, TextIO

from papertrail.llm import BudgetExceeded, LLMError, LLMGateway
from papertrail.nodes import run_data
from papertrail.nodes.draft import DRAFT_REPORT_FILE, DraftError, DraftOptions, run_draft
from papertrail.nodes.plan import PLAN_REPORT_FILE, PlanError, PlanOptions, read_plan, run_plan
from papertrail.nodes.verify import (
    SUPPORT_AUDIT_FILE,
    VERIFY_REPORT_FILE,
    VerifyError,
    VerifyOptions,
    run_verify,
)
from papertrail.schemas import SECTION_NAMES, CallRecord, IdeaChoice, PaperPlan
from papertrail.store import CALLS_FILE, ArchiveError, RunStore

STAGES = ("plan", "draft", "verify")


# =========================================================================== printing
def _counts(counts: dict[str, int]) -> str:
    return ", ".join(f"{key} {value}" for key, value in counts.items()) or "none"


def budget_status(words: int, budget: tuple[int, int] | list[int]) -> str:
    """ "within" or how far outside the budget a section is, in percent of the bound it crosses."""
    low, high = budget
    if words < low:
        return f"{(low - words) / low:.1%} under the minimum"
    if words > high:
        return f"{(words - high) / high:.1%} over the maximum"
    return "within"


def print_header(store: RunStore, choice: IdeaChoice, out: TextIO) -> None:
    manifest = store.read_manifest()
    brief = manifest.brief
    idea = choice.idea
    print(f"Run {store.run_id} (task {brief.task_id or '-'}, mode {manifest.mode}): draft", file=out)
    how = "the --auto rule" if choice.chosen_by == "auto" else f"the user ({choice.method})"
    novelty = idea.novelty
    if novelty is None:
        verdict = "novelty not checked"
    else:
        score = f"{novelty.score}/5" if novelty.score is not None else "no score"
        verdict = (
            f"novelty {novelty.status} {score}; closest prior: {', '.join(novelty.closest_prior) or '-'}"
        )
    print(f"Idea: {idea.id} '{idea.title}' (chosen by {how}); {verdict}", file=out)
    for warning in choice.warnings:
        print(f"  Warning: {warning}", file=out)
    if choice.novelty_claim_forbidden:
        print("  Novelty claims are forbidden: the text is checked for them.", file=out)


def print_plan(plan: PaperPlan, report: dict[str, Any], reused: bool, out: TextIO) -> None:
    state = "reused from the archive" if reused else "generated now"
    print("", file=out)
    print(f"Plan ({report['prompt']}, {report['model']}; {state}): '{plan.title}'", file=out)
    per_section = ", ".join(f"{name} {count}" for name, count in report["claims_per_section"].items())
    print(
        f"  Claims: {len(plan.all_claims())} ({per_section}); kinds: {_counts(report['claim_kinds'])}",
        file=out,
    )
    terms = "; ".join(f"{concept}: {name}" for concept, name in plan.terminology.items()) or "none"
    print(f"  Terminology: {terms}", file=out)
    print(f"  Protected terms: {', '.join(plan.protected_terms) or 'none'}", file=out)
    attempts = report.get("attempts", [])
    if len(attempts) > 1:
        print(f"  The first reply was re-asked once ({len(attempts[0]['problems'])} problem(s)):", file=out)
        for problem in attempts[0]["problems"]:
            print(f"    {problem}", file=out)
    for item in report.get("dropped_claims", []):
        print(
            f"  Dropped {item['section']} claim {item['position']} ('{item['text']}'): "
            + "; ".join(item["problems"]),
            file=out,
        )
    for warning in report.get("warnings", []):
        print(f"  Warning: {warning}", file=out)


def print_draft(report: dict[str, Any], reused: bool, out: TextIO) -> None:
    state = "reused from the archive" if reused else "generated now"
    prompts = report["prompts"]
    print("", file=out)
    print(
        f"Draft ({prompts['section_write']}, {prompts['abstract_write']}, {report['model']}; {state}): "
        f"{report['words_total']} words before verification",
        file=out,
    )
    print(f"  {'section':<13} {'words':>5}  {'budget':<8}  status", file=out)
    for name, item in report["sections"].items():
        low, high = item["budget"]
        status = budget_status(item["words"], item["budget"])
        if item["rewritten"]:
            first = item["attempts"][0]["problems"]
            status += "; rewritten once (" + "; ".join(first) + ")"
        if item["warnings"]:
            status += "; left after the rewrite: " + "; ".join(item["warnings"])
        print(f"  {name:<13} {item['words']:>5}  {f'{low}-{high}':<8}  {status}", file=out)


def print_verification(report: dict[str, Any], reused: bool, out: TextIO) -> None:
    summary = report["summary"]
    state = "reused from the archive" if reused else "run now"
    prompts = report["prompts"]
    print("", file=out)
    print(
        f"Verification (verify_citations; {prompts['support_audit']} on {report['models']['judge']}, "
        "batches of "
        f"{report['batch_size']}; {prompts['repair']} on {report['models']['writer']}; {state}):",
        file=out,
    )
    print(
        f"  Draft: {summary['sentences_draft']} sentences, {summary['cited_sentences_draft']} cited", file=out
    )
    errors = summary["errors_draft"]
    print(
        f"  Deterministic errors in the draft: {sum(errors.values())} ({_counts(errors)}); warnings: "
        f"{sum(summary['warnings_draft'].values())} ({_counts(summary['warnings_draft'])})",
        file=out,
    )
    print(f"  Audit verdicts (draft): {_counts(summary['verdicts_draft'])}", file=out)
    print(
        f"  Repair round: {summary['problem_sentences']} problem sentence(s): {summary['repaired']} "
        "repaired, "
        f"{summary['deleted_in_repair_round']} deleted",
        file=out,
    )
    if summary["reaudited_sentences"]:
        print(
            f"  Re-audit of {summary['reaudited_sentences']} repaired sentence(s): "
            f"{_counts(summary['verdicts_reaudit'])}",
            file=out,
        )
    for item in report["repair"]["items"]:
        if item["outcome"] == "repaired":
            print(f"    repaired {item['sentence_id']}: '{item['text']}'", file=out)
            print(f"      -> '{' '.join(item['new_sentences'])}'", file=out)
        else:
            print(f"    deleted {item['sentence_id']}: '{item['text']}'", file=out)
            print(f"      because {item['reason']}", file=out)
    for item in report.get("final_deletions", []):
        print(
            f"    deleted in the final check {item['sentence_id']}: '{item['text']}' ({item['reason']})",
            file=out,
        )
    print(f"  Deleted sentences in total: {summary['deleted']}", file=out)
    print(
        f"  v0: {summary['cited_sentences_v0']} cited sentences; verdicts {_counts(summary['verdicts_v0'])}; "
        f"{summary['partial_flagged']} partial sentence(s) flagged for spot checks in {SUPPORT_AUDIT_FILE}",
        file=out,
    )
    warnings = summary["warnings_v0"]
    print(f"  Warnings left in v0: {sum(warnings.values())} ({_counts(warnings)})", file=out)
    findings = [f for f in report["checks"]["v0"].get("findings", []) if f["warnings"]]
    for finding in findings:
        for warning in finding["warnings"]:
            print(f"    {finding['sentence_id']}: {warning['message']}", file=out)


def print_v0(store: RunStore, report: dict[str, Any], out: TextIO) -> None:
    summary = report["summary"]
    words = report["words"]
    print("", file=out)
    print(
        f"v0 (frozen, strategy {report['v0_strategy']}): {store.path(run_data.V0_MARKDOWN_FILE)} - "
        f"{summary['words_v0_total']} words (draft: {summary['words_draft_total']})",
        file=out,
    )
    print(f"  {'section':<13} {'words':>5}  {'budget':<8}  vs budget", file=out)
    for name in SECTION_NAMES:
        if name not in words["v0"]:
            continue
        low, high = words["budgets"][name]
        count = words["v0"][name]
        print(f"  {name:<13} {count:>5}  {f'{low}-{high}':<8}  {budget_status(count, (low, high))}", file=out)


# =========================================================================== the command
def _calls_since(store: RunStore, start: int) -> list[CallRecord]:
    return store.read_jsonl(CALLS_FILE, CallRecord, missing_ok=True)[start:]


def run_draft_command(
    run_id: str,
    *,
    out: TextIO | None = None,
    err: TextIO | None = None,
    gateway: LLMGateway | None = None,
    plan_options: PlanOptions | None = None,
    draft_options: DraftOptions | None = None,
    verify_options: VerifyOptions | None = None,
) -> int:
    """Returns 0 when v0 exists (made now or earlier), 1 when a stage failed (the message says which and how
    to resume), 2 on unusable input (unknown run, no idea chosen yet)."""
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    try:
        store = RunStore.open(run_id)
    except ArchiveError as exc:
        print(f"error: draft: {exc}", file=err)
        return 2
    try:
        choice = run_data.run_choice(store)
    except FileNotFoundError as exc:
        print(f"error: draft: {exc}", file=err)
        return 2
    except ArchiveError as exc:
        print(f"error: draft: the run's chosen idea or literature cannot be read: {exc}", file=err)
        return 2
    started = time.monotonic()
    calls_start = len(store.read_jsonl(CALLS_FILE, missing_ok=True))
    print_header(store, choice, out)
    verify_done = store.read_manifest().stage_status.get("verify")
    if run_data.v0_exists(store) and verify_done is not None and verify_done.status == "done":
        print(
            "v0 is frozen: reporting the archived plan, draft and verification; nothing is run again.",
            file=out,
        )
        print_plan(read_plan(store), store.read_json(PLAN_REPORT_FILE), True, out)
        print_draft(store.read_json(DRAFT_REPORT_FILE), True, out)
        report = store.read_json(VERIFY_REPORT_FILE)
        store.read_json(SUPPORT_AUDIT_FILE)  # the audit file must still be readable
        print_verification(report, True, out)
        run_data.read_v0(store)  # the text hash of v0 is checked on reading
        print_v0(store, report, out)
        stage_costs = _stage_costs(store)
        _print_cost(store, calls_start, stage_costs, started, out)
        return 0
    store.update_manifest(status="running")
    gateway = gateway or LLMGateway()
    stage = "plan"
    try:
        plan_result = run_plan(store, gateway, plan_options)
        print_plan(plan_result.plan, plan_result.report, plan_result.reused, out)
        stage = "draft"
        draft_result = run_draft(store, gateway, draft_options)
        print_draft(draft_result.report, draft_result.reused, out)
        stage = "verify"
        verify_result = run_verify(store, gateway, verify_options)
    except (BudgetExceeded, LLMError, PlanError, DraftError, VerifyError, ArchiveError) as exc:
        store.update_manifest(status="failed")
        print(f"error: draft: the {stage} stage failed: {type(exc).__name__}: {exc}", file=err)
        print(
            f"The run folder keeps what was done (events.jsonl, calls.jsonl): {store.root}. Finished stages "
            "and successful model calls are reused, so running "
            f"`papertrail draft --run-id {store.run_id}` again repeats only what failed.",
            file=err,
        )
        return 1
    print_verification(verify_result.report, verify_result.reused, out)
    print_v0(store, verify_result.report, out)
    _print_cost(store, calls_start, _stage_costs(store), started, out)
    store.update_manifest(status="interrupted")  # not "completed": the style loop continues the run (step 09)
    store.log_event(
        "draft_command",
        "interrupt",
        "Stopped after verify: v0 is frozen; the revision loop of step 09 continues the run from v0",
    )
    return 0


def _stage_costs(store: RunStore) -> dict[str, float]:
    costs: dict[str, float] = {}
    for name, relpath in (
        ("plan", PLAN_REPORT_FILE),
        ("draft", DRAFT_REPORT_FILE),
        ("verify", VERIFY_REPORT_FILE),
    ):
        if store.exists(relpath):
            costs[name] = float(store.read_json(relpath).get("totals", {}).get("cost_usd", 0.0))
    return costs


def _print_cost(
    store: RunStore, calls_start: int, stage_costs: dict[str, float], started: float, out: TextIO
) -> None:
    calls = _calls_since(store, calls_start)
    cost = sum(c.cost_usd for c in calls)
    cached = sum(c.cache_hit for c in calls)
    total = sum(stage_costs.values())
    parts = ", ".join(f"{name} ${value:.6f}" for name, value in stage_costs.items())
    print("", file=out)
    print(
        f"Cost of this command: ${cost:.6f} ({len(calls)} model call(s), {cached} from the cache); the three "
        f"stages cost ${total:.6f} when they last ran ({parts})",
        file=out,
    )
    print(f"Time: {time.monotonic() - started:.1f} s", file=out)
    print(f"Next: uv run papertrail lint --file {store.path(run_data.V0_MARKDOWN_FILE)}", file=out)
