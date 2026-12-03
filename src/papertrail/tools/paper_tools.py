"""LangChain tools over the literature clients (SPEC §7): ``search_papers``, ``search_arxiv``, ``get_paper``.

The tools are built by factory functions bound to a :class:`LiteratureSession`, which holds the two
clients and the in-memory :class:`~papertrail.tools.literature.CandidateStore`. A tool answers the model
with compact text (per paper: id, year, venue, citation count, title, the first 200 characters of the
abstract); the full metadata stays in the candidate store, from which the selected papers become
``Source`` records. Failures come back as a plain ``ERROR: ...`` / ``NOT FOUND: ...`` text that says
what to do next, never as invented results.

Extension point for step 05: ``ScoutSession(LiteratureSession)`` adds a query log and a tool-call budget
by overriding :meth:`LiteratureSession.before_tool` (return a text to answer a call without running it,
e.g. "budget used up, call select_papers now") and :meth:`LiteratureSession.after_tool` (receives a
:class:`ToolOutcome` for every call). ``make_literature_tools(session)`` gives the three tools; a fourth,
``select_papers``, belongs to step 05.

``run_search`` is ``uv run papertrail search "<query>" --source s2|arxiv``.
"""

from __future__ import annotations

import inspect
import secrets
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, TextIO

from langchain_core.tools import BaseTool, tool

from papertrail import config
from papertrail.store import RunStore, append_failure
from papertrail.tools.arxiv import ArxivClient, parse_date_from
from papertrail.tools.literature import (
    SERVICE_LABELS,
    CandidateStore,
    LiteratureError,
    LiteratureRequestError,
    PaperNotFound,
    PaperRecord,
    ResponseFormatError,
    SearchResult,
    SourceUnavailable,
    canonical_id,
    merge_records,
)
from papertrail.tools.scholar import ScholarClient


# =========================================================================== text for the model
def _preview(text: str | None, limit: int = config.ABSTRACT_PREVIEW_CHARS) -> str | None:
    if not text:
        return None
    return text if len(text) <= limit else text[:limit].rstrip() + "..."


def _venue(record: PaperRecord) -> str:
    if record.venue:
        return record.venue
    return "none (arXiv preprint)" if record.source_db == "arxiv" else "unknown"


def compact_entry(number: int, record: PaperRecord) -> str:
    """One search result for the model: id, year, venue, citations, title, start of the abstract."""
    year = record.year if record.year is not None else "unknown"
    cites = record.citation_count if record.citation_count is not None else "unknown"
    abstract = _preview(record.abstract) or "none in this result (get_paper may find one)"
    return (
        f"{number}. id: {record.paper_id} | year: {year} | venue: {_venue(record)} | citations: {cites}\n"
        f"   title: {record.title}\n"
        f"   abstract (first {config.ABSTRACT_PREVIEW_CHARS} characters): {abstract}"
    )


def search_text(result: SearchResult, papers: list[PaperRecord]) -> str:
    """The answer of a search tool: a header line and one compact entry per paper."""
    label = SERVICE_LABELS[result.service]
    total = f" of {result.total} matches" if result.total is not None else ""
    header = f'{label}: {len(papers)} result(s){total} for "{result.query}"'
    if result.sent_query != result.query:
        header += f" (sent as: {result.sent_query})"
    if not papers:
        return header + ". No papers found: try fewer or more general keywords."
    return (
        header
        + ", most relevant first.\n\n"
        + "\n\n".join(compact_entry(n, record) for n, record in enumerate(papers, start=1))
    )


def full_text(record: PaperRecord) -> str:
    """The answer of ``get_paper``: every field we hold, with the whole abstract."""
    year = record.year if record.year is not None else "unknown"
    cites = record.citation_count if record.citation_count is not None else "unknown"
    lines = [
        f"id: {record.paper_id}",
        f"title: {record.title}",
        f"authors: {', '.join(record.authors) if record.authors else 'unknown'}",
        f"year: {year} | venue: {_venue(record)} | citations: {cites}",
        f"DOI: {record.doi or 'unknown'} | arXiv: {record.arxiv_id or 'none'}",
        f"url: {record.url}",
    ]
    if record.aliases:
        lines.append(f"also listed as: {', '.join(record.aliases)}")
    if record.tldr:
        lines.append(f"TLDR: {record.tldr}")
    lines.append(
        f"abstract: {record.abstract}"
        if record.abstract
        else "abstract: not available from the services (read level: metadata only)"
    )
    return "\n".join(lines)


