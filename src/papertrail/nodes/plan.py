"""``plan`` stage (SPEC §8; build step 07): the outline of the paper (``PaperPlan``) for the chosen idea.

One ``plan`` call (role writer) returns the title, the shared terminology, the protected terms and, for each
body section (introduction, related_work, methodology, experiments, conclusion), a goal and 4 to 8 claims with
their kind and evidence ids. The abstract has no plan of its own: the draft stage writes it last, from the
sections.

The prompt shows the chosen idea with its novelty check (status, score, rationale and the closest prior work
with titles), the ``novelty_claim_forbidden`` flag and the warnings recorded when it was picked (D-051), so
that
Related Work positions the idea against the closest prior work, and an idea judged ``likely_already_done`` is
presented as a re-examination. The evidence table is the run's whole verified evidence (scout and novelty
check, read through :mod:`papertrail.nodes.run_data`).

Code checks the reply (:func:`check_plan_draft`) and re-asks once with the concrete problems
(``check_retry``):

- structure: every body section exactly once (otherwise the stage fails after the re-ask);
- claims: a ``literature_fact`` / ``observed_external_result`` claim lists evidence; every evidence id exists
  in
  this run and passed the verbatim check; the experiments section holds only ``planned_experiment`` and
  ``hypothesis`` claims; ``observed_system_result`` only when the brief has ``user_results``; no novelty claim
  when the idea was judged likely already done. A claim that still breaks one of these rules after the
  re-ask is dropped (event, ``plan_report.json``, ``eval/failures.jsonl``); a section left without claims
  fails
  the stage;
- soft rules, reported as warnings after the re-ask: 4 to 8 claims per section; Related Work cites the closest
  prior work that has evidence; a terminology concept named twice (the first name is kept); a novelty word in
  a claim of an idea that may still claim novelty.

The result goes through ``schemas.plan_from_draft`` (claim ids, initial support statuses, word budgets) and is
written as ``plan.json`` with the contract context (brief and evidence), so the contract rules hold on disk.
Artefacts: ``plan.json`` and ``plan_report.json`` (prompt, attempts with their problems, dropped claims,
warnings, cost).
"""

from __future__ import annotations

import json
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

from papertrail import config
from papertrail.llm import LLMGateway, load_prompt
from papertrail.nodes import run_data
from papertrail.nodes.checked import CHECK_RETRY_PROMPT_ID, ask_checked, clip, prompt_fingerprints
from papertrail.nodes.scout import stage_calls
from papertrail.schemas import (
    BODY_SECTION_NAMES,
    EVIDENCE_REQUIRED_KINDS,
    Brief,
    ClaimDraft,
    Evidence,
    IdeaChoice,
    PaperPlan,
    PlanDraft,
    SectionPlanDraft,
    Source,
    TermDraft,
    contract_context,
    plan_from_draft,
)
from papertrail.store import BRIEF_FILE, RunStore, append_failure_once, file_sha256, input_hash
from papertrail.tools.citations import NOVELTY_RE

STAGE = "plan"
STAGE_VERSION = 1
PLAN_FILE = "plan.json"
PLAN_REPORT_FILE = "plan_report.json"
PROMPT_ID = "plan"
PROMPT_IDS = (PROMPT_ID, CHECK_RETRY_PROMPT_ID)
OUTPUTS = (PLAN_FILE, PLAN_REPORT_FILE)
#: Claim kinds allowed in the experiments section (SPEC §8: nothing there may read as a result).
EXPERIMENT_KINDS = frozenset({"planned_experiment", "hypothesis"})


class PlanError(RuntimeError):
    """The plan stage cannot produce a usable outline (the message says why)."""


@dataclass(frozen=True)
class PlanOptions:
    """Claims per section asked for and the word budget of every body section (default: ``config``)."""

    min_claims: int = config.PLAN_MIN_CLAIMS
    max_claims: int = config.PLAN_MAX_CLAIMS
    word_budgets: Mapping[str, tuple[int, int]] = field(
        default_factory=lambda: {name: config.SECTION_WORD_BUDGETS[name] for name in BODY_SECTION_NAMES}
    )


@dataclass
class PlanStageResult:
    plan: PaperPlan
    report: dict[str, Any]
    reused: bool


