"""Deterministic text helpers shared by the style linter and the quality guard.

Reference implementation shipped with the PaperTrail build kit.
Pure standard library. Port into ``src/papertrail/`` and keep the golden tests green.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata

# Citation markers used inside drafts: [@S01] or [@S01; @S04]
CITE_RE = re.compile(r"\[@S\d{2,3}(?:;\s*@S\d{2,3})*\]")
CITE_KEY_RE = re.compile(r"@(S\d{2,3})")
# A number such as 3.5 or 1,000 counts as one word; so does a hyphenated or possessive word.
WORD_RE = re.compile(r"\d+(?:[.,]\d+)*|[A-Za-z0-9]+(?:[-'’][A-Za-z0-9]+)*")

_PH = ""  # private-use placeholder that temporarily replaces a protected "."

# Abbreviations whose trailing period never ends a sentence.
_ALWAYS = [
    "e.g.", "i.e.", "cf.", "vs.", "approx.", "resp.",
    "Fig.", "Figs.", "Eq.", "Eqs.", "Sec.", "Tab.", "No.", "Ref.", "Refs.",
    "Dr.", "Prof.", "Mr.", "Ms.", "Mrs.", "St.", "U.S.", "U.K.",
]
# Abbreviations that may legitimately end a sentence; protected only when the
# next character shows that the sentence continues.
_UNLESS_SENTENCE_END = ["et al.", "etc.", "a.m.", "p.m."]

_BOUNDARY = re.compile(r"([.!?][\"”’')\]]*)\s+(?=[\"“‘(\[]*@?[A-Z0-9])")
_INITIAL = re.compile(r"\b([A-Z])\.(?=\s[A-Z][a-z])")


def normalize_text(text: str) -> str:
    """NFC-normalise, unify spaces and collapse blank lines. Used before hashing."""
    text = unicodedata.normalize("NFC", text).replace(" ", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def text_sha256(text: str) -> str:
    """Stable hash of the normalised text (ties a score to the exact text scored)."""
    return hashlib.sha256(normalize_text(text).encode("utf-8")).hexdigest()


def split_paragraphs(text: str) -> list[str]:
    """Split on blank lines; Markdown heading lines are dropped."""
    paragraphs: list[str] = []
    for chunk in re.split(r"\n\s*\n", normalize_text(text)):
        lines = [ln.strip() for ln in chunk.split("\n") if not ln.lstrip().startswith("#")]
        paragraph = " ".join(ln for ln in lines if ln)
        if paragraph:
            paragraphs.append(paragraph)
    return paragraphs


def _protect(text: str) -> str:
    for abbr in _ALWAYS:
        text = text.replace(abbr, abbr.replace(".", _PH))
    for abbr in _UNLESS_SENTENCE_END:
        pattern = re.escape(abbr) + r"(?=\s*[a-z0-9(\[,;:])"
        text = re.sub(pattern, abbr.replace(".", _PH), text)
    return _INITIAL.sub(lambda m: m.group(1) + _PH, text)


def split_sentences(paragraph: str) -> list[str]:
    """Rule-based sentence splitter tuned for academic prose with [@Sxx] markers."""
    text = _protect(paragraph.strip())
    sentences: list[str] = []
    last = 0
    for match in _BOUNDARY.finditer(text):
        sentences.append(text[last : match.end(1)])
        last = match.end()
    sentences.append(text[last:])
    return [s.replace(_PH, ".").strip() for s in sentences if s.strip()]


def strip_citations(text: str) -> str:
    return re.sub(r"\s*" + CITE_RE.pattern, "", text)


def words(text: str) -> list[str]:
    return WORD_RE.findall(strip_citations(text))


def word_count(text: str) -> int:
    return len(words(text))


def cite_keys(text: str) -> list[str]:
    """All citation keys in order of appearance (duplicates kept)."""
    keys: list[str] = []
    for marker in CITE_RE.findall(text):
        keys.extend(CITE_KEY_RE.findall(marker))
    return keys


def count_syllables(word: str) -> int:
    """Heuristic syllable counter (good enough for a readability band)."""
    word = re.sub(r"[^a-z]", "", word.lower())
    if not word:
        return 0
    groups = re.findall(r"[aeiouy]+", word)
    count = len(groups)
    if word.endswith("e") and not word.endswith(("le", "ee")) and count > 1:
        count -= 1
    return max(count, 1)


def fk_grade(text: str) -> float:
    """Flesch-Kincaid grade level. Higher means harder to read."""
    sentences = [s for p in split_paragraphs(text) for s in split_sentences(p)]
    tokens = words(text)
    if not sentences or not tokens:
        return 0.0
    syllables = sum(count_syllables(t) for t in tokens)
    return 0.39 * len(tokens) / len(sentences) + 11.8 * syllables / len(tokens) - 15.59
