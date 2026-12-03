"""``draft`` stage (SPEC §8; build step 07): the five body sections from the plan, then the abstract.

Introduction, Related Work, Methodology, Experiments and Conclusion are written at the same time (at most
``config.DRAFT_MAX_WORKERS`` = 3 calls in flight), one ``section_write`` call each (role writer). The
prompt is a neutral academic-writing prompt without any "avoid AI style" rule (D-007): v0 is meant to be an
ordinary LLM draft whose facts are right, so that the style loop's effect can be measured on its own.

Prompt layout (SPEC §6, prompt caching): everything the five calls share comes first and is byte-identical
across them (title, idea, terminology, protected terms, the novelty check, the plan of the whole paper and the
requirements); the section's own material comes last (name, word budget, goal, its claims, the evidence those
claims cite and nothing else, the ``section_specific`` line from the ``section_specific`` prompt file).

Code checks every section (:func:`section_problems`) and asks for one rewrite (``text_retry``, through the
gateway's follow-up messages) when it finds any of these:

- a bullet or numbered list, a heading line or a title line: never stripped by string replacement; still there
  after the rewrite -> the stage fails (the model is not following the format);
- a length more than ``config.WORD_BUDGET_TOLERANCE`` (15 %) outside the word budget;
- citation keys that are not among the sources of the section's evidence, and citation markers that
  ``verify_citations`` would reject (evidence ids instead of source keys, keys in the running text, several
  markers in a sentence, a marker not right before the final punctuation);
- a result claim (``RESULT_CLAIM_RE``) in methodology, experiments or conclusion (or the abstract);
- a novelty claim, when the idea was judged likely already done.

Problems other than the format that are left after the rewrite are recorded as warnings; the verify stage
checks citations, numbers and result claims again and repairs what fails. The abstract (``abstract_write``) is
written last from the five sections and checked the same way, and must be one paragraph without citation
markers. Each section is split into paragraph blocks (``<section>-p<n>``).

Artefacts: ``draft.json`` (a ``DraftVersion`` with ``version_id`` "draft", strategy "draft",
``accepted=false``: it is the text before verification, not a version of the version chain, D-054),
``draft.md`` and ``draft_report.json`` (per section: words against the budget, attempts with their problems
and texts, warnings, the evidence shown; totals).
"""

from __future__ import annotations

import re
import time
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from typing import Any

import yaml

from papertrail import config
from papertrail.llm import BudgetExceeded, LLMError, LLMGateway, load_prompt
from papertrail.nodes import run_data
from papertrail.nodes.checked import TEXT_RETRY_PROMPT_ID, ask_text_checked, prompt_fingerprints
from papertrail.nodes.plan import PLAN_FILE, read_plan
from papertrail.nodes.scout import stage_calls
from papertrail.schemas import (
    BODY_SECTION_NAMES,
    SECTION_TITLES,
    DraftVersion,
    Evidence,
    IdeaChoice,
    PaperPlan,
    Section,
    Source,
    new_draft_version,
    section_from_text,
    sections_markdown,
)
from papertrail.store import RunStore, file_sha256, input_hash
from papertrail.text import cite_keys, normalize_text, split_paragraphs, word_count
from papertrail.tools.citations import NOVELTY_RE, marker_problems
from papertrail.tools.quality import PLANNED_SECTIONS, RESULT_CLAIM_RE

STAGE = "draft"
STAGE_VERSION = 1
DRAFT_FILE = "draft.json"
DRAFT_MARKDOWN_FILE = "draft.md"
DRAFT_REPORT_FILE = "draft_report.json"
DRAFT_VERSION_ID = "draft"
SECTION_PROMPT_ID = "section_write"
SPECIFIC_PROMPT_ID = "section_specific"
ABSTRACT_PROMPT_ID = "abstract_write"
PROMPT_IDS = (SECTION_PROMPT_ID, SPECIFIC_PROMPT_ID, ABSTRACT_PROMPT_ID, TEXT_RETRY_PROMPT_ID)
OUTPUTS = (DRAFT_FILE, DRAFT_MARKDOWN_FILE, DRAFT_REPORT_FILE)

