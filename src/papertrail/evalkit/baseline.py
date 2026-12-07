"""B0, the evaluation baseline (STEP_13 items 2 and 3; eval/PROTOCOL.md section 3).

``papertrail baseline --brief <file>`` makes one ``writer`` call with the ``baseline_plain`` prompt: the same
model as the system, the brief only, no tools, no evidence, no loop. The reply is stored as a run of its own
(``manifest.kind = "baseline"``):

- ``baseline.md``: the model's reply, verbatim;
- ``baseline.json``: what the reply contains: which of the six sections were found (lenient heading
  matching), their word counts, headings that are none of the six, the reference list as written and as
  parsed, and how many of the baseline's own citation markers the body holds;
- ``versions/v0.json`` (only when all six sections were found): the body as a draft version, so that the
  style linter, the readability measure and the GPTZero scan tools read B0 exactly like a system draft. As in
  the scan-text rule of SPEC section 10, the baseline's own citation markers ("[3]", "(Lee et al., 2021)") are
  removed from this copy and the reference list is left out; nothing else is changed. The removed markers are
  listed in ``baseline.json``.
- ``baseline_citations.json`` and ``.csv``: the citation-existence screen (below).

A reply whose sections cannot be found is reported as "structure incomplete" and stays that way: it is never
repaired by hand, and it then has no ``versions/v0.json``.

Citation-existence screen (M2, baseline side): each reference's title is searched on Semantic Scholar and
arXiv through the project's literature clients (same cache, same rate limits). ``found``: a result with a
title similarity of at least ``config.BASELINE_TITLE_FOUND`` and no contradiction from the year or the first
author; ``suspected``: such a title match with a contradiction, or a similarity of at least
``config.BASELINE_TITLE_SUSPECTED``; ``not_found``: nothing closer; ``unparsed``: no title could be read from
the entry; ``unchecked``: no service answered. This is a first screen. The CSV has empty ``human_verdict``
and ``human_notes`` columns, and a report shows the human-reviewed counts next to the automatic ones.
"""

from __future__ import annotations

import csv
import difflib
import io
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from papertrail import config
from papertrail import text as textutils
from papertrail.llm import LLMGateway, load_prompt
from papertrail.nodes import run_data
from papertrail.schemas import SECTION_NAMES, Block, Brief, Section, make_block_id, new_draft_version
from papertrail.store import ArchiveError, RunStore, input_hash
from papertrail.tools.arxiv import ArxivClient, parse_feed
from papertrail.tools.arxiv import keywords as arxiv_keywords
from papertrail.tools.literature import LiteratureError, PaperRecord, SourceUnavailable, normalize_title
from papertrail.tools.scholar import ScholarClient

STAGE = "baseline"
STAGE_VERSION = 1
CITATIONS_STAGE = "baseline_citations"
CITATIONS_STAGE_VERSION = 1
BASELINE_MD = "baseline.md"
BASELINE_JSON = "baseline.json"
CITATIONS_JSON = "baseline_citations.json"
CITATIONS_CSV = "baseline_citations.csv"
MARKER_RULE = "baseline_markers@v1"
AUTO_VERDICTS = ("found", "suspected", "not_found", "unparsed", "unchecked")
HUMAN_CITATION_VERDICTS = ("exists", "does_not_exist", "unsure")
CSV_FIELDS = (
    "ref",
    "raw_reference",
    "parsed_title",
    "parsed_year",
    "parsed_first_author",
    "auto_verdict",
    "similarity",
    "best_match_title",
    "best_match_year",
    "best_match_first_author",
    "best_match_url",
    "services",
    "notes",
    "human_verdict",
    "human_notes",
)


class BaselineError(RuntimeError):
    """The baseline cannot be made or read as asked (the message says why)."""


# =========================================================================== 1. the prompt's variables
def baseline_words() -> int:
    """ "about N words": the sum of the section budgets' midpoints, rounded (the system's own target)."""
    total = sum((low + high) / 2 for low, high in config.SECTION_WORD_BUDGETS.values())
    step = config.BASELINE_WORDS_ROUND_TO
    return int(round(total / step) * step)


def baseline_variables(brief: Brief) -> dict[str, Any]:
    """The values of the ``baseline_plain`` prompt: the brief's area, its idea (when it brings one) and its
    venue. Constraints, notes and the year limit are not passed: the prompt of PROMPTS_V1 section 17 has no
    place for them."""
    idea = " ".join(brief.given_idea.split()) if brief.given_idea else None
    return {
        "area": brief.area,
        "idea_line": f"Idea: {idea}" if idea else "",
        "target_venue": brief.target_venue or "not specified",
        "words": baseline_words(),
    }


