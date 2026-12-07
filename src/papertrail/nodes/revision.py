"""Work items, candidates and the guard pipeline of the revision loop (SPEC §9; build step 09).

These are the pieces of one round that every revision strategy shares; :mod:`papertrail.nodes.style_loop`
runs them round by round and keeps the records. In order:

1. **Score** (:func:`score_sections`): every section is linted on its own (``tools.style_lint.lint``) and
   combined as D = 1000 x total weight / total words (SPEC §9, D-034), the same number ``papertrail lint
   --file <version>.md`` prints.
2. **Work items** (:func:`select_work_items`). Findings with weight 0 are ignored (D-034). Strategy O: a
   section with a section-level finding (paragraph index -1: uniform sentence or paragraph lengths, uniform
   paragraph shape, connector density, em-dash density) becomes one *section* item that covers all its
   paragraphs and carries its sentence-level findings too; in any other section, every paragraph with a
   sentence-level finding becomes a *paragraph* item. Items therefore never overlap (D-062). Strategy G: one
   section item per section, findings or not (it receives no findings).
3. **Candidates** (:func:`generate_candidates`): one writer call per item, at most
   ``config.REVISION_MAX_WORKERS`` (3) in flight. O: ``revise_targeted_block`` for paragraph items,
   ``revise_targeted_section`` for section items, with every number, every citation marker (with the
   sentence it sits on) and the protected terms of the text listed in the prompt. G: ``revise_generic``.
4. **Deterministic review** (:func:`review_candidate`), every check recorded with a reason code:
   ``format`` (lists, headings, line breaks inside a paragraph; a paragraph item or the abstract must stay
   one paragraph), ``unchanged``, ``guard:<check>`` (the quality guard ``check_revision`` in strict mode:
   numbers, citation keys, protected terms and acronyms, result claims in planned sections, length,
   unicode tricks, grammar, readability), ``citation_check`` (``verify_citations``' per-sentence checks find
   an error or warning the original did not have), ``unflagged_changed`` (O paragraph items: too few of the
   sentences the linter did not flag came back word for word) and ``no_gain`` (O only: the weighted style
   score of the item's section with the candidate in place is not lower than without it).
5. **Revision audit** (:func:`audit_candidates`): the candidates that passed every deterministic check go
   to ONE ``revision_audit`` call per round (role judge). Any of ``meaning_preserved``,
   ``citation_attachment_ok``, ``fluency_ok`` false rejects the candidate (``audit:meaning``,
   ``audit:citation_attachment``, ``audit:fluency``); a pair without an answer after one re-ask is
   rejected (``audit:missing``), never passed.
6. **Assembly** (:func:`assemble_sections`): the parent version with the accepted candidates in place; the
   result is checked again with ``verify_citations`` (:func:`citation_regressions_in_sections`).

Strategy H (build step 09B, :mod:`papertrail.nodes.humanizer`) rewrites whole sections with an agent and may
add cited sentences, so its deterministic checks run in the guard's additive mode: :func:`additive_checks`
(format, "unchanged", ``check_revision`` with the run's source texts, the per-sentence citation checks with
:func:`additive_citation_context`). :func:`added_sentences` tells new content from rewording for the records.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from typing import Any, Literal

from papertrail import config
from papertrail.llm import LLMGateway, load_prompt
from papertrail.nodes.checked import ask_checked, clip
from papertrail.nodes.draft import format_problems
from papertrail.nodes.verify import answered_problems
from papertrail.schemas import (
    SECTION_TITLES,
    AuditRecord,
    Block,
    BlockDecision,
    DraftVersion,
    RevisionAuditDraft,
    Section,
    SectionStyle,
    StyleScore,
    revision_audit_records,
    section_from_text,
    sections_sha256,
)
from papertrail.store import RunStore
from papertrail.text import (
    CITE_RE,
    normalize_text,
    split_paragraphs,
    split_sentences,
    strip_citations,
    word_count,
    words,
)
from papertrail.tools.citations import CitationContext, check_sentence
from papertrail.tools.quality import ACRONYM_RE, NUMBER_RE, check_revision, plain_numbers
from papertrail.tools.style_lint import Finding, StyleReport, combine_reports, lint

BLOCK_PROMPT_ID = "revise_targeted_block"
SECTION_PROMPT_ID = "revise_targeted_section"
GENERIC_PROMPT_ID = "revise_generic"
AUDIT_PROMPT_ID = "revision_audit"
#: The revision audit of strategy H: one section per call, additions allowed (step 09B, D-068).
H_AUDIT_PROMPT_ID = "revision_audit_h"
#: The prompts each strategy's writer calls use (the audit and ``check_retry`` come on top).
STRATEGY_PROMPT_IDS: dict[str, tuple[str, ...]] = {
    "O": (BLOCK_PROMPT_ID, SECTION_PROMPT_ID),
    "G": (GENERIC_PROMPT_ID,),
}
#: Reason codes of the revision audit's checks.
AUDIT_CHECK_CODES = (
    ("meaning_preserved", "audit:meaning"),
    ("citation_attachment_ok", "audit:citation_attachment"),
    ("fluency_ok", "audit:fluency"),
)

#: Reason code of a candidate that repeats an edit rejected in an earlier round of the chain (D-063).
PREVIOUSLY_REJECTED = "previously_rejected"

ItemKind = Literal["paragraph", "section"]


@dataclass(frozen=True)
class GuardSettings:
    """Parameters of the deterministic checks (defaults: ``config.REVISION_*``, D-063)."""

    length_ratio: tuple[float, float] = config.REVISION_LENGTH_RATIO
    max_grade_shift: float = config.REVISION_MAX_GRADE_SHIFT
    grade_band: tuple[float, float] | None = config.REVISION_GRADE_BAND
    min_unflagged_kept: float = config.REVISION_MIN_UNFLAGGED_KEPT


def _norm(text: str) -> str:
    return " ".join(text.split())


def _paragraphs(text: str) -> list[str]:
    """The paragraphs of ``text`` with their whitespace normalised (paragraph breaks count, spacing not)."""
    return [_norm(paragraph) for paragraph in split_paragraphs(text)]


def edit_key(original: str, candidate: str) -> tuple[str, str]:
    """Identifies one edit of one text, whitespace aside (paragraph breaks count)."""
    return "\n\n".join(_paragraphs(original)), "\n\n".join(_paragraphs(candidate))


# =========================================================================== scoring
def weighted_score(report: StyleReport) -> float:
    """Sum of the finding weights of one report (not rounded to 3 decimals like ``weighted_total``)."""
    return round(math.fsum(f.weight for f in report.findings), 6)


def score_sections(
    version_id: str, sections: Sequence[Section], cfg: Mapping[str, Any]
) -> tuple[StyleScore, dict[str, StyleReport]]:
    """The style score of a version's sections (module docstring, step 1) and the lint report of each."""
    reports = {section.name: lint(section.text, cfg) for section in sections}
    by_section: dict[str, SectionStyle] = {}
    for name, report in reports.items():
        weighted = weighted_score(report)
        by_section[name] = SectionStyle(
            words=report.words,
            weighted_total=weighted,
            density=round(1000 * weighted / report.words, 6) if report.words else 0.0,
        )
    total = combine_reports(reports.values())
    weighted = weighted_score(total)
    score = StyleScore(
        version_id=version_id,
        text_sha256=sections_sha256(sections),
        words=total.words,
        weighted_total=weighted,
        density=round(1000 * weighted / total.words, 6) if total.words else 0.0,
        by_category={name: float(value) for name, value in total.by_category().items()},
        by_section=by_section,
    )
    return score, reports