#: A line of a bullet or numbered list.
LIST_LINE_RE = re.compile(r"^\s*(?:[-*•+–]\s+|\(?\d{1,2}[.)]\s+)")
#: A Markdown heading line, or a line that is only bold text (a heading in disguise).
HEADING_LINE_RE = re.compile(r"^\s*(?:#{1,6}\s|\*\*[^*\n]+\*\*\s*:?\s*$|__[^_\n]+__\s*:?\s*$)")
_TITLE_WORDS = {title.lower() for title in SECTION_TITLES.values()}


class DraftError(RuntimeError):
    """The draft stage cannot produce a usable section (the message says why)."""


@dataclass(frozen=True)
class DraftOptions:
    """``abstract_budget``: the abstract's word budget (body sections use the plan's budgets);
    ``tolerance``: share outside the budget that triggers a rewrite; ``max_workers``: sections in flight."""

    abstract_budget: tuple[int, int] = config.SECTION_WORD_BUDGETS["abstract"]
    tolerance: float = config.WORD_BUDGET_TOLERANCE
    max_workers: int = config.DRAFT_MAX_WORKERS


@dataclass
class SectionResult:
    name: str
    text: str
    words: int
    budget: tuple[int, int]
    attempts: list[dict[str, Any]]
    warnings: list[str]
    evidence_ids: list[str] = field(default_factory=list)


@dataclass
class DraftStageResult:
    version: DraftVersion
    report: dict[str, Any]
    reused: bool


# =========================================================================== checks
def _is_title_line(line: str) -> bool:
    stripped = line.strip().strip("#*_:").strip().lower()
    return bool(stripped) and stripped in _TITLE_WORDS


def format_problems(text: str, *, one_paragraph: bool = False) -> list[str]:
    """Bullet or numbered lists, heading or title lines; for the abstract also more than one paragraph."""
    lines = normalize_text(text).split("\n")
    problems: list[str] = []
    if any(LIST_LINE_RE.match(line) for line in lines):
        problems.append("the text contains a bullet or numbered list; write plain paragraphs only")
    if any(HEADING_LINE_RE.match(line) or _is_title_line(line) for line in lines):
        problems.append(
            "the text contains a heading or title line; write plain paragraphs without any heading"
        )
    if one_paragraph:
        count = len(split_paragraphs(text))
        if count > 1:
            problems.append(f"the text has {count} paragraphs; write exactly one paragraph")
    return problems


def length_problem(words: int, budget: tuple[int, int], tolerance: float) -> str | None:
    """A problem when ``words`` is more than ``tolerance`` outside the budget, else None."""
    low, high = budget
    if words < low * (1 - tolerance) or words > high * (1 + tolerance):
        return f"the text has {words} words; write {low} to {high} words"
    return None


def section_problems(
    name: str,
    text: str,
    *,
    budget: tuple[int, int],
    tolerance: float,
    allowed_keys: Sequence[str] | None,
    novelty_forbidden: bool,
) -> tuple[list[str], list[str]]:
    """(format problems, other problems) of one section's text. ``allowed_keys`` None means "no citation
    marker at all" (the abstract)."""
    formats = format_problems(text, one_paragraph=name == "abstract")
    other: list[str] = []
    problem = length_problem(word_count(text), budget, tolerance)
    if problem:
        other.append(problem)
    keys = list(dict.fromkeys(cite_keys(text)))
    if allowed_keys is None:
        if keys:
            other.append("the text contains citation markers; write it without any citation marker")
    else:
        outside = [key for key in keys if key not in allowed_keys]
        if outside:
            allowed = ", ".join(allowed_keys) if allowed_keys else "none: this section cites no source"
            other.append(
                f"the text cites {', '.join(outside)}, which is not among the sources of the evidence listed "
                f"for this section (allowed: {allowed})"
            )
        other.extend(marker_problems(text))
    if name in PLANNED_SECTIONS:
        claims = sorted({m.group(0) for m in RESULT_CLAIM_RE.finditer(text)})
        if claims:
            other.append(
                "the text states results of our own work ("
                + ", ".join(repr(c) for c in claims)
                + "); the work is only planned, so say what will be done or expected instead"
            )
    if novelty_forbidden:
        claims = sorted({m.group(0) for m in NOVELTY_RE.finditer(text)})
        if claims:
            other.append(
                "the text claims novelty ("
                + ", ".join(repr(c) for c in claims)
                + "), but the idea was judged likely already done: present it as a re-examination"
            )
    return formats, other


