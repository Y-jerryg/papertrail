"""Strategy H rounds of a revision chain (SPEC §9 "策略 H"; build step 09B).

:func:`papertrail.nodes.style_loop.run_revision_chain` runs one :func:`run_round` per round of an H chain:

1. score the current accepted version (D, exactly as for O and G);
2. run the rewrite agent (:mod:`papertrail.agents.rewriter`) on every body section, at most
   ``config.HUMANIZER_MAX_WORKERS`` (3) sessions at a time. The Abstract is kept as it is (D-069);
3. check every submission, by code, in a fixed order:

   1. the deterministic checks of the additive mode (:func:`papertrail.nodes.revision.additive_checks`:
      format, the quality guard with the run's source texts and the length range 75-150 %, the citation
      checks). Any problem rolls the whole section back (an unsourced number included);
   2. the support audit (step 07's ``audit_support``, role judge) of every cited sentence that is new or
      reworded, against the full text we hold for the cited sources (their abstracts). Sentences judged
      ``unsupported`` or ``contradicted`` are deleted and step 1 runs again on what is left; a problem then
      rolls the section back. ``partial`` sentences stay and are flagged for spot checks;
   3. the revision audit with the H reading (``revision_audit_h``, role judge, one call per section): existing
      claims unchanged and present, citation markers on the same statements, no uncited new fact, added
      content about its paragraph's point, academic register. Any check false rolls the section back.

   A session that ends without a submission (no ``submit_section`` call, or the step limit) keeps the original
   section as well;
4. assemble the round's version from the accepted sections (none accepted: ``no_accepted_changes``, no
   version) and score it. The version becomes the chain's current version when at least one section passed;
   D is recorded but is not a gate for strategy H (D-070). A rise of D is logged as a failure case.

Records, in the chain folder besides O's layout (``versions/``, ``audit/revision_r<k>.json``, ``rejected/``,
``scores/``, ``loop_report.json``): ``agent_traces/<section>.jsonl`` (one line per model turn and per tool
call, every round), ``agent_messages/r<k>-<section>.json`` (the conversation without the system prompt),
``system_prompt.md`` (the rendered system prompt) and ``new_sentences/r<k>.json`` (per accepted section:
every added sentence and every reworded cited sentence with its sources, audit verdict and kind). The same
lists sit in each version's ``block_decisions[].guard``. Every rolled-back section and every deleted sentence
is one line in ``eval/failures.jsonl``.
"""

from __future__ import annotations

import json
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from typing import Any

from papertrail import config
from papertrail.agents.rewriter import (
    AgentRun,
    RewriteContext,
    RewriteSession,
    run_rewrite_agent,
    system_prompt,
)
from papertrail.llm import load_prompt
from papertrail.nodes import run_data
from papertrail.nodes.checked import clip
from papertrail.nodes.revision import (
    H_AUDIT_PROMPT_ID,
    AdditiveCheck,
    additive_citation_context,
    citation_regressions_in_sections,
    content_stems,
    score_sections,
    section_weight,
    soft_flag_text,
    weighted_findings,
)
from papertrail.nodes.scout import stage_calls
from papertrail.nodes.style_loop import (
    STAGE_PREFIX,
    ReviseError,
    RevisionOptions,
    _Loop,
    _safe_target,
    _write_score,
    _write_version,
    chain_dir,
    loop_report_path,
    revision_protected_terms,
    version_id_for,
)
from papertrail.nodes.verify import FAILING_VERDICTS, AuditItem, audit_support, run_context
from papertrail.schemas import (
    SECTION_TITLES,
    AuditRecord,
    BlockDecision,
    DraftVersion,
    HumanizerAuditDraft,
    RevisionRound,
    Section,
    StyleScore,
    humanizer_audit_record,
    new_draft_version,
    section_from_text,
)
from papertrail.store import RunStore, append_failure_once
from papertrail.text import cite_keys, normalize_text, split_paragraphs, split_sentences
from papertrail.tools.citations import CitationContext
from papertrail.tools.style_lint import resolve_config