def section_weight(text: str, cfg: Mapping[str, Any]) -> float:
    """The weighted style score of one section's text (the "local weighted score" of SPEC §9 step 4)."""
    return weighted_score(lint(text, cfg))


# =========================================================================== work items
@dataclass(frozen=True)
class WorkItem:
    """What one writer call revises: a paragraph (``target`` = its block id) or a whole section
    (``target`` = ``section:<name>``), with the findings it is asked to fix. ``findings`` are the
    sentence-level findings of a paragraph item or the section-level findings of a section item;
    ``sentence_findings`` the sentence-level findings inside a section item."""

    target: str
    kind: ItemKind
    section: str
    block_index: int | None
    text: str
    findings: tuple[Finding, ...] = ()
    sentence_findings: tuple[Finding, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "kind": self.kind,
            "section": self.section,
            "findings": [asdict(f) for f in self.findings],
            "sentence_findings": [asdict(f) for f in self.sentence_findings],
        }


def weighted_findings(report: StyleReport) -> list[Finding]:
    """The findings that count: weight 0 means calibration switched the rule or word off (D-034)."""
    return [f for f in report.findings if f.weight > 0]


def select_work_items(
    version: DraftVersion, reports: Mapping[str, StyleReport], strategy: str
) -> list[WorkItem]:
    """The work items of one round (module docstring, step 2), in reading order."""
    items: list[WorkItem] = []
    for section in version.sections:
        paragraphs = split_paragraphs(section.text)
        if len(paragraphs) != len(section.blocks):
            raise ValueError(
                f"section {section.name} of {version.version_id} has {len(section.blocks)} blocks but "
                f"{len(paragraphs)} paragraphs; a block must be exactly one paragraph"
            )
        found = weighted_findings(reports[section.name])
        section_level = tuple(f for f in found if f.paragraph < 0)
        sentence_level = tuple(f for f in found if f.paragraph >= 0)
        whole = WorkItem(
            target=f"section:{section.name}",
            kind="section",
            section=section.name,
            block_index=None,
            text=section.text,
            findings=section_level,
            sentence_findings=sentence_level,
        )
        if strategy == "G" or section_level:
            items.append(whole)
            continue
        for index, block in enumerate(section.blocks):
            mine = tuple(f for f in sentence_level if f.paragraph == index)
            if mine:
                items.append(
                    WorkItem(
                        target=block.id,
                        kind="paragraph",
                        section=section.name,
                        block_index=index,
                        text=block.text,
                        findings=mine,
                    )
                )
    return items


