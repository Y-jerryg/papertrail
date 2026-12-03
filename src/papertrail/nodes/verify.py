"""``verify`` stage (SPEC §8; build step 07): citation checks, support audit, one repair round, frozen v0.

1. **Deterministic checks** (:func:`papertrail.tools.citations.verify_citations`) of every sentence of the
   draft: marker format and placement, keys of this run with evidence, numbers of cited sentences found in the
   cited evidence quotes, no result claims in planned sections; uncited talk of prior work is a warning.
2. **Support audit** (:func:`audit_support`): every cited sentence, in batches of at most
   ``config.SUPPORT_AUDIT_BATCH`` (8) per ``support_audit`` call (role judge, at most
   ``config.VERIFY_MAX_WORKERS`` calls in flight). Each item shows the sentence and every verified evidence
   item (quote and paraphrase) of each source it cites. Every item must be answered exactly once (re-asked
   once with ``check_retry``; still not -> the stage fails, no verdict is ever made up).
3. **Repair**, at most one round: a sentence with a deterministic error or the verdict ``unsupported`` or
   ``contradicted`` is a problem. One ``repair`` call per section with problems (role writer) answers, per
   problem sentence, "rewrite" with a new sentence or "delete" (D-056); code splices the rewrites into the
   section, so every other sentence stays exactly as it was.
4. **Checking the repair** (:func:`evaluate_rewrite`): a rewrite must pass the deterministic checks, may only
   use citation keys the problem sentence mentioned, must stay cited when the problem sentence was cited (a
   sentence is never turned into an uncited assertion), and must differ from the problem sentence; a cited
   rewrite is audited again and must come back ``supported`` or ``partial``. Anything else: the sentence is
   **deleted** and recorded (``verify_report.json``, an event, ``eval/failures.jsonl``). Repaired sentences
   are recorded too.
5. ``partial`` sentences stay; ``audit/support_v0.json`` flags them for spot checks.
6. **v0**: the draft with the repairs is checked once more; an error or a cited sentence without an audit
   verdict left at that point is deleted as well (recorded). v0 is written once as ``versions/v0.json`` and
   ``versions/v0.md`` (``RunStore.write_version`` refuses to overwrite). Its strategy is ``draft`` when the
   verification changed nothing and ``repair`` otherwise; its ``parent_id`` is None: the pre-verification
   text is ``draft.json``, not a version of the chain (D-054).

Artefacts: ``audit/support_v0.json`` (every audit record: the draft's cited sentences, the re-audited
rewrites, the verdict behind every cited sentence of v0, spot-check flags), ``verify_report.json`` (checks
before and after, every problem sentence with its repair and outcome, words per section, cost) and v0.
"""

from __future__ import annotations

import re
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from typing import Any

from papertrail import config
from papertrail.llm import LLMGateway, load_prompt
from papertrail.nodes import run_data
from papertrail.nodes.checked import CHECK_RETRY_PROMPT_ID, ask_checked, clip, prompt_fingerprints
from papertrail.nodes.draft import DRAFT_FILE, DRAFT_REPORT_FILE, read_draft
from papertrail.nodes.plan import PLAN_FILE, read_plan
from papertrail.nodes.scout import stage_calls
from papertrail.schemas import (
    SECTION_NAMES,
    SECTION_TITLES,
    AuditRecord,
    Block,
    DraftVersion,
    RepairDraft,
    RepairItemDraft,
    Section,
    SupportAuditDraft,
    make_block_id,
    new_draft_version,
    support_audit_records,
)
from papertrail.store import BRIEF_FILE, RunStore, append_failure_once, file_sha256, input_hash
from papertrail.text import split_paragraphs, split_sentences, word_count
from papertrail.tools.citations import (
    CitationContext,
    CitationReport,
    SentenceCheck,
    check_sentence,
    citation_context,
    verify_citations,
)

STAGE = "verify"
STAGE_VERSION = 1
SUPPORT_AUDIT_FILE = "audit/support_v0.json"
VERIFY_REPORT_FILE = "verify_report.json"
AUDIT_PROMPT_ID = "support_audit"
REPAIR_PROMPT_ID = "repair"
PROMPT_IDS = (AUDIT_PROMPT_ID, REPAIR_PROMPT_ID, CHECK_RETRY_PROMPT_ID)
OUTPUTS = (SUPPORT_AUDIT_FILE, VERIFY_REPORT_FILE, run_data.V0_FILE, run_data.V0_MARKDOWN_FILE)
#: Verdicts that make a cited sentence a problem; the others keep it (partial with a spot-check flag).
FAILING_VERDICTS = frozenset({"unsupported", "contradicted"})
KEPT_VERDICTS = frozenset({"supported", "partial"})
VERDICTS = ("supported", "partial", "unsupported", "contradicted")


class VerifyError(RuntimeError):
    """The verify stage cannot produce a usable v0 (the message says why)."""


@dataclass(frozen=True)
class VerifyOptions:
    batch_size: int = config.SUPPORT_AUDIT_BATCH
    max_workers: int = config.VERIFY_MAX_WORKERS


@dataclass
class VerifyStageResult:
    v0: DraftVersion
    report: dict[str, Any]
    audit: dict[str, Any]
    reused: bool


def _norm(text: str) -> str:
    return " ".join(text.split())