def _error_text(exc: Exception, *, tool_name: str) -> str:
    if isinstance(exc, SourceUnavailable):
        if exc.service == "semantic_scholar":
            return (
                f"ERROR: {exc}. Use search_arxiv instead; Semantic Scholar is skipped for the rest of "
                "this session."
            )
        return f"ERROR: {exc}. Try again later, or use search_papers."
    if isinstance(exc, ResponseFormatError):
        return f"ERROR: {exc}. The answer could not be read; it was logged as a failure case."
    if isinstance(exc, LiteratureRequestError):
        return f"ERROR: {exc}. Check the {tool_name} parameters."
    return f"ERROR: {exc}"


# =========================================================================== the session
@dataclass
class ToolOutcome:
    """What one tool call did. ``papers`` are the stored (merged) records the call returned."""

    tool: str
    args: dict[str, Any]
    text: str
    papers: list[PaperRecord] = field(default_factory=list)
    total: int | None = None
    sent_query: str | None = None
    from_cache: bool | None = None
    elapsed_s: float = 0.0
    error: str | None = None  # "<ErrorClass>: message" when the call failed
    refused: bool = False  # answered by before_tool without running


class LiteratureSession:
    """What the literature tools are bound to: the clients, the candidate store and a call history.

    ``scholar=None`` leaves Semantic Scholar out (arXiv-only mode). After Semantic Scholar has been
    unavailable once (429 / 5xx / network after the retries) the session stops asking it and says so in
    every later answer. ``store`` (optional) is the run that failure evidence is written to.
    """

    def __init__(
        self,
        *,
        arxiv: ArxivClient | None = None,
        scholar: ScholarClient | None = None,
        candidates: CandidateStore | None = None,
        store: RunStore | None = None,
        task_id: str | None = None,
    ) -> None:
        self.arxiv = arxiv
        self.scholar = scholar
        self.candidates = candidates if candidates is not None else CandidateStore()
        self.store = store
        self.task_id = task_id
        self.outcomes: list[ToolOutcome] = []
        self.unavailable: dict[str, str] = {}  # service -> why it is no longer asked

    @classmethod
    def from_config(cls, *, use_s2: bool = True, **kwargs: Any) -> LiteratureSession:
        """Real clients with the project cache (``use_s2=False``: arXiv only)."""
        return cls(arxiv=ArxivClient(), scholar=ScholarClient() if use_s2 else None, **kwargs)

    def close(self) -> None:
        for client in (self.arxiv, self.scholar):
            if client is not None:
                client.close()

    # ------------------------------------------------------------------ hooks for step 05
    def before_tool(self, tool_name: str, args: dict[str, Any]) -> str | None:
        """Return a text to answer the call with instead of running it. The base lets every call run."""
        return None

    def after_tool(self, outcome: ToolOutcome) -> None:
        """Called after every tool call. The base keeps the outcome in ``outcomes``."""
        self.outcomes.append(outcome)

    # ------------------------------------------------------------------ failures
    def log_unreadable_answer(self, tool_name: str, exc: ResponseFormatError) -> None:
        """SPEC §7: an answer that cannot be parsed is an error and a failure case (eval/failures.jsonl)."""
        evidence = None
        if self.store is not None:
            stamp = f"{time.strftime('%Y%m%dT%H%M%S')}-{secrets.token_hex(2)}"
            relpath = f"literature_failures/{exc.service}-{stamp}.txt"
            self.store.write_text(relpath, exc.body)
            evidence = f"runs/{self.store.run_id}/{relpath}"
        append_failure(
            stage=tool_name,
            type="infra",
            severity=2,
            summary=f"{tool_name}: unreadable {SERVICE_LABELS[exc.service]} answer: {exc}"[:500],
            detected_by="runtime",
            run_id=self.store.run_id if self.store is not None else None,
            task_id=self.task_id,
            evidence_path=evidence,
        )

    def run_tool(self, tool_name: str, args: dict[str, Any], action: Callable[[ToolOutcome], str]) -> str:
        """Run one tool call: ``before_tool``, the action (which fills the outcome and returns the text),
        error texts for the failures listed in SPEC §7, ``after_tool``."""
        outcome = ToolOutcome(tool=tool_name, args=dict(args), text="")
        refusal = self.before_tool(tool_name, outcome.args)
        if refusal is not None:
            outcome.text, outcome.refused = refusal, True
            self.after_tool(outcome)
            return refusal
        started = time.monotonic()
        try:
            outcome.text = action(outcome)
        except (LiteratureError, ValueError) as exc:
            if isinstance(exc, SourceUnavailable):
                self.unavailable[exc.service] = str(exc)
            if isinstance(exc, ResponseFormatError):
                self.log_unreadable_answer(tool_name, exc)
            outcome.error = f"{type(exc).__name__}: {exc}"
            outcome.text = _error_text(exc, tool_name=tool_name)
        outcome.elapsed_s = round(time.monotonic() - started, 3)
        self.after_tool(outcome)
        return outcome.text