# =========================================================================== prompts
def numbers_in(text: str) -> list[str]:
    """Numbers of ``text`` as written (citation markers left out), in order, without repeats."""
    return list(dict.fromkeys(NUMBER_RE.findall(strip_citations(text))))


def markers_in(text: str) -> list[str]:
    """Every citation marker of ``text`` with the start of the sentence it sits on."""
    entries: list[str] = []
    for paragraph in split_paragraphs(text):
        for sentence in split_sentences(paragraph):
            start = " ".join(strip_citations(sentence).split()[:7])
            for match in CITE_RE.finditer(sentence):
                entries.append(f'{match.group(0)} on the sentence beginning "{start} ..."')
    return entries


def terms_in(text: str, protected: Sequence[str]) -> list[str]:
    """The protected terms that occur in ``text`` plus its acronyms (the guard keeps both)."""
    found = [term for term in protected if term in text]
    acronyms = ACRONYM_RE.findall(strip_citations(text))
    return list(dict.fromkeys([*found, *acronyms]))


def _listed(values: Sequence[str], separator: str = ", ") -> str:
    return separator.join(values) or "none"


def block_findings_text(item: WorkItem) -> str:
    """``sentence number | problem | flagged text | what to do`` lines of a paragraph item."""
    return "\n".join(
        f'{f.sentence + 1} | {f.category}/{f.rule} | "{f.match}" | {f.hint}' for f in item.findings
    )


def _cv_threshold(rule: str, cfg: Mapping[str, Any]) -> str:
    key = {
        "sentence_length_uniform": "sentence_len_cv_min",
        "paragraph_length_uniform": "paragraph_len_cv_min",
    }
    return f"{float(cfg[key[rule]]):.2f}"


def measured_problems_text(item: WorkItem, cfg: Mapping[str, Any]) -> str:
    """The section-level findings of a section item with the measurements behind them."""
    paragraphs = split_paragraphs(item.text)
    lines: list[str] = []
    for f in item.findings:
        if f.rule == "sentence_length_uniform":
            lengths = [word_count(s) for p in paragraphs for s in split_sentences(p)]
            detail = (
                f"{f.match} (the linter flags values below {_cv_threshold(f.rule, cfg)}); sentence "
                f"lengths in words, in order: {', '.join(str(n) for n in lengths)}"
            )
        elif f.rule == "paragraph_length_uniform":
            lengths = [word_count(p) for p in paragraphs]
            detail = (
                f"{f.match} (the linter flags values below {_cv_threshold(f.rule, cfg)}); paragraph lengths "
                f"in words: {', '.join(str(n) for n in lengths)}"
            )
        elif f.rule == "uniform_paragraph_shape":
            counts = [len(split_sentences(p)) for p in paragraphs]
            detail = f"{f.match}; sentences per paragraph: {', '.join(str(n) for n in counts)}"
        elif f.rule == "connector_density":
            detail = f"{f.match} (the linter flags more than {float(cfg['connector_share_max']):.0%})"
        else:
            detail = f.match
        lines.append(f"- {f.category}/{f.rule}: {detail}. What to do: {f.hint}")
    return "\n".join(lines) or "none"


def sentence_findings_text(item: WorkItem) -> str:
    return (
        "\n".join(
            f'paragraph {f.paragraph + 1}, sentence {f.sentence + 1} | {f.category}/{f.rule} | "{f.match}" | '
            f"{f.hint}"
            for f in item.sentence_findings
        )
        or "none"
    )


def prompt_for(
    item: WorkItem, strategy: str, protected: Sequence[str], cfg: Mapping[str, Any]
) -> tuple[str, dict[str, str]]:
    """``(prompt id, variables)`` of the writer call that revises ``item``."""
    if strategy == "G":
        return GENERIC_PROMPT_ID, {"text": item.text}
    if strategy != "O":
        raise ValueError(f"no revision prompt for strategy {strategy!r}")
    common = {
        "section": SECTION_TITLES[item.section],
        "text": item.text,
        "numbers": _listed(numbers_in(item.text)),
        "cite_markers": _listed(markers_in(item.text), "; "),
        "protected_terms": _listed(terms_in(item.text, protected)),
    }
    if item.kind == "paragraph":
        return BLOCK_PROMPT_ID, {**common, "findings": block_findings_text(item)}
    return SECTION_PROMPT_ID, {
        **common,
        "findings": measured_problems_text(item, cfg),
        "sentence_findings": sentence_findings_text(item),
    }