def verdict_counts(records: Sequence[AuditRecord]) -> dict[str, int]:
    counts = Counter(record.verdict for record in records)
    return {verdict: counts.get(verdict, 0) for verdict in VERDICTS}


# =========================================================================== support audit
@dataclass(frozen=True)
class AuditItem:
    """One sentence to audit: ``target`` names it in the ``AuditRecord`` (e.g. ``draft/related_work-p2-s3``),
    ``keys`` are the sources it cites."""

    target: str
    sentence: str
    keys: tuple[str, ...]


def evidence_block(keys: Sequence[str], context: CitationContext, titles: Mapping[str, str]) -> str:
    """Every verified evidence item of each cited source, as shown to the auditor and the repair."""
    lines: list[str] = []
    for key in keys:
        if key not in context.known_keys:
            lines.append(f"Evidence from {key}: none ({key} is not a source of this run)")
            continue
        items = context.evidence_by_key.get(key, ())
        title = titles.get(key)
        label = f"{key} ({title})" if title else key
        if not items:
            lines.append(f"Evidence from {label}: none (no abstract was read for this source)")
            continue
        lines.append(f"Evidence from {label}:")
        lines.extend(f'- {e.id} quote: "{e.quote}" | paraphrase: {e.paraphrase}' for e in items)
    return "\n".join(lines)


def audit_items_text(
    batch: Sequence[tuple[str, AuditItem]],
    context: CitationContext,
    titles: Mapping[str, str],
    evidence_text: Callable[[Sequence[str]], str] | None = None,
) -> str:
    """The ``{items}`` of ``support_audit``. ``evidence_text`` renders what each item is judged against
    (default: :func:`evidence_block`, the verified evidence of the cited sources; strategy H passes the
    cited sources' abstracts, step 09B)."""
    render = evidence_text or (lambda keys: evidence_block(keys, context, titles))
    blocks = []
    for item_id, item in batch:
        blocks.append(f"Item {item_id}\nSentence: {item.sentence}\n" + render(item.keys))
    return "\n\n".join(blocks)


def normalize_item_id(value: str) -> str:
    """An answered id as it was asked: "Item 3", "#3", "3." and " 3 " all become "3"; "p2" becomes "P2".
    Only the label around the id is dropped, never a verdict."""
    cleaned = re.sub(r"^(?:item|id)\s*", "", value.strip(), flags=re.I).strip().lstrip("#").rstrip(".:)")
    return cleaned.upper() if re.fullmatch(r"[pP]\d+", cleaned) else cleaned


def answered_problems(answered: Sequence[str], asked: Sequence[str], what: str) -> list[str]:
    """Ids answered twice, ids that were not asked and ids without an answer (empty list = fine)."""
    problems: list[str] = []
    repeated = sorted({item for item in answered if answered.count(item) > 1})
    unknown = sorted(set(answered) - set(asked))
    missing = [item for item in asked if item not in answered]
    if repeated:
        problems.append(f"{what} answered more than once: {', '.join(repeated)}; answer each exactly once")
    if unknown:
        problems.append(f"answers for {what} that were not asked: {', '.join(unknown)}")
    if missing:
        problems.append(f"{what} without an answer: {', '.join(missing)}; answer every one of them")
    return problems


def audit_support(
    store: RunStore,
    gateway: LLMGateway,
    items: Sequence[AuditItem],
    *,
    context: CitationContext,
    titles: Mapping[str, str],
    batch_size: int = config.SUPPORT_AUDIT_BATCH,
    max_workers: int = config.VERIFY_MAX_WORKERS,
    stage: str = STAGE,
    evidence_text: Callable[[Sequence[str]], str] | None = None,
) -> tuple[list[AuditRecord], list[dict[str, Any]]]:
    """Audit ``items`` (module docstring, step 2): returns one ``AuditRecord`` per item, in order, and a log
    per batch. ``gateway`` must be bound to the run and node. Reusable by later steps: strategy H audits the
    new and reworded cited sentences of a rewritten section against the cited sources' abstracts, passed as
    ``evidence_text`` (keys -> the text shown under the sentence; default :func:`evidence_block`). Raises
    :class:`VerifyError` when a batch is still not answered item by item after the re-ask."""
    if not items:
        return [], []
    prompt = load_prompt(AUDIT_PROMPT_ID)
    model = gateway.model_for("judge")
    batches = [list(items[start : start + batch_size]) for start in range(0, len(items), max(1, batch_size))]

    def run(number: int, batch: list[AuditItem]) -> tuple[list[AuditRecord], dict[str, Any]]:
        ids = [str(position) for position in range(1, len(batch) + 1)]
        variables = {
            "items": audit_items_text(list(zip(ids, batch, strict=True)), context, titles, evidence_text)
        }
        reply = ask_checked(
            store,
            gateway,
            "judge",
            AUDIT_PROMPT_ID,
            variables,
            SupportAuditDraft,
            lambda draft: answered_problems(
                [normalize_item_id(i.item_id) for i in draft.items], ids, "items"
            ),
            what=f"audit batch {number}",
            stage=stage,
        )
        if reply.problems:
            raise VerifyError(
                f"support audit batch {number} is still not answered item by item after one re-ask: "
                + "; ".join(reply.problems)
            )
        targets = {item_id: item.target for item_id, item in zip(ids, batch, strict=True)}
        answered = reply.draft.model_copy(
            update={
                "items": [
                    item.model_copy(update={"item_id": normalize_item_id(item.item_id)})
                    for item in reply.draft.items
                ]
            }
        )
        records = support_audit_records(answered, targets=targets, model=model, prompt_id=prompt.ref)
        log = {
            "batch": number,
            "targets": list(targets.values()),
            "attempts": [
                {key: value for key, value in attempt.items() if key != "reply"} for attempt in reply.attempts
            ],
        }
        return records, log

    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as pool:
        futures = [pool.submit(run, number, batch) for number, batch in enumerate(batches, start=1)]
    records: list[AuditRecord] = []
    logs: list[dict[str, Any]] = []
    for future in futures:
        batch_records, log = future.result()
        records.extend(batch_records)
        logs.append(log)
    return records, logs