def _clamp(limit: int) -> int:
    return max(1, min(int(limit), config.TOOL_MAX_LIMIT))


def _stored(session: LiteratureSession, result: SearchResult) -> list[PaperRecord]:
    """The search results as stored in the candidate store (merged with what was seen before), each
    paper once: two results can turn out to be one stored paper (one matched by arXiv id, one by DOI)."""
    unique = {p.paper_id: p for p in session.candidates.add(result.papers)}
    return list(unique.values())


def _record_search(session: LiteratureSession, outcome: ToolOutcome, result: SearchResult) -> str:
    papers = _stored(session, result)
    outcome.papers = papers
    outcome.total = result.total
    outcome.sent_query = result.sent_query
    outcome.from_cache = result.from_cache
    return search_text(result, papers)


# =========================================================================== tool factories
def docstring_description(function: Callable[..., Any]) -> str:
    """The tool description the model sees: the docstring's paragraphs before ``Args:``, each unwrapped
    into one line, separated by blank lines. (``parse_docstring`` alone would join them into one run-on
    paragraph; the ``Args:`` block still becomes the per-parameter descriptions of the schema.)"""
    paragraphs = []
    for block in (inspect.getdoc(function) or "").split("\n\n"):
        if block.lstrip().startswith("Args:"):
            break
        if block.strip():
            paragraphs.append(" ".join(block.split()))
    if not paragraphs:
        raise ValueError(f"{function.__name__} needs a docstring: it is the model's manual for the tool")
    return "\n\n".join(paragraphs)


def as_tool(function: Callable[..., str]) -> BaseTool:
    """A LangChain tool from ``function``: description from :func:`docstring_description`, parameter
    descriptions from the docstring's ``Args:`` block (an invalid block raises ``ValueError``)."""
    return tool(function.__name__, description=docstring_description(function), parse_docstring=True)(
        function
    )


def make_search_papers_tool(session: LiteratureSession) -> BaseTool:
    """``search_papers`` (Semantic Scholar) bound to ``session``."""

    def search_papers(
        query: str,
        year_from: int | None = None,
        venue: str | None = None,
        limit: int = config.TOOL_DEFAULT_LIMIT,
    ) -> str:
        """Search Semantic Scholar for published papers on a topic, most relevant first.

        When to use: to find journal and conference papers on the brief; unlike search_arxiv it reports
        each paper's venue and citation count. If it answers with an ERROR saying that Semantic Scholar is
        rate-limited or unavailable, use search_arxiv for the rest of the session.

        What you get back: a header with the number of matches, then for each paper its id (pass it to
        get_paper or use it when selecting papers), year, venue, citation count, title and the first 200
        characters of its abstract. A paper without an abstract has only metadata: call get_paper on it
        before relying on it. Unknown values are shown as "unknown", never guessed.

        What it does not do: it does not download full texts, judge a paper's quality or relevance, or
        guarantee that a venue name matches how Semantic Scholar spells it (zero results with a venue may
        only mean another spelling; search again without the venue and say so).

        Args:
            query: 2 to 6 plain keywords, for example "bitcoin price prediction machine learning". No
                quotes, no boolean operators; hyphens are replaced by spaces before sending.
            year_from: earliest publication year as a four-digit number, for example 2018. Leave it out
                for no limit.
            venue: a conference or journal name or its abbreviation, for example "ICAIF". Leave it out to
                search all venues.
            limit: how many papers to return, 1 to 20 (larger values are reduced to 20). Default 10.
        """
        args = {"query": query, "year_from": year_from, "venue": venue, "limit": limit}

        def action(outcome: ToolOutcome) -> str:
            if session.scholar is None:
                raise LiteratureRequestError(
                    "Semantic Scholar is switched off in this session (arXiv-only mode); use search_arxiv",
                    service="semantic_scholar",
                )
            if "semantic_scholar" in session.unavailable:
                outcome.error = "skipped: Semantic Scholar was unavailable earlier in this session"
                return (
                    "ERROR: Semantic Scholar was unavailable earlier in this session "
                    f"({session.unavailable['semantic_scholar']}); it is not asked again. Use search_arxiv."
                )
            result = session.scholar.search(query, year_from=year_from, venue=venue, limit=_clamp(limit))
            return _record_search(session, outcome, result)

        return session.run_tool("search_papers", args, action)

    return as_tool(search_papers)