# =========================================================================== candidates
@dataclass(frozen=True)
class Candidate:
    """The writer's revision of one work item; ``call`` holds the ledger facts of the call."""

    item: WorkItem
    text: str
    call: dict[str, Any]


def generate_candidates(
    gateway: LLMGateway,
    items: Sequence[WorkItem],
    *,
    strategy: str,
    protected: Sequence[str],
    cfg: Mapping[str, Any],
    max_workers: int = config.REVISION_MAX_WORKERS,
) -> list[Candidate]:
    """One writer call per item, at most ``max_workers`` at a time; candidates in the order of ``items``.
    A failed call raises (the gateway already retried transient errors): the round does not go on with a
    candidate missing."""

    def one(item: WorkItem) -> Candidate:
        prompt_id, variables = prompt_for(item, strategy, protected, cfg)
        text, record = gateway.call_text("writer", prompt_id, variables)
        call = {
            "prompt": record.prompt_id,
            "model": record.model,
            "cache_key": record.cache_key,
            "cache_hit": record.cache_hit,
            "cost_usd": record.cost_usd,
        }
        return Candidate(item=item, text=text, call=call)

    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as pool:
        futures = [pool.submit(one, item) for item in items]
    return [future.result() for future in futures]


# =========================================================================== deterministic review
@dataclass
class Review:
    """A candidate on its way through the guard pipeline. ``reason_codes`` and ``messages`` are parallel:
    empty means every check so far passed. ``audit`` is the revision audit's record (None when the candidate
    did not reach the audit or got no answer)."""

    candidate: Candidate
    reason_codes: list[str] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)
    checks: dict[str, Any] = field(default_factory=dict)
    soft_flags: list[dict[str, Any]] = field(default_factory=list)
    style_before: float = 0.0
    style_after: float | None = None
    audit: AuditRecord | None = None

    @property
    def item(self) -> WorkItem:
        return self.candidate.item

    @property
    def text(self) -> str:
        return self.candidate.text

    @property
    def passed_checks(self) -> bool:
        """True while no check has rejected the candidate (before the audit: may go to the audit)."""
        return not self.reason_codes

    @property
    def accepted(self) -> bool:
        return not self.reason_codes and self.audit is not None and self.audit.verdict == "pass"

    def reject(self, code: str, message: str) -> None:
        self.reason_codes.append(code)
        self.messages.append(f"{code}: {message}")

    @property
    def codes(self) -> list[str]:
        """The reason codes without repeats, in order."""
        return list(dict.fromkeys(self.reason_codes))


_FENCE_RE = re.compile(r'"""|```')


def candidate_format_problems(item: WorkItem, text: str) -> list[str]:
    """Lists, headings or title lines, code fences, line breaks inside a paragraph; a paragraph item and
    the abstract must stay one paragraph. Nothing is stripped or repaired (D-059 / D-063)."""
    problems = format_problems(text, one_paragraph=item.kind == "paragraph" or item.section == "abstract")
    if _FENCE_RE.search(text):
        problems.append("the text contains triple quotes or a code fence")
    chunks = re.split(r"\n\s*\n", normalize_text(text))
    if any("\n" in chunk for chunk in chunks):
        problems.append("a paragraph contains a line break; paragraphs are separated by a blank line only")
    return problems


def describe_guard_failure(failure: Mapping[str, Any]) -> str:
    """One readable sentence for a hard failure of ``check_revision``."""
    check = failure.get("check")
    if check in ("numbers", "citations"):
        what = "numbers" if check == "numbers" else "citation keys"
        return f"{what} changed: missing {failure.get('missing') or []}, added {failure.get('added') or []}"
    if check == "terms":
        return f"protected terms or acronyms lost: {failure.get('missing')}"
    if check == "status_upgrade":
        return f"{failure.get('new_result_claims')} new result claim(s) in a section about planned work"
    if check == "length":
        return f"length ratio {failure.get('ratio')} outside the allowed range"
    if check == "readability":
        detail = failure.get("shift", failure.get("fk_after"))
        return f"readability: {failure.get('reason')} ({detail})"
    if check == "grammar":
        if "doubled_words" in failure:
            return f"doubled words {failure['doubled_words']}"
        return f"unbalanced brackets {failure.get('unbalanced')}"
    if check == "unicode":
        return f"unusual characters: {failure.get('problems')}"
    if check == "unknown_citation":
        return f"cites key(s) that are not sources of this run: {failure.get('keys')}"
    if check == "ungrounded_number":
        items = "; ".join(
            f"{', '.join(item.get('numbers', []))} in '{item.get('sentence', '')}'"
            for item in failure.get("items", [])
        )
        return (
            f"new number(s) that the text of the cited source(s) does not contain: {items}. A new number "
            "must appear in the text of the paper the sentence cites"
        )
    rest = {key: value for key, value in failure.items() if key != "check"}
    return f"{check}: {rest}"