#: The section strategy H never sends to the agent (no citations, no new facts allowed; D-069).
KEPT_SECTION = "abstract"
SYSTEM_PROMPT_FILE = "system_prompt.md"
TRACES_DIR = "agent_traces"
MESSAGES_DIR = "agent_messages"
NEW_SENTENCES_DIR = "new_sentences"
#: An added cited sentence is matched to an evidence item of its source when they share at least this many
#: content words and this share of the quote's content words (for counting evidence reuse; heuristic).
EVIDENCE_MATCH_MIN_SHARED = 3
EVIDENCE_MATCH_MIN_SHARE = 0.3


# =========================================================================== run-level material
def rewrite_context(
    store: RunStore,
    *,
    options: RevisionOptions,
    cfg: Mapping[str, Any],
    protected: Sequence[str],
    base: CitationContext,
) -> RewriteContext:
    """What every session of a round shares: the run's sources and verified evidence, the source texts, the
    additive citation context (from ``base``, the run's citation context), the protected terms, the linter
    configuration and the settings."""
    sources = run_data.run_sources(store)
    evidence = tuple(item for item in run_data.run_evidence(store) if item.verbatim_ok)
    texts = {source.key: source.abstract or "" for source in sources}
    return RewriteContext(
        sources={source.key: source for source in sources},
        evidence=evidence,
        source_texts=texts,
        citation=additive_citation_context(base, texts),
        titles={source.key: source.title for source in sources},
        protected=tuple(protected),
        lint_config=cfg,
        max_grade_shift=options.guard.max_grade_shift,
        grade_band=options.guard.grade_band,
        settings=options.humanizer,
    )


def context_for_run(store: RunStore, options: RevisionOptions | None = None) -> RewriteContext:
    """:func:`rewrite_context` built from the run alone, as an H chain of this run would build it."""
    options = options or RevisionOptions()
    base, _titles = run_context(store)
    return rewrite_context(
        store,
        options=options,
        cfg=resolve_config(options.lint_config),
        protected=revision_protected_terms(store),
        base=base,
    )


def source_text_block(keys: Sequence[str], context: RewriteContext) -> str:
    """What the support audit judges a strategy-H sentence against: the abstract of every cited source
    (step 09B: "证据用被引来源的原文")."""
    lines: list[str] = []
    for key in keys:
        source = context.sources.get(key)
        if source is None:
            lines.append(f"Evidence from {key}: none ({key} is not a source of this run)")
        elif not source.abstract:
            lines.append(f"Evidence from {key} ({source.title}): none (we hold no abstract for this source)")
        else:
            lines.append(
                f"Evidence from {key} ({source.title}), the abstract we hold, verbatim:\n"
                f'"""{source.abstract}"""'
            )
    return "\n".join(lines)


def delete_sentences(text: str, sentences: Sequence[str]) -> str:
    """``text`` without every occurrence of ``sentences`` (compared whitespace aside); a paragraph left empty
    disappears. The other sentences stay word for word."""
    targets = {normalize_text(sentence) for sentence in sentences}
    paragraphs = []
    for paragraph in split_paragraphs(text):
        kept = [s for s in split_sentences(paragraph) if normalize_text(s) not in targets]
        if kept:
            paragraphs.append(" ".join(kept))
    return "\n\n".join(paragraphs)


def matched_evidence(sentence: str, keys: Sequence[str], context: RewriteContext) -> list[str]:
    """Evidence items of the cited sources whose quote shares enough content words with ``sentence``, best
    first: where an added detail most likely came from (heuristic, for counting reuse across sections)."""
    stems = set(content_stems(sentence))
    scored: list[tuple[int, str]] = []
    for key in keys:
        for item in context.evidence_of(key):
            quote = set(content_stems(item.quote))
            shared = len(stems & quote)
            if (
                quote
                and shared >= EVIDENCE_MATCH_MIN_SHARED
                and shared / len(quote) >= EVIDENCE_MATCH_MIN_SHARE
            ):
                scored.append((-shared, item.id))
    return [evidence_id for _, evidence_id in sorted(scored)]