# =========================================================================== repair
@dataclass
class Problem:
    """A sentence of the draft that must be repaired: its check, its audit record (cited sentences) and the
    problems in words, as shown to the repair."""

    check: SentenceCheck
    audit: AuditRecord | None
    messages: list[str]

    @property
    def sentence_id(self) -> str:
        return self.check.sentence_id


def problem_messages(check: SentenceCheck, audit: AuditRecord | None) -> list[str]:
    messages = []
    if audit is not None and audit.verdict in FAILING_VERDICTS:
        messages.append(f"the support audit judged it {audit.verdict}: {audit.reason}")
    messages.extend(issue.message for issue in check.errors)
    return messages


def repair_problems_text(
    batch: Sequence[tuple[str, Problem]], context: CitationContext, titles: Mapping[str, str]
) -> str:
    blocks = []
    for problem_id, problem in batch:
        keys = [key for key in problem.check.mentioned_keys]
        evidence = (
            evidence_block(keys, context, titles)
            if keys
            else "Evidence available: none (the sentence cites no source)"
        )
        blocks.append(
            f"{problem_id}\nSentence: {problem.check.text}\nWhat is wrong: "
            + "; ".join(problem.messages)
            + f"\n{evidence}"
        )
    return "\n\n".join(blocks)


def repair_section(
    store: RunStore,
    gateway: LLMGateway,
    section: Section,
    problems: Sequence[Problem],
    *,
    context: CitationContext,
    titles: Mapping[str, str],
    stage: str = STAGE,
) -> tuple[dict[str, RepairItemDraft | None], dict[str, Any]]:
    """One ``repair`` call for the problem sentences of ``section`` (re-asked once when an id is missing,
    unknown or answered twice). Returns ``{sentence id: the answer, or None when there is none}`` and a
    log."""
    ids = [f"P{number}" for number in range(1, len(problems) + 1)]
    pairs = list(zip(ids, problems, strict=True))
    variables = {
        "section": SECTION_TITLES[section.name],
        "text": section.text,
        "problems": repair_problems_text(pairs, context, titles),
    }
    reply = ask_checked(
        store,
        gateway,
        "writer",
        REPAIR_PROMPT_ID,
        variables,
        RepairDraft,
        lambda draft: answered_problems(
            [normalize_item_id(i.item_id) for i in draft.items], ids, "problem ids"
        ),
        what=f"{section.name} repair ids",
        stage=stage,
    )
    answers: dict[str, RepairItemDraft] = {}
    for item in reply.draft.items:
        answers.setdefault(normalize_item_id(item.item_id), item)
    result = {problem.sentence_id: answers.get(problem_id) for problem_id, problem in pairs}
    log = {
        "section": section.name,
        "problem_ids": {problem_id: problem.sentence_id for problem_id, problem in pairs},
        "attempts": reply.attempts,
        "problems_left": reply.problems,
    }
    return result, log


def evaluate_rewrite(
    problem: Problem, text: str, *, context: CitationContext
) -> tuple[list[SentenceCheck], list[str]]:
    """The checks of a rewrite's sentences and the reasons it cannot be used (empty list: usable, pending
    the audit of its cited sentences)."""
    reasons: list[str] = []
    if len(split_paragraphs(text)) > 1:
        reasons.append("the rewrite is more than one paragraph")
    flat = _norm(text)
    if not flat:
        return [], ["the rewrite is empty"]
    if flat.startswith("#"):
        reasons.append("the rewrite is a heading, not a sentence")
    if flat == _norm(problem.check.text):
        reasons.append("the rewrite is identical to the problem sentence")
    if flat[-1] not in ".!?\"”’')":
        reasons.append("the rewrite does not end with its final punctuation")
    if not re.match(r"[\"“‘(\[]*[A-Z0-9]", flat):
        reasons.append("the rewrite does not start like a sentence (a capital letter or a digit)")
    original_keys = set(problem.check.mentioned_keys)
    checks = [
        check_sentence(s, section=problem.check.section, context=context) for s in split_sentences(flat)
    ]
    for check in checks:
        reasons.extend(f"{issue.code}: {issue.message}" for issue in check.errors)
        added = [key for key in check.mentioned_keys if key not in original_keys]
        if added:
            reasons.append(
                f"it adds citation key(s) {', '.join(added)} that the problem sentence did not cite"
            )
        if original_keys and not check.keys:
            reasons.append(
                "it has no citation marker: a statement about prior work keeps its citation (it may not "
                "become an uncited assertion)"
            )
    return checks, list(dict.fromkeys(reasons))