# =========================================================================== text for the prompts
def terminology_text(plan: PaperPlan) -> str:
    return "; ".join(f"{concept}: {name}" for concept, name in plan.terminology.items()) or "none"


def novelty_text(choice: IdeaChoice, sources: Sequence[Source]) -> str:
    """The novelty check in one paragraph: status, score, the closest prior work with titles, warnings."""
    novelty = choice.idea.novelty
    if novelty is None:
        return "not checked"
    by_key = {s.key: s for s in sources}
    closest = "; ".join(
        f"{key} '{by_key[key].title}' ({by_key[key].year})" if key in by_key else key
        for key in novelty.closest_prior
    )
    score = f", score {novelty.score}/5" if novelty.score is not None else ""
    parts = [f"{novelty.status}{score}; closest prior work: {closest or 'none named'}."]
    parts.extend(f"Warning: {warning}" for warning in choice.warnings)
    return " ".join(parts)


def plan_outline(plan: PaperPlan) -> str:
    """The plan of the whole paper (goals and claims, no evidence): the shared context of every section."""
    lines: list[str] = []
    for name in BODY_SECTION_NAMES:
        section = plan.sections.get(name)
        if section is None:
            continue
        lines.append(f"{SECTION_TITLES[name]} | goal: {section.goal}")
        lines.extend(f"- {claim.id} ({claim.kind}): {claim.text}" for claim in section.claims)
    return "\n".join(lines)


def section_evidence(plan: PaperPlan, name: str, evidence_index: Mapping[str, Evidence]) -> list[Evidence]:
    """The evidence the section's claims cite, in order of first use (nothing else goes into its prompt)."""
    ids = dict.fromkeys(eid for claim in plan.sections[name].claims for eid in claim.evidence_ids)
    return [evidence_index[eid] for eid in ids if eid in evidence_index]


def claim_rows(plan: PaperPlan, name: str) -> str:
    return "\n".join(
        f"{c.id} | {c.kind} | {c.text} | {', '.join(c.evidence_ids) or 'none'}"
        for c in plan.sections[name].claims
    )


def evidence_rows(items: Sequence[Evidence]) -> str:
    if not items:
        return "(none: this section cites no prior work, so it has no citation markers)"
    return "\n".join(f'{e.id} | {e.source_key} | {e.paraphrase} | "{e.quote}"' for e in items)


def section_specific_lines() -> dict[str, str]:
    """The ``section_specific`` line of every body section (prompt file ``section_specific``)."""
    data = yaml.safe_load(load_prompt(SPECIFIC_PROMPT_ID).template)
    if not isinstance(data, dict) or set(data) != set(BODY_SECTION_NAMES):
        raise DraftError(
            f"prompts/{SPECIFIC_PROMPT_ID}.md must map each of {list(BODY_SECTION_NAMES)} to a line of text"
        )
    return {name: str(data[name] or "") for name in BODY_SECTION_NAMES}


def shared_variables(plan: PaperPlan, choice: IdeaChoice, sources: Sequence[Source]) -> dict[str, Any]:
    """The variables that are the same in every section call (the cacheable prefix of the prompt)."""
    return {
        "title": plan.title,
        "one_line": choice.idea.one_line,
        "terminology": terminology_text(plan),
        "protected_terms": ", ".join(plan.protected_terms) or "none",
        "novelty": novelty_text(choice, sources),
        "context": plan_outline(plan),
    }


# =========================================================================== writing
def _write_section(
    store: RunStore,
    gateway: LLMGateway,
    name: str,
    variables: Mapping[str, Any],
    *,
    budget: tuple[int, int],
    allowed_keys: Sequence[str] | None,
    novelty_forbidden: bool,
    options: DraftOptions,
    prompt_id: str,
) -> SectionResult:
    def check(text: str) -> list[str]:
        formats, other = section_problems(
            name,
            text,
            budget=budget,
            tolerance=options.tolerance,
            allowed_keys=allowed_keys,
            novelty_forbidden=novelty_forbidden,
        )
        return formats + other

    reply = ask_text_checked(store, gateway, prompt_id, variables, check, what=f"{name} section", stage=STAGE)
    formats, other = section_problems(
        name,
        reply.text,
        budget=budget,
        tolerance=options.tolerance,
        allowed_keys=allowed_keys,
        novelty_forbidden=novelty_forbidden,
    )
    if formats:
        raise DraftError(
            f"{name}: the text still breaks the format after one rewrite ({'; '.join(formats)}); it is not "
            "repaired by deleting lines. See the draft attempts in the events; run the command again with "
            "another "
            "writer model or adjust the prompt"
        )
    words = word_count(reply.text)
    store.log_event(
        STAGE,
        "progress",
        f"{name}: {words} words (budget {budget[0]}-{budget[1]})"
        + (f"; {len(reply.attempts) - 1} rewrite" if len(reply.attempts) > 1 else "")
        + (f"; warnings: {'; '.join(other)}" if other else ""),
        {"section": name, "words": words, "attempts": len(reply.attempts), "warnings": other},
    )
    return SectionResult(
        name=name, text=reply.text, words=words, budget=budget, attempts=reply.attempts, warnings=other
    )