# =========================================================================== one section
@dataclass
class SectionResult:
    """One body section in one round: the agent's session, every check and the outcome."""

    section: str
    original: str
    agent: AgentRun
    style_before: float
    submitted: str | None = None
    after_deletions: str | None = None
    final_text: str | None = None
    reason_codes: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    steps: list[dict[str, Any]] = field(default_factory=list)
    support: list[tuple[AuditItem, AuditRecord]] = field(default_factory=list)
    support_batches: list[dict[str, Any]] = field(default_factory=list)
    deleted: list[dict[str, Any]] = field(default_factory=list)
    revision_audit: AuditRecord | None = None
    revision_audit_call: dict[str, Any] | None = None
    new_sentences: list[dict[str, Any]] = field(default_factory=list)
    style_after: float | None = None
    elapsed_s: float = 0.0

    @property
    def accepted(self) -> bool:
        return self.final_text is not None and not self.reason_codes

    @property
    def codes(self) -> list[str]:
        return list(dict.fromkeys(self.reason_codes))

    @property
    def target(self) -> str:
        return f"section:{self.section}"

    def reject(self, code: str, message: str) -> None:
        self.reason_codes.append(code)
        self.reasons.append(f"{code}: {message}")

    @property
    def added_count(self) -> int:
        return sum(1 for entry in self.new_sentences if entry["kind"] == "added")

    @property
    def check_cost_usd(self) -> float:
        cost = sum(
            float(attempt.get("cost_usd") or 0.0)
            for batch in self.support_batches
            for attempt in batch.get("attempts", [])
        )
        if self.revision_audit_call is not None:
            cost += float(self.revision_audit_call.get("cost_usd") or 0.0)
        return round(cost, 6)

    @property
    def cost_usd(self) -> float:
        return round(self.agent.cost_usd + self.check_cost_usd, 6)


def revision_audit_h(
    loop: _Loop, section: str, original: str, text: str, check: AdditiveCheck
) -> tuple[AuditRecord, dict[str, Any]]:
    """The H revision audit of one section (module docstring, step 3.3): one ``revision_audit_h`` call."""
    prompt = load_prompt(H_AUDIT_PROMPT_ID)
    flags = (
        "Automatic flags (hints, not verdicts): "
        + "; ".join(soft_flag_text(flag) for flag in check.soft_flags)
        if check.soft_flags
        else ""
    )
    variables = {
        "section": SECTION_TITLES[section],
        "before": original,
        "after": text,
        "new_sentences": "\n".join(f"- {sentence}" for sentence in check.added) or "(none)",
        "flags": flags,
    }
    draft, call = loop.gateway.call_structured("judge", H_AUDIT_PROMPT_ID, variables, HumanizerAuditDraft)
    record = humanizer_audit_record(
        draft,  # type: ignore[arg-type]
        target=f"section:{section}",
        model=loop.gateway.model_for("judge"),
        prompt_id=prompt.ref,
    )
    attempt = {
        "prompt": call.prompt_id,
        "cache_key": call.cache_key,
        "cache_hit": call.cache_hit,
        "cost_usd": call.cost_usd,
    }
    return record, attempt


def _accept(result: SectionResult, text: str, check: AdditiveCheck, context: RewriteContext) -> None:
    """Accept ``text`` and list its new content: every changed cited sentence with its audit verdict (kind
    "added" or "reworded") and every added sentence without a citation."""
    verdicts = {normalize_text(item.sentence): record for item, record in result.support}
    added = {normalize_text(sentence) for sentence in check.added}
    entries: list[dict[str, Any]] = []
    for sentence in check.changed_cited:
        key = normalize_text(sentence)
        record = verdicts.get(key)
        keys = list(dict.fromkeys(cite_keys(sentence)))
        kind = "added" if key in added else "reworded"
        entries.append(
            {
                "text": sentence,
                "kind": kind,
                "keys": keys,
                "verdict": record.verdict if record is not None else None,
                "reason": record.reason if record is not None else None,
                "spot_check": record is not None and record.verdict == "partial",
                "evidence": matched_evidence(sentence, keys, context) if kind == "added" else [],
            }
        )
    for sentence in check.added:
        if not cite_keys(sentence):
            entries.append(
                {
                    "text": sentence,
                    "kind": "added",
                    "keys": [],
                    "verdict": None,
                    "reason": "no citation marker: the revision audit checked that it states no new fact",
                    "spot_check": False,
                    "evidence": [],
                }
            )
    result.final_text = text
    result.new_sentences = entries