# =========================================================================== text for the prompt
def evidence_rows(evidence: Sequence[Evidence]) -> str:
    """Rows ``evidence id | source key | kind | paraphrase | quote`` of the verified evidence."""
    return "\n".join(
        f'{e.id} | {e.source_key} | {e.kind} | {e.paraphrase} | "{e.quote}"'
        for e in evidence
        if e.verbatim_ok
    )


def source_rows(sources: Sequence[Source], evidence: Sequence[Evidence]) -> str:
    """Rows ``key | year | title`` of the sources that have evidence (only those can be cited)."""
    cited = {e.source_key for e in evidence if e.verbatim_ok}
    return "\n".join(
        f"{s.key} | {s.year if s.year is not None else 'year unknown'} | {s.title}"
        for s in sources
        if s.key in cited
    )


def idea_payload(choice: IdeaChoice, sources: Sequence[Source]) -> dict[str, Any]:
    """The chosen idea with its novelty check, the closest prior work named with year and title."""
    idea = choice.idea
    by_key = {s.key: s for s in sources}
    novelty = idea.novelty
    payload: dict[str, Any] = {
        "id": idea.id,
        "title": idea.title,
        "one_line": idea.one_line,
        "gap": idea.gap,
        "gap_evidence_ids": idea.gap_evidence_ids,
        "method_sketch": idea.method_sketch,
        "planned_evaluation": idea.planned_evaluation,
        "risks": idea.risks,
    }
    if novelty is not None:
        payload["novelty_check"] = {
            "status": novelty.status,
            "score": novelty.score,
            "rationale": novelty.rationale,
            "closest_prior": [
                {
                    "key": key,
                    "year": by_key[key].year if key in by_key else None,
                    "title": by_key[key].title if key in by_key else None,
                }
                for key in novelty.closest_prior
            ],
        }
    payload["novelty_claim_forbidden"] = choice.novelty_claim_forbidden
    payload["warnings"] = choice.warnings
    return payload


def plan_variables(
    brief: Brief, choice: IdeaChoice, sources: Sequence[Source], evidence: Sequence[Evidence]
) -> dict[str, Any]:
    return {
        "idea_json": json.dumps(idea_payload(choice, sources), ensure_ascii=False, indent=2),
        "sources": source_rows(sources, evidence),
        "evidence_table": evidence_rows(evidence),
        "user_results": brief.user_results or "none",
    }


# =========================================================================== checking the reply
@dataclass
class PlanCheck:
    """Problems of a ``PlanDraft``: ``structural`` ones cannot be fixed by dropping claims; ``claims`` maps
    (section, 0-based claim position) to the problems of that claim; ``soft`` ones are only reported after
    the re-ask."""

    structural: list[str] = field(default_factory=list)
    claims: dict[tuple[str, int], list[str]] = field(default_factory=dict)
    soft: list[str] = field(default_factory=list)
    claim_texts: dict[tuple[str, int], str] = field(default_factory=dict)

    def messages(self) -> list[str]:
        lines = list(self.structural)
        for (section, position), problems in self.claims.items():
            text = clip(self.claim_texts.get((section, position), ""), 90)
            lines.append(f"{section} claim {position + 1} ('{text}'): " + "; ".join(problems))
        lines.extend(self.soft)
        return lines


def closest_prior_with_evidence(choice: IdeaChoice, evidence: Sequence[Evidence]) -> list[str]:
    """Keys of the closest prior work (novelty check) that have evidence, so that a claim can cite them."""
    novelty = choice.idea.novelty
    if novelty is None:
        return []
    keys = {e.source_key for e in evidence if e.verbatim_ok}
    return [key for key in novelty.closest_prior if key in keys]


