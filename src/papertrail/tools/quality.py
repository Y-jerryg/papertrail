"""Deterministic "no gaming the score" guard for revisions (the ``check_quality`` tool of SPEC §7).

A revision is compared with the text it replaces. HARD failures reject the revision outright. SOFT flags
do not reject by themselves: they are handed to the LLM revision auditor, which decides whether the
meaning was preserved.

Two modes:
* strict (default, strategies O and G): numbers and citation keys must be identical.
* additive (strategy H, pass ``source_texts``): everything that was there must survive, and anything new
  must be grounded. A new citation key must belong to the run; a new number must sit in a sentence that
  cites a source whose text contains that number. New cited sentences are returned so that the caller
  can send them to the support audit.

Ported from ``reference/quality_guard.py``: names, checks and defaults are the same, and the reference
golden cases of both modes pass unchanged (``tests/test_quality.py``). One behaviour differs since step
09C (A1): a repeated word followed by a hyphen is not a doubled word (see ``DOUBLED_WORD_RE``). The
Flesch-Kincaid grade is still the reference implementation (``papertrail.text.fk_grade``): ``textstat``
was evaluated in step 09 and not adopted (D-035), because its English syllable counter needs the NLTK
``cmudict`` corpus and downloads it on first use, which offline tests and CI cannot do.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass, field

from papertrail.text import (
    cite_keys,
    fk_grade,
    normalize_text,
    split_paragraphs,
    split_sentences,
    strip_citations,
    word_count,
)

NUMBER_RE = re.compile(r"(?<![A-Za-z@])\d+(?:,\d{3})*(?:\.\d+)?%?")
ACRONYM_RE = re.compile(r"\b[A-Z][A-Z0-9]{1,}(?:-[A-Z0-9]+)*\b")
NEGATION_RE = re.compile(
    r"\b(no|not|never|none|neither|nor|cannot|without|fails? to|failed to|lacks?|lacked)\b|n't\b", re.I
)
UP_RE = re.compile(
    r"\b(higher|more|greater|better|increas\w*|outperform\w*|ris(?:e|es|ing)|rose|gain\w*|above|"
    r"improv\w*)\b",
    re.I,
)
DOWN_RE = re.compile(
    r"\b(lower|less|fewer|worse|decreas\w*|underperform\w*|fall(?:s|ing)?|fell|loss(?:es)?|below|"
    r"degrad\w*)\b",
    re.I,
)
HEDGE_RE = re.compile(
    r"\b(may|might|could|potentially|possibly|perhaps|likely|suggests?|appears? to|seems? to)\b", re.I
)
RESULT_CLAIM_RE = re.compile(
    r"\b(?:we|our (?:results|experiments|evaluation|findings|model|method|approach))\s+"
    r"(?:show|shows|showed|find|finds|found|demonstrate|demonstrates|demonstrated|achieve|achieves|achieved|"
    r"outperform|outperforms|outperformed|confirm|confirms|confirmed|obtain|obtains|obtained)\b|"
    r"\b(?:results|experiments) (?:show|shows|showed|demonstrate|demonstrated|confirm|confirmed)\b",
    re.I,
)
# A repeated word is a slip ("on on the chain") unless the second one starts a hyphenated compound
# ("depends on on-chain metrics"): a hyphen right after the repeat is not a word boundary here. This is
# the one place the port departs from the reference guard (STEP_09C A1: the reference regex rejected a
# correct candidate in run 20261204-055302-short-horizon-bitcoin-3496).
DOUBLED_WORD_RE = re.compile(r"\b([A-Za-z]+)\s+\1\b(?!-)", re.I)
_DOUBLED_OK = {"that", "had", "is"}
# Invisible characters that can fool a detector but damage the text.
ZERO_WIDTH = {
    "\N{ZERO WIDTH SPACE}",
    "\N{ZERO WIDTH NON-JOINER}",
    "\N{ZERO WIDTH JOINER}",
    "\N{LEFT-TO-RIGHT MARK}",
    "\N{RIGHT-TO-LEFT MARK}",
    "\N{WORD JOINER}",
    "\N{ZERO WIDTH NO-BREAK SPACE}",
    "\N{SOFT HYPHEN}",
}
PLANNED_SECTIONS = {"abstract", "methodology", "experiments", "conclusion"}


@dataclass
class GuardReport:
    hard: list[dict] = field(default_factory=list)
    soft: list[dict] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return not self.hard

    def to_dict(self) -> dict:
        return {"passed": self.passed, **asdict(self)}


def _numbers(text: str) -> Counter:
    body = strip_citations(text)
    return Counter(n.replace(",", "") for n in NUMBER_RE.findall(body))


def _plain_numbers(text: str) -> set[str]:
    """Numbers without the percent sign, used to look a number up in a source text."""
    return {n.rstrip("%") for n in _numbers(text)}


def plain_numbers(text: str) -> set[str]:
    """The numbers of ``text`` as the guard compares them with a source: citation markers are removed first,
    thousands separators are dropped (``1,000`` -> ``1000``) and so is a trailing percent sign (``54.3%`` ->
    ``54.3``). Public for ``verify_citations`` (step 07), so that both checks normalise numbers alike."""
    return _plain_numbers(text)


def _sentences(text: str) -> list[str]:
    return [s for p in split_paragraphs(text) for s in split_sentences(p)]


def _new_sentences(before: str, after: str) -> list[str]:
    """Sentences of ``after`` that do not occur verbatim (whitespace aside) in ``before``."""
    known = {normalize_text(s) for s in _sentences(before)}
    return [s for s in _sentences(after) if normalize_text(s) not in known]


def _script(ch: str) -> str:
    name = unicodedata.name(ch, "")
    for script in ("LATIN", "CYRILLIC", "GREEK"):
        if name.startswith(script):
            return script
    return ""


def _unicode_problems(text: str) -> list[str]:
    problems = [f"zero-width or soft-hyphen U+{ord(c):04X}" for c in sorted(set(text) & ZERO_WIDTH)]
    for token in re.findall(r"\w+", text):
        scripts = {_script(c) for c in token if c.isalpha()} - {""}
        if len(scripts) > 1:
            problems.append(f"mixed-script token {token!r}")
    return problems


def check_revision(
    before: str,
    after: str,
    *,
    section: str = "",
    protected_terms: list[str] | None = None,
    grade_band: tuple[float, float] | None = None,
    max_grade_shift: float = 3.0,
    length_ratio: tuple[float, float] = (0.75, 1.30),
    source_texts: dict[str, str] | None = None,
) -> GuardReport:
    """Compare a revision with the original block or section.

    ``source_texts`` maps every citation key of the run to the source text we hold
    (abstract or full text). Passing it switches on additive mode.
    """
    report = GuardReport()
    hard, soft = report.hard.append, report.soft.append
    additive = source_texts is not None

    # 1. Numbers: nothing may disappear; in strict mode nothing may be added either.
    nb, na = _numbers(before), _numbers(after)
    missing_n, added_n = nb - na, na - nb
    if missing_n or (added_n and not additive):
        hard(
            {"check": "numbers", "missing": sorted(missing_n.elements()), "added": sorted(added_n.elements())}
        )

    # 2. Citation keys: same rule.
    cb, ca = Counter(cite_keys(before)), Counter(cite_keys(after))
    missing_c, added_c = cb - ca, ca - cb
    if missing_c or (added_c and not additive):
        hard(
            {
                "check": "citations",
                "missing": sorted(missing_c.elements()),
                "added": sorted(added_c.elements()),
            }
        )

    # 2b. Additive mode: whatever is new must be grounded in a source of this run.
    if additive:
        unknown = sorted(k for k in set(ca) if k not in source_texts)
        if unknown:
            hard({"check": "unknown_citation", "keys": unknown})
        fresh_sentences = _new_sentences(before, after)
        report.metrics["new_cited_sentences"] = [s for s in fresh_sentences if cite_keys(s)]
        known_numbers = _plain_numbers(before)
        ungrounded = []
        for sentence in fresh_sentences:
            fresh = sorted(n for n in _plain_numbers(sentence) if n not in known_numbers)
            if not fresh:
                continue
            pool: set[str] = set()
            for key in cite_keys(sentence):
                pool |= _plain_numbers(source_texts.get(key, ""))
            bad = [n for n in fresh if n not in pool]
            if bad:
                ungrounded.append({"sentence": sentence[:160], "numbers": bad})
        if ungrounded:
            hard({"check": "ungrounded_number", "items": ungrounded})

    # 3. Protected terms and acronyms present before must still be present.
    terms = set(protected_terms or []) | set(ACRONYM_RE.findall(strip_citations(before)))
    lost = sorted(t for t in terms if t in before and t not in after)
    if lost:
        hard({"check": "terms", "missing": lost})

    # 4. No new result claims in sections that describe planned work.
    if section.lower() in PLANNED_SECTIONS:
        new_claims = len(RESULT_CLAIM_RE.findall(after)) - len(RESULT_CLAIM_RE.findall(before))
        if new_claims > 0:
            hard({"check": "status_upgrade", "new_result_claims": new_claims})

    # 5. Length: no silent deletion of content and no padding.
    wb, wa = word_count(before), word_count(after)
    ratio = wa / wb if wb else 1.0
    report.metrics.update(words_before=wb, words_after=wa, length_ratio=round(ratio, 3))
    if not length_ratio[0] <= ratio <= length_ratio[1]:
        hard({"check": "length", "ratio": round(ratio, 3)})

    # 6. Text-integrity tricks that fool detectors but damage the text.
    problems = _unicode_problems(after)
    if problems:
        hard({"check": "unicode", "problems": problems})
    doubled = [m.group(0) for m in DOUBLED_WORD_RE.finditer(after) if m.group(1).lower() not in _DOUBLED_OK]
    if doubled:
        hard({"check": "grammar", "doubled_words": doubled})
    for open_c, close_c in ("()", "[]"):
        if after.count(open_c) != after.count(close_c):
            hard({"check": "grammar", "unbalanced": open_c + close_c})

    # 7. Readability must stay inside the band measured on human reference text.
    gb, ga = fk_grade(before), fk_grade(after)
    report.metrics.update(fk_before=round(gb, 2), fk_after=round(ga, 2))
    if abs(ga - gb) > max_grade_shift:
        hard({"check": "readability", "reason": "grade shift too large", "shift": round(ga - gb, 2)})
    elif grade_band and not grade_band[0] <= ga <= grade_band[1] and grade_band[0] <= gb <= grade_band[1]:
        hard({"check": "readability", "reason": "left the human band", "fk_after": round(ga, 2)})

    # ---- soft flags: the LLM auditor decides ----
    neg_b, neg_a = len(NEGATION_RE.findall(before)), len(NEGATION_RE.findall(after))
    if neg_b != neg_a:
        soft({"check": "negation", "before": neg_b, "after": neg_a})
    dir_b = (len(UP_RE.findall(before)), len(DOWN_RE.findall(before)))
    dir_a = (len(UP_RE.findall(after)), len(DOWN_RE.findall(after)))
    if dir_b != dir_a:
        soft({"check": "direction", "before_up_down": dir_b, "after_up_down": dir_a})
    hed_b, hed_a = len(HEDGE_RE.findall(before)), len(HEDGE_RE.findall(after))
    if hed_b > 0 and hed_a == 0:
        soft({"check": "certainty", "note": "all hedges removed; check that no claim was strengthened"})
    return report