def _issue_counts(text: str, section: str, context: CitationContext) -> tuple[Counter, dict[str, list[str]]]:
    counts: Counter = Counter()
    examples: dict[str, list[str]] = {}
    for paragraph in split_paragraphs(text):
        for sentence in split_sentences(paragraph):
            check = check_sentence(sentence, section=section, context=context)
            for kind, issues in (("error", check.errors), ("warning", check.warnings)):
                for issue in issues:
                    key = f"{kind} {issue.code}"
                    counts[key] += 1
                    examples.setdefault(key, []).append(f"'{clip(sentence, 90)}': {issue.message}")
    return counts, examples


def citation_regressions(before: str, after: str, *, section: str, context: CitationContext) -> list[str]:
    """Citation errors and warnings (``verify_citations``' per-sentence checks) that ``after`` has more of
    than ``before``, e.g. a marker moved into the middle of a sentence, two markers in one sentence, a number
    now in a sentence citing a source whose evidence lacks it, or prior work now mentioned without a citation.
    Empty list: nothing new."""
    old, _ = _issue_counts(before, section, context)
    new, examples = _issue_counts(after, section, context)
    problems = []
    for key, count in sorted(new.items()):
        if count > old.get(key, 0):
            problems.append(
                f"{key} ({old.get(key, 0)} before, {count} after): " + "; ".join(examples[key][:2])
            )
    return problems


def citation_regressions_in_sections(
    before: Sequence[Section], after: Sequence[Section], *, context: CitationContext
) -> list[str]:
    """:func:`citation_regressions` for every section of two versions (by section name)."""
    old = {section.name: section.text for section in before}
    problems = []
    for section in after:
        for problem in citation_regressions(
            old.get(section.name, ""), section.text, section=section.name, context=context
        ):
            problems.append(f"{section.name}: {problem}")
    return problems


def unflagged_kept(item: WorkItem, text: str) -> tuple[int, int]:
    """(kept, total): how many sentences of a paragraph item that the linter did not flag come back word for
    word (whitespace aside) in ``text``."""
    sentences = split_sentences(item.text)
    flagged = {f.sentence for f in item.findings}
    unflagged = [s for i, s in enumerate(sentences) if i not in flagged]
    after = {_norm(s) for p in split_paragraphs(text) for s in split_sentences(p)}
    return sum(_norm(s) in after for s in unflagged), len(unflagged)


def text_with_candidate(section: Section, item: WorkItem, text: str) -> str:
    """The section's text with ``text`` in place of the item."""
    if item.kind == "section":
        return text
    return "\n\n".join(
        text if index == item.block_index else block.text for index, block in enumerate(section.blocks)
    )


def review_candidate(
    candidate: Candidate,
    *,
    strategy: str,
    parent: DraftVersion,
    protected: Sequence[str],
    context: CitationContext,
    cfg: Mapping[str, Any],
    settings: GuardSettings,
) -> Review:
    """Every deterministic check of one candidate (module docstring, step 4). All checks run, so a rejected
    candidate lists every reason, not only the first."""
    item = candidate.item
    text = candidate.text
    review = Review(candidate=candidate)
    for problem in candidate_format_problems(item, text):
        review.reject("format", problem)
    if _paragraphs(text) == _paragraphs(item.text):  # merging or splitting paragraphs is a change
        review.reject("unchanged", "the candidate is the original text")

    guard = check_revision(
        item.text,
        text,
        section=item.section,
        protected_terms=list(protected),
        grade_band=settings.grade_band,
        max_grade_shift=settings.max_grade_shift,
        length_ratio=settings.length_ratio,
    )
    review.checks["quality_guard"] = guard.to_dict()
    review.soft_flags = list(guard.soft)
    for failure in guard.hard:
        review.reject(f"guard:{failure['check']}", describe_guard_failure(failure))

    regressions = citation_regressions(item.text, text, section=item.section, context=context)
    review.checks["citation_check"] = regressions
    for problem in regressions:
        review.reject("citation_check", problem)

    if strategy == "O" and item.kind == "paragraph":
        kept, total = unflagged_kept(item, text)
        review.checks["unflagged_kept"] = {
            "kept": kept,
            "total": total,
            "minimum_share": settings.min_unflagged_kept,
        }
        if total and kept / total < settings.min_unflagged_kept:
            review.reject(
                "unflagged_changed",
                f"only {kept} of the {total} sentence(s) the linter did not flag came back word for word "
                f"(at least {settings.min_unflagged_kept:.0%} must)",
            )

    section = parent.section(item.section)
    if section is None:
        raise ValueError(f"version {parent.version_id} has no section {item.section}")
    review.style_before = section_weight(section.text, cfg)
    review.style_after = section_weight(text_with_candidate(section, item, text), cfg)
    review.checks["style"] = {
        "section_weighted_before": review.style_before,
        "section_weighted_after": review.style_after,
    }
    if strategy == "O" and not review.style_after < review.style_before:
        review.reject(
            "no_gain",
            f"the weighted style score of the {item.section} section does not fall "
            f"({review.style_before:g} -> {review.style_after:g})",
        )
    return review