@dataclass(frozen=True)
class TaggedSentence:
    """A sentence on its way into v0, with the tag of the audit record behind it: ``draft/<sentence id>``
    for a sentence of the draft, ``repair/<sentence id>`` (``-<k>`` when a rewrite has several sentences) for
    a rewrite. The tag equals the ``target`` of the sentence's ``AuditRecord`` when it is cited."""

    text: str
    tag: str


@dataclass(frozen=True)
class TaggedBlock:
    """A paragraph: its sentences, and its original text as long as none of them changed (kept exactly)."""

    sentences: tuple[TaggedSentence, ...]
    original: str | None


TaggedDoc = list[tuple[str, list[TaggedBlock]]]


def tagged_doc(sections: Sequence[Section]) -> TaggedDoc:
    """The draft as tagged sentences (``draft/<block id>-s<n>``), paragraph by paragraph."""
    return [
        (
            section.name,
            [
                TaggedBlock(
                    sentences=tuple(
                        TaggedSentence(text=s, tag=f"draft/{block.id}-s{n}")
                        for n, s in enumerate(split_sentences(block.text), start=1)
                    ),
                    original=block.text,
                )
                for block in section.blocks
            ],
        )
        for section in sections
    ]


def replace_sentences(doc: TaggedDoc, replacements: Mapping[str, Sequence[TaggedSentence]]) -> TaggedDoc:
    """The document with the sentences of the given tags replaced (an empty sequence deletes the sentence).
    A paragraph left without sentences disappears; a section left without any sentence is an error."""
    result: TaggedDoc = []
    for name, blocks in doc:
        kept: list[TaggedBlock] = []
        for block in blocks:
            if not any(s.tag in replacements for s in block.sentences):
                kept.append(block)
                continue
            sentences = [new for s in block.sentences for new in replacements.get(s.tag, (s,))]
            if sentences:
                kept.append(TaggedBlock(sentences=tuple(sentences), original=None))
        if not kept:
            raise VerifyError(
                f"section {name} has no sentence left after verification: its evidence cannot support it. "
                "The cause is upstream (too few or too thin sources): add sources or evidence rather than "
                "loosening the audit"
            )
        result.append((name, kept))
    return result


def render_doc(doc: TaggedDoc) -> list[Section]:
    """Sections with paragraph blocks numbered from 1; unchanged paragraphs keep their exact text."""
    sections: list[Section] = []
    for name, blocks in doc:
        texts = [
            block.original if block.original is not None else " ".join(_norm(s.text) for s in block.sentences)
            for block in blocks
        ]
        sections.append(
            Section(
                name=name, blocks=[Block(id=make_block_id(name, n), text=t) for n, t in enumerate(texts, 1)]
            )
        )
    return sections


def resync_doc(doc: TaggedDoc, records_by_text: Mapping[str, AuditRecord]) -> TaggedDoc:
    """Make every paragraph's sentences equal to how its rendered text splits. Normally nothing changes
    (rewrites start like a sentence and end with final punctuation, so the boundaries hold). Where a
    paragraph splits differently, its sentences are re-tagged by text: the record of an audited sentence with
    the same text, otherwise ``unaudited/...`` (a cited one is then deleted by the final check)."""
    result: TaggedDoc = []
    for (name, blocks), section in zip(doc, render_doc(doc), strict=True):
        fixed: list[TaggedBlock] = []
        for block, rendered in zip(blocks, section.blocks, strict=True):
            split = split_sentences(rendered.text)
            if [_norm(s) for s in split] == [_norm(s.text) for s in block.sentences]:
                fixed.append(block)
                continue
            sentences = []
            for n, text in enumerate(split, start=1):
                record = records_by_text.get(_norm(text))
                tag = record.target if record is not None else f"unaudited/{rendered.id}-s{n}"
                sentences.append(TaggedSentence(text=text, tag=tag))
            fixed.append(TaggedBlock(sentences=tuple(sentences), original=rendered.text))
        result.append((name, fixed))
    return result


def sentence_tags(doc: TaggedDoc) -> dict[str, str]:
    """``{sentence id in the rendered sections: tag}`` (call on a document returned by :func:`resync_doc`)."""
    tags: dict[str, str] = {}
    for name, blocks in doc:
        for block_number, block in enumerate(blocks, start=1):
            for n, sentence in enumerate(block.sentences, start=1):
                tags[f"{make_block_id(name, block_number)}-s{n}"] = sentence.tag
    return tags


def _failure_type(outcome: dict[str, Any]) -> tuple[str, str]:
    """(failure type, detected_by) of a problem sentence for eval/failures.jsonl."""
    codes = set(outcome.get("error_codes", []))
    if outcome.get("audit_verdict") in FAILING_VERDICTS:
        return "claim_unsupported", "audit"
    if "number_not_in_evidence" in codes:
        return "number_mismatch", "guard"
    if "result_claim" in codes:
        return "status_upgrade", "guard"
    if codes & {"unknown_key", "key_without_evidence"}:
        return "claim_unsupported", "guard"
    return "other", "guard"


def words_per_section(version: DraftVersion) -> dict[str, int]:
    return {section.name: word_count(section.text) for section in version.sections}