def make_search_arxiv_tool(session: LiteratureSession) -> BaseTool:
    """``search_arxiv`` bound to ``session``."""

    def search_arxiv(
        query: str,
        category: str | None = None,
        date_from: str | None = None,
        limit: int = config.TOOL_DEFAULT_LIMIT,
    ) -> str:
        """Search arXiv preprints by keywords, most relevant first.

        When to use: for recent preprints, for fields where arXiv is the main outlet, and whenever
        search_papers fails or is rate-limited. Every keyword must appear in a paper's abstract, so two to
        four specific keywords work best; if nothing is found, drop a keyword.

        What you get back: a header with the number of matches, then for each paper its id
        (ARXIV:<number>; pass it to get_paper or use it when selecting papers), year of first submission,
        venue, citation count, title and the first 200 characters of its abstract. arXiv has no venues or
        citation counts, so those are shown as "none (arXiv preprint)" and "unknown".

        What it does not do: it does not download full texts, judge quality, or filter by conference or
        journal (arXiv has no venues; use the category and date filters instead).

        Args:
            query: 2 to 4 plain keywords, for example "bitcoin price prediction". Words such as "and",
                "of", "with" are ignored; no quotes or boolean operators.
            category: optional arXiv category, for example "q-fin.ST" (statistical finance), "q-fin.TR"
                (trading), "cs.LG" (machine learning). Leave it out to search all categories.
            date_from: optional earliest submission date as YYYY, YYYY-MM or YYYY-MM-DD, for example
                "2018".
            limit: how many papers to return, 1 to 20 (larger values are reduced to 20). Default 10.
        """
        args = {"query": query, "category": category, "date_from": date_from, "limit": limit}

        def action(outcome: ToolOutcome) -> str:
            if session.arxiv is None:
                raise LiteratureRequestError("arXiv is switched off in this session", service="arxiv")
            result = session.arxiv.search(
                query, category=category, date_from=parse_date_from(date_from), limit=_clamp(limit)
            )
            return _record_search(session, outcome, result)

        return session.run_tool("search_arxiv", args, action)

    return as_tool(search_arxiv)


def _lookup(session: LiteratureSession, paper_id: str, notes: list[str]) -> PaperRecord | None:
    """Fetch a paper: Semantic Scholar first (venue, citations), then arXiv for an arXiv id it does not
    know or for an abstract it lacks. Problems are added to ``notes``; ``None`` means nobody found it."""
    canonical = canonical_id(paper_id)
    stored = session.candidates.get(paper_id)
    record: PaperRecord | None = None
    if session.scholar is not None and "semantic_scholar" not in session.unavailable:
        try:
            record = session.scholar.get(paper_id)
        except PaperNotFound:
            notes.append("Semantic Scholar does not know this id")
        except SourceUnavailable as exc:
            session.unavailable["semantic_scholar"] = str(exc)
            notes.append(f"Semantic Scholar is unavailable ({exc})")
        except LiteratureRequestError as exc:
            notes.append(f"Semantic Scholar rejected the lookup ({exc})")
    arxiv_id = None
    if record is not None:
        arxiv_id = record.arxiv_id
    elif canonical.startswith("ARXIV:"):
        arxiv_id = canonical.split(":", 1)[1]
    elif stored is not None:
        arxiv_id = stored.arxiv_id
    if session.arxiv is not None and arxiv_id and (record is None or record.abstract is None):
        try:
            from_arxiv = session.arxiv.get(arxiv_id)
        except PaperNotFound:
            notes.append(f"arXiv does not know {arxiv_id}")
        except SourceUnavailable as exc:
            notes.append(f"arXiv is unavailable ({exc})")
        else:
            record = from_arxiv if record is None else merge_records(record, from_arxiv)
    return record