# =========================================================================== revision audit
#: An answered pair id: an optional "Pair" (or "Item", "Id"), an optional "#", then the number, which must end
#: there ("12" is not pair 1, "3rd" is not pair 3).
_PAIR_NUMBER_RE = re.compile(r"^\s*(?:(?:pair|item|id)\s*)?#?\s*(\d+)(?![0-9A-Za-z])", re.I)


def normalize_pair_id(value: str) -> str:
    """An answered pair id as it was asked: the number it starts with. "Pair 3", "#3", "3." and " 3 " all
    become "3", and so does "Pair 3 (Introduction, paragraph 2)": the judge often answers with the whole
    heading the pair was shown under. Until step 09C only the bare forms were read, so every verdict of such
    a reply was discarded and its candidates were rejected as ``audit:missing`` (13 candidates in the dev
    runs of 2026-12-08, 8 of them with a passing verdict; D-105). An id that does not start with a number is
    returned stripped: it matches no asked id, and the pair stays without an answer. A number that was not
    asked, and an id given twice, are handled by the caller exactly as before."""
    match = _PAIR_NUMBER_RE.match(value)
    return match.group(1) if match else value.strip()


def _soft_flag_text(flag: Mapping[str, Any]) -> str:
    check = flag.get("check")
    if check == "negation":
        return f"the number of negations changed ({flag.get('before')} before, {flag.get('after')} after)"
    if check == "direction":
        return (
            f"the counts of words for higher/lower changed (before {flag.get('before_up_down')}, after "
            f"{flag.get('after_up_down')})"
        )
    if check == "certainty":
        return "every hedge of the original was removed"
    rest = {key: value for key, value in flag.items() if key != "check"}
    return f"{check}: {rest}"


def pairs_text(pairs: Sequence[tuple[str, Review]]) -> str:
    """The ``{pairs}`` of ``revision_audit``: id, where, before, after and the guard's soft flags."""
    blocks = []
    for pair_id, review in pairs:
        item = review.item
        where = SECTION_TITLES[item.section] + (
            f", paragraph {item.block_index + 1}"
            if item.kind == "paragraph" and item.block_index is not None
            else ", whole section"
        )
        lines = [f"Pair {pair_id} ({where})", f'Before:\n"""{item.text}"""', f'After:\n"""{review.text}"""']
        if review.soft_flags:
            lines.append("Automatic flags: " + "; ".join(_soft_flag_text(flag) for flag in review.soft_flags))
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def audit_candidates(
    store: RunStore,
    gateway: LLMGateway,
    reviews: Sequence[Review],
    *,
    stage: str,
    what: str,
) -> dict[str, Any]:
    """The revision audit (module docstring, step 5): ONE ``revision_audit`` call for every review that
    passed the deterministic checks, re-asked once (``check_retry``) when a pair is answered twice, not
    asked or not answered. Sets ``review.audit`` and rejects what fails; returns the log for
    ``audit/revision_r<k>.json``. ``gateway`` must be bound to the run and node."""
    prompt = load_prompt(AUDIT_PROMPT_ID)
    model = gateway.model_for("judge")
    pending = [review for review in reviews if review.passed_checks]
    log: dict[str, Any] = {
        "prompt": prompt.ref,
        "model": model,
        "pairs": [],
        "attempts": [],
        "problems_left": [],
    }
    if not pending:
        log["skipped"] = "no candidate passed the deterministic checks, so there was nothing to audit"
        return log
    ids = [str(number) for number in range(1, len(pending) + 1)]
    reply = ask_checked(
        store,
        gateway,
        "judge",
        AUDIT_PROMPT_ID,
        {"pairs": pairs_text(list(zip(ids, pending, strict=True)))},
        RevisionAuditDraft,
        lambda draft: answered_problems([normalize_pair_id(p.pair_id) for p in draft.pairs], ids, "pairs"),
        what=what,
        stage=stage,
    )
    first: dict[str, Any] = {}
    for pair in reply.draft.pairs:
        pair_id = normalize_pair_id(pair.pair_id)
        if pair_id in ids and pair_id not in first:
            first[pair_id] = pair.model_copy(update={"pair_id": pair_id})
    targets = {
        pair_id: review.item.target for pair_id, review in zip(ids, pending, strict=True) if pair_id in first
    }
    records = revision_audit_records(
        RevisionAuditDraft(pairs=[first[pair_id] for pair_id in targets]),
        targets=targets,
        model=model,
        prompt_id=prompt.ref,
    )
    by_id = dict(zip(targets, records, strict=True))
    for pair_id, review in zip(ids, pending, strict=True):
        record = by_id.get(pair_id)
        review.audit = record
        if record is None:
            review.reject(
                "audit:missing", "the revision audit gave no verdict for this edit, even after one re-ask"
            )
        elif record.verdict != "pass":
            issues = "; ".join(record.issues)
            for check, code in AUDIT_CHECK_CODES:
                if not record.checks.get(check, False):
                    review.reject(code, f"{check} is false" + (f" ({issues})" if issues else ""))
        log["pairs"].append(
            {
                "pair_id": pair_id,
                "target": review.item.target,
                "kind": review.item.kind,
                "soft_flags": review.soft_flags,
                "before": review.item.text,
                "after": review.text,
                "outcome": "missing" if record is None else record.verdict,
                "record": record.model_dump(mode="json") if record is not None else None,
            }
        )
    log["attempts"] = reply.attempts
    log["problems_left"] = reply.problems
    return log