def check_plan_draft(
    draft: PlanDraft,
    *,
    evidence_index: Mapping[str, Evidence],
    user_results: bool,
    novelty_forbidden: bool,
    closest_prior: Sequence[str],
    options: PlanOptions,
) -> PlanCheck:
    """Every problem of a plan reply (module docstring). Evidence ids must match exactly, apart from
    surrounding white space."""
    check = PlanCheck()
    names = [section.section for section in draft.sections]
    for name in BODY_SECTION_NAMES:
        count = names.count(name)
        if count == 0:
            check.structural.append(f"the plan has no {name} section; give all five sections")
        elif count > 1:
            check.structural.append(f"section {name} appears {count} times; give each section once")
    concepts = [term.concept for term in draft.terminology]
    repeated = sorted({c for c in concepts if concepts.count(c) > 1})
    if repeated:
        check.soft.append(
            f"terminology names the concept(s) {repeated} more than once; name each concept once"
        )
    for section in draft.sections:
        claims = section.claims
        if not options.min_claims <= len(claims) <= options.max_claims:
            check.soft.append(
                f"section {section.section} has {len(claims)} claims; give {options.min_claims} to "
                f"{options.max_claims}"
            )
        for position, claim in enumerate(claims):
            problems = _claim_problems(
                section.section,
                claim,
                evidence_index=evidence_index,
                user_results=user_results,
                novelty_forbidden=novelty_forbidden,
            )
            if problems:
                check.claims[(section.section, position)] = problems
                check.claim_texts[(section.section, position)] = claim.text
            elif not novelty_forbidden and (match := NOVELTY_RE.search(claim.text)):
                check.soft.append(
                    f"{section.section} claim {position + 1} claims novelty ({match.group(0)!r}); the "
                    "novelty "
                    "check is not proof of novelty, so do not call the idea novel or the first"
                )
    related = [s for s in draft.sections if s.section == "related_work"]
    if related:
        cited_sources = {
            evidence_index[eid.strip()].source_key
            for claim in related[0].claims
            for eid in claim.evidence_ids
            if eid.strip() in evidence_index
        }
        for key in closest_prior:
            if key not in cited_sources:
                check.soft.append(
                    f"related_work cites no evidence of {key}, which the novelty check named as closest "
                    "prior "
                    "work; add a literature_fact claim about it (with its evidence ids) and a proposal claim "
                    "saying how the idea differs"
                )
    return check


def _claim_problems(
    section: str,
    claim: ClaimDraft,
    *,
    evidence_index: Mapping[str, Evidence],
    user_results: bool,
    novelty_forbidden: bool,
) -> list[str]:
    problems: list[str] = []
    if claim.kind in EVIDENCE_REQUIRED_KINDS and not claim.evidence_ids:
        problems.append(f"a {claim.kind} claim must list at least one evidence id")
    for evidence_id in dict.fromkeys(claim.evidence_ids):
        found = evidence_index.get(evidence_id.strip())
        if found is None:
            problems.append(
                f"cites {evidence_id}, which is not in the evidence table; use ids exactly as listed"
            )
        elif not found.verbatim_ok:
            problems.append(
                f"cites {evidence_id}, whose quote failed the verbatim check; it must not be cited"
            )
    if section == "experiments" and claim.kind not in EXPERIMENT_KINDS:
        problems.append(
            "the experiments section may only hold planned_experiment and hypothesis claims, not "
            f"{claim.kind}"
        )
    if claim.kind == "observed_system_result" and not user_results:
        problems.append(
            "observed_system_result is only for results the user has actually obtained, and none are given"
        )
    if novelty_forbidden and (match := NOVELTY_RE.search(claim.text)):
        problems.append(
            f"claims novelty ({match.group(0)!r}), but the idea was judged likely already done: present it "
            "as "
            "a re-examination"
        )
    return problems


def _failure_type(problems: Sequence[str]) -> str:
    text = " ".join(problems)
    if "experiments section" in text or "observed_system_result" in text:
        return "status_upgrade"
    if "evidence" in text:
        return "claim_unsupported"
    return "other"


