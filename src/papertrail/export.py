"""Export of a finished draft (SPEC §3 ``export.py``, §8 ``finalize``): numbered citations and the reference
list, both made by code from the archive. No model is involved.

- Citations are numbered in order of first appearance: the markers ``[@S01]`` / ``[@S03; @S01]`` are read in
  reading order (sections in paper order, each marker left to right); a source gets its number the first time
  it is cited. A numbered marker lists its numbers in ascending order: ``[@S03; @S01]`` becomes ``[1, 2]``
  when S01 was cited first.
- Every reference entry is built from the ``Source`` metadata the scout or the novelty check retrieved:
  authors (at most three, then "et al."), year, title, venue, arXiv id, DOI and link. A value the metadata
  does not hold is left out, never guessed (an unknown year is written "n.d.", missing authors "Authors not
  listed").
- Only cited sources are references; the sources that no sentence cites are listed separately in
  ``references.json`` so that the selection stays auditable.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from papertrail.schemas import SECTION_TITLES, Section, Source
from papertrail.text import CITE_KEY_RE, CITE_RE

#: Authors written out in a reference entry before "et al.".
MAX_AUTHORS_SHOWN = 3
REFERENCES_TITLE = "References"


class ExportError(ValueError):
    """The draft cannot be exported as asked (e.g. it cites a key that is not a source of the run)."""


@dataclass(frozen=True)
class Reference:
    """One entry of the reference list: its number, the source key and the formatted text."""

    number: int
    key: str
    entry: str
    source: Source
    cited_in: tuple[str, ...] = field(default_factory=tuple)
    citations: int = 0

    def to_dict(self) -> dict[str, Any]:
        source = self.source
        return {
            "number": self.number,
            "key": self.key,
            "entry": self.entry,
            "title": source.title,
            "authors": list(source.authors),
            "year": source.year,
            "venue": source.venue,
            "doi": source.doi,
            "arxiv_id": source.arxiv_id,
            "url": source.url,
            "source_db": source.source_db,
            "first_cited_in": self.cited_in[0] if self.cited_in else None,
            "cited_in": list(self.cited_in),
            "citations": self.citations,
        }


# =========================================================================== citation order
def marker_keys(marker: str) -> list[str]:
    """``[@S03; @S01]`` -> ``["S03", "S01"]``."""
    return CITE_KEY_RE.findall(marker)


def citation_order(sections: Iterable[Section]) -> list[str]:
    """Source keys in order of first appearance (sections in the given order, markers left to right)."""
    order: dict[str, None] = {}
    for section in sections:
        for marker in CITE_RE.findall(section.text):
            for key in marker_keys(marker):
                order.setdefault(key, None)
    return list(order)


def citation_counts(sections: Iterable[Section]) -> tuple[dict[str, int], dict[str, list[str]]]:
    """How often each key is cited, and in which sections (in paper order)."""
    counts: dict[str, int] = {}
    where: dict[str, list[str]] = {}
    for section in sections:
        for marker in CITE_RE.findall(section.text):
            for key in marker_keys(marker):
                counts[key] = counts.get(key, 0) + 1
                places = where.setdefault(key, [])
                if section.name not in places:
                    places.append(section.name)
    return counts, where


def numbered_text(text: str, numbers: Mapping[str, int]) -> str:
    """Replace every marker by its numbers: ``[@S03; @S01]`` -> ``[1, 2]`` (ascending, duplicates once).
    Raises :class:`ExportError` for a key without a number."""

    def replace(match: re.Match[str]) -> str:
        keys = marker_keys(match.group(0))
        missing = [key for key in keys if key not in numbers]
        if missing:
            raise ExportError(
                f"citation marker {match.group(0)} names {', '.join(missing)}, which has no number"
            )
        values = sorted({numbers[key] for key in keys})
        return "[" + ", ".join(str(value) for value in values) + "]"

    return CITE_RE.sub(replace, text)


# =========================================================================== reference entries
def _sentence(text: str) -> str:
    text = " ".join(text.split())
    return text if text.endswith((".", "?", "!")) else f"{text}."


def authors_text(authors: Sequence[str]) -> str:
    names = [" ".join(name.split()) for name in authors if name and name.strip()]
    if not names:
        return "Authors not listed"
    if len(names) > MAX_AUTHORS_SHOWN:
        return ", ".join(names[:MAX_AUTHORS_SHOWN]) + ", et al."
    return ", ".join(names)


def reference_entry(source: Source) -> str:
    """One reference, built from the metadata only: ``Authors (Year). Title. Venue. arXiv:<id>. doi:<doi>.
    <url>``; parts that the metadata does not hold are left out."""
    year = str(source.year) if source.year is not None else "n.d."
    parts = [f"{authors_text(source.authors)} ({year}).", _sentence(source.title)]
    if source.venue:
        parts.append(_sentence(source.venue))
    if source.arxiv_id:
        parts.append(f"arXiv:{source.arxiv_id}.")
    if source.doi:
        parts.append(f"doi:{source.doi}.")
    parts.append(source.url)
    return " ".join(parts)


def build_references(sections: Sequence[Section], sources: Sequence[Source]) -> list[Reference]:
    """The numbered reference list of a draft. Raises :class:`ExportError` when the draft cites a key that is
    not among ``sources``."""
    by_key = {source.key: source for source in sources}
    order = citation_order(sections)
    unknown = [key for key in order if key not in by_key]
    if unknown:
        raise ExportError(f"the draft cites {', '.join(unknown)}, which is not a source of the run")
    counts, where = citation_counts(sections)
    return [
        Reference(
            number=number,
            key=key,
            entry=reference_entry(by_key[key]),
            source=by_key[key],
            cited_in=tuple(where.get(key, [])),
            citations=counts.get(key, 0),
        )
        for number, key in enumerate(order, start=1)
    ]


# =========================================================================== Markdown
def paper_markdown(
    title: str | None,
    sections: Sequence[Section],
    references: Sequence[Reference],
    *,
    numbered: bool,
    statement: str | None = None,
) -> str:
    """The whole paper as Markdown: ``# title``, ``## section`` blocks, ``## References`` and, when given,
    the AI use statement as the last paragraph. ``numbered``: citations as ``[n]`` and references as
    ``[n] entry``; otherwise the archive's markers ``[@S01]`` and references labelled ``[S01]``."""
    numbers = {reference.key: reference.number for reference in references}
    parts: list[str] = []
    if title:
        parts.append(f"# {' '.join(title.split())}")
    for section in sections:
        parts.append(f"## {SECTION_TITLES[section.name]}")
        for block in section.blocks:
            parts.append(numbered_text(block.text, numbers) if numbered else block.text)
    if references:
        parts.append(f"## {REFERENCES_TITLE}")
        for reference in references:
            label = f"[{reference.number}]" if numbered else f"[{reference.key}]"
            parts.append(f"{label} {reference.entry}")
    if statement:
        parts.append(" ".join(statement.split()))
    return "\n\n".join(parts) + "\n"


__all__ = [
    "MAX_AUTHORS_SHOWN",
    "REFERENCES_TITLE",
    "ExportError",
    "Reference",
    "authors_text",
    "build_references",
    "citation_counts",
    "citation_order",
    "marker_keys",
    "numbered_text",
    "paper_markdown",
    "reference_entry",
]