# =========================================================================== decisions and assembly
def block_decision(review: Review) -> BlockDecision:
    """The ``BlockDecision`` of one work item: its target, accepted or not, the reasons, every check and the
    local style score (the section's weighted score) before and with the candidate."""
    accepted = review.accepted
    reasons = (
        ["passed the deterministic checks and the revision audit"] if accepted else list(review.messages)
    )
    guard = {
        "kind": review.item.kind,
        "reason_codes": review.codes,
        **review.checks,
        "soft_flags": review.soft_flags,
        "audit": review.audit.model_dump(mode="json") if review.audit is not None else None,
        "call": review.candidate.call,
    }
    return BlockDecision(
        target=review.item.target,
        accepted=accepted,
        reasons=reasons,
        guard=guard,
        style_before=review.style_before,
        style_after=review.style_after,
    )


def assemble_sections(parent: DraftVersion, accepted: Sequence[Review]) -> list[Section]:
    """The parent's sections with the accepted candidates in place: a section item replaces the section
    (paragraph blocks renumbered from 1), a paragraph item replaces its block (ids kept)."""
    by_section = {r.item.section: r for r in accepted if r.item.kind == "section"}
    by_block = {r.item.target: r for r in accepted if r.item.kind == "paragraph"}
    sections: list[Section] = []
    for section in parent.sections:
        if section.name in by_section:
            sections.append(section_from_text(section.name, by_section[section.name].text))
            continue
        blocks = [
            Block(id=block.id, text=by_block[block.id].text.strip()) if block.id in by_block else block
            for block in section.blocks
        ]
        sections.append(Section(name=section.name, blocks=blocks))
    return sections


# ===================================================================== additive mode (strategy H, step 09B)
def additive_citation_context(context: CitationContext, source_texts: Mapping[str, str]) -> CitationContext:
    """The run's citation context for a strategy-H rewrite: a cited number may come from the whole text we
    hold for the cited source (its abstract), not only from the evidence quotes, because SPEC §9 "策略 H"
    defines a grounded number as one found in the cited paper's text and the agent reads that text with
    ``get_source_text``. Every other rule of ``verify_citations`` is unchanged (D-067)."""
    numbers = {
        key: frozenset(
            context.numbers_by_key.get(key, frozenset()) | plain_numbers(source_texts.get(key) or "")
        )
        for key in context.known_keys
    }
    return replace(context, numbers_by_key=numbers)


#: Function words left out when comparing the content of two texts (added-sentence heuristic).
_FUNCTION_WORDS = frozenset(
    "about above across after also and any are because been before being between both but can could did does "
    "each for from had has have how into its may more most not only other our over per rather same should "
    "such than that the their them then there these they this those through under very was were what when "
    "where whether which while who will with within without would".split()
)


def content_stems(text: str) -> list[str]:
    """Content words of ``text`` (citation markers left out): numbers as written, other words lower-cased and
    cut to their first five letters, so that "forecast" and "forecasting" count as the same word."""
    stems = []
    for word in words(text):
        token = word.lower()
        if token[0].isdigit():
            stems.append(token)
        elif len(token) > 2 and token not in _FUNCTION_WORDS:
            stems.append(token[:5])
    return stems


def added_sentences(
    before: str, after: str, *, min_new_words: float = config.HUMANIZER_ADDED_MIN_NEW_WORDS
) -> list[str]:
    """Sentences of ``after`` that carry new content: not in ``before`` word for word (whitespace aside), and
    at least ``min_new_words`` of their content words occur nowhere in ``before``. A reworded sentence reuses
    the original's words; a sentence with a detail taken from a paper does not. A heuristic for counting and
    display (step 09B: the UI highlights new sentences); the checks never depend on it (D-067)."""
    known_sentences = {normalize_text(s) for p in split_paragraphs(before) for s in split_sentences(p)}
    known = set(content_stems(before))
    found = []
    for paragraph in split_paragraphs(after):
        for sentence in split_sentences(paragraph):
            if normalize_text(sentence) in known_sentences:
                continue
            stems = content_stems(sentence)
            if stems and sum(stem not in known for stem in stems) / len(stems) >= min_new_words:
                found.append(sentence)
    return found