# =========================================================================== 2. sections
_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_BOLD_HEADING_RE = re.compile(r"^(?:\*\*|__)\s*(.+?)\s*(?:\*\*|__)\s*[:.]?\s*$")
_NUMBERING_RE = re.compile(r"^\s*(?P<number>(?:\d+(?:\.\d+)*|[IVXLC]+))[.)]?\s+(?=\S)")
_INLINE_ABSTRACT_RE = re.compile(
    r"^\s*(?:\*\*|__)?\s*abstract\s*(?:\*\*|__)?\s*[:.—–-]+\s*(?:\*\*|__)?\s*(?P<rest>\S.*)$", re.IGNORECASE
)
_REFERENCE_TITLES = ("references", "reference list", "bibliography", "works cited", "literature cited")
_PLAIN_HEADING_MAX_WORDS = 8


def _clean_title(title: str) -> str:
    title = re.sub(r"[*_`]+", "", title).strip()
    title = _NUMBERING_RE.sub("", title, count=1)
    return title.strip(" :.—–-").strip()


def section_for(title: str) -> str | None:
    """The section a heading title names: one of the six, ``"references"``, or None. Lenient on purpose
    (STEP_13: the baseline writes its headings as it likes)."""
    name = " ".join(_clean_title(title).lower().split())
    if not name:
        return None
    if name in _REFERENCE_TITLES or name.startswith("references"):
        return "references"
    if name.startswith("abstract"):
        return "abstract"
    if name.startswith("introduction"):
        return "introduction"
    if any(key in name for key in ("related work", "literature review", "prior work", "previous work")) or (
        name in ("background", "background and related work", "related literature")
    ):
        return "related_work"
    if any(key in name for key in ("method", "approach", "research design", "proposed framework")):
        return "methodology"
    if any(key in name for key in ("experiment", "evaluation")) or name in (
        "results",
        "results and discussion",
        "empirical study",
        "empirical analysis",
    ):
        return "experiments"
    if "conclusion" in name or name.startswith("concluding"):
        return "conclusion"
    return None


@dataclass(frozen=True)
class _Heading:
    kind: str  # "md", "bold" or "plain"
    level: int  # the number of # for md headings, else 0
    title: str
    numbered_sub: bool  # numbered like 3.1: a subsection


def _heading(line: str) -> _Heading | None:
    stripped = line.strip()
    if not stripped:
        return None
    match = _MD_HEADING_RE.match(stripped)
    if match:
        kind, level, title = "md", len(match.group(1)), match.group(2)
    else:
        match = _BOLD_HEADING_RE.match(stripped)
        if match:
            kind, level, title = "bold", 0, match.group(1)
        else:
            # A plain line is a heading only when it names one of the known sections, e.g. "1. Introduction".
            if stripped.endswith((".", ",", ";")) or len(stripped.split()) > _PLAIN_HEADING_MAX_WORDS:
                return None
            if section_for(stripped) is None:
                return None
            kind, level, title = "plain", 0, stripped
    number = _NUMBERING_RE.match(re.sub(r"[*_`]+", "", title).strip())
    numbered_sub = bool(number and "." in number["number"])
    return _Heading(kind=kind, level=level, title=_clean_title(title), numbered_sub=numbered_sub)


@dataclass
class BaselineStructure:
    """What a baseline reply contains (module docstring). ``sections`` maps each found section to its
    paragraphs, verbatim apart from line joining; ``other`` lists headings that are none of the six with the
    words under them; ``reference_lines`` is the text after the reference heading."""

    title: str | None
    sections: dict[str, list[str]]
    other: list[dict[str, Any]]
    reference_lines: list[str]
    headings: list[dict[str, Any]]

    @property
    def missing(self) -> list[str]:
        return [name for name in SECTION_NAMES if not self.sections.get(name)]

    @property
    def complete(self) -> bool:
        return not self.missing


