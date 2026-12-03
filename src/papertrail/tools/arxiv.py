"""arXiv API client (SPEC §7): keyword search and id lookup over ``https://export.arxiv.org/api/query``.

Interface facts confirmed by real responses on 2026-12-04 (``scripts/probe_literature_apis.py``, raw
responses in ``tests/fixtures/raw/arxiv_*.xml``):

- HTTPS answers directly (no redirect) with ``application/atom+xml; charset=utf-8``: an Atom feed using
  the Atom, OpenSearch (``totalResults``) and arXiv (``doi``, ``journal_ref``, ``comment``,
  ``primary_category``) namespaces.
- ``all:bitcoin AND cat:q-fin.ST``, ``submittedDate:[YYYYMMDDTTTT TO YYYYMMDDTTTT]`` and ``id_list``
  work as documented; an open upper bound ``TO 209912312359`` is accepted.
- Entry ids look like ``http://arxiv.org/abs/2001.03099v1``; the PDF link carries ``title="pdf"``. Each
  abstract came as one line, but whitespace is collapsed anyway.

Keyword queries become ``abs:<word> AND abs:<word> ...``: every keyword must occur in the abstract. The
step-04 notes found ``all:`` too broad; ``abs:bitcoin AND abs:price AND abs:prediction`` returned 133
on-topic matches. Stop words and boolean operators typed into the query are dropped, other punctuation
splits words. arXiv has no venue: records have ``venue=None`` and no citation count.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import date, datetime
from typing import Any

import httpx

from papertrail import config
from papertrail.tools.literature import (
    HttpFetcher,
    HttpResponse,
    LiteratureRequestError,
    PaperNotFound,
    PaperRecord,
    RateLimiter,
    ResponseCache,
    ResponseFormatError,
    SearchResult,
    build_record,
    canonical_id,
    dedupe_papers,
    default_cache,
    is_arxiv_id,
    squash,
    strip_arxiv_version,
)

SERVICE = "arxiv"
NAMESPACES = {
    "atom": "http://www.w3.org/2005/Atom",
    "opensearch": "http://a9.com/-/spec/opensearch/1.1/",
    "arxiv": "http://arxiv.org/schemas/atom",
}
MAX_LIMIT = 100
OPEN_END = "209912312359"  # upper bound of an open-ended submittedDate range (accepted, probe 2026-12-04)
# Lucene's classic English stop words: they carry no topic and may never match an abs: term.
STOP_WORDS = frozenset(
    "a an and are as at be but by for if in into is it no not of on or such that the their then there "
    "these they this to was will with".split()
)
BOOLEAN_WORDS = frozenset({"and", "or", "andnot", "not"})
CATEGORY_RE = re.compile(r"[a-z][a-z\-]*(?:\.[A-Za-z][A-Za-z\-]*)?")
_WORD_RE = re.compile(r"[0-9A-Za-z]+")


def keywords(query: str) -> list[str]:
    """The query's words in lower case, without stop words, boolean operators and repeats."""
    words = [w.lower() for w in _WORD_RE.findall(query)]
    kept = [w for w in words if w not in STOP_WORDS and w not in BOOLEAN_WORDS]
    return list(dict.fromkeys(kept))


def parse_date_from(value: str | date | None) -> date | None:
    """``YYYY``, ``YYYY-MM`` or ``YYYY-MM-DD`` (or a date) -> the first day it denotes; None stays None."""
    if value is None or isinstance(value, date):
        return value
    text = value.strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m", "%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"date_from {value!r} is not YYYY, YYYY-MM or YYYY-MM-DD")


def build_search_query(query: str, *, category: str | None = None, date_from: date | None = None) -> str:
    """arXiv ``search_query`` for plain keywords:
    ``abs:w1 AND abs:w2 ... [AND cat:c] [AND submittedDate:[...]]``."""
    words = keywords(query)
    if not words:
        raise ValueError(f"the query {query!r} has no keywords left after removing stop words")
    parts = [f"abs:{word}" for word in words]
    if category:
        category = category.strip()
        if not CATEGORY_RE.fullmatch(category):
            raise ValueError(f"category {category!r} is not an arXiv category such as q-fin.ST or cs.LG")
        parts.append(f"cat:{category}")
    if date_from is not None:
        parts.append(f"submittedDate:[{date_from:%Y%m%d}0000 TO {OPEN_END}]")
    return " AND ".join(parts)


def _find_text(element: ET.Element, path: str) -> str | None:
    return squash(element.findtext(path, default=None, namespaces=NAMESPACES))


def _entry_arxiv_id(entry: ET.Element) -> str | None:
    raw = _find_text(entry, "atom:id")
    if not raw or "/abs/" not in raw:
        return None
    return strip_arxiv_version(raw.split("/abs/", 1)[1])