def review_submission(loop: _Loop, context: RewriteContext, result: SectionResult, submitted: str) -> None:
    """The checks after the submission, in the fixed order of the module docstring (step 3)."""
    name, original = result.section, result.original
    result.submitted = submitted
    result.style_after = section_weight(submitted, loop.cfg)
    first = context.check(original, submitted, name)
    result.steps.append({"step": "deterministic checks of the submission", **first.to_dict()})
    if not first.passed:
        for code, message in first.problems:
            result.reject(code, message)
        return

    items = [
        AuditItem(
            target=f"H/{name}/s{number}", sentence=sentence, keys=tuple(dict.fromkeys(cite_keys(sentence)))
        )
        for number, sentence in enumerate(first.changed_cited, start=1)
    ]
    records, batches = audit_support(
        loop.store,
        loop.gateway,
        items,
        context=context.citation,
        titles=context.titles,
        stage=loop.stage,
        evidence_text=lambda keys: source_text_block(keys, context),
    )
    result.support = list(zip(items, records, strict=True))
    result.support_batches = batches
    result.steps.append(
        {
            "step": "support audit of the new and reworded cited sentences",
            "records": [record.model_dump(mode="json") for record in records],
        }
    )
    failing = [(item, record) for item, record in result.support if record.verdict in FAILING_VERDICTS]
    text, final = submitted, first
    if failing:
        result.deleted = [
            {
                "sentence": item.sentence,
                "keys": list(item.keys),
                "verdict": record.verdict,
                "reason": record.reason,
            }
            for item, record in failing
        ]
        text = delete_sentences(submitted, [item.sentence for item, _ in failing])
        result.after_deletions = text
        result.style_after = section_weight(text, loop.cfg) if text.strip() else None
        final = context.check(original, text, name)
        result.steps.append(
            {
                "step": f"deterministic checks again after deleting {len(failing)} unsupported sentence(s)",
                **final.to_dict(),
            }
        )
        if not final.passed:
            result.reject(
                "support_audit",
                f"{len(failing)} cited sentence(s) judged unsupported or contradicted were deleted, and what "
                "was left failed the checks",
            )
            for code, message in final.problems:
                result.reject(code, message)
            return

    record, call = revision_audit_h(loop, name, original, text, final)
    result.revision_audit = record
    result.revision_audit_call = call
    result.steps.append({"step": "revision audit (H reading)", "record": record.model_dump(mode="json")})
    if record.verdict != "pass":
        issues = "; ".join(record.issues)
        for check, ok in record.checks.items():
            if not ok:
                result.reject(f"audit:{check}", f"{check} is false" + (f" ({issues})" if issues else ""))
        return
    _accept(result, text, final, context)


def process_section(
    loop: _Loop, context: RewriteContext, section: Section, number: int, system: str
) -> SectionResult:
    """Agent session, then the checks; returns the section's result (raises only for errors that fail the
    round: a model call that failed after the retries, a spending cap, an archive problem)."""
    started = time.monotonic()
    session = RewriteSession(
        context=context,
        section=section.name,
        original=section.text,
        round_number=number,
        store=loop.store,
        stage=loop.stage,
    )
    factory = loop.options.agent_model
    model = factory(section.name) if factory is not None else loop.gateway.agent_chat_model("agent")
    agent = run_rewrite_agent(session, loop.gateway, chat_model=model, system=system, node=loop.stage)
    result = SectionResult(
        section=section.name,
        original=section.text,
        agent=agent,
        style_before=section_weight(section.text, loop.cfg),
    )
    if agent.submission is None:
        result.reject(f"agent:{agent.failure_kind}", agent.failure or "the agent did not submit")
    else:
        review_submission(loop, context, result, agent.submission)
    result.elapsed_s = round(time.monotonic() - started, 3)
    return result