def split_baseline(text: str) -> BaselineStructure:
    """Find the six sections and the reference list in a baseline reply. Headings may be Markdown (``#``),
    bold lines, or plain lines such as "1. Introduction"; the title wording is matched leniently
    (:func:`section_for`). A heading that is none of the six starts an "other" part when it has the same
    form as the recognised section headings, and counts as a subsection of the current section otherwise.

    Markdown levels are a hierarchy: a ``###`` heading under ``## Methodology`` is a subsection of the
    methodology whatever its title says, also when the title names another section ("### Evaluation").
    The one exception keeps the split lenient towards the baseline: a nested heading that names one of the six
    sections starts that section when the reply has no heading for it outside another section. (The first
    real baseline, run 20261207-161734-dev-01-5c79, put all of its methodology into ``###`` subsections and
    was reported with a methodology of 0 words.)"""
    lines = textutils.normalize_text(text).split("\n")
    sections: dict[str, list[str]] = {}
    other: list[dict[str, Any]] = []
    headings: list[dict[str, Any]] = []
    reference_lines: list[str] = []
    title: str | None = None
    # First pass. The forms (kind, level) the reply uses for the headings of the six sections outside any
    # other section: a heading of another title in one of these forms is a part of its own ("Discussion"),
    # any other heading a subsection. ``top_level`` holds the sections that have such a heading.
    forms: set[tuple[str, int]] = set()
    top_level: set[str] = set()
    seen_section = False
    open_level: int | None = None  # the Markdown level of the heading that opened the current part
    for line in lines:
        found = _heading(line)
        if found is None:
            continue
        if found.kind == "md" and seen_section and open_level is not None and found.level > open_level:
            continue  # nested in the part above it
        name = section_for(found.title)
        if name in SECTION_NAMES and not found.numbered_sub:
            forms.add((found.kind, found.level))
            top_level.add(name)
            seen_section = True
        if seen_section:
            open_level = found.level if found.kind == "md" else None
    top_md = min((level for kind, level in forms if kind == "md"), default=None)
    started = False  # a section heading has been seen
    open_level = None
    current: str | None = None  # a section name, "other", "references" or None (before the first heading)
    paragraph: list[str] = []

    def flush() -> None:
        if not paragraph:
            return
        joined = " ".join(part.strip() for part in paragraph if part.strip())
        paragraph.clear()
        if not joined:
            return
        if current in SECTION_NAMES:
            sections.setdefault(current, []).append(joined)
        elif current == "other" and other:
            other[-1]["paragraphs"].append(joined)
        # text before the first heading (a title line, a byline) belongs to no section

    for line in lines:
        if current == "references":
            reference_lines.append(line)
            continue
        inline = _INLINE_ABSTRACT_RE.match(line)
        if inline and "abstract" not in sections and current is None:
            flush()
            current = "abstract"
            headings.append({"title": "Abstract", "kind": "inline", "section": "abstract"})
            paragraph.append(inline["rest"])
            continue
        heading = _heading(line)
        if heading is None:
            if line.strip():
                paragraph.append(line)
            else:
                flush()
            continue
        flush()
        name = section_for(heading.title)
        record = {"title": heading.title, "kind": heading.kind, "level": heading.level, "section": name}
        nested = heading.kind == "md" and started and open_level is not None and heading.level > open_level
        if nested and not (name in SECTION_NAMES and name not in top_level and not heading.numbered_sub):
            record["section"] = f"subsection of {current}" if current else "ignored"
            headings.append(record)
            continue
        if name is not None and not heading.numbered_sub:
            started = True
            current = name
            open_level = heading.level if heading.kind == "md" else None
            headings.append(record)
            continue
        if not started:
            # Before the first recognised section: the paper's title (first one wins).
            if title is None:
                title = heading.title
            record["section"] = "title"
            headings.append(record)
            continue
        same_form = (heading.kind, heading.level) in forms and not heading.numbered_sub
        shallower = heading.kind == "md" and top_md is not None and heading.level < top_md
        if same_form or shallower:
            current = "other"
            open_level = heading.level if heading.kind == "md" else None
            other.append({"title": heading.title, "paragraphs": []})
            record["section"] = "other"
        else:
            record["section"] = f"subsection of {current}" if current else "ignored"
        headings.append(record)
    flush()
    for item in other:
        item["words"] = sum(textutils.word_count(p) for p in item["paragraphs"])
    return BaselineStructure(
        title=title, sections=sections, other=other, reference_lines=reference_lines, headings=headings
    )


# =========================================================================== 3. the baseline's own markers
NUMERIC_MARKER_RE = re.compile(r"\s*\[\s*\d+(?:\s*[-–—,;]\s*\d+)*\s*\]")
_CITE_ITEM = (
    r"[A-Z][A-Za-z'’\-]+(?:\s+(?:et\s+al\.?|(?:and|&)\s+[A-Z][A-Za-z'’\-]+))?,?\s+(?:19|20)\d{2}[a-z]?"
)
AUTHOR_YEAR_RE = re.compile(
    rf"\s*\(\s*(?:(?:e\.g\.|see|cf\.),?\s*)?{_CITE_ITEM}(?:\s*[;,]\s*(?:and\s+)?{_CITE_ITEM})*\s*\)"
)
_YEAR_ONLY_RE = re.compile(r"\s*\((?:19|20)\d{2}[a-z]?\)")
_MARKER_KINDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("numeric", NUMERIC_MARKER_RE),
    ("author_year", AUTHOR_YEAR_RE),
    ("year_only", _YEAR_ONLY_RE),
)


def own_markers(text: str) -> list[tuple[str, str]]:
    """The baseline's own citation markers in ``text`` as ``(kind, marker)``: numeric brackets ("[3]",
    "[2, 5]", "[4-6]"), author-year parentheses ("(Lee et al., 2021; Wu and Li, 2020)") and the year of a
    narrative citation ("Lee et al. (2021)")."""
    found: list[tuple[int, str, str]] = []
    for kind, pattern in _MARKER_KINDS:
        found.extend((match.start(), kind, match.group(0).strip()) for match in pattern.finditer(text))
    return [(kind, marker) for _, kind, marker in sorted(found)]


def strip_own_markers(text: str) -> str:
    """``text`` without the baseline's own citation markers (rule ``baseline_markers@v1``); a space left in
    front of punctuation by a removal is closed."""
    for _, pattern in _MARKER_KINDS:
        text = pattern.sub("", text)
    return re.sub(r"\s+([.,;:])", r"\1", text).strip()


