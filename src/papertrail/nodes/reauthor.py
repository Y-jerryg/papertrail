"""Strategy R: rewrite every paragraph from its claim cards (build step 09C, part C).

Strategy O only touches what the linter names, strategy H rolls a whole section back on any doubt, and the
generic control arm G rewrites freely without choosing among attempts. R takes G's coverage and adds O's hard
constraints, two human-written example paragraphs and a choice among several candidates. One round
(:func:`run_round`; :mod:`papertrail.nodes.style_loop` runs the rounds and keeps the chain's records):

1. **Work items.** Round 1: every paragraph of the six sections. Later rounds: the paragraphs that still
   carry a weighted style finding in the current version (a sentence-level finding in the paragraph, or a
   section-level finding in its section), plus the paragraphs for which no candidate was accepted in the
   round before.
2. **Claim cards** (``reauthor_cards``, role judge): one call per section that has a work item turns every
   sentence of the section's v0 paragraphs into a card (claim, citation markers, numbers, status, certainty).
   Code checks the reply: one card per sentence, in order; each card's markers are those of its sentence;
   every number of a sentence is on its card. One re-ask (``check_retry``); a paragraph whose cards still do
   not match keeps its text and is logged as ``cards_mismatch``.
3. **Candidates** (``reauthor_write``, role writer): one call per paragraph returns exactly three candidate
   paragraphs. The writer sees the cards, the gist of the neighbouring paragraphs, two human examples and the
   hard constraints. It never sees the earlier wording: that is what breaks "nudge the old sentence".
4. **Deterministic checks** per candidate: format (still one paragraph), the strict quality guard against the
   v0 paragraph (numbers, citation keys, protected terms, planned work written as done, length 0.75-1.30,
   unicode, grammar, readability shift), the per-sentence citation checks, and ``guard:exemplar_overlap``
   (six consecutive words shared with an example it was shown).
5. **Ranking.** Within a section, paragraph by paragraph: each surviving candidate is put into the section
   (with the best candidate of the earlier paragraphs in place) and the section's weighted style issues
   are counted; a candidate that raises the count is dropped (``no_gain``); the rest are ranked by the
   count, earlier candidates first on a tie. (R-v1 of the rule compared densities per 1,000 words.)
6. **Audit** (``reauthor_audit``, role judge): one batched call per section audits each paragraph's
   best-ranked candidate against the original paragraph and its cards; a paragraph whose candidate fails
   gets its next-ranked one audited in a second call (at most ``config.REAUTHOR_MAX_AUDITS_PER_PARAGRAPH``).
   Any of the five answers false rejects the candidate; no answer after one re-ask rejects it too.
7. **Version.** Paragraphs are accepted one by one. With at least one accepted paragraph the round writes a
   version; it is accepted when the full text's weighted issue count is not above the previous version's,
   otherwise it is archived with ``accepted=false`` (outcome ``plateau``, one failure case). The count, not
   the density D: a rewrite that is tighter and has no more issues would otherwise be thrown away whole
   because D rises with fewer words (dev runs of 2026-12-08, advisor directive S-005; decided after seeing
   those results and before the freeze, D-108). D is recorded and reported as before. The chain then stops
   with
   ``plateau`` when the gain was below ``min_gain`` (the version stays accepted), see ``style_loop``.

Everything is anchored on v0: cards are extracted from the v0 paragraphs in every round (the same request,
so it is served from the cache), and the guard, the citation checks and the audit compare a candidate with
the v0 paragraph, not with the previous round's rewrite. Meaning cannot drift round by round (D-100).

Records, in addition to what an O chain keeps (``versions/``, ``scores/``, ``rejected/``,
``loop_report.json``): ``cards/r<k>/<section>.json`` (cards and their check), ``candidates/r<k>/<block
id>.json`` (the three candidates, every check, the section density with each in place, rank, audit verdict,
the two example ids) and ``audit/reauthor_r<k>.json``. Every rejected candidate is one line in
``eval/failures.jsonl``. The rewrite ratio of a version (share of its sentences that equal no v0 sentence) is
reported only; no decision reads it.
"""

from __future__ import annotations

import math
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from typing import Any

from papertrail import config
from papertrail.human_refs import RefParagraph, exemplar_overlap, pick_exemplars
from papertrail.llm import load_prompt
from papertrail.nodes import run_data
from papertrail.nodes.checked import ask_checked, clip
from papertrail.nodes.revision import (
    WorkItem,
    candidate_format_problems,
    citation_regressions,
    citation_regressions_in_sections,
    describe_guard_failure,
    numbers_in,
    score_sections,
    section_weight,
    soft_flag_text,
    terms_in,
    weighted_findings,
    weighted_score,
)
from papertrail.nodes.scout import stage_calls
from papertrail.nodes.style_loop import (
    R_AUDIT_PROMPT_ID,
    R_CARDS_PROMPT_ID,
    R_WRITE_PROMPT_ID,
    STAGE_PREFIX,
    ReviseError,
    _failure_type,
    _Loop,
    _safe_target,
    _write_score,
    _write_version,
    chain_dir,
    loop_report_path,
    version_id_for,
)
from papertrail.nodes.verify import answered_problems
from papertrail.schemas import (
    BLOCK_ID_RE,
    REAUTHOR_AUDIT_CHECKS,
    SECTION_TITLES,
    AuditRecord,
    Block,
    BlockDecision,
    ClaimCardDraft,
    DraftVersion,
    LoopReport,
    ReauthorAuditDraft,
    ReauthorCandidatesDraft,
    ReauthorCardsDraft,
    RevisionRound,
    Section,
    StyleScore,
    new_draft_version,
    reauthor_audit_record,
)
from papertrail.store import append_failure_once
from papertrail.text import (
    CITE_RE,
    cite_keys,
    normalize_text,
    split_paragraphs,
    split_sentences,
    strip_citations,
    word_count,
)
from papertrail.tools.quality import NUMBER_RE, check_revision
from papertrail.tools.style_lint import Finding, lint