# =========================================================================== records
def trace_path(chain: str, section: str) -> str:
    return f"{chain_dir(chain)}/{TRACES_DIR}/{section}.jsonl"


def messages_path(chain: str, number: int, section: str) -> str:
    return f"{chain_dir(chain)}/{MESSAGES_DIR}/r{number}-{section}.json"


def new_sentences_path(chain: str, number: int) -> str:
    return f"{chain_dir(chain)}/{NEW_SENTENCES_DIR}/r{number}.json"


def _write_trace(loop: _Loop, number: int, result: SectionResult) -> str:
    """``agent_traces/<section>.jsonl``: the lines of earlier rounds, then this round's (rewritten whole, so a
    resumed round never doubles its lines)."""
    relpath = trace_path(loop.chain, result.section)
    earlier = [
        line
        for line in loop.store.read_jsonl(relpath, missing_ok=True)
        if isinstance(line.get("round"), int) and line["round"] < number
    ]
    lines = [*earlier, *result.agent.trace]
    loop.store.write_text(
        relpath, "".join(json.dumps(line, ensure_ascii=False, allow_nan=False) + "\n" for line in lines)
    )
    return relpath


def _agent_summary(loop: _Loop, number: int, result: SectionResult) -> dict[str, Any]:
    return {
        **result.agent.summary(),
        "trace_file": trace_path(loop.chain, result.section),
        "messages_file": messages_path(loop.chain, number, result.section),
    }


def _decision(loop: _Loop, number: int, result: SectionResult) -> BlockDecision:
    reasons = (
        ["passed the additive checks, the support audit and the revision audit"]
        if result.accepted
        else list(result.reasons)
    )
    guard = {
        "kind": "section",
        "strategy": "H",
        "reason_codes": result.codes,
        "agent": _agent_summary(loop, number, result),
        "checks": result.steps,
        "deleted_sentences": result.deleted,
        "new_sentences": result.new_sentences,
        "added_sentences": result.added_count,
        "revision_audit": result.revision_audit.model_dump(mode="json") if result.revision_audit else None,
        "cost_usd": result.cost_usd,
        "elapsed_s": result.elapsed_s,
    }
    return BlockDecision(
        target=result.target,
        accepted=result.accepted,
        reasons=reasons,
        guard=guard,
        style_before=result.style_before,
        style_after=result.style_after,
    )


def _rejected_record(loop: _Loop, number: int, result: SectionResult) -> str:
    relpath = f"{chain_dir(loop.chain)}/rejected/r{number}-{_safe_target(result.target)}.json"
    loop.store.write_json(
        relpath,
        {
            "chain": loop.chain,
            "strategy": "H",
            "round": number,
            "target": result.target,
            "kind": "section",
            "section": result.section,
            "reason_codes": result.codes,
            "reasons": result.reasons,
            "original": result.original,
            "submitted": result.submitted,
            "after_deletions": result.after_deletions,
            "deleted_sentences": result.deleted,
            "checks": result.steps,
            "revision_audit": result.revision_audit.model_dump(mode="json")
            if result.revision_audit
            else None,
            "agent": _agent_summary(loop, number, result),
            "style_before": result.style_before,
            "style_after": result.style_after,
        },
    )
    return relpath