def clean_plan_draft(draft: PlanDraft, check: PlanCheck) -> tuple[PlanDraft, list[dict[str, Any]], list[str]]:
    """The reply without the claims that still break a rule, sections in canonical order, evidence ids
    stripped and de-duplicated, each terminology concept once. Returns (draft, dropped claims, notes)."""
    dropped: list[dict[str, Any]] = []
    notes: list[str] = []
    sections: list[SectionPlanDraft] = []
    for section in sorted(draft.sections, key=lambda s: BODY_SECTION_NAMES.index(s.section)):
        kept: list[ClaimDraft] = []
        for position, claim in enumerate(section.claims):
            problems = check.claims.get((section.section, position))
            if problems:
                dropped.append(
                    {
                        "section": section.section,
                        "position": position + 1,
                        "text": claim.text,
                        "kind": claim.kind,
                        "evidence_ids": claim.evidence_ids,
                        "problems": problems,
                    }
                )
                continue
            ids = list(dict.fromkeys(eid.strip() for eid in claim.evidence_ids))
            kept.append(claim.model_copy(update={"evidence_ids": ids}))
        sections.append(section.model_copy(update={"claims": kept}))
    terms: list[TermDraft] = []
    seen: set[str] = set()
    for term in draft.terminology:
        if term.concept in seen:
            notes.append(f"terminology concept {term.concept!r} named twice; kept the first name")
            continue
        seen.add(term.concept)
        terms.append(term)
    cleaned = draft.model_copy(update={"sections": sections, "terminology": terms})
    return cleaned, dropped, notes


# =========================================================================== the stage
def plan_input_hash(store: RunStore, brief: Brief, gateway: LLMGateway, options: PlanOptions) -> str:
    return input_hash(
        stage=STAGE,
        stage_version=STAGE_VERSION,
        brief=brief,
        idea_sha256=file_sha256(store.path(run_data.IDEA_FILE)),
        literature=run_data.literature_sha256(store),
        prompts=prompt_fingerprints(PROMPT_IDS),
        model=gateway.model_for("writer"),
        options=asdict(options),
    )


def read_plan(store: RunStore) -> PaperPlan:
    """``plan.json`` of the run, checked against the run's brief and evidence (the contract rules)."""
    brief = store.read_json(BRIEF_FILE, Brief)
    context = contract_context(brief=brief, evidence=run_data.run_evidence(store))
    return store.read_json(PLAN_FILE, PaperPlan, context=context)


def protected_terms(store: RunStore) -> list[str]:
    """The plan's protected terms (names and acronyms the revision guard keeps, step 09)."""
    return list(read_plan(store).protected_terms)