STRATEGY = "R"
CARDS_MISMATCH = "cards_mismatch"
EXEMPLAR_OVERLAP = "guard:exemplar_overlap"
NO_GAIN = "no_gain"
#: Reason codes of the audit's five checks (each check is true when all is well).
AUDIT_CHECK_CODES = {
    "claims_present": "audit:claims",
    "certainty_preserved": "audit:certainty",
    "no_new_content": "audit:new_content",
    "citation_attachment_ok": "audit:citation_attachment",
    "fluency_ok": "audit:fluency",
}
AUDIT_MISSING = "audit:missing"
AVOID_HEADER = "An earlier attempt at this paragraph was flagged for the following. Avoid it."
#: At most this many lines in the "avoid" list of a later round (the prompt stays short).
AVOID_MAX_LINES = 8
CARDS_DIR = "cards"
CANDIDATES_DIR = "candidates"


# =========================================================================== small text helpers
def _norm(text: str) -> str:
    return " ".join(text.split())


def block_id_in(answered: str) -> str:
    """The paragraph id inside an id as a model returned it. Models copy the label they were shown around
    the id ("[introduction-p1]", "Item introduction-p1"): the block id is taken out of it, so that a real
    answer is never counted as missing. Text without a block id is returned stripped (and matches nothing)."""
    found = BLOCK_ID_RE.search(answered)
    return found.group(0) if found else answered.strip()


def number_counts(text: str) -> Counter:
    """The numbers of ``text`` as the quality guard counts them (citation markers left out, thousands
    separators dropped)."""
    return Counter(n.replace(",", "") for n in NUMBER_RE.findall(strip_citations(text)))


def all_sentences(sections: Sequence[Section]) -> list[str]:
    return [s for section in sections for block in section.blocks for s in split_sentences(block.text)]


def rewrite_ratio(sections: Sequence[Section], v0: DraftVersion) -> float:
    """Share of the sentences of ``sections`` that equal no sentence of v0 (whitespace aside). 0.0 for a text
    without sentences."""
    known = {normalize_text(s) for s in all_sentences(v0.sections)}
    sentences = all_sentences(sections)
    if not sentences:
        return 0.0
    return round(sum(normalize_text(s) not in known for s in sentences) / len(sentences), 6)


def section_density(text: str, cfg: Mapping[str, Any]) -> float:
    """Weighted style findings per 1,000 words of one section's text."""
    report = lint(text, cfg)
    return 1000 * weighted_score(report) / report.words if report.words else 0.0


# =========================================================================== state of one round
@dataclass
class Attempt:
    """One candidate paragraph on its way through the checks, the ranking and the audit."""

    number: int  # 1, 2, 3: the order the writer returned them in
    text: str
    reason_codes: list[str] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)
    checks: dict[str, Any] = field(default_factory=dict)
    soft_flags: list[dict[str, Any]] = field(default_factory=list)
    weight_before: float | None = None  # weighted style issues of the section, the ranking's measure
    weight_after: float | None = None
    density_before: float | None = None  # per 1,000 words, recorded for information
    density_after: float | None = None
    rank: int | None = None
    audit: AuditRecord | None = None
    audited: bool = False
    accepted: bool = False

    @property
    def passed(self) -> bool:
        return not self.reason_codes

    @property
    def codes(self) -> list[str]:
        return list(dict.fromkeys(self.reason_codes))

    def reject(self, code: str, message: str) -> None:
        self.reason_codes.append(code)
        self.messages.append(f"{code}: {message}")

    @property
    def status(self) -> str:
        if self.accepted:
            return "accepted"
        if self.reason_codes:
            return "rejected"
        return "not_audited"  # passed the checks; a better-ranked candidate of the paragraph was accepted

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate": self.number,
            "text": self.text,
            "status": self.status,
            "rank": self.rank,
            "reason_codes": self.codes,
            "reasons": self.messages,
            "checks": self.checks,
            "soft_flags": self.soft_flags,
            "section_weight_before": self.weight_before,
            "section_weight_after": self.weight_after,
            "section_density_before": self.density_before,
            "section_density_after": self.density_after,
            "audited": self.audited,
            "audit": self.audit.model_dump(mode="json") if self.audit is not None else None,
        }


@dataclass
class ParagraphWork:
    """One paragraph a round rewrites. ``original`` is the v0 paragraph (the anchor of the cards and of every
    check); ``current`` is the paragraph in the version the round starts from."""

    section: str
    index: int  # 0-based position in the section
    count: int  # paragraphs in the section
    block_id: str
    original: str
    current: str
    why: list[str]
    findings: list[Finding]
    avoid: list[str] = field(default_factory=list)
    cards: list[ClaimCardDraft] | None = None
    card_problems: list[str] = field(default_factory=list)
    exemplars: tuple[RefParagraph, ...] = ()
    attempts: list[Attempt] = field(default_factory=list)
    call: dict[str, Any] | None = None

    @property
    def accepted(self) -> Attempt | None:
        return next((attempt for attempt in self.attempts if attempt.accepted), None)

    @property
    def codes(self) -> list[str]:
        """Reason codes of a paragraph that got no accepted candidate, without repeats."""
        if self.cards is None:
            return [CARDS_MISMATCH]
        return list(dict.fromkeys(code for attempt in self.attempts for code in attempt.codes))

    def to_item(self) -> dict[str, Any]:
        return {
            "target": self.block_id,
            "kind": "paragraph",
            "section": self.section,
            "why": self.why,
            "findings": [asdict(f) for f in self.findings],
            "sentence_findings": [],
        }