def marker_numbers(marker: str) -> list[int]:
    """The reference numbers of a numeric marker: "[2, 5-7]" -> [2, 5, 6, 7]."""
    numbers: list[int] = []
    for part in re.split(r"[,;]", marker.strip("[] ")):
        ends = [int(n) for n in re.findall(r"\d+", part)]
        if len(ends) == 2 and re.search(r"[-–—]", part) and ends[0] <= ends[1] <= ends[0] + 50:
            numbers.extend(range(ends[0], ends[1] + 1))
        else:
            numbers.extend(ends)
    return list(dict.fromkeys(numbers))


# =========================================================================== 4. the reference list
_ENTRY_START_RE = re.compile(r"^\s*(?:\[(?P<bracket>\d+)\]|(?P<number>\d+)[.)]|[-*•])\s+(?=\S)")
_QUOTED_RE = re.compile(r"[\"“]([^\"”]{12,})[\"”]")
_APA_YEAR_RE = re.compile(r"\((?:19|20)\d{2}[a-z]?(?:,[^)]*)?\)\.?\s*")
_YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")


@dataclass
class Reference:
    """One entry of the baseline's reference list: as written, and what could be read from it."""

    index: int  # position in the list, 1-based
    raw: str
    number: int | None = None  # the entry's own number ("[3]", "3."), when it has one
    title: str | None = None
    year: int | None = None
    first_author: str | None = None  # the first author's surname, lower case


def _first_surname(authors: str) -> str | None:
    chunk = re.split(r",|\band\b|&|\bet al\b|;", authors, maxsplit=1)[0].strip(" .")
    words = [w for w in re.findall(r"[A-Za-zÀ-ÿ'’\-]+", chunk) if len(w.strip(".")) > 1]
    if not words:
        return None
    # "Smith" / "Smith J" -> Smith; "J. Smith" / "John Smith" -> Smith (initials were dropped above).
    surname = words[0] if len(words) == 1 or len(words[-1]) <= 2 else words[-1]
    if "," in authors and re.match(r"\s*[A-Za-zÀ-ÿ'’\-]+\s*,", authors):
        surname = words[0]  # "Smith, J., ..." (surname first)
    return normalize_title(surname) or None


def _looks_like_names(segment: str) -> bool:
    """True for an author list: every comma- or and-separated part is at most three words long."""
    parts = [part.strip() for part in re.split(r",|\band\b|&|;", segment) if part.strip()]
    return len(parts) > 1 and all(len(part.split()) <= 3 for part in parts)


def parse_reference(index: int, raw: str) -> Reference:
    entry = " ".join(raw.split())
    start = _ENTRY_START_RE.match(entry)
    number = None
    if start:
        digits = start["bracket"] or start["number"]
        number = int(digits) if digits else None
        entry = entry[start.end() :].strip()
    plain = re.sub(r"[*_`]+", "", entry)
    years = _YEAR_RE.findall(plain)
    year = int(years[0]) if years else None
    parenthesised = re.search(r"\(((?:19|20)\d{2})[a-z]?(?:,[^)]*)?\)", plain)
    if parenthesised:
        year = int(parenthesised.group(1))
    elif years:
        year = int(years[-1])  # IEEE-like entries end with the year
    title: str | None = None
    authors = plain
    quoted = _QUOTED_RE.search(plain)
    apa = _APA_YEAR_RE.search(plain)
    if quoted:
        title = quoted.group(1)
        authors = plain[: quoted.start()]
    elif apa:
        rest = plain[apa.end() :]
        title = re.split(r"(?<=[a-z0-9?!)])\.\s", rest, maxsplit=1)[0]
        authors = plain[: apa.start()]
    else:
        # No quotes and no "(year)": the first sentence-like part that is long enough and is not a list of
        # names ("McNally S, Roche J, Caton S. Predicting the price ... . PDP 2018.").
        segments = [s.strip() for s in re.split(r"\.\s+(?=[A-Z\"“])", plain) if s.strip()]
        for position, segment in enumerate(segments):
            if len(segment.split()) >= 4 and not _looks_like_names(segment):
                title = segment
                authors = ". ".join(segments[:position])
                break
    if title is not None:
        title = title.strip(' .,;:"“”')
        if len(title.split()) < 2:
            title = None
    return Reference(
        index=index,
        raw=" ".join(raw.split()),
        number=number,
        title=title,
        year=year,
        first_author=_first_surname(authors) if authors.strip() else None,
    )


def extract_references(lines: Sequence[str]) -> list[Reference]:
    """The entries of the reference list (the lines after its heading). An entry starts at a numbered or
    bulleted line; when the list uses no such markers, every blank-line-separated block (or, without blank
    lines, every line) is one entry."""
    content = [line.rstrip() for line in lines]
    marked = any(_ENTRY_START_RE.match(line) for line in content if line.strip())
    entries: list[str] = []
    if marked:
        for line in content:
            if not line.strip():
                continue
            if _ENTRY_START_RE.match(line) or not entries:
                entries.append(line.strip())
            else:
                entries[-1] += " " + line.strip()
    else:
        blocks = [block for block in re.split(r"\n\s*\n", "\n".join(content)) if block.strip()]
        if len(blocks) > 1:
            entries = [" ".join(block.split()) for block in blocks]
        else:
            entries = [line.strip() for line in content if line.strip()]
    return [parse_reference(position, entry) for position, entry in enumerate(entries, start=1)]


