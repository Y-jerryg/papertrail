"""Semantic Scholar Graph API client (SPEC §7): relevance search and single-paper lookup.

Interface facts, as far as real responses confirmed them (``scripts/probe_literature_apis.py``, raw
responses in ``tests/fixtures/raw/``; DEVLOG step 04):

- Without a key the shared pool answered HTTP 429 to 24 of 25 attempts on 2026-12-04, with no
  ``Retry-After`` header and the body ``{"message": "Too Many Requests. ...", "code": "429"}``.
- ``GET /paper/ARXIV:<id>?fields=...`` answered 200 once: a paper object with exactly the requested
  fields plus ``paperId``. Seen in it: ``externalIds`` holds ``ArXiv``, ``DOI``, ``MAG`` and
  ``CorpusId`` (an integer); ``openAccessPdf.url`` can be an empty string; author names may be initials
  ("P. Ciaian"); ``publicationVenue`` has ``id, name, type, alternate_names, issn``.
- Not confirmed (no 200 from ``/paper/search``): the ``total/offset/next/data`` wrapper, ``year`` and
  ``venue`` filters, the "hyphens give no results" rule, and whether ``tldr`` may be requested. The
  client follows the documented forms; ``tldr`` is not requested until a probe shows it is accepted
  (``config.S2_REQUEST_TLDR``).

Hyphens in queries are replaced by spaces before sending (SPEC §7). The key, when set, goes in the
``x-api-key`` header and is never logged or cached; the pause between requests is 1.1 s with a key and
3 s without.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import datetime
from typing import Any

import httpx

from papertrail import config
from papertrail.tools.literature import (
    HttpFetcher,
    HttpResponse,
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
    squash,
    strip_arxiv_version,
)

SERVICE = "semantic_scholar"
MAX_LIMIT = 100  # documented maximum of /paper/search


def search_fields() -> str:
    """The ``fields`` parameter: every field a :class:`PaperRecord` needs (``tldr`` only when enabled)."""
    fields = list(config.S2_FIELDS)
    if config.S2_REQUEST_TLDR:
        fields.append("tldr")
    return ",".join(fields)


def clean_query(query: str) -> str:
    """Plain keywords for ``/paper/search``: hyphens (also en/em dashes) become spaces (SPEC §7), and
    whitespace is collapsed. Raises ``ValueError`` when nothing is left."""
    cleaned = " ".join(re.sub(r"[-‐-―]", " ", query).split())
    if not cleaned:
        raise ValueError("the query is empty")
    return cleaned


def s2_path_id(paper_id: str) -> str:
    """The id form ``/paper/{id}`` accepts: an S2 paper id, ``ARXIV:<id>``, ``DOI:<doi>`` or
    ``CorpusId:<n>``."""
    canonical = canonical_id(paper_id)
    if canonical.startswith("CORPUSID:"):
        return "CorpusId:" + canonical.split(":", 1)[1]
    return canonical


def _text(value: Any) -> str | None:
    return squash(value) if isinstance(value, str) else None


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def paper_from_json(
    data: Mapping[str, Any], *, fetched_at: datetime, from_cache: bool, skipped: list[str]
) -> PaperRecord | None:
    """Normalise one S2 paper object; ``None`` (with the reason in ``skipped``) if it cannot be used."""
    paper_id = _text(data.get("paperId"))
    external = data.get("externalIds") if isinstance(data.get("externalIds"), Mapping) else {}
    venue = _text(data.get("venue"))
    publication_venue = data.get("publicationVenue")
    if venue is None and isinstance(publication_venue, Mapping):
        venue = _text(publication_venue.get("name"))
    authors = data.get("authors") if isinstance(data.get("authors"), list) else []
    names = [_text(a.get("name")) for a in authors if isinstance(a, Mapping)]
    pdf = data.get("openAccessPdf")
    tldr = data.get("tldr")
    arxiv = _text(external.get("ArXiv"))
    record = {
        "paper_id": paper_id,
        "source_db": SERVICE,
        "external_id": paper_id,
        "doi": _text(external.get("DOI")),
        "arxiv_id": strip_arxiv_version(arxiv) if arxiv else None,
        "title": _text(data.get("title")),
        "authors": tuple(name for name in names if name),
        "year": _int(data.get("year")),
        "venue": venue,
        "url": _text(data.get("url"))
        or (f"https://www.semanticscholar.org/paper/{paper_id}" if paper_id else None),
        "pdf_url": _text(pdf.get("url")) if isinstance(pdf, Mapping) else None,
        "abstract": _text(data.get("abstract")),
        "tldr": _text(tldr.get("text")) if isinstance(tldr, Mapping) else None,
        "citation_count": _int(data.get("citationCount")),
        "access_mode": "cache" if from_cache else "live",
        "retrieved_at": fetched_at,
    }
    return build_record(record, skipped, f"Semantic Scholar paper {paper_id or '(no paperId)'}")


def _load_json(response: HttpResponse) -> Any:
    try:
        return json.loads(response.text)
    except ValueError as exc:
        raise ResponseFormatError(
            f"Semantic Scholar sent a body that is not JSON for {response.url}: {exc}",
            service=SERVICE,
            body=response.text,
        ) from exc


def parse_search(response: HttpResponse) -> tuple[list[PaperRecord], int | None, list[str]]:
    """Papers (deduplicated), the reported total and skipped entries of a ``/paper/search`` body."""
    data = _load_json(response)
    if not isinstance(data, Mapping) or not isinstance(data.get("data", []), list):
        raise ResponseFormatError(
            "Semantic Scholar search answer has no 'data' list (got "
            f"{sorted(data) if isinstance(data, Mapping) else type(data).__name__})",
            service=SERVICE,
            body=response.text,
        )
    skipped: list[str] = []
    papers = []
    for item in data.get("data", []):
        if not isinstance(item, Mapping):
            skipped.append(f"Semantic Scholar result is not an object: {item!r:.80}")
            continue
        record = paper_from_json(
            item, fetched_at=response.fetched_at, from_cache=response.from_cache, skipped=skipped
        )
        if record is not None:
            papers.append(record)
    return dedupe_papers(papers), _int(data.get("total")), skipped


def parse_paper(response: HttpResponse) -> PaperRecord:
    """The paper of a ``/paper/{id}`` body; raises :class:`ResponseFormatError` if it is not usable."""
    data = _load_json(response)
    if not isinstance(data, Mapping):
        raise ResponseFormatError(
            "Semantic Scholar paper answer is not a JSON object", service=SERVICE, body=response.text
        )
    skipped: list[str] = []
    record = paper_from_json(
        data, fetched_at=response.fetched_at, from_cache=response.from_cache, skipped=skipped
    )
    if record is None:
        raise ResponseFormatError(
            f"Semantic Scholar paper answer cannot be used: {'; '.join(skipped)}",
            service=SERVICE,
            body=response.text,
        )
    return record


class ScholarClient:
    """Semantic Scholar search and lookup. ``api_key`` defaults to ``S2_API_KEY`` from the environment;
    ``transport``, ``cache``, ``limiter`` and ``sleep`` are injectable for tests (see ``HttpFetcher``)."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        use_env_key: bool = True,
        cache: ResponseCache | None = None,
        use_cache: bool = True,
        limiter: RateLimiter | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep: Any = None,
        max_retries: int | None = None,
    ) -> None:
        key = api_key or (config.s2_api_key() if use_env_key else None)
        self.has_key = key is not None
        interval = config.S2_MIN_INTERVAL_WITH_KEY_S if key else config.S2_MIN_INTERVAL_NO_KEY_S
        extra: dict[str, Any] = {}
        if sleep is not None:
            extra["sleep"] = sleep
        if max_retries is not None:
            extra["max_retries"] = max_retries
        self.http = HttpFetcher(
            SERVICE,
            min_interval_s=interval,
            headers={"x-api-key": key} if key else None,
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
        year_from: int | None = None,
        venue: str | None = None,
        limit: int = config.TOOL_DEFAULT_LIMIT,
        offset: int = 0,
    ) -> SearchResult:
        """Relevance search. ``venue`` is passed as given (S2 matches names or ISO4 abbreviations)."""
        sent = clean_query(query)
        params: dict[str, Any] = {
            "query": sent,
            "fields": search_fields(),
            "limit": max(1, min(limit, MAX_LIMIT)),
        }
        if offset:
            params["offset"] = offset
        if year_from is not None:
            params["year"] = f"{year_from}-"
        if venue and venue.strip():
            params["venue"] = venue.strip()
        url = f"{config.S2_API_URL}/paper/search"
        response, (papers, total, skipped) = self.http.parsed(url, params, parse_search)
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
        """One paper by S2 id, ``ARXIV:``, ``DOI:`` or ``CorpusId:`` id. Raises :class:`PaperNotFound`."""
        path_id = s2_path_id(paper_id)
        if not path_id:
            raise PaperNotFound("empty paper id", service=SERVICE)
        url = f"{config.S2_API_URL}/paper/{path_id}"
        _, record = self.http.parsed(url, {"fields": search_fields()}, parse_paper)
        return record