def run_plan(store: RunStore, gateway: LLMGateway, options: PlanOptions | None = None) -> PlanStageResult:
    """Run (or reuse) the plan stage of ``store``'s run (module docstring). Raises :class:`PlanError` when no
    usable plan results, ``run_data.V0FrozenError`` when v0 exists and the stage would have to run again,
    :class:`~papertrail.llm.BudgetExceeded` at a spending cap and the gateway's errors when a call fails."""
    options = options or PlanOptions()
    brief = store.read_json(BRIEF_FILE, Brief)
    choice = run_data.run_choice(store)
    gateway = gateway.bind(store=store, node=STAGE)
    h = plan_input_hash(store, brief, gateway, options)
    reuse = store.check_reuse(STAGE, input_hash=h)
    if reuse.reusable:
        store.log_event(STAGE, "progress", f"Reusing the archived plan: {reuse.reason}")
        return PlanStageResult(plan=read_plan(store), report=store.read_json(PLAN_REPORT_FILE), reused=True)
    run_data.refuse_after_v0(store, STAGE)
    store.stage_started(STAGE, input_hash=h)
    started = time.monotonic()
    calls_before = len(stage_calls(store, STAGE))
    dropped: list[dict[str, Any]] = []
    try:
        sources = run_data.run_sources(store)
        evidence = [e for e in run_data.run_evidence(store) if e.verbatim_ok]
        if not evidence:
            raise PlanError("the run has no verified evidence to plan claims on")
        evidence_index = {e.id: e for e in evidence}
        idea = choice.idea
        closest = closest_prior_with_evidence(choice, evidence)
        store.log_event(
            STAGE,
            "start",
            f"Planning the paper for {idea.id} '{idea.title}' with {PROMPT_ID} from {len(evidence)} evidence "
            f"items of {len({e.source_key for e in evidence})} sources"
            + (
                " (novelty claims forbidden: the idea was judged likely already done)"
                if choice.novelty_claim_forbidden
                else ""
            ),
            {"idea_id": idea.id, "evidence": len(evidence), "closest_prior": closest},
        )

        def check(draft: PlanDraft) -> list[str]:
            return check_plan_draft(
                draft,
                evidence_index=evidence_index,
                user_results=brief.user_results is not None,
                novelty_forbidden=choice.novelty_claim_forbidden,
                closest_prior=closest,
                options=options,
            ).messages()

        reply = ask_checked(
            store,
            gateway,
            "writer",
            PROMPT_ID,
            plan_variables(brief, choice, sources, evidence),
            PlanDraft,
            check,
            what="plan rules",
            stage=STAGE,
        )
        final = check_plan_draft(
            reply.draft,
            evidence_index=evidence_index,
            user_results=brief.user_results is not None,
            novelty_forbidden=choice.novelty_claim_forbidden,
            closest_prior=closest,
            options=options,
        )
        if final.structural:
            raise PlanError("the plan is unusable even after one re-ask: " + "; ".join(final.structural))
        cleaned, dropped, notes = clean_plan_draft(reply.draft, final)
        empty = [s.section for s in cleaned.sections if not s.claims]
        if empty:
            raise PlanError(
                f"no usable claim is left in section(s) {', '.join(empty)} after dropping the claims that "
                "break "
                "the plan rules (see the events)"
            )
        for item in dropped:
            store.log_event(
                STAGE,
                "progress",
                clip(
                    f"Dropped {item['section']} claim {item['position']} ('{item['text']}'): "
                    + "; ".join(item["problems"]),
                    1500,
                ),
                item,
            )
        plan = plan_from_draft(cleaned, brief=brief, evidence=evidence, word_budgets=options.word_budgets)
        warnings = [*final.soft, *notes]
        calls = stage_calls(store, STAGE)[calls_before:]
        totals = {
            "cost_usd": round(sum(c.cost_usd for c in calls), 6),
            "model_calls": len(calls),
            "cache_hits": sum(c.cache_hit for c in calls),
            "elapsed_s": round(time.monotonic() - started, 3),
        }
        kinds: dict[str, int] = {}
        for claim in plan.all_claims():
            kinds[claim.kind] = kinds.get(claim.kind, 0) + 1
        report = {
            "stage_version": STAGE_VERSION,
            "prompt": load_prompt(PROMPT_ID).ref,
            "model": gateway.model_for("writer"),
            "idea_id": idea.id,
            "novelty_claim_forbidden": choice.novelty_claim_forbidden,
            "closest_prior_with_evidence": closest,
            "evidence_shown": len(evidence),
            "attempts": reply.attempts,
            "dropped_claims": dropped,
            "warnings": warnings,
            "claims_per_section": {name: len(sp.claims) for name, sp in plan.sections.items()},
            "claim_kinds": dict(sorted(kinds.items())),
            "totals": totals,
        }
        context = contract_context(brief=brief, evidence=run_data.run_evidence(store))
        store.write_json(PLAN_FILE, plan, context=context)
        store.write_json(PLAN_REPORT_FILE, report)
    except Exception as exc:
        store.stage_failed(STAGE, error=f"{type(exc).__name__}: {exc}"[:1000], input_hash=h)
        store.log_event(STAGE, "error", f"Plan failed: {type(exc).__name__}: {exc}"[:2000])
        raise
    for item in dropped:
        append_failure_once(
            stage=STAGE,
            type=_failure_type(item["problems"]),
            severity=2,
            summary=clip(
                f"plan: {item['section']} claim '{item['text']}' ({item['kind']}) dropped after one re-ask: "
                + "; ".join(item["problems"]),
                500,
            ),
            detected_by="guard",
            run_id=store.run_id,
            task_id=brief.task_id,
            evidence_path=f"runs/{store.run_id}/{PLAN_REPORT_FILE}",
        )
    store.stage_done(STAGE, input_hash=h, outputs=list(OUTPUTS))
    per_section = ", ".join(f"{name} {len(sp.claims)}" for name, sp in plan.sections.items())
    store.log_event(
        STAGE,
        "end",
        f"Plan: '{plan.title}'; {len(plan.all_claims())} claims ({per_section}); {len(dropped)} dropped, "
        f"{len(report['warnings'])} warning(s); ${totals['cost_usd']:.4f} in {totals['model_calls']} model "
        f"call(s), {totals['cache_hits']} from the cache",
        {"claims": len(plan.all_claims()), "dropped": len(dropped), **totals},
    )
    return PlanStageResult(plan=plan, report=report, reused=False)