# =========================================================================== 5. analysis, draft version
def analyse(text: str) -> dict[str, Any]:
    """Everything ``baseline.json`` says about a reply (module docstring)."""
    structure = split_baseline(text)
    references = extract_references(structure.reference_lines)
    words = {
        name: sum(textutils.word_count(p) for p in structure.sections.get(name, [])) for name in SECTION_NAMES
    }
    markers: dict[str, int] = {}
    removed: list[dict[str, str]] = []
    for name in SECTION_NAMES:
        for position, paragraph in enumerate(structure.sections.get(name, []), start=1):
            for kind, marker in own_markers(paragraph):
                markers[kind] = markers.get(kind, 0) + 1
                removed.append({"block": make_block_id(name, position), "kind": kind, "marker": marker})
    return {
        "title": structure.title,
        "structure": "complete" if structure.complete else "incomplete",
        "sections_found": [name for name in SECTION_NAMES if structure.sections.get(name)],
        "sections_missing": structure.missing,
        "words_by_section": words,
        "words_total": sum(words.values()),
        "paragraphs_by_section": {name: len(structure.sections.get(name, [])) for name in SECTION_NAMES},
        "other_sections": [{"title": item["title"], "words": item["words"]} for item in structure.other],
        "headings": structure.headings,
        "sections": {name: structure.sections.get(name, []) for name in SECTION_NAMES},
        "reference_list_found": bool(structure.reference_lines)
        or any(h.get("section") == "references" for h in structure.headings),
        "references": [asdict(reference) for reference in references],
        "own_citation_markers": {"rule": MARKER_RULE, "counts": markers, "removed_from_version": removed},
    }


def baseline_sections(analysis: Mapping[str, Any]) -> list[Section]:
    """The six sections as draft sections, own citation markers removed (rule ``baseline_markers@v1``)."""
    sections: list[Section] = []
    for name in SECTION_NAMES:
        paragraphs = [strip_own_markers(p) for p in analysis["sections"][name]]
        paragraphs = [p for p in paragraphs if p and not p.lstrip().startswith("#")]
        if not paragraphs:
            raise BaselineError(f"section {name} has no text left after removing citation markers")
        blocks = [Block(id=make_block_id(name, n), text=p) for n, p in enumerate(paragraphs, start=1)]
        sections.append(Section(name=name, blocks=blocks))
    return sections


@dataclass
class BaselineResult:
    store: RunStore
    analysis: dict[str, Any]
    reused: bool
    cost_usd: float
    elapsed_s: float


def is_baseline(store: RunStore) -> bool:
    return store.read_manifest().kind == "baseline"


def read_analysis(store: RunStore) -> dict[str, Any]:
    if not store.exists(BASELINE_JSON):
        raise BaselineError(f"run {store.run_id} has no {BASELINE_JSON}: it is not a finished baseline run")
    return store.read_json(BASELINE_JSON)