# =========================================================================== the stage
def verify_input_hash(store: RunStore, gateway: LLMGateway, options: VerifyOptions) -> str:
    return input_hash(
        stage=STAGE,
        stage_version=STAGE_VERSION,
        draft_sha256=file_sha256(store.path(DRAFT_FILE)),
        plan_sha256=file_sha256(store.path(PLAN_FILE)),
        idea_sha256=file_sha256(store.path(run_data.IDEA_FILE)),
        literature=run_data.literature_sha256(store),
        prompts=prompt_fingerprints(PROMPT_IDS),
        models={"judge": gateway.model_for("judge"), "writer": gateway.model_for("writer")},
        options=asdict(options),
    )


def run_context(store: RunStore) -> tuple[CitationContext, dict[str, str]]:
    """The citation context of the run (its sources and evidence, the novelty rule of the chosen idea) and
    the titles of its sources: what :func:`verify_citations` and :func:`audit_support` need to check a text of
    this run again (e.g. a revision in step 09)."""
    sources = run_data.run_sources(store)
    choice = run_data.run_choice(store)
    context = citation_context(
        sources, run_data.run_evidence(store), novelty_claims_forbidden=choice.novelty_claim_forbidden
    )
    return context, {s.key: s.title for s in sources}


def _reused(store: RunStore, reason: str) -> VerifyStageResult:
    store.log_event(STAGE, "progress", f"Reusing the archived verification and v0: {reason}")
    return VerifyStageResult(
        v0=run_data.read_v0(store),
        report=store.read_json(VERIFY_REPORT_FILE),
        audit=store.read_json(SUPPORT_AUDIT_FILE),
        reused=True,
    )


def run_verify(
    store: RunStore, gateway: LLMGateway, options: VerifyOptions | None = None
) -> VerifyStageResult:
    """Run (or reuse) the verify stage of ``store``'s run and freeze v0 (module docstring). Raises
    :class:`VerifyError`, ``run_data.V0FrozenError`` (v0 exists and the stage would make a different one),
    :class:`~papertrail.llm.BudgetExceeded` at a spending cap and the gateway's errors when a call fails."""
    options = options or VerifyOptions()
    gateway = gateway.bind(store=store, node=STAGE)
    if not store.exists(DRAFT_FILE):
        raise VerifyError(f"run {store.run_id} has no {DRAFT_FILE}: run the draft stage first")
    h = verify_input_hash(store, gateway, options)
    reuse = store.check_reuse(STAGE, input_hash=h)
    if reuse.reusable:
        return _reused(store, reuse.reason)
    previous = store.read_manifest().stage_status.get(STAGE)
    resuming = previous is not None and previous.status != "done" and previous.input_hash == h
    if not resuming:
        run_data.refuse_after_v0(store, STAGE)
    store.stage_started(STAGE, input_hash=h)
    started = time.monotonic()
    calls_before = len(stage_calls(store, STAGE))
    try:
        result, failures = _verify(store, gateway, options, started=started, calls_before=calls_before)
    except Exception as exc:
        store.stage_failed(STAGE, error=f"{type(exc).__name__}: {exc}"[:1000], input_hash=h)
        store.log_event(STAGE, "error", f"Verify failed: {type(exc).__name__}: {exc}"[:2000])
        raise
    task_id = store.read_json(BRIEF_FILE)["task_id"]
    for outcome in failures:
        failure_type, detected_by = _failure_type(outcome)
        deleted = outcome["outcome"] == "deleted"
        what = "deleted from v0" if deleted else "repaired before v0"
        reason = outcome.get("reason") or "; ".join(outcome.get("problems", []))
        append_failure_once(
            stage=STAGE,
            type=failure_type,
            severity=2 if deleted else 1,
            summary=clip(
                f"{outcome['section']} sentence {what}: '{outcome['text']}'. Problem: "
                + "; ".join(outcome.get("problems", []))
                + (f". Why deleted: {reason}" if deleted else f". Repaired as: '{outcome.get('rewrite')}'"),
                900,
            ),
            detected_by=detected_by,
            run_id=store.run_id,
            task_id=task_id,
            evidence_path=f"runs/{store.run_id}/{VERIFY_REPORT_FILE}",
        )
    store.stage_done(STAGE, input_hash=h, outputs=list(OUTPUTS))
    summary = result.report["summary"]
    totals = result.report["totals"]
    store.log_event(
        STAGE,
        "end",
        f"Verify: {summary['cited_sentences_draft']} cited sentences audited "
        f"({', '.join(f'{k} {v}' for k, v in summary['verdicts_draft'].items())}); "
        f"{summary['problem_sentences']} problem sentence(s): {summary['repaired']} repaired, "
        f"{summary['deleted']} deleted; v0 frozen ({result.v0.strategy}, {summary['words_v0_total']} words, "
        f"{summary['cited_sentences_v0']} cited sentences, {summary['partial_flagged']} partial flagged for "
        f"spot checks); ${totals['cost_usd']:.4f} in {totals['model_calls']} model call(s), "
        f"{totals['cache_hits']} from the cache",
        {**summary, **totals},
    )
    return result


