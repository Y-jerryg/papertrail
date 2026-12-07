"""Human reference paragraphs (``eval/human_refs/``): validation, the exemplar pool of strategy R and the
attribution file (build step 09C, part B; the collection rules are in ``eval/human_refs/README.md``).

The paragraphs are collected by people (copying text and checking licences is manual work). This module
only reads them:

* :func:`validate` checks ``MANIFEST.csv`` and the files it lists: every column present, every file there,
  readable as UTF-8 and one paragraph of 80 to 200 words, no reference to a numbered figure, table, section
  or equation, published before November 2022, and no overlap between the ``calib`` and ``study`` halves.
  Nothing is repaired, rewritten or truncated: problems are listed for the person who collects the texts.
* :func:`exemplar_pool` is what strategy R may show the writer: ``calib`` paragraphs only (``study`` is kept
  for the reader study and the GPTZero calibration scans), only rows whose ``license`` and
  ``license_checked_on`` are filled in, because the repository ships them, and only rows without a problem
  that makes the text unusable. A paragraph that only breaks a collection rule of the README (201 words
  where 200 are allowed, a "Table 2" in the text) is still reported, and is still a usable example.
  :func:`pool_shortfalls` says what is missing for R's minimum (two paragraphs per section type, three
  papers); R then refuses to run. There is no exemplar-free mode.
* :func:`pick_exemplars` chooses two paragraphs of one section type from a hash of the run, section,
  paragraph, round and candidate batch, so a replayed chain shows the same examples.
* :func:`exemplar_overlap` finds runs of six consecutive words that a candidate shares with an exemplar.
* :func:`attribution_markdown` builds ``ATTRIBUTION.md`` from the manifest (CC BY requires attribution).
"""

from __future__ import annotations

import csv
import hashlib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from papertrail import config
from papertrail.text import normalize_text, split_paragraphs, strip_citations, text_sha256, word_count

MANIFEST_FILE = "MANIFEST.csv"
ATTRIBUTION_FILE = "ATTRIBUTION.md"
MANIFEST_COLUMNS = (
    "id",
    "split",
    "source_title",
    "authors",
    "year",
    "venue",
    "doi_or_url",
    "published_date",
    "license",
    "license_checked_on",
    "section_type",
    "paragraph_locator",
    "words",
    "file",
)
SPLITS = ("calib", "study")
SECTION_TYPES = ("introduction", "related_work", "methodology")
#: Columns a row may leave empty without being a problem: only the person who read the licence on the
#: article page fills them in; an empty value keeps the paragraph out of strategy R and out of the repository.
LICENCE_COLUMNS = ("license", "license_checked_on")
#: README rule: no paragraph that points at a numbered figure, table, section or equation.
NUMBERED_REFERENCE_RE = re.compile(
    r"\b(?:Tables?|Figures?|Figs?\.?|Sections?|Sec\.|Equations?|Eqs?\.?|Algorithms?|Appendix)\s*\(?\d", re.I
)
_TOKEN_RE = re.compile(r"[a-z0-9]+")


class HumanRefsError(RuntimeError):
    """The human reference paragraphs cannot be used as asked (the message says what is missing)."""


@dataclass(frozen=True)
class RefParagraph:
    """One row of the manifest with the text of its file."""

    id: str
    split: str
    section_type: str
    source_title: str
    authors: str
    year: str
    venue: str
    doi_or_url: str
    published_date: str
    license: str
    license_checked_on: str
    paragraph_locator: str
    file: str
    text: str
    words: int

    @property
    def licensed(self) -> bool:
        return bool(self.license.strip() and self.license_checked_on.strip())

    @property
    def sha256(self) -> str:
        return text_sha256(self.text)