def failure_type(codes: Sequence[str]) -> tuple[str, str]:
    """(failure type, detected_by) of a rolled-back section for eval/failures.jsonl (D-071)."""
    if any(code.startswith("agent:") for code in codes):
        return "agent_fallback", "runtime"
    if list(codes) == ["unchanged"]:
        return "no_gain", "runtime"
    if "guard:ungrounded_number" in codes:
        return "number_mismatch", "guard"
    if "support_audit" in codes:
        return "claim_unsupported", "audit"
    if codes and all(code.startswith("audit:") for code in codes):
        return "revision_rejected_audit", "audit"
    return "revision_rejected_hard", "guard"


def _log_failures(
    loop: _Loop, number: int, result: SectionResult, rejected_file: str | None, audit_file: str
) -> None:
    """One failure line per rolled-back section and per deleted sentence. The summaries name neither the chain
    nor a version, so a chain that replays another one from the cache logs nothing new (D-064, D-071)."""
    store = loop.store
    common = {"stage": STAGE_PREFIX, "run_id": store.run_id, "task_id": loop.task_id, "severity": 1}
    for entry in result.deleted:
        append_failure_once(
            **common,
            type="claim_unsupported",
            detected_by="audit",
            summary=clip(
                f"Strategy H round {number}, {result.target}: a new or reworded cited sentence was judged "
                f"{entry['verdict']} by the support audit and deleted: '{clip(entry['sentence'], 400)}' "
                f"({clip(entry['reason'] or '', 300)})",
                1400,
            ),
            evidence_path=f"runs/{store.run_id}/{audit_file}",
        )
    if rejected_file is None:
        return
    kind, detected_by = failure_type(result.codes)
    submitted = result.submitted if result.submitted is not None else "(nothing was submitted)"
    append_failure_once(
        **common,
        type=kind,
        detected_by=detected_by,
        summary=clip(
            f"Strategy H round {number}, {result.target}: section rolled back, the original is kept "
            f"({', '.join(result.codes)}). "
            + " | ".join(result.reasons)
            + f". Original: '{clip(result.original, 200)}' Submitted: '{clip(submitted, 200)}'",
            1400,
        ),
        evidence_path=f"runs/{store.run_id}/{rejected_file}",
    )


def evidence_usage(results: Sequence[SectionResult]) -> dict[str, list[str]]:
    """Evidence id -> the sections whose accepted added sentences most likely drew on it (heuristic)."""
    usage: dict[str, list[str]] = {}
    for result in results:
        if not result.accepted:
            continue
        for entry in result.new_sentences:
            for evidence_id in entry.get("evidence", []):
                sections = usage.setdefault(evidence_id, [])
                if result.section not in sections:
                    sections.append(result.section)
    return dict(sorted(usage.items()))


# =========================================================================== one round
def work_items(parent: DraftVersion, reports: Mapping[str, Any]) -> list[dict[str, Any]]:
    """One work item per body section (the linter's findings are listed for the record; the agent sees them
    through ``lint_style``)."""
    items = []
    for section in parent.sections:
        if section.name == KEPT_SECTION:
            continue
        found = weighted_findings(reports[section.name])
        items.append(
            {
                "target": f"section:{section.name}",
                "kind": "section",
                "section": section.name,
                "findings": [asdict(f) for f in found if f.paragraph < 0],
                "sentence_findings": [asdict(f) for f in found if f.paragraph >= 0],
            }
        )
    return items