def _verify(
    store: RunStore, gateway: LLMGateway, options: VerifyOptions, *, started: float, calls_before: int
) -> tuple[VerifyStageResult, list[dict[str, Any]]]:
    draft = read_draft(store)
    read_plan(store)  # the plan must still be valid against the run's evidence
    choice = run_data.run_choice(store)
    context, titles = run_context(store)
    judge_model = gateway.model_for("judge")

    # 1. deterministic checks of the draft
    initial = verify_citations(draft.sections, context=context)
    counts = initial.counts()
    store.log_event(
        STAGE,
        "start",
        f"verify_citations on the draft: {counts['sentences']} sentences, {counts['cited_sentences']} cited; "
        f"{sum(counts['errors'].values())} error(s) in {counts['failing_sentences']} sentence(s)"
        + (f" ({', '.join(f'{k} {v}' for k, v in counts['errors'].items())})" if counts["errors"] else "")
        + f"; {sum(counts['warnings'].values())} warning(s)",
        counts,
    )

    # 2. support audit of every cited sentence
    cited = initial.cited()
    items = [AuditItem(target=f"draft/{c.sentence_id}", sentence=c.text, keys=tuple(c.keys)) for c in cited]
    initial_records, audit_logs = audit_support(
        store,
        gateway,
        items,
        context=context,
        titles=titles,
        batch_size=options.batch_size,
        max_workers=options.max_workers,
    )
    audit_by_id = {c.sentence_id: r for c, r in zip(cited, initial_records, strict=True)}
    store.log_event(
        STAGE,
        "progress",
        f"Support audit of {len(cited)} cited sentence(s) in {len(audit_logs)} batch(es): "
        + ", ".join(f"{k} {v}" for k, v in verdict_counts(initial_records).items()),
        verdict_counts(initial_records),
    )

    # 3. problems and one repair round per section
    problems: dict[str, Problem] = {}
    for check in initial.sentences:
        record = audit_by_id.get(check.sentence_id)
        messages = problem_messages(check, record)
        if messages:
            problems[check.sentence_id] = Problem(check=check, audit=record, messages=messages)
    sections_by_name = {section.name: section for section in draft.sections}
    by_section: dict[str, list[Problem]] = {}
    for problem in problems.values():
        by_section.setdefault(problem.check.section, []).append(problem)
    answers: dict[str, RepairItemDraft | None] = {}
    repair_logs: list[dict[str, Any]] = []
    if by_section:
        store.log_event(
            STAGE,
            "progress",
            f"Repairing {len(problems)} sentence(s) in {len(by_section)} section(s): "
            + ", ".join(f"{name} {len(items)}" for name, items in by_section.items()),
            {"problems": {name: [p.sentence_id for p in items] for name, items in by_section.items()}},
        )
        with ThreadPoolExecutor(max_workers=max(1, options.max_workers)) as pool:
            futures = [
                pool.submit(
                    repair_section,
                    store,
                    gateway,
                    sections_by_name[name],
                    section_problems,
                    context=context,
                    titles=titles,
                )
                for name, section_problems in by_section.items()
            ]
        for future in futures:
            section_answers, log = future.result()
            answers.update(section_answers)
            repair_logs.append(log)

    # 4. check every rewrite, audit the cited ones again
    outcomes: dict[str, dict[str, Any]] = {}
    pending: dict[str, list[SentenceCheck]] = {}
    for sentence_id, problem in problems.items():
        answer = answers.get(sentence_id)
        outcome: dict[str, Any] = {
            "sentence_id": sentence_id,
            "section": problem.check.section,
            "text": problem.check.text,
            "keys": problem.check.keys,
            "problems": problem.messages,
            "error_codes": [issue.code for issue in problem.check.errors],
            "audit_verdict": problem.audit.verdict if problem.audit else None,
            "audit_reason": problem.audit.reason if problem.audit else None,
            "repair_action": answer.action if answer else None,
            "rewrite": answer.text if answer else None,
            "rewrite_problems": [],
            "reaudit": [],
            "outcome": None,
            "reason": None,
            "new_sentences": [],
        }
        outcomes[sentence_id] = outcome
        if answer is None:
            outcome.update(outcome="deleted", reason="the repair gave no answer for this sentence")
        elif answer.action == "delete":
            outcome.update(
                outcome="deleted", reason="the repair deleted it: the evidence does not support it"
            )
        else:
            checks, reasons = evaluate_rewrite(problem, answer.text or "", context=context)
            if reasons:
                outcome.update(
                    outcome="deleted",
                    rewrite_problems=reasons,
                    reason="the rewrite still fails: " + "; ".join(reasons),
                )
            else:
                pending[sentence_id] = checks
                outcome["new_sentences"] = [check.text for check in checks]
    reaudit_items: list[AuditItem] = []
    reaudit_owner: list[str] = []
    for sentence_id, checks in pending.items():
        for number, check in enumerate(checks, start=1):
            if check.cited:
                suffix = f"-{number}" if len(checks) > 1 else ""
                reaudit_items.append(
                    AuditItem(
                        target=f"repair/{sentence_id}{suffix}", sentence=check.text, keys=tuple(check.keys)
                    )
                )
                reaudit_owner.append(sentence_id)
    reaudit_records, reaudit_logs = audit_support(
        store,
        gateway,
        reaudit_items,
        context=context,
        titles=titles,
        batch_size=options.batch_size,
        max_workers=options.max_workers,
    )
    for owner, item, record in zip(reaudit_owner, reaudit_items, reaudit_records, strict=True):
        outcomes[owner]["reaudit"].append(
            {"text": item.sentence, "verdict": record.verdict, "reason": record.reason, "target": item.target}
        )
    for sentence_id in pending:
        outcome = outcomes[sentence_id]
        failing = [entry for entry in outcome["reaudit"] if entry["verdict"] not in KEPT_VERDICTS]
        if failing:
            outcome.update(
                outcome="deleted",
                reason="after the repair the support audit judged it "
                + "; ".join(f"{entry['verdict']}: {entry['reason']}" for entry in failing),
            )
        else:
            outcome["outcome"] = "repaired"
    if reaudit_items:
        store.log_event(
            STAGE,
            "progress",
            f"Re-audit of {len(reaudit_items)} repaired sentence(s): "
            + ", ".join(f"{k} {v}" for k, v in verdict_counts(reaudit_records).items()),
            verdict_counts(reaudit_records),
        )
    for outcome in outcomes.values():
        if outcome["outcome"] == "deleted":
            store.log_event(
                STAGE,
                "progress",
                clip(f"Deleted {outcome['sentence_id']} ('{outcome['text']}'): {outcome['reason']}", 1500),
                {"sentence_id": outcome["sentence_id"], "reason": outcome["reason"]},
            )

    # 5. build v0 from the draft and the repairs; every sentence keeps the tag of its audit record
    def tagged_rewrite(sentence_id: str, texts: list[str]) -> list[TaggedSentence]:
        return [
            TaggedSentence(text=text, tag=f"repair/{sentence_id}" + (f"-{n}" if len(texts) > 1 else ""))
            for n, text in enumerate(texts, start=1)
        ]

    replacements = {
        f"draft/{sentence_id}": (
            tagged_rewrite(sentence_id, outcome["new_sentences"]) if outcome["outcome"] == "repaired" else []
        )
        for sentence_id, outcome in outcomes.items()
    }
    records_by_tag: dict[str, AuditRecord] = {}
    records_by_text: dict[str, AuditRecord] = {}
    for check, record in zip(cited, initial_records, strict=True):
        if check.sentence_id not in problems:
            records_by_tag[record.target] = record
            records_by_text.setdefault(_norm(check.text), record)
    for item, record in zip(reaudit_items, reaudit_records, strict=True):
        if record.verdict in KEPT_VERDICTS:
            records_by_tag[record.target] = record
            records_by_text.setdefault(_norm(item.sentence), record)
    doc = resync_doc(replace_sentences(tagged_doc(draft.sections), replacements), records_by_text)

    # 6. the final check of v0: whatever still fails (or has no verdict) is deleted too
    final, final_deletions, tags = _final_check(doc, context, records_by_tag)
    if final_deletions:
        doc = resync_doc(
            replace_sentences(doc, {item["tag"]: [] for item in final_deletions}), records_by_text
        )
        for item in final_deletions:
            store.log_event(
                STAGE,
                "progress",
                clip(f"Deleted {item['sentence_id']} of v0 ('{item['text']}'): {item['reason']}", 1500),
                item,
            )
        final, again, tags = _final_check(doc, context, records_by_tag)
        if again:
            raise VerifyError(
                "v0 still has sentences that fail the checks after the deletions: "
                + "; ".join(f"{item['sentence_id']}: {item['reason']}" for item in again)
            )
    sections = render_doc(doc)
    changed = any(outcome["outcome"] for outcome in outcomes.values()) or bool(final_deletions)
    v0 = new_draft_version(
        version_id=run_data.V0_ID,
        parent_id=None,
        round=0,
        strategy="repair" if changed else "draft",
        sections=sections,
        accepted=True,
    )
    if v0.text_sha256 == draft.text_sha256 and changed:
        raise VerifyError("internal: the repairs left the text unchanged")

    # 7. archive
    v0_entries = []
    v0_records = []
    for check in final.cited():
        record = records_by_tag[tags[check.sentence_id]]
        v0_records.append(record)
        v0_entries.append(
            {
                "sentence_id": check.sentence_id,
                "section": check.section,
                "text": check.text,
                "keys": check.keys,
                "verdict": record.verdict,
                "reason": record.reason,
                "origin": "repair" if record.target.startswith("repair/") else "draft",
                "spot_check": record.verdict == "partial",
                "audit": record.model_dump(mode="json"),
            }
        )
    status_of = {sid: outcome["outcome"] for sid, outcome in outcomes.items()}
    calls = stage_calls(store, STAGE)[calls_before:]
    totals = {
        "cost_usd": round(sum(c.cost_usd for c in calls), 6),
        "model_calls": len(calls),
        "cache_hits": sum(c.cache_hit for c in calls),
        "elapsed_s": round(time.monotonic() - started, 3),
    }
    deleted = [o for o in outcomes.values() if o["outcome"] == "deleted"]
    repaired = [o for o in outcomes.values() if o["outcome"] == "repaired"]
    words_draft = words_per_section(draft)
    words_v0 = words_per_section(v0)
    summary = {
        "sentences_draft": counts["sentences"],
        "cited_sentences_draft": len(cited),
        "verdicts_draft": verdict_counts(initial_records),
        "errors_draft": counts["errors"],
        "warnings_draft": counts["warnings"],
        "problem_sentences": len(problems),
        "repaired": len(repaired),
        "deleted": len(deleted) + len(final_deletions),
        "deleted_in_repair_round": len(deleted),
        "deleted_in_final_check": len(final_deletions),
        "reaudited_sentences": len(reaudit_items),
        "verdicts_reaudit": verdict_counts(reaudit_records),
        "cited_sentences_v0": len(v0_entries),
        "verdicts_v0": verdict_counts(v0_records),
        "partial_flagged": sum(entry["spot_check"] for entry in v0_entries),
        "errors_v0": final.counts()["errors"],
        "warnings_v0": final.counts()["warnings"],
        "words_draft_total": sum(words_draft.values()),
        "words_v0_total": sum(words_v0.values()),
    }
    asked = store.read_json(DRAFT_REPORT_FILE)["sections"]  # the budgets the draft stage asked for
    budgets = {name: list(asked[name]["budget"]) for name in SECTION_NAMES if name in asked}
    audit_doc = {
        "version_id": run_data.V0_ID,
        "prompt": load_prompt(AUDIT_PROMPT_ID).ref,
        "model": judge_model,
        "batch_size": options.batch_size,
        "summary": {
            "draft_cited_sentences": len(cited),
            "draft_verdicts": verdict_counts(initial_records),
            "reaudited_sentences": len(reaudit_items),
            "reaudit_verdicts": verdict_counts(reaudit_records),
            "v0_cited_sentences": len(v0_entries),
            "v0_verdicts": verdict_counts(v0_records),
            "spot_check": summary["partial_flagged"],
        },
        "v0_sentences": v0_entries,
        "draft_audit": [
            {
                "sentence_id": check.sentence_id,
                "section": check.section,
                "text": check.text,
                "keys": check.keys,
                "verdict": record.verdict,
                "reason": record.reason,
                "outcome": status_of.get(check.sentence_id) or "kept",
                "audit": record.model_dump(mode="json"),
            }
            for check, record in zip(cited, initial_records, strict=True)
        ],
        "reaudit": [
            {
                "problem_sentence_id": owner,
                "text": item.sentence,
                "keys": list(item.keys),
                "verdict": record.verdict,
                "reason": record.reason,
                "outcome": outcomes[owner]["outcome"],
                "audit": record.model_dump(mode="json"),
            }
            for owner, item, record in zip(reaudit_owner, reaudit_items, reaudit_records, strict=True)
        ],
        "batches": {"draft": audit_logs, "reaudit": reaudit_logs},
    }
    report = {
        "stage_version": STAGE_VERSION,
        "prompts": {pid: load_prompt(pid).ref for pid in PROMPT_IDS},
        "models": {"judge": judge_model, "writer": gateway.model_for("writer")},
        "batch_size": options.batch_size,
        "novelty_claims_forbidden": choice.novelty_claim_forbidden,
        "draft_sha256": draft.text_sha256,
        "v0_sha256": v0.text_sha256,
        "v0_strategy": v0.strategy,
        "summary": summary,
        "checks": {"draft": initial.to_dict(), "v0": final.to_dict()},
        "repair": {"sections": repair_logs, "items": list(outcomes.values())},
        "final_deletions": final_deletions,
        "words": {"budgets": budgets, "draft": words_draft, "v0": words_v0},
        "totals": totals,
    }
    store.write_json(SUPPORT_AUDIT_FILE, audit_doc)
    store.write_json(VERIFY_REPORT_FILE, report)
    if run_data.v0_exists(store):  # resuming after a crash between writing v0 and marking the stage done
        existing = run_data.read_v0(store)
        if existing.text_sha256 != v0.text_sha256:
            raise run_data.V0FrozenError(
                f"v0 of run {store.run_id} exists with another text than this verification produced; v0 is "
                "frozen and is not replaced"
            )
        v0 = existing
    else:
        store.write_version(v0)
    failures = [*outcomes.values()]
    failures.extend(
        {
            "sentence_id": item["sentence_id"],
            "section": item["section"],
            "text": item["text"],
            "problems": [item["reason"]],
            "error_codes": item["error_codes"],
            "audit_verdict": None,
            "outcome": "deleted",
            "reason": item["reason"],
        }
        for item in final_deletions
    )
    return VerifyStageResult(v0=v0, report=report, audit=audit_doc, reused=False), failures