@dataclass
class RefsReport:
    """What :func:`validate` found. ``problems`` maps a row id (or ``MANIFEST`` / a file path) to its
    problems; ``notes`` are facts that are not errors (an unfilled licence, a word count that differs from the
    manifest's column); ``paragraphs`` are the rows whose file could be read, problem or not."""

    root: Path
    rows: int = 0
    problems: dict[str, list[str]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    paragraphs: list[RefParagraph] = field(default_factory=list)
    #: Rows with a problem that makes the paragraph unusable as an example (see :meth:`add`).
    unusable: set[str] = field(default_factory=set)

    @property
    def ok(self) -> bool:
        return not self.problems

    def add(self, where: str, problem: str, *, collection_rule: bool = False) -> None:
        """Record a problem. ``collection_rule``: the paragraph breaks a rule of the README about which
        paragraphs to collect (its length, a numbered figure or table reference). It is reported like any
        other problem, for the person who collects the texts, but the text is still a human-written
        paragraph with a known source and licence, so strategy R may show it as an example. Every other
        problem (an unreadable file, an unknown split, an overlap, a late publication date ...) makes the
        row unusable."""
        self.problems.setdefault(where, []).append(problem)
        if not collection_rule:
            self.unusable.add(where)

    def clean(self) -> list[RefParagraph]:
        """The paragraphs without any problem of their own."""
        return [p for p in self.paragraphs if p.id not in self.problems]

    def usable(self) -> list[RefParagraph]:
        """The paragraphs that may serve as examples: no problem other than a collection rule."""
        return [p for p in self.paragraphs if p.id not in self.unusable]


def human_refs_dir() -> Path:
    """``eval/human_refs/`` of the repository (see ``config.HUMAN_REFS_DIR``)."""
    return config.HUMAN_REFS_DIR


def _read_manifest(root: Path, report: RefsReport) -> list[dict[str, str]]:
    path = root / MANIFEST_FILE
    if not path.is_file():
        report.add("MANIFEST", f"{path} does not exist")
        return []
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        report.add("MANIFEST", f"{MANIFEST_FILE} is not UTF-8: {exc}")
        return []
    reader = csv.DictReader(text.splitlines())
    header = list(reader.fieldnames or [])
    missing = [name for name in MANIFEST_COLUMNS if name not in header]
    extra = [name for name in header if name not in MANIFEST_COLUMNS]
    if missing:
        report.add("MANIFEST", f"column(s) missing: {', '.join(missing)}")
    if extra:
        report.add("MANIFEST", f"unknown column(s): {', '.join(extra)}")
    if missing:
        return []
    return [{key: (value or "").strip() for key, value in row.items() if key} for row in reader]


def _row_paragraph(root: Path, row: Mapping[str, str], report: RefsReport) -> RefParagraph | None:
    row_id = row["id"] or "(row without id)"
    for column in MANIFEST_COLUMNS:
        if column not in LICENCE_COLUMNS and not row.get(column):
            report.add(row_id, f"column {column} is empty")
    split, section_type = row["split"], row["section_type"]
    if split and split not in SPLITS:
        report.add(row_id, f"split {split!r} is not one of {', '.join(SPLITS)}")
    if section_type and section_type not in SECTION_TYPES:
        report.add(row_id, f"section_type {section_type!r} is not one of {', '.join(SECTION_TYPES)}")
    for column in LICENCE_COLUMNS:
        if not row.get(column):
            report.notes.append(
                f"{row_id}: {column} is empty, so strategy R will not use this paragraph and it must not be "
                "committed; only the person who checked the article page fills it in"
            )
    published = row.get("published_date", "")
    if published:
        try:
            limit = config.HUMAN_REFS_PUBLISHED_BEFORE
            if date.fromisoformat(published) >= limit:
                report.add(row_id, f"published_date {published} is not before {limit.isoformat()}")
        except ValueError:
            report.add(row_id, f"published_date {published!r} is not a date (YYYY-MM-DD)")
    relative = row.get("file", "")
    if not relative:
        return None
    relative_path = Path(relative)
    if relative_path.is_absolute() or ".." in relative_path.parts:
        report.add(row_id, f"file {relative!r} must be a path inside {root.name}/")
        return None
    if split in SPLITS and relative_path.parts[:1] != (split,):
        report.add(row_id, f"file {relative!r} is not in the {split}/ folder of its split")
    path = root / relative_path
    if not path.is_file():
        report.add(row_id, f"file {relative} does not exist")
        return None
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        report.add(row_id, f"file {relative} is not UTF-8: {exc}")
        return None
    paragraphs = split_paragraphs(text)
    if len(paragraphs) != 1:
        report.add(row_id, f"file {relative} holds {len(paragraphs)} paragraphs; one file is one paragraph")
    body = normalize_text(text).strip()
    count = word_count(body)
    low, high = config.HUMAN_REFS_WORDS
    if not low <= count <= high:
        report.add(
            row_id,
            f"{count} words (text.word_count); a reference paragraph has {low} to {high}",
            collection_rule=True,
        )
    stated = row.get("words", "")
    if stated and stated != str(count):
        if stated.isdigit():
            report.notes.append(
                f"{row_id}: the manifest says {stated} words, papertrail counts {count} (text.word_count)"
            )
        else:
            report.add(row_id, f"words {stated!r} is not a number")
    reference = NUMBERED_REFERENCE_RE.search(body)
    if reference:
        report.add(
            row_id,
            f"refers to a numbered figure, table, section or equation ({reference.group(0)!r})",
            collection_rule=True,
        )
    return RefParagraph(
        id=row["id"],
        split=split,
        section_type=section_type,
        source_title=row["source_title"],
        authors=row["authors"],
        year=row["year"],
        venue=row["venue"],
        doi_or_url=row["doi_or_url"],
        published_date=published,
        license=row["license"],
        license_checked_on=row["license_checked_on"],
        paragraph_locator=row["paragraph_locator"],
        file=relative_path.as_posix(),
        text=body,
        words=count,
    )


def validate(root: Path | None = None) -> RefsReport:
    """Check the manifest and every file it lists (module docstring). Never raises for bad content: every
    problem is in the report."""
    root = Path(root) if root is not None else human_refs_dir()
    report = RefsReport(root=root)
    rows = _read_manifest(root, report)
    report.rows = len(rows)
    seen_ids: set[str] = set()
    seen_files: dict[str, str] = {}
    for row in rows:
        row_id = row["id"] or "(row without id)"
        if row_id in seen_ids:
            report.add(row_id, "this id appears in more than one row")
        seen_ids.add(row_id)
        paragraph = _row_paragraph(root, row, report)
        if paragraph is None:
            continue
        if paragraph.file in seen_files:
            report.add(row_id, f"file {paragraph.file} is also listed for {seen_files[paragraph.file]}")
        seen_files.setdefault(paragraph.file, row_id)
        report.paragraphs.append(paragraph)
    by_text: dict[str, RefParagraph] = {}
    for paragraph in report.paragraphs:
        first = by_text.setdefault(paragraph.sha256, paragraph)
        if first is not paragraph:
            where = "calib and study overlap" if first.split != paragraph.split else "the same text twice"
            report.add(paragraph.id, f"{where}: the text is the same as {first.id} ({first.file})")
    for split in SPLITS:
        folder = root / split
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.txt")):
            relative = path.relative_to(root).as_posix()
            if relative not in seen_files:
                report.add(relative, "this file is not listed in the manifest")
    return report


# =========================================================================== strategy R: the exemplar pool
def exemplar_pool(root: Path | None = None) -> tuple[dict[str, list[RefParagraph]], RefsReport]:
    """``{section type: paragraphs}`` strategy R may show (module docstring), each list sorted by id, and
    the validation report it was taken from."""
    report = validate(root)
    pool: dict[str, list[RefParagraph]] = {name: [] for name in SECTION_TYPES}
    for paragraph in sorted(report.usable(), key=lambda p: p.id):
        if paragraph.split == "calib" and paragraph.licensed and paragraph.section_type in pool:
            pool[paragraph.section_type].append(paragraph)
    return pool, report


def pool_shortfalls(pool: Mapping[str, Sequence[RefParagraph]]) -> list[str]:
    """What the pool lacks for strategy R's minimum (empty: enough)."""
    lacking: list[str] = []
    for name in SECTION_TYPES:
        have = len(pool.get(name, ()))
        if have < config.REAUTHOR_MIN_EXEMPLARS_PER_TYPE:
            lacking.append(
                f"section type {name}: {have} usable paragraph(s), "
                f"{config.REAUTHOR_MIN_EXEMPLARS_PER_TYPE - have} more needed"
            )
    papers = {p.doi_or_url or p.source_title for paragraphs in pool.values() for p in paragraphs}
    if len(papers) < config.REAUTHOR_MIN_EXEMPLAR_PAPERS:
        lacking.append(
            f"{len(papers)} paper(s) among the usable paragraphs, "
            f"{config.REAUTHOR_MIN_EXEMPLAR_PAPERS - len(papers)} more needed"
        )
    return lacking


def require_exemplar_pool(root: Path | None = None) -> dict[str, list[RefParagraph]]:
    """The pool of :func:`exemplar_pool`, or :class:`HumanRefsError` naming what is missing. Strategy R has
    no mode without human examples (CLAUDE.md red line 3: no silent fallback)."""
    pool, report = exemplar_pool(root)
    lacking = pool_shortfalls(pool)
    if lacking:
        excluded = [
            f"{where}: {'; '.join(problems)}"
            for where, problems in report.problems.items()
            if where in report.unusable
        ]
        unlicensed = sorted(p.id for p in report.usable() if p.split == "calib" and not p.licensed)
        detail = ""
        if excluded:
            detail += " Rows left out for validation problems: " + " | ".join(excluded) + "."
        if unlicensed:
            detail += f" calib rows without a filled-in licence: {', '.join(unlicensed)}."
        raise HumanRefsError(
            "strategy R needs human-written example paragraphs in "
            f"{report.root / 'calib'} (listed in {MANIFEST_FILE}, licence filled in): "
            + "; ".join(lacking)
            + f". The minimum is {config.REAUTHOR_MIN_EXEMPLARS_PER_TYPE} per section type "
            f"({', '.join(SECTION_TYPES)}) from at least {config.REAUTHOR_MIN_EXEMPLAR_PAPERS} papers; see "
            "eval/human_refs/README.md." + detail
        )
    return pool


def pool_fingerprint(pool: Mapping[str, Sequence[RefParagraph]]) -> dict[str, dict[str, str]]:
    """``{section type: {id: text hash}}``: part of an R chain's input hash, so that a changed pool is a
    changed chain."""
    return {name: {p.id: p.sha256 for p in pool.get(name, ())} for name in SECTION_TYPES}


def exemplar_type(section: str) -> str:
    """The section type whose examples a section of the paper is shown (step 09C, part B)."""
    return config.REAUTHOR_EXEMPLAR_TYPE[section]


def pick_exemplars(
    pool: Mapping[str, Sequence[RefParagraph]],
    *,
    run_id: str,
    section: str,
    paragraph: int,
    round_number: int,
    batch: int = 0,
) -> tuple[RefParagraph, RefParagraph]:
    """Two different paragraphs of the section's type, chosen by a hash of the run, section, paragraph number
    (1-based), round and candidate batch: the same request always gets the same two."""
    candidates = list(pool[exemplar_type(section)])
    if len(candidates) < 2:
        raise HumanRefsError(f"fewer than two example paragraphs of type {exemplar_type(section)}")
    digest = hashlib.sha256(f"{run_id}|{section}|{paragraph}|{round_number}|{batch}".encode()).hexdigest()
    number = int(digest, 16)
    first = candidates.pop(number % len(candidates))
    second = candidates[(number // (len(candidates) + 1)) % len(candidates)]
    return first, second


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall(strip_citations(text).lower())


def exemplar_overlap(candidate: str, exemplar: str, *, n: int = config.REAUTHOR_OVERLAP_WORDS) -> list[str]:
    """Runs of ``n`` consecutive words (lower case, punctuation removed) that ``candidate`` shares with
    ``exemplar``; overlapping hits are merged into the longest run. Empty: nothing was copied."""
    theirs = _tokens(exemplar)
    known = {tuple(theirs[i : i + n]) for i in range(len(theirs) - n + 1)}
    mine = _tokens(candidate)
    runs: list[str] = []
    start = None
    for i in range(len(mine) - n + 1):
        hit = tuple(mine[i : i + n]) in known
        if hit and start is None:
            start = i
        if not hit and start is not None:
            runs.append(" ".join(mine[start : i - 1 + n]))
            start = None
    if start is not None:
        runs.append(" ".join(mine[start:]))
    return runs


# =========================================================================== attribution
def attribution_markdown(paragraphs: Sequence[RefParagraph]) -> str:
    """``ATTRIBUTION.md``: one entry per paper (title, authors, year, venue, DOI or URL, licence as recorded
    in the manifest) with the ids of the paragraphs taken from it. Rows without a filled-in licence are
    listed separately as not cleared for redistribution."""
    lines = [
        "# Attribution of the human reference paragraphs",
        "",
        "Generated from `MANIFEST.csv` by `uv run papertrail refs attribution`; do not edit by hand.",
        "The paragraphs in `calib/` and `study/` are quoted verbatim from the articles below, under the",
        "licence each article states. Each file holds one paragraph; `MANIFEST.csv` says where in the",
        "article it is.",
        "",
    ]
    papers: dict[str, list[RefParagraph]] = {}
    for paragraph in sorted(paragraphs, key=lambda p: p.id):
        if paragraph.licensed:
            papers.setdefault(paragraph.doi_or_url or paragraph.source_title, []).append(paragraph)
    for group in sorted(papers.values(), key=lambda g: (g[0].year, g[0].source_title)):
        first = group[0]
        lines += [
            f"## {first.source_title}",
            "",
            f"- Authors: {first.authors}",
            f"- Published: {first.venue}, {first.year} ({first.published_date})",
            f"- DOI or URL: {first.doi_or_url}",
            f"- Licence: {first.license} (checked on {first.license_checked_on})",
            f"- Paragraphs: {', '.join(f'{p.id} ({p.file})' for p in group)}",
            "",
        ]
    pending = sorted(p.id for p in paragraphs if not p.licensed)
    if pending:
        lines += [
            "## Not cleared for redistribution",
            "",
            "The licence of these paragraphs is not recorded yet; they must stay out of the repository and",
            f"are not used by the system: {', '.join(pending)}.",
            "",
        ]
    return "\n".join(lines)


__all__ = [
    "ATTRIBUTION_FILE",
    "MANIFEST_COLUMNS",
    "MANIFEST_FILE",
    "SECTION_TYPES",
    "SPLITS",
    "HumanRefsError",
    "RefParagraph",
    "RefsReport",
    "attribution_markdown",
    "exemplar_overlap",
    "exemplar_pool",
    "exemplar_type",
    "human_refs_dir",
    "pick_exemplars",
    "pool_fingerprint",
    "pool_shortfalls",
    "require_exemplar_pool",
    "validate",
]