def paper_from_entry(
    entry: ET.Element, *, fetched_at: datetime, from_cache: bool, skipped: list[str]
) -> PaperRecord | None:
    """Normalise one Atom entry; ``None`` (with the reason in ``skipped``) if it cannot be used."""
    arxiv_id = _entry_arxiv_id(entry)
    published = _find_text(entry, "atom:published") or ""
    year = int(published[:4]) if re.match(r"\d{4}-", published) else None
    pdf_url = None
    for link in entry.findall("atom:link", NAMESPACES):
        if link.get("title") == "pdf" and link.get("href"):
            pdf_url = link.get("href")
            break
    authors = [_find_text(author, "atom:name") for author in entry.findall("atom:author", NAMESPACES)]
    record = {
        "paper_id": f"ARXIV:{arxiv_id}" if arxiv_id else None,
        "source_db": SERVICE,
        "external_id": arxiv_id,
        "doi": _find_text(entry, "arxiv:doi"),
        "arxiv_id": arxiv_id,
        "title": _find_text(entry, "atom:title"),
        "authors": tuple(name for name in authors if name),
        "year": year,
        "venue": None,  # arXiv has no venue concept (SPEC §7)
        "url": f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else None,
        "pdf_url": pdf_url,
        "abstract": _find_text(entry, "atom:summary"),
        "tldr": None,
        "citation_count": None,
        "access_mode": "cache" if from_cache else "live",
        "retrieved_at": fetched_at,
    }
    return build_record(record, skipped, f"arXiv entry {arxiv_id or '(no id)'}")


def parse_feed(response: HttpResponse) -> tuple[list[PaperRecord], int | None, list[str]]:
    """Papers (deduplicated), ``opensearch:totalResults`` and skipped entries of an Atom feed.

    Raises :class:`ResponseFormatError` when the body is not an Atom feed and
    :class:`LiteratureRequestError` when arXiv answered with an error entry.
    """
    try:
        root = ET.fromstring(response.text.encode("utf-8"))
    except ET.ParseError as exc:
        raise ResponseFormatError(
            f"arXiv sent a body that is not XML for {response.url}: {exc}",
            service=SERVICE,
            body=response.text,
        ) from exc
    if root.tag != f"{{{NAMESPACES['atom']}}}feed":
        raise ResponseFormatError(
            f"arXiv sent XML that is not an Atom feed (root element {root.tag!r})",
            service=SERVICE,
            body=response.text,
        )
    entries = root.findall("atom:entry", NAMESPACES)
    for entry in entries:
        entry_id = _find_text(entry, "atom:id") or ""
        if "/api/errors" in entry_id:
            raise LiteratureRequestError(
                f"arXiv rejected the query: {_find_text(entry, 'atom:summary') or entry_id}", service=SERVICE
            )
    total_text = _find_text(root, "opensearch:totalResults")
    total = int(total_text) if total_text and total_text.isdigit() else None
    skipped: list[str] = []
    papers = []
    for entry in entries:
        record = paper_from_entry(
            entry, fetched_at=response.fetched_at, from_cache=response.from_cache, skipped=skipped
        )
        if record is not None:
            papers.append(record)
    return dedupe_papers(papers), total, skipped


class ArxivClient:
    """arXiv search and lookup; ``transport``, ``cache``, ``limiter`` and ``sleep`` are injectable for
    tests."""

    def __init__(
        self,
        *,
        cache: ResponseCache | None = None,
        use_cache: bool = True,
        limiter: RateLimiter | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep: Any = None,
        max_retries: int | None = None,
    ) -> None:
        extra: dict[str, Any] = {}
        if sleep is not None:
            extra["sleep"] = sleep
        if max_retries is not None:
            extra["max_retries"] = max_retries
        self.http = HttpFetcher(
            SERVICE,
            min_interval_s=config.ARXIV_MIN_INTERVAL_S,
            cache=(cache or default_cache(SERVICE)) if use_cache else None,
            limiter=limiter,
            transport=transport,
            **extra,
        )

    def close(self) -> None:
        self.http.close()

    def search(
        self,
        query: str,
        *,
        category: str | None = None,
        date_from: str | date | None = None,
        limit: int = config.TOOL_DEFAULT_LIMIT,
        start: int = 0,
    ) -> SearchResult:
        """Keyword search ranked by relevance; ``date_from`` limits the submission date."""
        sent = build_search_query(query, category=category, date_from=parse_date_from(date_from))
        params: dict[str, Any] = {
            "search_query": sent,
            "start": max(0, start),
            "max_results": max(1, min(limit, MAX_LIMIT)),
            "sortBy": "relevance",
            "sortOrder": "descending",
        }
        response, (papers, total, skipped) = self.http.parsed(config.ARXIV_API_URL, params, parse_feed)
        return SearchResult(
            service=SERVICE,
            query=query,
            sent_query=sent,
            params=params,
            papers=papers,
            total=total,
            from_cache=response.from_cache,
            elapsed_s=response.elapsed_s,
            skipped=skipped,
        )

    def get(self, paper_id: str) -> PaperRecord:
        """One paper by arXiv id (``ARXIV:2001.03099``, ``2001.03099v2`` or an arxiv.org URL)."""
        canonical = canonical_id(paper_id)
        arxiv_id = canonical.split(":", 1)[1] if canonical.startswith("ARXIV:") else canonical
        if not is_arxiv_id(arxiv_id):
            raise PaperNotFound(f"{paper_id!r} is not an arXiv id", service=SERVICE)
        params = {"id_list": arxiv_id, "start": 0, "max_results": 1}
        _, (papers, _, skipped) = self.http.parsed(config.ARXIV_API_URL, params, parse_feed)
        if not papers:
            why = f" ({'; '.join(skipped)})" if skipped else ""
            raise PaperNotFound(f"arXiv has no paper {arxiv_id}{why}", service=SERVICE)
        return papers[0]