def draft_input_hash(store: RunStore, gateway: LLMGateway, options: DraftOptions) -> str:
    return input_hash(
        stage=STAGE,
        stage_version=STAGE_VERSION,
        plan_sha256=file_sha256(store.path(PLAN_FILE)),
        idea_sha256=file_sha256(store.path(run_data.IDEA_FILE)),
        literature=run_data.literature_sha256(store),
        prompts=prompt_fingerprints(PROMPT_IDS),
        model=gateway.model_for("writer"),
        options=asdict(options),
    )


def read_draft(store: RunStore) -> DraftVersion:
    """``draft.json``: the text before verification (its hash is checked on reading)."""
    return store.read_json(DRAFT_FILE, DraftVersion)


def _section_report(result: SectionResult, tolerance: float) -> dict[str, Any]:
    low, high = result.budget
    return {
        "words": result.words,
        "budget": [low, high],
        "within_budget": low <= result.words <= high,
        "within_tolerance": length_problem(result.words, result.budget, tolerance) is None,
        "rewritten": len(result.attempts) > 1,
        "attempts": result.attempts,
        "warnings": result.warnings,
        "evidence_ids": result.evidence_ids,
    }


def run_draft(store: RunStore, gateway: LLMGateway, options: DraftOptions | None = None) -> DraftStageResult:
    """Run (or reuse) the draft stage of ``store``'s run (module docstring). Raises :class:`DraftError` when a
    section cannot be written, ``run_data.V0FrozenError`` when v0 exists and the stage would have to run
    again,
    :class:`~papertrail.llm.BudgetExceeded` at a spending cap and the gateway's errors when a call fails."""
    options = options or DraftOptions()
    gateway = gateway.bind(store=store, node=STAGE)
    if not store.exists(PLAN_FILE):
        raise DraftError(f"run {store.run_id} has no {PLAN_FILE}: run the plan stage first")
    h = draft_input_hash(store, gateway, options)
    reuse = store.check_reuse(STAGE, input_hash=h)
    if reuse.reusable:
        store.log_event(STAGE, "progress", f"Reusing the archived draft: {reuse.reason}")
        return DraftStageResult(
            version=read_draft(store), report=store.read_json(DRAFT_REPORT_FILE), reused=True
        )
    run_data.refuse_after_v0(store, STAGE)
    store.stage_started(STAGE, input_hash=h)
    started = time.monotonic()
    calls_before = len(stage_calls(store, STAGE))
    try:
        plan = read_plan(store)
        choice = run_data.run_choice(store)
        sources = run_data.run_sources(store)
        evidence_index = {e.id: e for e in run_data.run_evidence(store) if e.verbatim_ok}
        missing = [name for name in BODY_SECTION_NAMES if name not in plan.sections]
        if missing:
            raise DraftError(f"the plan has no section(s) {', '.join(missing)}")
        forbidden = choice.novelty_claim_forbidden
        shared = shared_variables(plan, choice, sources)
        specific = section_specific_lines()
        store.log_event(
            STAGE,
            "start",
            f"Writing {len(BODY_SECTION_NAMES)} sections with {SECTION_PROMPT_ID} (up to "
            f"{options.max_workers} "
            f"at a time), then the abstract with {ABSTRACT_PROMPT_ID}",
            {"sections": list(BODY_SECTION_NAMES), "max_workers": options.max_workers},
        )

        def write(name: str) -> SectionResult:
            section_plan = plan.sections[name]
            items = section_evidence(plan, name, evidence_index)
            low, high = section_plan.word_budget
            variables = {
                **shared,
                "section_title": SECTION_TITLES[name],
                "min_words": low,
                "max_words": high,
                "goal": section_plan.goal,
                "claims": claim_rows(plan, name),
                "evidence": evidence_rows(items),
                "section_specific": specific[name],
            }
            allowed = list(dict.fromkeys(e.source_key for e in items))
            result = _write_section(
                store,
                gateway,
                name,
                variables,
                budget=(low, high),
                allowed_keys=allowed,
                novelty_forbidden=forbidden,
                options=options,
                prompt_id=SECTION_PROMPT_ID,
            )
            result.evidence_ids = [e.id for e in items]
            return result

        with ThreadPoolExecutor(max_workers=max(1, options.max_workers)) as pool:
            futures = [(name, pool.submit(write, name)) for name in BODY_SECTION_NAMES]
        results: dict[str, SectionResult] = {}
        errors: list[str] = []
        for name, future in futures:
            try:
                results[name] = future.result()
            except BudgetExceeded:
                raise
            except (LLMError, DraftError) as exc:
                errors.append(f"{name}: {type(exc).__name__}: {exc}")
        if errors:
            raise DraftError("; ".join(errors))
        body = [section_from_text(name, results[name].text) for name in BODY_SECTION_NAMES]
        abstract = _write_abstract(store, gateway, plan, choice, sources, body, options)
        sections: list[Section] = [section_from_text("abstract", abstract.text), *body]
        version = new_draft_version(
            version_id=DRAFT_VERSION_ID,
            parent_id=None,
            round=0,
            strategy="draft",
            sections=sections,
            accepted=False,
        )
        calls = stage_calls(store, STAGE)[calls_before:]
        totals = {
            "cost_usd": round(sum(c.cost_usd for c in calls), 6),
            "model_calls": len(calls),
            "cache_hits": sum(c.cache_hit for c in calls),
            "elapsed_s": round(time.monotonic() - started, 3),
        }
        all_results = {"abstract": abstract, **results}
        report = {
            "stage_version": STAGE_VERSION,
            "prompts": {pid: load_prompt(pid).ref for pid in PROMPT_IDS},
            "model": gateway.model_for("writer"),
            "tolerance": options.tolerance,
            "text_sha256": version.text_sha256,
            "words_total": sum(r.words for r in all_results.values()),
            "sections": {
                name: _section_report(all_results[name], options.tolerance)
                for name in ("abstract", *BODY_SECTION_NAMES)
            },
            "totals": totals,
        }
        store.write_json(DRAFT_FILE, version)
        store.write_text(DRAFT_MARKDOWN_FILE, version.markdown)
        store.write_json(DRAFT_REPORT_FILE, report)
    except Exception as exc:
        store.stage_failed(STAGE, error=f"{type(exc).__name__}: {exc}"[:1000], input_hash=h)
        store.log_event(STAGE, "error", f"Draft failed: {type(exc).__name__}: {exc}"[:2000])
        raise
    store.stage_done(STAGE, input_hash=h, outputs=list(OUTPUTS))
    rewritten = [name for name, item in report["sections"].items() if item["rewritten"]]
    store.log_event(
        STAGE,
        "end",
        f"Draft: {report['words_total']} words in 6 sections"
        + (f"; rewritten once: {', '.join(rewritten)}" if rewritten else "")
        + f"; ${totals['cost_usd']:.4f} in {totals['model_calls']} model call(s), "
        f"{totals['cache_hits']} from "
        "the cache",
        {"words": report["words_total"], "rewritten": rewritten, **totals},
    )
    return DraftStageResult(version=version, report=report, reused=False)


def _write_abstract(
    store: RunStore,
    gateway: LLMGateway,
    plan: PaperPlan,
    choice: IdeaChoice,
    sources: Sequence[Source],
    body: Sequence[Section],
    options: DraftOptions,
) -> SectionResult:
    low, high = options.abstract_budget
    variables = {
        "title": plan.title,
        "min_words": low,
        "max_words": high,
        "sections_text": sections_markdown(body).strip(),
        "terminology": terminology_text(plan),
        "novelty": novelty_text(choice, sources),
    }
    return _write_section(
        store,
        gateway,
        "abstract",
        variables,
        budget=(low, high),
        allowed_keys=None,
        novelty_forbidden=choice.novelty_claim_forbidden,
        options=options,
        prompt_id=ABSTRACT_PROMPT_ID,
    )