def run_round(
    loop: _Loop, number: int, parent: DraftVersion, parent_score: StyleScore
) -> tuple[RevisionRound, DraftVersion | None]:
    """One round of strategy H (module docstring). Returns the round's record and the version it made, or None
    when no section was accepted."""
    store = loop.store
    started = time.monotonic()
    calls_before = len(stage_calls(store, loop.stage))
    context = rewrite_context(
        store, options=loop.options, cfg=loop.cfg, protected=loop.protected, base=loop.context
    )
    system = system_prompt(loop.options.humanizer)
    store.write_text(f"{chain_dir(loop.chain)}/{SYSTEM_PROMPT_FILE}", system)
    _, reports = score_sections(parent.version_id, parent.sections, loop.cfg)
    items = work_items(parent, reports)
    body = [section for section in parent.sections if section.name != KEPT_SECTION]
    workers = max(1, min(loop.options.max_workers, config.HUMANIZER_MAX_WORKERS))
    store.log_event(
        loop.stage,
        "start",
        f"Round {number} from {parent.version_id}: D = {parent_score.density:.2f}; the rewrite agent takes "
        f"{len(body)} section(s), at most {workers} at a time; the abstract is kept as it is",
        {"round": number, "parent": parent.version_id, "targets": [item["target"] for item in items]},
    )
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(process_section, loop, context, section, number, system) for section in body]
    results = [future.result() for future in futures]

    audit_file = f"{chain_dir(loop.chain)}/audit/revision_r{number}.json"
    usage = evidence_usage(results)
    store.write_json(
        audit_file,
        {
            "chain": loop.chain,
            "strategy": "H",
            "round": number,
            "parent_id": parent.version_id,
            "sections": {
                result.section: {
                    "support_audit": [
                        {
                            "target": item.target,
                            "sentence": item.sentence,
                            "keys": list(item.keys),
                            "record": record.model_dump(mode="json"),
                        }
                        for item, record in result.support
                    ],
                    "support_batches": result.support_batches,
                    "deleted_sentences": result.deleted,
                    "revision_audit": result.revision_audit.model_dump(mode="json")
                    if result.revision_audit
                    else None,
                    "revision_audit_call": result.revision_audit_call,
                }
                for result in results
            },
            "evidence_usage": usage,
        },
    )
    decisions: list[BlockDecision] = []
    rejected_files: list[str] = []
    for result in results:
        _write_trace(loop, number, result)
        store.write_json(messages_path(loop.chain, number, result.section), result.agent.transcript)
        rejected_file = None if result.accepted else _rejected_record(loop, number, result)
        if rejected_file is not None:
            rejected_files.append(rejected_file)
        _log_failures(loop, number, result, rejected_file, audit_file)
        decisions.append(_decision(loop, number, result))
        if result.accepted:
            state = (
                f"accepted: {result.added_count} added sentence(s), "
                f"{sum(1 for e in result.new_sentences if e['kind'] == 'reworded')} reworded cited "
                "sentence(s), "
                f"{len(result.deleted)} deleted"
            )
        else:
            state = "rolled back (" + ", ".join(result.codes) + ")"
        store.log_event(
            loop.stage,
            "progress",
            clip(f"Round {number}, {result.target}: {state}", 1500),
            {"round": number, "target": result.target, "reasons": result.reasons},
        )
    for evidence_id, sections in usage.items():
        if len(sections) > 1:
            append_failure_once(
                stage=STAGE_PREFIX,
                type="other",
                severity=1,
                detected_by="runtime",
                summary=(
                    f"Strategy H round {number}: evidence {evidence_id} most likely supplied added "
                    f"sentences in {len(sections)} sections ({', '.join(sections)}); the abstracts hold few "
                    "concrete details, so the same detail is reused (step 09B FAQ)"
                ),
                run_id=store.run_id,
                task_id=loop.task_id,
                evidence_path=f"runs/{store.run_id}/{audit_file}",
            )

    accepted = [result for result in results if result.accepted]
    reasons = Counter(code for result in results if not result.accepted for code in result.codes)

    def finish(**fields: Any) -> RevisionRound:
        calls = stage_calls(store, loop.stage)[calls_before:]
        return RevisionRound(
            round=number,
            parent_id=parent.version_id,
            score_before=parent_score,
            work_items=items,
            candidates=len(results),
            accepted=len(accepted),
            rejected=len(results) - len(accepted),
            rejection_reasons=dict(sorted(reasons.items())),
            decisions=decisions,
            audit_file=audit_file,
            rejected_files=rejected_files,
            cost_usd=round(sum(c.cost_usd for c in calls), 6),
            model_calls=len(calls),
            cache_hits=sum(c.cache_hit for c in calls),
            elapsed_s=round(time.monotonic() - started, 3),
            **fields,
        )

    if not accepted:
        return finish(outcome="no_accepted_changes"), None

    by_name = {result.section: result for result in accepted}
    sections = [
        section_from_text(section.name, by_name[section.name].final_text)  # type: ignore[arg-type]
        if section.name in by_name
        else section
        for section in parent.sections
    ]
    regressions = citation_regressions_in_sections(parent.sections, sections, context=context.citation)
    if regressions:  # every accepted section passed the same per-sentence checks: a bug, not a result
        raise ReviseError(
            "internal: the assembled version has citation problems its parent did not have although every "
            "accepted section passed the citation checks: " + "; ".join(regressions)
        )
    version_id = version_id_for(loop.chain, number)
    score, new_reports = score_sections(version_id, sections, loop.cfg)
    version = _write_version(
        loop,
        new_draft_version(
            version_id=version_id,
            parent_id=parent.version_id,
            round=number,
            strategy="H",
            sections=sections,
            accepted=True,
            block_decisions=decisions,
        ),
    )
    _write_score(loop, score, new_reports)
    store.write_json(
        new_sentences_path(loop.chain, number),
        {
            "chain": loop.chain,
            "round": number,
            "version_id": version.version_id,
            "parent_id": parent.version_id,
            "note": (
                "Per accepted section: every cited sentence that is not in the parent word for word (kind "
                "'reworded', or 'added' when most of its content words are new) with its sources and support "
                "verdict, and every added sentence without a citation."
            ),
            "sections": {result.section: result.new_sentences for result in accepted},
        },
    )
    drop = 1 - score.density / parent_score.density if parent_score.density else None
    if score.density > parent_score.density:
        append_failure_once(
            stage=STAGE_PREFIX,
            type="score_regression",
            severity=1,
            detected_by="runtime",
            summary=(
                f"Strategy H round {number}: D rose from {parent_score.density:.4f} to "
                f"{score.density:.4f} with {len(accepted)} accepted section(s) "
                f"({', '.join(r.target for r in accepted)}); the version is kept because D is not a gate "
                "for strategy H (D-070)"
            ),
            run_id=store.run_id,
            task_id=loop.task_id,
            evidence_path=f"runs/{store.run_id}/{loop_report_path(loop.chain)}",
        )
    return (
        finish(
            outcome="accepted",
            score_after=score,
            relative_drop=round(drop, 6) if drop is not None else None,
            version_id=version.version_id,
            version_accepted=True,
        ),
        version,
    )