def run_baseline(
    brief: Brief,
    gateway: LLMGateway,
    *,
    runs_dir: Path | None = None,
    store: RunStore | None = None,
) -> BaselineResult:
    """Make (or reuse) the baseline of ``brief``. ``store``: an existing baseline run of the same brief to
    continue; None: a new run. The model call goes through the gateway (ledger, caps, cache)."""
    if store is None:
        store = RunStore.create(brief, mode=config.EVAL_RUN_MODE, runs_dir=runs_dir)  # type: ignore[arg-type]
        store.update_manifest(kind="baseline")
    else:
        manifest = store.read_manifest()
        if manifest.kind != "baseline":
            raise BaselineError(f"run {store.run_id} is not a baseline run")
        if manifest.brief != brief:
            raise BaselineError(f"baseline run {store.run_id} was made from another brief")
    gateway = gateway.bind(store=store, node=STAGE)
    prompt = load_prompt(config.BASELINE_PROMPT_ID)
    variables = baseline_variables(brief)
    model = gateway.model_for("writer")
    h = input_hash(
        stage=STAGE,
        stage_version=STAGE_VERSION,
        prompt=prompt.ref,
        prompt_sha256=prompt.sha256,
        model=model,
        variables=variables,
        max_output_tokens=config.BASELINE_MAX_OUTPUT_TOKENS,
        marker_rule=MARKER_RULE,
    )
    if store.check_reuse(STAGE, input_hash=h).reusable:
        return BaselineResult(store, read_analysis(store), True, 0.0, 0.0)
    store.update_manifest(status="running")
    store.stage_started(STAGE, input_hash=h)
    store.log_event(STAGE, "start", f"Baseline B0: one {model} call with {prompt.ref}, the brief only.")
    started = time.monotonic()
    try:
        reply, record = gateway.call_text(
            "writer", prompt.id, variables, max_output_tokens=config.BASELINE_MAX_OUTPUT_TOKENS
        )
        store.write_text(BASELINE_MD, reply.strip() + "\n")
        analysis = analyse(reply)
        analysis.update(
            {
                "run_id": store.run_id,
                "task_id": brief.task_id,
                "prompt": prompt.ref,
                "model": record.model,
                "variables": variables,
                "call": {
                    "cache_key": record.cache_key,
                    "cache_hit": record.cache_hit,
                    "cost_usd": record.cost_usd,
                    "output_tokens": record.output_tokens,
                    "reasoning_tokens": record.reasoning_tokens,
                },
            }
        )
        outputs = [BASELINE_MD, BASELINE_JSON]
        if analysis["structure"] == "complete":
            version = new_draft_version(
                version_id=run_data.V0_ID,
                parent_id=None,
                round=0,
                strategy="draft",
                sections=baseline_sections(analysis),
                accepted=True,
            )
            if not run_data.v0_exists(store):
                store.write_version(version)
            elif run_data.read_v0(store).text_sha256 != version.text_sha256:
                raise BaselineError(
                    f"run {store.run_id} already holds a baseline version with another text; versions are "
                    "immutable, so make a new baseline run"
                )
            analysis["version"] = {
                "file": run_data.V0_FILE,
                "text_sha256": version.text_sha256,
                "note": "the six sections without the baseline's own citation markers; no reference list",
            }
            outputs.append(run_data.V0_FILE)
        else:
            analysis["version"] = None
        elapsed = time.monotonic() - started
        analysis["elapsed_s"] = round(elapsed, 3)
        store.write_json(BASELINE_JSON, analysis)
    except BaseException as exc:
        store.stage_failed(STAGE, error=f"{type(exc).__name__}: {exc}"[:500], input_hash=h)
        store.update_manifest(status="failed")
        store.log_event(STAGE, "error", f"Baseline B0 failed: {type(exc).__name__}: {exc}"[:900])
        raise
    store.stage_done(STAGE, input_hash=h, outputs=outputs)
    store.update_manifest(status="completed", duration_s=round(elapsed, 3))
    missing = ", ".join(analysis["sections_missing"]) or "none"
    store.log_event(
        STAGE,
        "end",
        f"Baseline B0 written: {analysis['words_total']} words in the six sections, structure "
        f"{analysis['structure']} (missing: {missing}), {len(analysis['references'])} reference(s).",
    )
    return BaselineResult(store, analysis, False, record.cost_usd, elapsed)


# =========================================================================== 6. citation existence
Searcher = Callable[[str], list[PaperRecord]]


def title_similarity(a: str, b: str) -> float:
    """Similarity of two titles after normalisation (0-1, difflib ratio)."""
    left, right = normalize_title(a), normalize_title(b)
    if not left or not right:
        return 0.0
    return difflib.SequenceMatcher(None, left, right).ratio()


def _record_surname(record: PaperRecord) -> str | None:
    if not record.authors:
        return None
    parts = normalize_title(record.authors[0]).split()
    return parts[-1] if parts else None


@dataclass
class ReferenceCheck:
    """The screen's result for one reference."""

    reference: Reference
    verdict: str
    similarity: float | None = None
    best: PaperRecord | None = None
    services: list[str] = field(default_factory=list)  # the services that answered
    notes: list[str] = field(default_factory=list)

    def row(self) -> dict[str, str]:
        best = self.best
        return {
            "ref": str(self.reference.number or self.reference.index),
            "raw_reference": self.reference.raw,
            "parsed_title": self.reference.title or "",
            "parsed_year": str(self.reference.year or ""),
            "parsed_first_author": self.reference.first_author or "",
            "auto_verdict": self.verdict,
            "similarity": "" if self.similarity is None else f"{self.similarity:.3f}",
            "best_match_title": best.title if best else "",
            "best_match_year": str(best.year or "") if best else "",
            "best_match_first_author": (best.authors[0] if best and best.authors else ""),
            "best_match_url": best.url if best else "",
            "services": ", ".join(self.services),
            "notes": "; ".join(self.notes),
            "human_verdict": "",
            "human_notes": "",
        }