# =========================================================================== step 1: work items
def _blocks_match(parent: DraftVersion, v0: DraftVersion) -> None:
    """R keeps every paragraph in its place, so a version of its chain has v0's blocks, id for id."""
    for section in v0.sections:
        mine = parent.section(section.name)
        if mine is None or [b.id for b in mine.blocks] != [b.id for b in section.blocks]:
            raise ReviseError(
                f"version {parent.version_id} does not have the paragraphs of v0 in section {section.name}; "
                "strategy R rewrites paragraph by paragraph and cannot run on it"
            )
        for block in section.blocks:
            if len(split_paragraphs(block.text)) != 1:
                raise ReviseError(f"block {block.id} of v0 is not exactly one paragraph")


def _previous_round_file(loop: _Loop, number: int, block_id: str) -> str:
    return f"{chain_dir(loop.chain)}/{CANDIDATES_DIR}/r{number}/{block_id}.json"


def _avoid_lines(loop: _Loop, number: int, work: ParagraphWork, unaccepted_before: bool) -> list[str]:
    """What an earlier attempt at the paragraph was flagged for: the linter's findings on the current text,
    and, when the round before accepted no candidate, why its candidates were rejected."""
    lines = [f'{f.category}/{f.rule}: "{clip(f.match, 120)}"' for f in work.findings]
    relpath = _previous_round_file(loop, number - 1, work.block_id)
    if unaccepted_before and loop.store.exists(relpath):
        seen: set[str] = set()
        for attempt in loop.store.read_json(relpath).get("candidates", []):
            for reason in attempt.get("reasons", []):
                code = reason.split(":", 1)[0]
                if code not in seen:
                    seen.add(code)
                    lines.append(clip(f"rejected, {reason}", 300))
    return list(dict.fromkeys(lines))[:AVOID_MAX_LINES]


def select_paragraphs(
    loop: _Loop, number: int, parent: DraftVersion, v0: DraftVersion, report: LoopReport
) -> list[ParagraphWork]:
    """The paragraphs of round ``number`` (module docstring, step 1), in reading order."""
    _blocks_match(parent, v0)
    _, reports = score_sections(parent.version_id, parent.sections, loop.cfg)
    previous = report.rounds[number - 2] if number >= 2 and len(report.rounds) >= number - 1 else None
    unaccepted = {d.target for d in previous.decisions if not d.accepted} if previous is not None else set()
    works: list[ParagraphWork] = []
    for section in parent.sections:
        anchor = v0.section(section.name)
        assert anchor is not None  # _blocks_match
        found = weighted_findings(reports[section.name])
        section_level = [f for f in found if f.paragraph < 0]
        for index, block in enumerate(section.blocks):
            own = [f for f in found if f.paragraph == index]
            why: list[str] = []
            if number == 1:
                why.append("round 1 rewrites every paragraph")
            else:
                if own:
                    why.append(f"{len(own)} sentence-level style finding(s) in the paragraph")
                if section_level:
                    why.append(f"{len(section_level)} section-level style finding(s) in its section")
                if block.id in unaccepted:
                    why.append(f"no candidate was accepted in round {number - 1}")
            if not why:
                continue
            work = ParagraphWork(
                section=section.name,
                index=index,
                count=len(section.blocks),
                block_id=block.id,
                original=anchor.blocks[index].text,
                current=block.text,
                why=why,
                findings=[*own, *section_level],
            )
            if number > 1:
                work.avoid = _avoid_lines(loop, number, work, block.id in unaccepted)
            works.append(work)
    return works