def changed_sentences(before: str, after: str) -> list[str]:
    """Sentences of ``after`` that are not in ``before`` word for word (whitespace aside)."""
    known = {normalize_text(s) for p in split_paragraphs(before) for s in split_sentences(p)}
    return [s for p in split_paragraphs(after) for s in split_sentences(p) if normalize_text(s) not in known]


@dataclass
class AdditiveCheck:
    """The deterministic checks of a strategy-H rewrite of one section (step 09B): post-submission step 1 and
    the agent's ``check_draft`` tool run the same function. ``problems`` are hard (reason code, message)
    pairs; any of them rolls the section back. ``changed_cited`` are the guard's ``new_cited_sentences``
    (cited sentences that are not in the original word for word, new or reworded): the support audit checks
    every one of them. ``added`` is the new-content subset found by :func:`added_sentences`."""

    problems: list[tuple[str, str]]
    soft_flags: list[dict[str, Any]]
    guard: dict[str, Any]
    citation_problems: list[str]
    changed_cited: list[str]
    added: list[str]
    unchanged: bool

    @property
    def passed(self) -> bool:
        return not self.problems

    @property
    def codes(self) -> list[str]:
        return list(dict.fromkeys(code for code, _ in self.problems))

    def messages(self) -> list[str]:
        return [f"{code}: {message}" for code, message in self.problems]

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "reason_codes": self.codes,
            "problems": self.messages(),
            "soft_flags": self.soft_flags,
            "quality_guard": self.guard,
            "citation_check": self.citation_problems,
            "changed_cited_sentences": self.changed_cited,
            "added_sentences": self.added,
        }


def additive_checks(
    original: str,
    text: str,
    *,
    section: str,
    protected: Sequence[str],
    context: CitationContext,
    source_texts: Mapping[str, str],
    length_ratio: tuple[float, float] = config.HUMANIZER_LENGTH_RATIO,
    max_grade_shift: float = config.REVISION_MAX_GRADE_SHIFT,
    grade_band: tuple[float, float] | None = config.REVISION_GRADE_BAND,
    added_min_new_words: float = config.HUMANIZER_ADDED_MIN_NEW_WORDS,
) -> AdditiveCheck:
    """Every deterministic check of a rewritten section in additive mode: the format rules of the revision
    loop (several paragraphs are fine, lists and headings are not), "unchanged", the quality guard with
    ``source_texts`` (nothing that was there may disappear; a new key must be a source of the run; a new
    number must be in the text of the source its sentence cites; protected terms, result claims, length,
    unicode, grammar, readability) and the per-sentence citation checks of ``verify_citations``
    (:func:`citation_regressions`; ``context`` should come from :func:`additive_citation_context`). All
    checks run, so a failing text lists every problem."""
    item = WorkItem(
        target=f"section:{section}", kind="section", section=section, block_index=None, text=original
    )
    problems: list[tuple[str, str]] = [("format", p) for p in candidate_format_problems(item, text)]
    unchanged = _paragraphs(text) == _paragraphs(original)
    if unchanged:
        problems.append(("unchanged", "the text is the original section"))
    guard = check_revision(
        original,
        text,
        section=section,
        protected_terms=list(protected),
        grade_band=grade_band,
        max_grade_shift=max_grade_shift,
        length_ratio=length_ratio,
        source_texts=dict(source_texts),
    )
    for failure in guard.hard:
        problems.append((f"guard:{failure['check']}", describe_guard_failure(failure)))
    regressions = citation_regressions(original, text, section=section, context=context)
    problems.extend(("citation_check", problem) for problem in regressions)
    return AdditiveCheck(
        problems=problems,
        soft_flags=list(guard.soft),
        guard=guard.to_dict(),
        citation_problems=regressions,
        changed_cited=list(guard.metrics.get("new_cited_sentences", [])),
        added=added_sentences(original, text, min_new_words=added_min_new_words),
        unchanged=unchanged,
    )


def soft_flag_text(flag: Mapping[str, Any]) -> str:
    """One readable phrase for a soft flag of the quality guard (shown to the revision audit)."""
    return _soft_flag_text(flag)


__all__ = [
    "AUDIT_PROMPT_ID",
    "BLOCK_PROMPT_ID",
    "PREVIOUSLY_REJECTED",
    "GENERIC_PROMPT_ID",
    "SECTION_PROMPT_ID",
    "STRATEGY_PROMPT_IDS",
    "AdditiveCheck",
    "Candidate",
    "GuardSettings",
    "Review",
    "WorkItem",
    "H_AUDIT_PROMPT_ID",
    "added_sentences",
    "additive_checks",
    "additive_citation_context",
    "assemble_sections",
    "audit_candidates",
    "block_decision",
    "candidate_format_problems",
    "changed_sentences",
    "citation_regressions",
    "citation_regressions_in_sections",
    "content_stems",
    "edit_key",
    "generate_candidates",
    "prompt_for",
    "review_candidate",
    "score_sections",
    "section_weight",
    "select_work_items",
    "soft_flag_text",
    "weighted_findings",
]
