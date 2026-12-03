"""``verify_citations`` (SPEC §7): deterministic checks of a draft's citation markers and cited numbers.

The check runs sentence by sentence (``papertrail.text.split_sentences`` on every paragraph block). A sentence
is *cited* when it holds at least one well-formed marker ``[@S01]`` or ``[@S01; @S04]``. Errors make a
sentence fail (the verify stage repairs it once and deletes it if it still fails); warnings are only reported.

Errors (code: rule)

- ``malformed_marker``: a bracket group that is meant as a citation but is not one of the two allowed forms
  (``[S01]``, ``[@S1]``, ``[@S01, @S04]`` ...).
- ``bare_key``: a source key or an evidence id in the running text (``as S08 shows``): finalize turns only
  markers into references, and readers never see our ids. A marker that names evidence ids (``[@E06-2]``)
  is a ``malformed_marker``; the source it points to (S06) still counts as mentioned, so the repair is shown
  that source's evidence and may cite it.
- ``multiple_markers``: more than one marker in a sentence; SPEC §4 allows one, right before the final
  punctuation (``[@S01; @S04]`` cites two sources).
- ``marker_placement``: the marker is not immediately followed by the sentence's final ``.``, ``!`` or ``?``.
- ``unknown_key``: a key that is not a source of this run.
- ``key_without_evidence``: a key of a source that has no evidence in this run (no abstract was read), so
  nothing could ever support the sentence.
- ``number_not_in_evidence``: a number in a cited sentence that appears in no evidence quote of the cited
  sources. Numbers are normalised exactly as the quality guard does (:func:`papertrail.tools.quality.
  plain_numbers`) after our own identifiers are taken out (the "1" of ``S01`` is not a number): markers
  are removed, ``1,000`` equals ``1000``, and a trailing percent sign is ignored,
  so ``54.3%`` in the text matches ``54.3%`` or ``54.3`` in a quote (and vice versa). Otherwise the comparison
  is exact: ``54.30`` does not match ``54.3`` and numbers written in words are not checked. Only the quotes
  count, not the paraphrases (the quote is the verbatim text of the source).
- ``result_claim``: a result of our own work (``RESULT_CLAIM_RE`` of the guard: "our results show", "we
  found" ...) in a section that describes planned work: abstract, methodology, experiments, conclusion.
- ``novelty_claim`` (only when the chosen idea forbids novelty claims, i.e. it was judged
  ``likely_already_done``): "novel", "the first", "for the first time" ...

Warnings

- ``uncited_prior_work``: a sentence without any citation that clearly talks about prior work ("prior work",
  "previous studies", "has been shown" ...). Not in the abstract, which carries no citation markers by
  design (``abstract_write``).
- ``novelty_claim`` when novelty claims are not forbidden: the novelty check is no proof of novelty.

Sentence ids are ``<block id>-s<n>`` (``related_work-p2-s3`` = third sentence of the second paragraph of
Related Work). The checks are per sentence and need no other context than the section name, so a revised
text can be checked again with :func:`verify_citations` (whole sections) or :func:`check_sentence`.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from papertrail.schemas import Evidence, Section, Source
from papertrail.text import CITE_KEY_RE, CITE_RE, split_paragraphs, split_sentences
from papertrail.tools.quality import PLANNED_SECTIONS, RESULT_CLAIM_RE, plain_numbers

#: Any bracket group; a group holding "@" or a source key is meant as a citation marker.
BRACKET_RE = re.compile(r"\[[^\[\]]*\]")
#: A source key as a token (S01 ... S999), also right after "@".
KEY_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9])S\d{2,3}(?![A-Za-z0-9])")
#: An evidence id as a token (E03-2 = item 2 of source S03); group 1 is the number of its source.
EVIDENCE_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9])E(\d{2,3})-[1-9]\d*(?![A-Za-z0-9])")
#: Our own identifiers (source keys and evidence ids): their digits are not numbers of the text.
ID_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9])(?:S\d{2,3}|E\d{2,3}-[1-9]\d*)(?![A-Za-z0-9])")
#: A sentence whose only marker sits right before its final punctuation (closing quotes may follow).
_FINAL_MARKER_RE = re.compile(r"(?P<marker>" + CITE_RE.pattern + r")[.!?][\"”’')\]]*$")
#: Uncited sentences that clearly talk about prior work (a warning, never an error).
PRIOR_WORK_RE = re.compile(
    r"\b(?:prior|previous|earlier|existing|past|recent) (?:work|works|studies|study|research|literature|"
    r"papers|approaches|methods|models|evaluations|findings)\b"
    r"|\b(?:has|have) been (?:shown|reported|demonstrated|found|documented|observed)\b"
    r"|\b(?:studies|researchers|authors|papers) (?:have|has) (?:shown|reported|found|demonstrated|proposed|"
    r"used|applied|argued)\b"
    r"|\b(?:in|from|across) the literature\b",
    re.I,
)
#: Claims of novelty: an error when the idea was judged likely already done, otherwise a warning.
NOVELTY_RE = re.compile(
    r"\b(?:novel|novelty|for the first time|(?:is|are|be|being) the first|first (?:study|work|paper|attempt|"
    r"approach|method|framework|audit|analysis|to)|unprecedented|pioneering|groundbreaking)\b",
    re.I,
)

ERROR_CODES = (
    "malformed_marker",
    "bare_key",
    "multiple_markers",
    "marker_placement",
    "unknown_key",
    "key_without_evidence",
    "number_not_in_evidence",
    "result_claim",
    "novelty_claim",
)
WARNING_CODES = ("uncited_prior_work", "novelty_claim")


@dataclass(frozen=True)
class Issue:
    """One finding: ``code`` (see the module docstring) and a message that says what to fix."""

    code: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


@dataclass(frozen=True)
class CitationContext:
    """What the checks need to know about the run: its source keys, the evidence of every source, and the
    novelty rule. Build it with :func:`citation_context`."""

    known_keys: frozenset[str]
    evidence_by_key: Mapping[str, tuple[Evidence, ...]]
    numbers_by_key: Mapping[str, frozenset[str]]
    planned_sections: frozenset[str] = frozenset(PLANNED_SECTIONS)
    novelty_claims_forbidden: bool = False

    def evidence_for(self, keys: Iterable[str]) -> list[Evidence]:
        return [item for key in dict.fromkeys(keys) for item in self.evidence_by_key.get(key, ())]


def citation_context(
    sources: Iterable[Source] | Iterable[str],
    evidence: Iterable[Evidence],
    *,
    planned_sections: Collection[str] = PLANNED_SECTIONS,
    novelty_claims_forbidden: bool = False,
) -> CitationContext:
    """``sources``: the run's sources (or their keys; the union read by ``run_data.run_sources``);
    ``evidence``: the run's evidence (``run_data.run_evidence``). Evidence that failed the verbatim check is
    ignored: it may never support anything."""
    keys = frozenset(s if isinstance(s, str) else s.key for s in sources)
    grouped: dict[str, list[Evidence]] = {}
    for item in evidence:
        if item.verbatim_ok:
            grouped.setdefault(item.source_key, []).append(item)
    by_key = {key: tuple(items) for key, items in grouped.items()}
    numbers = {
        key: frozenset(n for item in items for n in plain_numbers(item.quote))
        for key, items in by_key.items()
    }
    return CitationContext(
        known_keys=keys,
        evidence_by_key=by_key,
        numbers_by_key=numbers,
        planned_sections=frozenset(planned_sections),
        novelty_claims_forbidden=novelty_claims_forbidden,
    )


@dataclass
class SentenceCheck:
    """The result for one sentence. ``keys`` are the keys of its well-formed markers (in order, without
    repeats); ``mentioned_keys`` every source key in it, in any form (also malformed or bare)."""

    sentence_id: str
    section: str
    block_id: str
    text: str
    keys: list[str]
    mentioned_keys: list[str]
    errors: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)

    @property
    def cited(self) -> bool:
        return bool(self.keys)

    @property
    def ok(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict[str, Any]:
        return {
            "sentence_id": self.sentence_id,
            "section": self.section,
            "text": self.text,
            "keys": self.keys,
            "errors": [issue.to_dict() for issue in self.errors],
            "warnings": [issue.to_dict() for issue in self.warnings],
        }


@dataclass
class CitationReport:
    """Every sentence of the checked sections, in reading order."""

    sentences: list[SentenceCheck]

    def cited(self) -> list[SentenceCheck]:
        return [s for s in self.sentences if s.cited]

    def failing(self) -> list[SentenceCheck]:
        return [s for s in self.sentences if s.errors]

    def with_warnings(self) -> list[SentenceCheck]:
        return [s for s in self.sentences if s.warnings]

    def by_id(self) -> dict[str, SentenceCheck]:
        return {s.sentence_id: s for s in self.sentences}

    def counts(self) -> dict[str, Any]:
        errors = Counter(issue.code for s in self.sentences for issue in s.errors)
        warnings = Counter(issue.code for s in self.sentences for issue in s.warnings)
        return {
            "sentences": len(self.sentences),
            "cited_sentences": len(self.cited()),
            "failing_sentences": len(self.failing()),
            "errors": dict(sorted(errors.items())),
            "warnings": dict(sorted(warnings.items())),
        }

    def to_dict(self) -> dict[str, Any]:
        """Counts plus every sentence that has an error or a warning (clean sentences are left out)."""
        return {
            **self.counts(),
            "findings": [s.to_dict() for s in self.sentences if s.errors or s.warnings],
        }


@dataclass(frozen=True)
class SentenceRef:
    """Where a sentence sits: section, paragraph block and position (1-based) inside the block."""

    sentence_id: str
    section: str
    block_id: str
    block_index: int  # 0-based position of the block in its section
    position: int  # 1-based position of the sentence in its block
    text: str


def section_sentences(section: Section) -> list[SentenceRef]:
    """The sentences of a section with their ids (``<block id>-s<n>``)."""
    refs: list[SentenceRef] = []
    for block_index, block in enumerate(section.blocks):
        for position, sentence in enumerate(split_sentences(block.text), start=1):
            refs.append(
                SentenceRef(
                    sentence_id=f"{block.id}-s{position}",
                    section=section.name,
                    block_id=block.id,
                    block_index=block_index,
                    position=position,
                    text=sentence,
                )
            )
    return refs


def _dedupe(items: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(items))


def _marker_issues(sentence: str) -> tuple[list[str], list[str], list[Issue]]:
    """(keys of well-formed markers, every key mentioned, marker errors) of one sentence."""
    issues: list[Issue] = []
    valid = list(CITE_RE.finditer(sentence))
    keys = _dedupe(key for match in valid for key in CITE_KEY_RE.findall(match.group(0)))
    valid_spans = [match.span() for match in valid]
    covered: list[tuple[int, int]] = list(valid_spans)
    for match in BRACKET_RE.finditer(sentence):
        if match.span() in valid_spans:
            continue
        group = match.group(0)
        evidence_ids = [m.group(0) for m in EVIDENCE_TOKEN_RE.finditer(group)]
        if evidence_ids:
            covered.append(match.span())
            sources = _dedupe(f"S{m.group(1)}" for m in EVIDENCE_TOKEN_RE.finditer(group))
            issues.append(
                Issue(
                    "malformed_marker",
                    f"the citation marker {group!r} names evidence id(s) {', '.join(evidence_ids)}; a marker "
                    f"names source keys, here [@{'; @'.join(sources)}]",
                )
            )
        elif "@" in group or KEY_TOKEN_RE.search(group):
            covered.append(match.span())
            issues.append(
                Issue(
                    "malformed_marker",
                    f"the citation marker {group!r} is malformed; the only allowed forms are [@S01] and "
                    "[@S01; @S04]",
                )
            )
    bare = [
        m.group(0)
        for m in ID_TOKEN_RE.finditer(sentence)
        if not any(start <= m.start() < end for start, end in covered)
    ]
    if bare:
        issues.append(
            Issue(
                "bare_key",
                f"names {', '.join(_dedupe(bare))} in the running text; refer to the work in words and cite "
                "its source key in one marker before the final punctuation",
            )
        )
    if len(valid) > 1:
        issues.append(
            Issue(
                "multiple_markers",
                f"the sentence has {len(valid)} citation markers; use a single marker such as [@S01; @S04] "
                "right before the final punctuation",
            )
        )
    elif len(valid) == 1 and not _FINAL_MARKER_RE.search(sentence.strip()):
        issues.append(
            Issue(
                "marker_placement",
                f"the citation marker {valid[0].group(0)} must come right before the sentence's final "
                "punctuation, e.g. '... prior work [@S01].'",
            )
        )
    mentioned = _dedupe(
        [
            *keys,
            *(m.group(0) for m in KEY_TOKEN_RE.finditer(sentence)),
            *(f"S{m.group(1)}" for m in EVIDENCE_TOKEN_RE.finditer(sentence)),
        ]
    )
    return keys, mentioned, issues


def marker_problems(text: str, *, limit: int = 6) -> list[str]:
    """The marker errors (malformed markers, evidence ids or source keys in the running text, several markers
    in a sentence, a misplaced marker) anywhere in ``text``, one line per sentence with the sentence's start;
    used by the draft stage to ask for a rewrite before verification."""
    lines: list[str] = []
    for paragraph in split_paragraphs(text):
        for sentence in split_sentences(paragraph):
            _, _, issues = _marker_issues(sentence)
            if issues:
                start = sentence if len(sentence) <= 70 else sentence[:70].rstrip() + "..."
                lines.append(f"'{start}': " + "; ".join(issue.message for issue in issues))
    if len(lines) > limit:
        lines = [*lines[:limit], f"and {len(lines) - limit} more sentence(s) with citation marker problems"]
    return lines


def check_sentence(sentence: str, *, section: str, context: CitationContext) -> SentenceCheck:
    """All checks of one sentence of ``section`` (module docstring); the ids are left empty."""
    keys, mentioned, errors = _marker_issues(sentence)
    warnings: list[Issue] = []
    unknown = [key for key in keys if key not in context.known_keys]
    if unknown:
        errors.append(Issue("unknown_key", f"cites {', '.join(unknown)}, which is not a source of this run"))
    empty = [key for key in keys if key in context.known_keys and not context.evidence_by_key.get(key)]
    if empty:
        errors.append(
            Issue(
                "key_without_evidence",
                f"cites {', '.join(empty)}, which has no evidence in this run (no abstract was read), so "
                "nothing can support the sentence",
            )
        )
    if keys:
        pool: set[str] = set()
        for key in keys:
            pool |= context.numbers_by_key.get(key, frozenset())
        missing = sorted(plain_numbers(ID_TOKEN_RE.sub(" ", sentence)) - pool)
        if missing:
            errors.append(
                Issue(
                    "number_not_in_evidence",
                    f"the number(s) {', '.join(missing)} appear in no evidence quote of the cited source(s) "
                    f"{', '.join(keys)}",
                )
            )
    if section in context.planned_sections:
        claim = RESULT_CLAIM_RE.search(sentence)
        if claim:
            errors.append(
                Issue(
                    "result_claim",
                    f"states a result of our own work ({claim.group(0)!r}) in the {section} section, where "
                    "the work is only planned; say what will be done or expected instead",
                )
            )
    novelty = NOVELTY_RE.search(sentence)
    if novelty:
        if context.novelty_claims_forbidden:
            errors.append(
                Issue(
                    "novelty_claim",
                    f"claims novelty ({novelty.group(0)!r}), but the novelty check judged the idea likely "
                    "already done: present the work as a re-examination of that prior work",
                )
            )
        else:
            warnings.append(
                Issue(
                    "novelty_claim",
                    f"claims novelty ({novelty.group(0)!r}); the novelty check is not proof of novelty",
                )
            )
    if not mentioned and not CITE_RE.search(sentence) and section != "abstract":
        prior = PRIOR_WORK_RE.search(sentence)
        if prior:
            warnings.append(
                Issue(
                    "uncited_prior_work",
                    f"talks about prior work ({prior.group(0)!r}) without a citation marker",
                )
            )
    return SentenceCheck(
        sentence_id="",
        section=section,
        block_id="",
        text=sentence,
        keys=keys,
        mentioned_keys=mentioned,
        errors=errors,
        warnings=warnings,
    )


def verify_citations(sections: Sequence[Section], *, context: CitationContext) -> CitationReport:
    """Check every sentence of ``sections`` (e.g. ``DraftVersion.sections``); see the module docstring."""
    checks: list[SentenceCheck] = []
    for section in sections:
        for ref in section_sentences(section):
            check = check_sentence(ref.text, section=ref.section, context=context)
            check.sentence_id = ref.sentence_id
            check.block_id = ref.block_id
            checks.append(check)
    return CitationReport(sentences=checks)


__all__ = [
    "ERROR_CODES",
    "NOVELTY_RE",
    "PRIOR_WORK_RE",
    "WARNING_CODES",
    "CitationContext",
    "CitationReport",
    "Issue",
    "SentenceCheck",
    "SentenceRef",
    "check_sentence",
    "citation_context",
    "marker_problems",
    "section_sentences",
    "verify_citations",
]