def judge_reference(reference: Reference, candidates: Sequence[PaperRecord]) -> ReferenceCheck:
    """found / suspected / not_found for one reference against the search results (module docstring).
    Anything the screen is unsure about is ``suspected`` and goes to a person."""
    if reference.title is None:
        return ReferenceCheck(reference, "unparsed", notes=["no title could be read from the entry"])
    if not candidates:
        return ReferenceCheck(reference, "not_found", similarity=0.0, notes=["no search result"])
    scored = [(title_similarity(reference.title, record.title), record) for record in candidates]
    similarity, best = max(scored, key=lambda item: item[0])
    notes: list[str] = []
    if similarity >= config.BASELINE_TITLE_FOUND:
        if (
            reference.year is not None
            and best.year is not None
            and abs(reference.year - best.year) > config.BASELINE_YEAR_TOLERANCE
        ):
            notes.append(f"year differs: reference {reference.year}, match {best.year}")
        surname = _record_surname(best)
        if reference.first_author and surname and reference.first_author != surname:
            notes.append(f"first author differs: reference {reference.first_author}, match {surname}")
        verdict = "suspected" if notes else "found"
    elif similarity >= config.BASELINE_TITLE_SUSPECTED:
        verdict = "suspected"
        notes.append("title is similar but not the same")
    else:
        verdict = "not_found"
        notes.append("no result with a similar title")
    return ReferenceCheck(reference, verdict, similarity=round(similarity, 4), best=best, notes=notes)


def check_references(
    references: Sequence[Reference], searchers: Mapping[str, Searcher]
) -> list[ReferenceCheck]:
    """Screen every reference with every searcher (service name -> title search). A service that fails once
    is not asked again and every later row says so. ``not_found`` needs an answer from every service: when a
    service did not answer for a reference and the others found nothing like it, the verdict is ``unchecked``
    (a service outage is not evidence that a paper does not exist; arXiv alone does not hold journal papers
    and books). A match found by the services that did answer still counts."""
    down: dict[str, str] = {}
    checks: list[ReferenceCheck] = []
    for reference in references:
        if reference.title is None:
            checks.append(judge_reference(reference, []))
            continue
        candidates: list[PaperRecord] = []
        answered: list[str] = []
        notes: list[str] = []
        for service, search in searchers.items():
            if service in down:
                notes.append(f"{service} unavailable ({down[service]})")
                continue
            try:
                candidates.extend(search(reference.title))
                answered.append(service)
            except (LiteratureError, ValueError) as exc:
                reason = f"{type(exc).__name__}: {exc}"[:200]
                if isinstance(exc, SourceUnavailable):  # 429 / 5xx / network after the retries
                    down[service] = reason
                notes.append(f"{service} failed for this title ({reason})")
        if not answered:
            check = ReferenceCheck(reference, "unchecked", notes=["no literature service answered"])
        else:
            check = judge_reference(reference, candidates)
            silent = [service for service in searchers if service not in answered]
            if check.verdict == "not_found" and silent:
                check.verdict = "unchecked"
                check.notes.append(
                    f"nothing similar in {', '.join(answered)}, but {', '.join(silent)} did not answer: not "
                    "evidence that the paper does not exist"
                )
        check.services = answered
        check.notes.extend(notes)
        checks.append(check)
    return checks


def arxiv_title_search(client: ArxivClient, title: str, *, limit: int) -> list[PaperRecord]:
    """arXiv search with the title's keywords in the title field (``ti:``), through the project's fetcher
    (cache, rate limit, retries). ``ArxivClient.search`` looks in abstracts, where a title's words need not
    occur."""
    words = arxiv_keywords(title)[:10]
    if not words:
        raise ValueError(f"the title {title!r} has no keywords")
    params = {
        "search_query": " AND ".join(f"ti:{word}" for word in words),
        "start": 0,
        "max_results": limit,
        "sortBy": "relevance",
        "sortOrder": "descending",
    }
    _response, (papers, _total, _skipped) = client.http.parsed(config.ARXIV_API_URL, params, parse_feed)
    return papers


def default_searchers(*, use_s2: bool = True) -> tuple[dict[str, Searcher], Callable[[], None]]:
    """The real services (Semantic Scholar first, then arXiv) and a function that closes their clients."""
    limit = config.BASELINE_SEARCH_LIMIT
    arxiv = ArxivClient()
    scholar = ScholarClient() if use_s2 else None
    searchers: dict[str, Searcher] = {}
    if scholar is not None:
        searchers["semantic_scholar"] = lambda title: scholar.search(title, limit=limit).papers
    searchers["arxiv"] = lambda title: arxiv_title_search(arxiv, title, limit=limit)

    def close() -> None:
        arxiv.close()
        if scholar is not None:
            scholar.close()

    return searchers, close


def citations_csv(checks: Sequence[ReferenceCheck]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_FIELDS, lineterminator="\n")
    writer.writeheader()
    for check in checks:
        writer.writerow(check.row())
    return buffer.getvalue()