def _final_check(
    doc: TaggedDoc, context: CitationContext, records_by_tag: Mapping[str, AuditRecord]
) -> tuple[CitationReport, list[dict[str, Any]], dict[str, str]]:
    """The checks of the rendered v0, the sentences to delete (any with an error, any cited one without an
    audit verdict) and the tag of every sentence id."""
    tags = sentence_tags(doc)
    final = verify_citations(render_doc(doc), context=context)
    deletions: list[dict[str, Any]] = []
    for check in final.sentences:
        tag = tags[check.sentence_id]
        if check.errors:
            reason = "fails the checks on v0: " + "; ".join(issue.message for issue in check.errors)
        elif check.cited and tag not in records_by_tag:
            reason = "a cited sentence of v0 without a support-audit verdict"
        else:
            continue
        deletions.append(
            {
                "sentence_id": check.sentence_id,
                "tag": tag,
                "section": check.section,
                "text": check.text,
                "error_codes": [issue.code for issue in check.errors],
                "reason": reason,
            }
        )
    return final, deletions, tags


__all__ = [
    "AuditItem",
    "Problem",
    "TaggedBlock",
    "TaggedSentence",
    "VerifyError",
    "VerifyOptions",
    "VerifyStageResult",
    "audit_support",
    "evaluate_rewrite",
    "render_doc",
    "repair_section",
    "replace_sentences",
    "resync_doc",
    "run_context",
    "run_verify",
    "tagged_doc",
]