# =========================================================================== step 2: claim cards
def paragraphs_text(section: Section) -> str:
    """The ``{paragraphs}`` of ``reauthor_cards``: each paragraph as its id and its numbered sentences."""
    parts = []
    for block in section.blocks:
        sentences = split_sentences(block.text)
        parts.append(f"[{block.id}]\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(sentences, start=1)))
    return "\n\n".join(parts)


def card_problems(
    block_id: str,
    sentences: Sequence[str],
    cards: Sequence[ClaimCardDraft],
    protected: Sequence[str] = (),
) -> list[str]:
    """Why the cards of one paragraph do not match its sentences (empty: they match). Besides the count, the
    markers and the numbers: every protected term and acronym of a sentence must be on its card word for
    word (the writer only sees the cards, and the guard rejects a rewrite that lost one), and a card of
    planned work must not record it as a plain statement (the first real runs rewrote "we will compare"
    as "are compared" from cards that said our_plan / states)."""
    if len(cards) != len(sentences):
        return [
            f"{block_id}: {len(cards)} card(s) for {len(sentences)} sentence(s); give exactly one card per "
            "sentence, without merging or splitting sentences"
        ]
    problems: list[str] = []
    for position, (sentence, card) in enumerate(zip(sentences, cards, strict=True), start=1):
        if card.n != position:
            problems.append(
                f"{block_id}: card {position} has n = {card.n}; number the cards 1, 2, ... in order"
            )
        wanted, given = Counter(cite_keys(sentence)), Counter(cite_keys(card.cite))
        if wanted != given:
            markers = " ".join(CITE_RE.findall(sentence)) or "no marker"
            problems.append(
                f"{block_id} card {position}: cite is {card.cite!r}, but sentence {position} has {markers}; "
                "copy the markers of the sentence exactly"
            )
        on_card = set(number_counts(" ".join([*card.numbers, card.claim])))
        missing = sorted(set(number_counts(sentence)) - on_card)
        if missing:
            problems.append(
                f"{block_id} card {position}: the number(s) {', '.join(missing)} of sentence {position} are "
                "not on the card; list every number of the sentence"
            )
        lost = [term for term in terms_in(sentence, protected) if term not in card.claim]
        if lost:
            problems.append(
                f"{block_id} card {position}: the term(s) {', '.join(lost)} of sentence {position} are not "
                "in the claim; keep every technical term, name and acronym exactly as written"
            )
        if card.status == "our_plan" and card.certainty == "states":
            problems.append(
                f"{block_id} card {position}: status is our_plan but certainty is 'states'; planned work is "
                "'planned' (or 'may' / 'suggests' when the sentence hedges), never a plain statement"
            )
    return problems


def cards_text(cards: Sequence[ClaimCardDraft]) -> str:
    """The ``{cards}`` of ``reauthor_write`` and of the audit items: one line per card."""
    return "\n".join(
        f"{card.n}. {card.claim} | status: {card.status} | certainty: {card.certainty} | "
        f"cite: {card.cite or 'none'} | numbers: {', '.join(card.numbers) or 'none'}"
        for card in cards
    )


def extract_cards(loop: _Loop, number: int, section: Section) -> dict[str, Any]:
    """The claim cards of every paragraph of one v0 section: one ``reauthor_cards`` call, checked by code and
    re-asked once. Returns the record written to ``cards/r<k>/<section>.json``; ``paragraphs[id]["cards"]``
    is None for a paragraph whose cards do not match."""
    ids = [block.id for block in section.blocks]
    sentences = {block.id: split_sentences(block.text) for block in section.blocks}

    def problems_of(draft: ReauthorCardsDraft) -> dict[str, list[str]]:
        answered = [block_id_in(p.paragraph_id) for p in draft.paragraphs]
        found: dict[str, list[str]] = {}
        for problem in answered_problems(answered, ids, "paragraph ids"):
            found.setdefault("", []).append(problem)
        first = {}
        for paragraph_id, paragraph in zip(answered, draft.paragraphs, strict=True):
            first.setdefault(paragraph_id, paragraph)
        for block_id in ids:
            if block_id not in first:
                found.setdefault(block_id, []).append(f"{block_id}: no cards were returned")
                continue
            issues = card_problems(block_id, sentences[block_id], first[block_id].cards, loop.protected)
            if issues:
                found[block_id] = issues
        return found

    reply = ask_checked(
        loop.store,
        loop.gateway,
        "judge",
        R_CARDS_PROMPT_ID,
        {"section": SECTION_TITLES[section.name], "paragraphs": paragraphs_text(section)},
        ReauthorCardsDraft,
        lambda draft: [p for issues in problems_of(draft).values() for p in issues],
        what=f"claim cards of {section.name}, round {number}",
        stage=loop.stage,
    )
    left = problems_of(reply.draft)
    by_id = {}
    for paragraph in reply.draft.paragraphs:
        by_id.setdefault(block_id_in(paragraph.paragraph_id), paragraph)
    record = {
        "chain": loop.chain,
        "strategy": STRATEGY,
        "round": number,
        "section": section.name,
        "prompt": load_prompt(R_CARDS_PROMPT_ID).ref,
        "model": loop.gateway.model_for("judge"),
        "source": "the paragraphs of v0 (cards are anchored on v0 in every round)",
        "paragraphs": {
            block_id: {
                "sentences": sentences[block_id],
                "cards": None
                if block_id in left or block_id not in by_id
                else [card.model_dump(mode="json") for card in by_id[block_id].cards],
                "problems": left.get(block_id, []),
            }
            for block_id in ids
        },
        "attempts": reply.attempts,
        "problems_left": reply.problems,
    }
    loop.store.write_json(f"{chain_dir(loop.chain)}/{CARDS_DIR}/r{number}/{section.name}.json", record)
    return record


# =========================================================================== step 3: candidates
def _gist(cards: Sequence[ClaimCardDraft] | None) -> str:
    return cards[0].claim if cards else "not available"


def write_variables(
    work: ParagraphWork,
    *,
    section_cards: Mapping[str, list[ClaimCardDraft] | None],
    neighbours: Sequence[str],
    protected: Sequence[str],
    length_ratio: tuple[float, float],
) -> dict[str, Any]:
    """The variables of one ``reauthor_write`` call. ``neighbours`` are the block ids of the section in
    order; the gist of a neighbouring paragraph is the claim of its first card."""
    assert work.cards is not None and len(work.exemplars) == config.REAUTHOR_EXEMPLARS
    before = (
        _gist(section_cards.get(neighbours[work.index - 1]))
        if work.index > 0
        else "nothing; this is the first paragraph of the section"
    )
    after = (
        _gist(section_cards.get(neighbours[work.index + 1]))
        if work.index + 1 < len(neighbours)
        else "nothing; this is the last paragraph of the section"
    )
    words_before = word_count(work.original)
    markers = list(dict.fromkeys(CITE_RE.findall(work.original)))
    return {
        "section": SECTION_TITLES[work.section],
        "index": work.index + 1,
        "count": work.count,
        "prev_gist": before,
        "next_gist": after,
        "cards": cards_text(work.cards),
        "exemplar_1": work.exemplars[0].text,
        "exemplar_2": work.exemplars[1].text,
        "numbers": ", ".join(numbers_in(work.original)) or "none",
        "cite_markers": "; ".join(markers) or "none",
        "protected_terms": ", ".join(terms_in(work.original, protected)) or "none",
        "min_words": math.ceil(words_before * max(length_ratio[0], config.REAUTHOR_PROMPT_LENGTH_RATIO[0])),
        "max_words": math.floor(words_before * min(length_ratio[1], config.REAUTHOR_PROMPT_LENGTH_RATIO[1])),
        "avoid_block": "\n".join([AVOID_HEADER, *(f"- {line}" for line in work.avoid)]) if work.avoid else "",
    }


def write_candidates(loop: _Loop, work: ParagraphWork, variables: Mapping[str, Any]) -> None:
    """One ``reauthor_write`` call: three candidates for ``work``. A failed call raises (the round does not go
    on with a paragraph missing; the chain resumes from the cache)."""
    draft, record = loop.gateway.call_structured(
        "writer", R_WRITE_PROMPT_ID, variables, ReauthorCandidatesDraft
    )
    work.call = {
        "prompt": record.prompt_id,
        "model": record.model,
        "cache_key": record.cache_key,
        "cache_hit": record.cache_hit,
        "cost_usd": record.cost_usd,
    }
    work.attempts = [Attempt(number=n, text=text.strip()) for n, text in enumerate(draft.texts(), start=1)]


# =========================================================================== step 4: deterministic checks
def check_attempt(loop: _Loop, work: ParagraphWork, attempt: Attempt) -> None:
    """Every deterministic check of one candidate (module docstring, step 4). All checks run, so a rejected
    candidate lists every reason."""
    text = attempt.text
    item = WorkItem(
        target=work.block_id,
        kind="paragraph",
        section=work.section,
        block_index=work.index,
        text=work.original,
    )
    for problem in candidate_format_problems(item, text):
        attempt.reject("format", problem)
    if _norm(text) == _norm(work.current):
        attempt.reject("unchanged", "the candidate is the current text of the paragraph")
    settings = loop.options.guard
    guard = check_revision(
        work.original,
        text,
        section=work.section,
        protected_terms=list(loop.protected),
        grade_band=settings.grade_band,
        max_grade_shift=settings.max_grade_shift,
        length_ratio=settings.length_ratio,
    )
    attempt.checks["quality_guard"] = guard.to_dict()
    attempt.soft_flags = list(guard.soft)
    for failure in guard.hard:
        attempt.reject(f"guard:{failure['check']}", describe_guard_failure(failure))
    regressions = citation_regressions(work.original, text, section=work.section, context=loop.context)
    attempt.checks["citation_check"] = regressions
    for problem in regressions:
        attempt.reject("citation_check", problem)
    copied = {
        exemplar.id: runs
        for exemplar in work.exemplars
        if (runs := exemplar_overlap(text, exemplar.text, n=config.REAUTHOR_OVERLAP_WORDS))
    }
    attempt.checks["exemplar_overlap"] = copied
    for exemplar_id, runs in copied.items():
        attempt.reject(
            EXEMPLAR_OVERLAP,
            f"shares {config.REAUTHOR_OVERLAP_WORDS} or more consecutive words with example {exemplar_id}: "
            + "; ".join(f"'{clip(run, 120)}'" for run in runs),
        )


# =========================================================================== step 5: ranking
def rank_section(works: Sequence[ParagraphWork], blocks: Sequence[str], cfg: Mapping[str, Any]) -> None:
    """Rank the surviving candidates of one section's paragraphs (module docstring, step 5). ``blocks`` are
    the section's current paragraphs; ``works`` its work items in paragraph order. The measure is the
    section's weighted issue count, not its density per 1,000 words: with the density a candidate that is
    merely shorter was dropped for the same findings over fewer words (first real runs; advisor directive
    S-004). Length is the length guard's business. The density is still recorded."""
    placed = list(blocks)
    for work in works:
        before_text = "\n\n".join(placed)
        base, base_density = section_weight(before_text, cfg), section_density(before_text, cfg)
        for attempt in work.attempts:
            if not attempt.passed:
                continue
            trial = "\n\n".join(attempt.text if i == work.index else text for i, text in enumerate(placed))
            attempt.weight_before, attempt.weight_after = base, section_weight(trial, cfg)
            attempt.density_before = round(base_density, 6)
            attempt.density_after = round(section_density(trial, cfg), 6)
            if attempt.weight_after > attempt.weight_before + 1e-9:
                attempt.reject(
                    NO_GAIN,
                    f"the weighted style issues of the {work.section} section rise with this candidate in "
                    f"place ({attempt.weight_before:g} -> {attempt.weight_after:g})",
                )
        ranked = sorted((a for a in work.attempts if a.passed), key=lambda a: (a.weight_after, a.number))
        for rank, attempt in enumerate(ranked, start=1):
            attempt.rank = rank
        if ranked:
            placed[work.index] = ranked[0].text


# =========================================================================== step 6: audit
def audit_items_text(pairs: Sequence[tuple[ParagraphWork, Attempt]]) -> str:
    """The ``{items}`` of ``reauthor_audit``: id, original paragraph, claim cards, rewrite, soft flags."""
    blocks = []
    for work, attempt in pairs:
        assert work.cards is not None
        lines = [
            f"Item {work.block_id}",
            f'Original paragraph:\n"""{work.original}"""',
            f"Claim cards:\n{cards_text(work.cards)}",
            f'Rewrite:\n"""{attempt.text}"""',
        ]
        if attempt.soft_flags:
            lines.append("Automatic flags: " + "; ".join(soft_flag_text(flag) for flag in attempt.soft_flags))
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def audit_section(
    loop: _Loop, number: int, section: str, works: Sequence[ParagraphWork]
) -> list[dict[str, Any]]:
    """Audit one section's paragraphs (module docstring, step 6): the best-ranked candidate of each first,
    then the next-ranked one of the paragraphs that failed. Marks the accepted attempts; returns the log of
    the audit calls."""
    prompt = load_prompt(R_AUDIT_PROMPT_ID)
    model = loop.gateway.model_for("judge")
    log: list[dict[str, Any]] = []
    for attempt_number in range(1, config.REAUTHOR_MAX_AUDITS_PER_PARAGRAPH + 1):
        pairs = []
        for work in works:
            if work.accepted is not None:
                continue
            waiting = sorted(
                (a for a in work.attempts if a.passed and not a.audited), key=lambda a: a.rank or 0
            )
            if waiting:
                pairs.append((work, waiting[0]))
        if not pairs:
            break
        ids = [work.block_id for work, _ in pairs]
        reply = ask_checked(
            loop.store,
            loop.gateway,
            "judge",
            R_AUDIT_PROMPT_ID,
            {"section": SECTION_TITLES[section], "items": audit_items_text(pairs)},
            ReauthorAuditDraft,
            lambda draft, ids=ids: answered_problems(
                [block_id_in(i.item_id) for i in draft.items], ids, "items"
            ),
            what=f"audit of {section}, round {number}, pass {attempt_number}",
            stage=loop.stage,
        )
        verdicts: dict[str, Any] = {}
        for verdict in reply.draft.items:
            verdicts.setdefault(block_id_in(verdict.item_id), verdict)
        entries = []
        for work, attempt in pairs:
            attempt.audited = True
            verdict = verdicts.get(work.block_id)
            if verdict is None:
                attempt.reject(
                    AUDIT_MISSING, "the audit gave no verdict for this candidate, even after one re-ask"
                )
            else:
                attempt.audit = reauthor_audit_record(
                    verdict, target=work.block_id, model=model, prompt_id=prompt.ref
                )
                issues = "; ".join(attempt.audit.issues)
                for check in REAUTHOR_AUDIT_CHECKS:
                    if not attempt.audit.checks[check]:
                        attempt.reject(
                            AUDIT_CHECK_CODES[check], f"{check} is false" + (f" ({issues})" if issues else "")
                        )
                attempt.accepted = attempt.passed
            entries.append(
                {
                    "id": work.block_id,
                    "candidate": attempt.number,
                    "rank": attempt.rank,
                    "outcome": "missing" if attempt.audit is None else attempt.audit.verdict,
                    "record": attempt.audit.model_dump(mode="json") if attempt.audit is not None else None,
                }
            )
        log.append(
            {
                "pass": attempt_number,
                "items": entries,
                "attempts": reply.attempts,
                "problems_left": reply.problems,
            }
        )
    return log


# =========================================================================== records
def _candidates_record(loop: _Loop, number: int, work: ParagraphWork) -> str:
    relpath = f"{chain_dir(loop.chain)}/{CANDIDATES_DIR}/r{number}/{work.block_id}.json"
    accepted = work.accepted
    loop.store.write_json(
        relpath,
        {
            "chain": loop.chain,
            "strategy": STRATEGY,
            "round": number,
            "target": work.block_id,
            "section": work.section,
            "paragraph": work.index + 1,
            "why": work.why,
            "original_v0": work.original,
            "current": work.current,
            "cards": None if work.cards is None else [card.model_dump(mode="json") for card in work.cards],
            "card_problems": work.card_problems,
            "exemplars": [exemplar.id for exemplar in work.exemplars],
            "avoid": work.avoid,
            "call": work.call,
            "candidates": [attempt.to_dict() for attempt in work.attempts],
            "accepted_candidate": accepted.number if accepted is not None else None,
        },
    )
    return relpath


def _shown_attempt(work: ParagraphWork) -> Attempt | None:
    """The candidate that stands for a paragraph without an accepted one: the last audited, else the first."""
    audited = [a for a in work.attempts if a.audited]
    if audited:
        return max(audited, key=lambda a: a.rank or 0)
    return work.attempts[0] if work.attempts else None


def _rejected_record(
    loop: _Loop, number: int, work: ParagraphWork, candidates_file: str, style_before: float
) -> str:
    """``rejected/r<k>-<block id>.json`` in the format of an O chain (the UI lists rejected edits from it):
    one file per paragraph that got no accepted candidate, showing one candidate; all of them are in the
    paragraph's candidates file."""
    relpath = f"{chain_dir(loop.chain)}/rejected/r{number}-{_safe_target(work.block_id)}.json"
    shown = _shown_attempt(work)
    reasons = (
        [f"{CARDS_MISMATCH}: " + "; ".join(work.card_problems)]
        if work.cards is None
        else [f"candidate {a.number}: {message}" for a in work.attempts for message in a.messages]
    )
    loop.store.write_json(
        relpath,
        {
            "chain": loop.chain,
            "strategy": STRATEGY,
            "round": number,
            "target": work.block_id,
            "kind": "paragraph",
            "section": work.section,
            "reason_codes": work.codes,
            "reasons": reasons,
            "original": work.current,
            "original_v0": work.original,
            "candidate": shown.text if shown is not None else "",
            "candidate_number": shown.number if shown is not None else None,
            "candidates_file": candidates_file,
            "findings": [asdict(f) for f in work.findings],
            "sentence_findings": [],
            "checks": shown.checks if shown is not None else {},
            "soft_flags": shown.soft_flags if shown is not None else [],
            "audit": shown.audit.model_dump(mode="json") if shown is not None and shown.audit else None,
            "style_before": style_before,
            "style_after": None,
            "call": work.call,
        },
    )
    return relpath


def _log_failures(loop: _Loop, number: int, work: ParagraphWork, candidates_file: str) -> None:
    """One line in ``eval/failures.jsonl`` per rejected candidate, and one for a paragraph whose cards did not
    match. No chain name in the summary: a chain replayed from the cache logs nothing new (D-064)."""
    common = {
        "stage": STAGE_PREFIX,
        "severity": 1,
        "run_id": loop.store.run_id,
        "task_id": loop.task_id,
        "evidence_path": f"runs/{loop.store.run_id}/{candidates_file}",
    }
    if work.cards is None:
        append_failure_once(
            **common,
            type="other",
            detected_by="guard",
            summary=clip(
                f"Strategy R round {number}, {work.block_id}: {CARDS_MISMATCH}, the paragraph is kept. "
                + " | ".join(work.card_problems)
                + f". Paragraph: '{clip(work.original, 220)}'",
                1400,
            ),
        )
        return
    for attempt in work.attempts:
        if attempt.passed:
            continue
        failure_type, detected_by = _failure_type(attempt.codes)
        append_failure_once(
            **common,
            type=failure_type,
            detected_by=detected_by,
            summary=clip(
                f"Strategy R round {number}, {work.block_id}, candidate {attempt.number}: rejected "
                f"({', '.join(attempt.codes)}). "
                + " | ".join(attempt.messages)
                + f". Original: '{clip(work.original, 220)}' Candidate: '{clip(attempt.text, 220)}'",
                1400,
            ),
        )


def _decision(loop: _Loop, parent: DraftVersion, work: ParagraphWork, candidates_file: str) -> BlockDecision:
    section = parent.section(work.section)
    assert section is not None
    before = section_weight(section.text, loop.cfg)
    accepted = work.accepted
    after = None
    if accepted is not None:
        after = section_weight(
            "\n\n".join(accepted.text if i == work.index else b.text for i, b in enumerate(section.blocks)),
            loop.cfg,
        )
    reasons = (
        [f"candidate {accepted.number} passed the deterministic checks and the audit"]
        if accepted is not None
        else (
            [f"{CARDS_MISMATCH}: " + "; ".join(work.card_problems)]
            if work.cards is None
            else [f"candidate {a.number}: {message}" for a in work.attempts for message in a.messages]
        )
    )
    return BlockDecision(
        target=work.block_id,
        accepted=accepted is not None,
        reasons=reasons,
        guard={
            "kind": "paragraph",
            "strategy": STRATEGY,
            "reason_codes": [] if accepted is not None else work.codes,
            "why": work.why,
            "exemplars": [exemplar.id for exemplar in work.exemplars],
            "accepted_candidate": accepted.number if accepted is not None else None,
            "candidates": [
                {"candidate": a.number, "status": a.status, "rank": a.rank, "reason_codes": a.codes}
                for a in work.attempts
            ],
            "candidates_file": candidates_file,
            "soft_flags": accepted.soft_flags if accepted is not None else [],
            "audit": accepted.audit.model_dump(mode="json")
            if accepted is not None and accepted.audit
            else None,
            "call": work.call,
        },
        style_before=before,
        style_after=after,
    )


def _assert_content_kept(work: ParagraphWork, attempt: Attempt) -> None:
    """An accepted paragraph has exactly the numbers and the citation keys of the v0 paragraph. The quality
    guard already rejected anything else; this makes the property explicit where the version is assembled."""
    if number_counts(attempt.text) != number_counts(work.original) or Counter(
        cite_keys(attempt.text)
    ) != Counter(cite_keys(work.original)):
        raise ReviseError(
            f"internal: the accepted candidate of {work.block_id} lacks the numbers and citation keys "
            "of the original paragraph although it passed the quality guard"
        )


# =========================================================================== one round
def run_round(
    loop: _Loop, number: int, parent: DraftVersion, parent_score: StyleScore, report: LoopReport
) -> tuple[RevisionRound, DraftVersion | None]:
    """One round of strategy R (module docstring). Returns the round's record and the version it wrote when
    that version is accepted (D not above the parent's), else None."""
    if loop.exemplars is None:
        raise ReviseError("internal: strategy R was started without its exemplar pool")
    store = loop.store
    started = time.monotonic()
    calls_before = len(stage_calls(store, loop.stage))
    v0 = run_data.read_v0(store)
    works = select_paragraphs(loop, number, parent, v0, report)
    store.log_event(
        loop.stage,
        "start",
        f"Round {number} from {parent.version_id}: D = {parent_score.density:.2f}; {len(works)} paragraph(s) "
        "to rewrite from claim cards",
        {"round": number, "parent": parent.version_id, "targets": [work.block_id for work in works]},
    )

    def finish(**fields: Any) -> RevisionRound:
        calls = stage_calls(store, loop.stage)[calls_before:]
        return RevisionRound(
            round=number,
            parent_id=parent.version_id,
            score_before=parent_score,
            work_items=[work.to_item() for work in works],
            cost_usd=round(sum(c.cost_usd for c in calls), 6),
            model_calls=len(calls),
            cache_hits=sum(c.cache_hit for c in calls),
            elapsed_s=round(time.monotonic() - started, 3),
            **fields,
        )

    if not works:
        return (
            finish(
                outcome="no_work_items",
                candidates=0,
                accepted=0,
                rejected=0,
                candidates_generated=0,
                candidates_passed_checks=0,
            ),
            None,
        )

    workers = max(1, loop.options.max_workers)
    by_section: dict[str, list[ParagraphWork]] = {}
    for work in works:
        by_section.setdefault(work.section, []).append(work)

    # step 2: cards of every section that has a work item (v0 paragraphs)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            name: pool.submit(extract_cards, loop, number, v0.section(name))  # type: ignore[arg-type]
            for name in by_section
        }
    section_cards: dict[str, dict[str, list[ClaimCardDraft] | None]] = {}
    for name, future in futures.items():
        record = future.result()
        section_cards[name] = {
            block_id: None
            if entry["cards"] is None
            else [ClaimCardDraft.model_validate(card) for card in entry["cards"]]
            for block_id, entry in record["paragraphs"].items()
        }
        for work in by_section[name]:
            work.cards = section_cards[name][work.block_id]
            work.card_problems = record["paragraphs"][work.block_id]["problems"]

    # step 3: three candidates per paragraph that has cards
    ready = [work for work in works if work.cards is not None]
    for work in ready:
        work.exemplars = pick_exemplars(
            loop.exemplars,
            run_id=store.run_id,
            section=work.section,
            paragraph=work.index + 1,
            round_number=number,
        )
    with ThreadPoolExecutor(max_workers=workers) as pool:
        written = [
            pool.submit(
                write_candidates,
                loop,
                work,
                write_variables(
                    work,
                    section_cards=section_cards[work.section],
                    neighbours=[b.id for b in v0.section(work.section).blocks],  # type: ignore[union-attr]
                    protected=loop.protected,
                    length_ratio=loop.options.guard.length_ratio,
                ),
            )
            for work in ready
        ]
    for future in written:
        future.result()

    # steps 4 and 5: deterministic checks, then the ranking inside each section
    for work in ready:
        for attempt in work.attempts:
            check_attempt(loop, work, attempt)
    generated = sum(len(work.attempts) for work in ready)
    passed_checks = sum(attempt.passed for work in ready for attempt in work.attempts)
    for name, section_works in by_section.items():
        section = parent.section(name)
        assert section is not None
        rank_section(
            [w for w in section_works if w.cards is not None], [b.text for b in section.blocks], loop.cfg
        )

    # step 6: the audit, one section at a time in a worker each
    with ThreadPoolExecutor(max_workers=workers) as pool:
        audits = {
            name: pool.submit(audit_section, loop, number, name, [w for w in ws if w.cards is not None])
            for name, ws in by_section.items()
        }
    audit_log = {name: future.result() for name, future in audits.items()}
    audit_file = f"{chain_dir(loop.chain)}/audit/reauthor_r{number}.json"
    store.write_json(
        audit_file,
        {
            "chain": loop.chain,
            "strategy": STRATEGY,
            "round": number,
            "parent_id": parent.version_id,
            "prompt": load_prompt(R_AUDIT_PROMPT_ID).ref,
            "model": loop.gateway.model_for("judge"),
            "sections": audit_log,
        },
    )

    # records of every paragraph
    decisions: list[BlockDecision] = []
    rejected_files: list[str] = []
    for work in works:
        candidates_file = _candidates_record(loop, number, work)
        decision = _decision(loop, parent, work, candidates_file)
        if work.accepted is None:
            rejected_files.append(
                _rejected_record(loop, number, work, candidates_file, decision.style_before)
            )
        else:
            _assert_content_kept(work, work.accepted)
        _log_failures(loop, number, work, candidates_file)
        decisions.append(decision)
        state = (
            f"accepted candidate {work.accepted.number}"
            if work.accepted is not None
            else "no candidate accepted (" + ", ".join(work.codes) + ")"
        )
        store.log_event(
            loop.stage,
            "progress",
            clip(f"Round {number}, {work.block_id}: {state}", 1500),
            {"round": number, "target": work.block_id, "reason_codes": work.codes},
        )
    accepted = [work for work in works if work.accepted is not None]
    reasons = Counter(code for work in works if work.accepted is None for code in work.codes)
    common = {
        "candidates": len(works),
        "accepted": len(accepted),
        "rejected": len(works) - len(accepted),
        "rejection_reasons": dict(sorted(reasons.items())),
        "decisions": decisions,
        "audit_file": audit_file,
        "rejected_files": rejected_files,
        "candidates_generated": generated,
        "candidates_passed_checks": passed_checks,
    }
    if not accepted:
        return finish(outcome="no_accepted_changes", **common), None

    # step 7: the version
    new_text = {work.block_id: work.accepted.text for work in accepted}  # type: ignore[union-attr]
    sections = [
        Section(
            name=section.name,
            blocks=[Block(id=b.id, text=new_text[b.id]) if b.id in new_text else b for b in section.blocks],
        )
        for section in parent.sections
    ]
    regressions = citation_regressions_in_sections(v0.sections, sections, context=loop.context)
    if regressions:  # every accepted candidate passed the same per-sentence checks against v0: a bug
        raise ReviseError(
            "internal: the assembled version has citation problems v0 did not have although every accepted "
            "candidate passed the citation checks: " + "; ".join(regressions)
        )
    version_id = version_id_for(loop.chain, number)
    score, new_reports = score_sections(version_id, sections, loop.cfg)
    version_accepted = score.weighted_total <= parent_score.weighted_total + 1e-9
    version = _write_version(
        loop,
        new_draft_version(
            version_id=version_id,
            parent_id=parent.version_id,
            round=number,
            strategy=STRATEGY,
            sections=sections,
            accepted=version_accepted,
            block_decisions=decisions,
        ),
    )
    _write_score(loop, score, new_reports)
    drop = 1 - score.density / parent_score.density if parent_score.density else None
    record = finish(
        outcome="accepted" if version_accepted else "plateau",
        score_after=score,
        relative_drop=round(drop, 6) if drop is not None else None,
        version_id=version.version_id,
        version_accepted=version_accepted,
        rewrite_ratio=rewrite_ratio(sections, v0),
        **common,
    )
    if not version_accepted:
        append_failure_once(
            stage=STAGE_PREFIX,
            type="score_regression",
            severity=1,
            summary=(
                f"Strategy R round {number}: the weighted issues of the full text rose from "
                f"{parent_score.weighted_total:g} to {score.weighted_total:g} "
                f"(D {parent_score.density:.4f} -> "
                f"{score.density:.4f}) with {len(accepted)} accepted paragraph(s) "
                f"({', '.join(w.block_id for w in accepted)}) although no candidate raised its own section's "
                "count when it was ranked; the round's version is archived with accepted=false."
            ),
            detected_by="runtime",
            run_id=store.run_id,
            task_id=loop.task_id,
            evidence_path=f"runs/{store.run_id}/{loop_report_path(loop.chain)}",
        )
    return record, version if version_accepted else None


__all__ = [
    "AUDIT_CHECK_CODES",
    "CARDS_MISMATCH",
    "EXEMPLAR_OVERLAP",
    "Attempt",
    "ParagraphWork",
    "audit_section",
    "block_id_in",
    "card_problems",
    "cards_text",
    "check_attempt",
    "extract_cards",
    "number_counts",
    "paragraphs_text",
    "rank_section",
    "rewrite_ratio",
    "run_round",
    "section_density",
    "select_paragraphs",
    "write_variables",
]