def run_citation_check(
    store: RunStore, *, searchers: Mapping[str, Searcher] | None = None, force: bool = False
) -> dict[str, Any]:
    """Screen the reference list of a baseline run and write ``baseline_citations.json`` and ``.csv``.
    Reused when the references are unchanged, unless ``force`` (e.g. after a service outage left rows
    ``unchecked``)."""
    analysis = read_analysis(store)
    references = [Reference(**item) for item in analysis["references"]]
    h = input_hash(
        stage=CITATIONS_STAGE,
        stage_version=CITATIONS_STAGE_VERSION,
        references=[asdict(reference) for reference in references],
        found=config.BASELINE_TITLE_FOUND,
        suspected=config.BASELINE_TITLE_SUSPECTED,
        year_tolerance=config.BASELINE_YEAR_TOLERANCE,
    )
    if not force and store.check_reuse(CITATIONS_STAGE, input_hash=h).reusable:
        return store.read_json(CITATIONS_JSON)
    close: Callable[[], None] | None = None
    if searchers is None:
        searchers, close = default_searchers()
    store.stage_started(CITATIONS_STAGE, input_hash=h)
    try:
        checks = check_references(references, searchers)
    except BaseException as exc:
        store.stage_failed(CITATIONS_STAGE, error=f"{type(exc).__name__}: {exc}"[:500], input_hash=h)
        raise
    finally:
        if close is not None:
            close()
    counts = {verdict: sum(1 for c in checks if c.verdict == verdict) for verdict in AUTO_VERDICTS}
    result = {
        "run_id": store.run_id,
        "references": len(references),
        "counts": counts,
        "thresholds": {
            "found": config.BASELINE_TITLE_FOUND,
            "suspected": config.BASELINE_TITLE_SUSPECTED,
            "year_tolerance": config.BASELINE_YEAR_TOLERANCE,
        },
        "services_asked": list(searchers),
        "note": "automatic first screen; the human-reviewed verdicts are in the CSV's human_verdict column",
        "rows": [check.row() for check in checks],
    }
    store.write_json(CITATIONS_JSON, result)
    store.write_text(CITATIONS_CSV, citations_csv(checks))
    store.stage_done(CITATIONS_STAGE, input_hash=h, outputs=[CITATIONS_JSON, CITATIONS_CSV])
    return result


def read_citation_rows(path: Path) -> list[dict[str, str]]:
    """The rows of a citation table (the run's CSV or its reviewed copy under eval/results). A
    ``human_verdict`` outside ``HUMAN_CITATION_VERDICTS`` is an error, not a guess."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for number, row in enumerate(rows, start=2):
        verdict = (row.get("human_verdict") or "").strip().lower()
        if verdict and verdict not in HUMAN_CITATION_VERDICTS:
            raise ArchiveError(
                f"{path}, line {number}: human_verdict {verdict!r} is not one of "
                f"{', '.join(HUMAN_CITATION_VERDICTS)}"
            )
        row["human_verdict"] = verdict
    return rows


# =========================================================================== 7. cited sentences (for M3)
def cited_sentences(analysis: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Every body sentence of the baseline that carries one of its own citation markers, with the reference
    entries the markers point to (numeric markers by number; author-year markers by surname and year, when
    exactly that can be matched). Used to draw the baseline's M3 sample."""
    references = [Reference(**item) for item in analysis.get("references", [])]
    by_number = {r.number or r.index: r for r in references}
    out: list[dict[str, Any]] = []
    for name in SECTION_NAMES:
        for block_number, paragraph in enumerate(analysis["sections"].get(name, []), start=1):
            for position, sentence in enumerate(textutils.split_sentences(paragraph), start=1):
                markers = own_markers(sentence)
                if not markers:
                    continue
                cited: list[Reference] = []
                for kind, marker in markers:
                    if kind == "numeric":
                        cited.extend(by_number[n] for n in marker_numbers(marker) if n in by_number)
                    else:
                        years = {int(y) for y in _YEAR_RE.findall(marker)}
                        names = {normalize_title(w) for w in re.findall(r"[A-Z][A-Za-z'’\-]+", marker)}
                        context = {normalize_title(w) for w in re.findall(r"[A-Z][A-Za-z'’\-]+", sentence)}
                        pool = names if kind == "author_year" else context
                        cited.extend(
                            r
                            for r in references
                            if r.year in years and r.first_author and r.first_author in pool
                        )
                unique = list({r.index: r for r in cited}.values())
                out.append(
                    {
                        "sentence_id": f"{make_block_id(name, block_number)}-s{position}",
                        "section": name,
                        "text": sentence,
                        "markers": [marker for _, marker in markers],
                        "references": [asdict(r) for r in unique],
                    }
                )
    return out


__all__ = [
    "AUTHOR_YEAR_RE",
    "AUTO_VERDICTS",
    "BASELINE_JSON",
    "BASELINE_MD",
    "CITATIONS_CSV",
    "CITATIONS_JSON",
    "CSV_FIELDS",
    "HUMAN_CITATION_VERDICTS",
    "NUMERIC_MARKER_RE",
    "BaselineError",
    "BaselineResult",
    "BaselineStructure",
    "Reference",
    "ReferenceCheck",
    "analyse",
    "arxiv_title_search",
    "baseline_sections",
    "baseline_variables",
    "baseline_words",
    "check_references",
    "cited_sentences",
    "citations_csv",
    "default_searchers",
    "extract_references",
    "is_baseline",
    "judge_reference",
    "marker_numbers",
    "own_markers",
    "parse_reference",
    "read_analysis",
    "read_citation_rows",
    "run_baseline",
    "run_citation_check",
    "section_for",
    "split_baseline",
    "strip_own_markers",
    "title_similarity",
]