def section_results(decisions: Sequence[BlockDecision]) -> list[dict[str, Any]]:
    """Per section of an H round as the command prints it: outcome, reasons, added sentences, weights before
    and after, tool calls, cost and time (read back from the decisions' guard records)."""
    rows = []
    for decision in decisions:
        guard = decision.guard or {}
        agent = guard.get("agent", {})
        rows.append(
            {
                "target": decision.target,
                "accepted": decision.accepted,
                "reasons": decision.reasons,
                "reason_codes": guard.get("reason_codes", []),
                "added": guard.get("added_sentences", 0),
                "reworded": sum(1 for e in guard.get("new_sentences", []) if e.get("kind") == "reworded"),
                "deleted": len(guard.get("deleted_sentences", [])),
                "style_before": decision.style_before,
                "style_after": decision.style_after,
                "tool_calls": agent.get("tool_calls", 0),
                "tool_counts": agent.get("tool_counts", {}),
                "model_turns": agent.get("model_turns", 0),
                "cost_usd": guard.get("cost_usd", 0.0),
                "elapsed_s": guard.get("elapsed_s", 0.0),
            }
        )
    return rows


__all__ = [
    "KEPT_SECTION",
    "SectionResult",
    "context_for_run",
    "delete_sentences",
    "evidence_usage",
    "failure_type",
    "matched_evidence",
    "new_sentences_path",
    "process_section",
    "review_submission",
    "rewrite_context",
    "run_round",
    "section_results",
    "source_text_block",
    "trace_path",
]