def make_get_paper_tool(session: LiteratureSession) -> BaseTool:
    """``get_paper`` bound to ``session``."""

    def get_paper(paper_id: str) -> str:
        """Get the full record of one paper: all authors, the whole abstract, venue, citation count, DOI
        and arXiv id.

        When to use: when a promising search result shows no abstract, or when you need the whole
        abstract or exact metadata of a paper before choosing it. A paper that get_paper reports as NOT
        FOUND must not be selected.

        What you get back: the paper's id, title, authors, year, venue, citation count, DOI, arXiv id,
        URL and full abstract, or a note that no abstract is available, in which case only the metadata
        can be used.

        What it does not do: it does not return the full text, and it does not search; use
        search_papers or search_arxiv to find papers.

        Args:
            paper_id: an id exactly as a search result showed it (a Semantic Scholar id such as
                "dea2755b3f9515a56a4f176193652188e3e4520e", or "ARXIV:1812.09452"), or "DOI:<doi>".
        """
        args = {"paper_id": paper_id}

        def action(outcome: ToolOutcome) -> str:
            if not paper_id.strip():
                raise ValueError("paper_id is empty")
            stored = session.candidates.get(paper_id)
            if stored is not None and stored.abstract:
                outcome.papers = [stored]
                return full_text(stored)  # the services already sent everything we can show
            notes: list[str] = []
            record = _lookup(session, paper_id, notes)
            if record is None:
                if stored is not None:
                    outcome.papers = [stored]
                    return full_text(stored) + "\nnote: could not refresh this record: " + "; ".join(notes)
                why = "; ".join(notes) or "no service knows it"
                return f"NOT FOUND: no paper with id {paper_id!r} ({why}). Do not select it."
            (merged,) = session.candidates.add([record])
            outcome.papers = [merged]
            outcome.from_cache = merged.access_mode == "cache"
            text = full_text(merged)
            return text + ("\nnote: " + "; ".join(notes) if notes else "")

        return session.run_tool("get_paper", args, action)

    return as_tool(get_paper)


def make_literature_tools(session: LiteratureSession) -> list[BaseTool]:
    """``search_papers`` (only when the session has a Semantic Scholar client), ``search_arxiv`` and
    ``get_paper``."""
    tools = [make_search_arxiv_tool(session), make_get_paper_tool(session)]
    if session.scholar is not None:
        tools.insert(0, make_search_papers_tool(session))
    return tools


# =========================================================================== `papertrail search`
def _cell(value: Any, width: int) -> str:
    text = "n/a" if value is None else str(value)
    return text if len(text) <= width else text[: width - 3] + "..."


def format_table(papers: list[PaperRecord]) -> list[str]:
    """Rows of the result table: number, id, year, venue, citations, abstract yes/no, title."""
    lines = [f"{'#':>2}  {'id':<42} {'year':<4}  {'venue':<28} {'cites':>5}  {'abs':<3}  title"]
    for n, p in enumerate(papers, start=1):
        venue = p.venue if p.venue else ("arXiv preprint" if p.source_db == "arxiv" else None)
        abstract = "yes" if p.abstract else "no"
        lines.append(
            f"{n:>2}  {_cell(p.paper_id, 42):<42} {_cell(p.year, 4):<4}  {_cell(venue, 28):<28} "
            f"{_cell(p.citation_count, 5):>5}  {abstract:<3}  {p.title}"
        )
    return lines


def run_search(
    query: str,
    *,
    source: str,
    limit: int = config.TOOL_DEFAULT_LIMIT,
    out: TextIO | None = None,
    err: TextIO | None = None,
    session: LiteratureSession | None = None,
) -> int:
    """``papertrail search "<query>" --source s2|arxiv [--limit N]``: one search, printed as a table.

    Returns 0 on success (also when nothing matched), 1 when the service failed, 2 on unusable input.
    """
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    own = session is None
    if session is None:
        session = LiteratureSession.from_config(use_s2=source == "s2")
    client = session.scholar if source == "s2" else session.arxiv
    label = "Semantic Scholar" if source == "s2" else "arXiv"
    if client is None:
        print(f"error: search: {label} is not available in this session", file=err)
        return 2
    started = time.monotonic()
    try:
        result = client.search(query, limit=max(1, min(limit, 100)))
    except ValueError as exc:
        print(f"error: search: {exc}", file=err)
        return 2
    except SourceUnavailable as exc:
        hint = (
            " Without a key Semantic Scholar shares a public pool that is often rate-limited (BLOCKERS "
            "B-001): set S2_API_KEY in .env, or use --source arxiv."
            if source == "s2"
            else " Try again in a few minutes."
        )
        print(f"error: search: {exc}.{hint}", file=err)
        return 1
    except LiteratureError as exc:
        print(f"error: search: {exc}", file=err)
        return 1
    finally:
        if own:
            session.close()
    elapsed = time.monotonic() - started
    papers = _stored(session, result)
    origin = "served from the disk cache, no request sent" if result.from_cache else "live request"
    total = f" of {result.total} matches" if result.total is not None else ""
    print(f'{label} search: "{result.query}"', file=out)
    print(f"Sent query: {result.sent_query}", file=out)
    print(f"{len(papers)} result(s){total} in {elapsed:.2f} s ({origin})", file=out)
    for note in result.skipped:
        print(f"skipped: {note}", file=out)
    print(file=out)
    if not papers:
        print("No papers found.", file=out)
        return 0
    for line in format_table(papers):
        print(line, file=out)
    return 0
