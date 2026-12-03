"""Shared parts of the literature tools (SPEC §7): paper records, the candidate store, deduplication and
the HTTP layer (rate limit, retries, disk cache) used by ``scholar.py`` and ``arxiv.py``.

- :class:`PaperRecord` is one paper as a service returned it, normalised. Unknown fields are ``None``
  (never ``0``, ``""`` or "N/A"). It becomes a :class:`~papertrail.schemas.Source` only when it is
  selected (:meth:`PaperRecord.to_source`), because the source key (S01 ...) is given at selection.
- :class:`CandidateStore` keeps every paper the tools returned in one session, merged across services
  and queries. A paper is the same as one already stored when the arXiv ids match, the DOIs match, any
  of their ids match, or the normalised titles match and neither the years (more than one apart) nor
  the first authors' surnames contradict it (DECISIONS D-037). Any id a paper was ever shown under keeps
  resolving to it.
- :class:`HttpFetcher` sends GET requests for one service: at least ``min_interval_s`` between two
  requests, HTTP 429 / 5xx / timeouts / connection errors retried at most ``max_retries`` times (waiting
  for ``Retry-After`` when the server sends it, otherwise the backoff schedule), and successful responses
  cached on disk for ``config.LITERATURE_CACHE_TTL_S`` (keyed by URL and parameters). Headers, and so any
  API key, are never part of the cache key or of a cache entry.
"""

from __future__ import annotations

import json
import re
import sys
import threading
import time
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from papertrail import config
from papertrail.schemas import (
    NonNegativeInt,
    OptionalText,
    Source,
    Text,
    UtcDatetime,
    Year,
    utc_now,
)
from papertrail.store import atomic_write_bytes, input_hash

ServiceName = Literal["semantic_scholar", "arxiv"]
SERVICE_LABELS: dict[str, str] = {"semantic_scholar": "Semantic Scholar", "arxiv": "arXiv"}

#: Bump when the layout of cache entries changes; old entries then simply stop matching.
CACHE_FORMAT = 1


# =========================================================================== errors
class LiteratureError(RuntimeError):
    """A literature service could not give an answer we can use."""

    def __init__(self, message: str, *, service: str, status: int | None = None) -> None:
        super().__init__(message)
        self.service = service
        self.status = status


class SourceUnavailable(LiteratureError):
    """The service kept answering 429 / 5xx or could not be reached, also after the retries."""

    def __init__(
        self,
        message: str,
        *,
        service: str,
        status: int | None = None,
        attempts: int = 0,
        retry_after_s: float | None = None,
    ) -> None:
        super().__init__(message, service=service, status=status)
        self.attempts = attempts
        self.retry_after_s = retry_after_s


class PaperNotFound(LiteratureError):
    """The service does not know the requested paper (HTTP 404, or an empty id lookup)."""


class LiteratureRequestError(LiteratureError):
    """The service rejected the request itself (HTTP 4xx other than 404 and 429, or an API error entry)."""


class ResponseFormatError(LiteratureError):
    """The response body is not the JSON or XML the service documents; the raw body is kept on the error."""

    def __init__(self, message: str, *, service: str, body: str = "") -> None:
        super().__init__(message, service=service)
        self.body = body


# =========================================================================== text and ids
_WS_RE = re.compile(r"\s+")


def squash(text: str | None) -> str | None:
    """Collapse every run of whitespace (line breaks included) into one space; ``None``/blank -> ``None``."""
    if text is None:
        return None
    cleaned = _WS_RE.sub(" ", text).strip()
    return cleaned or None


def ascii_header(value: str) -> str:
    """HTTP header values must be ASCII (httpx encodes them as ASCII and raises otherwise). Characters
    outside ASCII are dropped, e.g. from a contact name in PAPERTRAIL_CONTACT; the rest is kept."""
    return _WS_RE.sub(" ", value.encode("ascii", "ignore").decode("ascii")).strip()


def _fold(text: str) -> str:
    """Lower case without accents: "Ünïcode" -> "unicode"."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()


def normalize_title(title: str) -> str:
    """Title form used for deduplication: no accents, lower case, punctuation as spaces, single spaces."""
    return " ".join(re.sub(r"[^0-9a-z]+", " ", _fold(title)).split())


_ARXIV_NEW_RE = re.compile(r"\d{4}\.\d{4,5}")
_ARXIV_OLD_RE = re.compile(r"[a-z][a-z\-]*(?:\.[A-Z]{2})?/\d{7}")
_ARXIV_VERSION_RE = re.compile(r"v\d+$")
_S2_PAPER_ID_RE = re.compile(r"[0-9a-f]{40}")


def strip_arxiv_version(arxiv_id: str) -> str:
    """``2001.03099v2`` -> ``2001.03099``; old-style ids such as ``hep-th/9901001v1`` likewise."""
    return _ARXIV_VERSION_RE.sub("", arxiv_id.strip())


def is_arxiv_id(text: str) -> bool:
    """True for a bare arXiv id, new style (``2001.03099``) or old style (``hep-th/9901001``), any version."""
    base = strip_arxiv_version(text)
    return bool(_ARXIV_NEW_RE.fullmatch(base) or _ARXIV_OLD_RE.fullmatch(base))


def canonical_id(paper_id: str) -> str:
    """One spelling per paper id, so that lookups match however the id was written.

    ``ARXIV:<id>`` (version removed; a bare arXiv id or an arxiv.org/abs URL also gives this form),
    ``DOI:<doi in lower case>`` (a bare ``10.xxxx/...`` DOI or a doi.org URL as well), ``CORPUSID:<n>``,
    a Semantic Scholar paper id in lower case. Anything else is returned stripped.
    """
    raw = paper_id.strip()
    prefix, sep, rest = raw.partition(":")
    upper = prefix.upper()
    if sep and upper == "ARXIV":
        return f"ARXIV:{strip_arxiv_version(rest)}"
    if sep and upper == "DOI":
        return f"DOI:{rest.strip().lower()}"
    if sep and upper == "CORPUSID":
        return f"CORPUSID:{rest.strip()}"
    for marker in ("arxiv.org/abs/", "arxiv.org/pdf/"):
        if marker in raw:
            tail = raw.split(marker, 1)[1].split("?", 1)[0].removesuffix(".pdf")
            return f"ARXIV:{strip_arxiv_version(tail)}"
    if "doi.org/" in raw:
        return f"DOI:{raw.split('doi.org/', 1)[1].strip().lower()}"
    if raw.startswith("10.") and "/" in raw:
        return f"DOI:{raw.lower()}"
    if is_arxiv_id(raw):
        return f"ARXIV:{strip_arxiv_version(raw)}"
    if _S2_PAPER_ID_RE.fullmatch(raw.lower()):
        return raw.lower()
    return raw


# =========================================================================== paper records
class PaperRecord(BaseModel):
    """One paper as a literature service returned it, normalised (unknown fields are ``None``).

    ``paper_id`` is the id shown to the model: the Semantic Scholar paper id, or ``ARXIV:<id>`` for an
    arXiv result. ``aliases`` are other ids under which the same paper was returned (other S2 paper ids,
    ``ARXIV:`` / ``DOI:`` forms) after deduplication. ``access_mode`` says whether the data came from a
    live request or from the disk cache; ``retrieved_at`` is when the service sent it.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    paper_id: Text
    source_db: ServiceName
    external_id: Text
    doi: OptionalText = None
    arxiv_id: OptionalText = None
    title: Text
    authors: tuple[Text, ...] = ()
    year: Year | None = None
    venue: OptionalText = None
    url: Text
    pdf_url: OptionalText = None
    abstract: OptionalText = None
    tldr: OptionalText = None
    citation_count: NonNegativeInt | None = None
    access_mode: Literal["live", "cache"]
    retrieved_at: UtcDatetime
    aliases: tuple[str, ...] = ()

    @property
    def read_level(self) -> Literal["metadata", "abstract"]:
        """``abstract`` when we hold an abstract, else ``metadata`` (SPEC §7)."""
        return "abstract" if self.abstract else "metadata"

    def ids(self) -> set[str]:
        """Every canonical id this paper is known under (see :func:`canonical_id`)."""
        found = {canonical_id(self.paper_id), *(canonical_id(alias) for alias in self.aliases)}
        if self.arxiv_id:
            found.add(f"ARXIV:{strip_arxiv_version(self.arxiv_id)}")
        if self.doi:
            found.add(f"DOI:{self.doi.lower()}")
        if self.source_db == "semantic_scholar":
            found.add(canonical_id(self.external_id))
        return found

    def to_source(self, key: str, *, selected_reason: str | None = None) -> Source:
        """The archive record of this paper once it is selected as source ``key`` (S01, S02 ...)."""
        return Source(
            key=key,
            source_db=self.source_db,
            external_id=self.external_id,
            doi=self.doi,
            arxiv_id=self.arxiv_id,
            title=self.title,
            authors=list(self.authors),
            year=self.year,
            venue=self.venue,
            url=self.url,
            pdf_url=self.pdf_url,
            abstract=self.abstract,
            tldr=self.tldr,
            citation_count=self.citation_count,
            read_level=self.read_level,
            access_mode=self.access_mode,
            retrieved_at=self.retrieved_at,
            selected_reason=selected_reason,
        )


def build_record(data: Mapping[str, Any], skipped: list[str], what: str) -> PaperRecord | None:
    """Validate a normalised paper; an entry that cannot be a record (e.g. no title) is skipped and the
    reason appended to ``skipped`` instead of failing the whole response."""
    try:
        return PaperRecord.model_validate(dict(data))
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors())
        skipped.append(f"{what}: {problems}")
        return None


@dataclass(frozen=True)
class SearchResult:
    """One search as sent and answered. ``total`` is the number of matches the service reported."""

    service: ServiceName
    query: str  # as the caller gave it
    sent_query: str  # what was sent (hyphens replaced, arXiv query syntax ...)
    params: dict[str, Any]
    papers: list[PaperRecord]
    total: int | None
    from_cache: bool
    elapsed_s: float
    skipped: list[str] = field(default_factory=list)


# =========================================================================== deduplication
def _first_surname(record: PaperRecord) -> str | None:
    if not record.authors:
        return None
    parts = normalize_title(record.authors[0]).split()
    return parts[-1] if parts else None


def same_paper(a: PaperRecord, b: PaperRecord) -> bool:
    """True when ``a`` and ``b`` describe the same paper (D-037): a shared arXiv id, DOI or other id, or
    the same normalised title with no contradiction from the years (more than one year apart) or the
    first authors' surnames. Generic titles ("Bitcoin price prediction using machine learning") are used
    by different papers, so a title match alone is not enough when the authors disagree."""
    if a.ids() & b.ids():
        return True
    if normalize_title(a.title) != normalize_title(b.title):
        return False
    if a.year is not None and b.year is not None and abs(a.year - b.year) > 1:
        return False
    surname_a, surname_b = _first_surname(a), _first_surname(b)
    return surname_a is None or surname_b is None or surname_a == surname_b


def _publication_rank(record: PaperRecord) -> int:
    """Which record's bibliographic data wins a merge: a Semantic Scholar record with a venue other than
    arXiv (the published version) over any other S2 record over an arXiv record."""
    if record.source_db != "semantic_scholar":
        return 0
    venue = (record.venue or "").strip().lower()
    return 2 if venue and venue not in {"arxiv", "arxiv.org"} else 1


def merge_records(existing: PaperRecord, new: PaperRecord) -> PaperRecord:
    """One record for two descriptions of the same paper.

    The primary record (higher :func:`_publication_rank`; on a tie the one seen first) keeps its id,
    service and every field it has; fields it lacks (``None``, or no authors) are filled from the other.
    Every id of both stays reachable through ``aliases``.
    """
    primary, other = (
        (new, existing) if _publication_rank(new) > _publication_rank(existing) else (existing, new)
    )
    filled: dict[str, Any] = {}
    for name in ("doi", "arxiv_id", "year", "venue", "pdf_url", "abstract", "tldr", "citation_count"):
        if getattr(primary, name) is None and getattr(other, name) is not None:
            filled[name] = getattr(other, name)
    if not primary.authors and other.authors:
        filled["authors"] = other.authors
    aliases = [primary.paper_id, *primary.aliases, other.paper_id, *other.aliases]
    if other.source_db == "semantic_scholar":
        aliases.append(other.external_id)
    unique = tuple(dict.fromkeys(a for a in aliases if a and a != primary.paper_id))
    return primary.model_copy(update={**filled, "aliases": unique})


class CandidateStore:
    """Every paper the literature tools returned in one session, deduplicated (thread-safe).

    ``add`` merges new records into the store and returns, for each input, the stored record it became
    part of; ``get`` resolves any id a paper was ever shown under (any spelling accepted by
    :func:`canonical_id`). Step 05's scout keeps its candidates here and maps selected ids to sources.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._records: dict[int, PaperRecord] = {}  # slot -> record, in first-seen order
        self._index: dict[str, int] = {}  # canonical id -> slot
        self._next_slot = 0

    def __len__(self) -> int:
        with self._lock:
            return len(self._records)

    def __contains__(self, paper_id: object) -> bool:
        return isinstance(paper_id, str) and self.get(paper_id) is not None

    def records(self) -> list[PaperRecord]:
        """All stored papers, in the order they were first seen."""
        with self._lock:
            return list(self._records.values())

    def get(self, paper_id: str) -> PaperRecord | None:
        with self._lock:
            slot = self._index.get(canonical_id(paper_id))
            return None if slot is None else self._records[slot]

    def add(self, papers: Iterable[PaperRecord]) -> list[PaperRecord]:
        papers = list(papers)
        with self._lock:
            for paper in papers:
                self._add_one(paper)
            # Resolve through the index only now: a later paper of the batch may have merged the slot an
            # earlier one landed in into another slot.
            return [self._records[self._index[canonical_id(paper.paper_id)]] for paper in papers]

    def _add_one(self, paper: PaperRecord) -> int:
        matches = sorted(slot for slot, record in self._records.items() if same_paper(record, paper))
        if not matches:
            slot = self._next_slot
            self._next_slot += 1
            self._records[slot] = paper
        else:
            slot = matches[0]
            merged = self._records[slot]
            for other in matches[1:]:  # the new paper links papers stored separately so far
                merged = merge_records(merged, self._records.pop(other))
            self._records[slot] = merge_records(merged, paper)
        for key in self._records[slot].ids():
            self._index[key] = slot
        for key, value in list(self._index.items()):  # ids of merged-away slots now point here
            if value not in self._records:
                self._index[key] = slot
        return slot


def dedupe_papers(papers: Iterable[PaperRecord]) -> list[PaperRecord]:
    """The papers with duplicates merged (same rules as :class:`CandidateStore`), first-seen order."""
    store = CandidateStore()
    store.add(papers)
    return store.records()


# =========================================================================== HTTP layer
class RateLimiter:
    """Keeps at least ``min_interval_s`` seconds between the starts of two requests (thread-safe)."""

    def __init__(
        self,
        min_interval_s: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.min_interval_s = min_interval_s
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._last: float | None = None

    def wait(self) -> float:
        """Block until the next request may start; returns the seconds waited."""
        with self._lock:
            waited = 0.0
            if self._last is not None:
                waited = max(0.0, self.min_interval_s - (self._clock() - self._last))
                if waited:
                    self._sleep(waited)
            self._last = self._clock()
            return waited


_SHARED_LIMITERS: dict[tuple[str, float], RateLimiter] = {}
_SHARED_LOCK = threading.Lock()


def shared_rate_limiter(service: str, min_interval_s: float) -> RateLimiter:
    """One limiter per service and interval for the whole process, so separate clients share the pause."""
    with _SHARED_LOCK:
        key = (service, min_interval_s)
        if key not in _SHARED_LIMITERS:
            _SHARED_LIMITERS[key] = RateLimiter(min_interval_s)
        return _SHARED_LIMITERS[key]


@dataclass(frozen=True)
class CachedBody:
    status: int
    text: str
    fetched_at: datetime


class ResponseCache:
    """Successful responses on disk, one JSON file per (URL, parameters); entries expire after ``ttl_s``.

    A file that cannot be read or has the wrong layout is ignored with a warning (the request is then
    sent again); it is never used as an answer.
    """

    def __init__(
        self,
        root: Path,
        *,
        ttl_s: float = config.LITERATURE_CACHE_TTL_S,
        now: Callable[[], datetime] = utc_now,
        warn: Callable[[str], None] | None = None,
    ) -> None:
        self.root = Path(root)
        self.ttl_s = ttl_s
        self._now = now
        self._warn = warn or (lambda message: print(message, file=sys.stderr))

    @staticmethod
    def key(url: str, params: Mapping[str, Any]) -> str:
        return input_hash(cache_format=CACHE_FORMAT, url=url, params=dict(params))

    def path(self, url: str, params: Mapping[str, Any]) -> Path:
        key = self.key(url, params)
        return self.root / key[:2] / f"{key}.json"

    def get(self, url: str, params: Mapping[str, Any]) -> CachedBody | None:
        path = self.path(url, params)
        if not path.is_file():
            return None
        try:
            entry = json.loads(path.read_bytes().decode("utf-8-sig"))
            if entry.get("format") != CACHE_FORMAT or entry.get("url") != url:
                raise ValueError("unexpected layout")
            fetched_at = datetime.fromisoformat(entry["fetched_at"]).astimezone(UTC)
            cached = CachedBody(status=int(entry["status"]), text=str(entry["body"]), fetched_at=fetched_at)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self._warn(f"warning: ignoring unreadable literature cache entry {path} ({exc}); asking again")
            return None
        if (self._now() - cached.fetched_at).total_seconds() > self.ttl_s:
            return None
        return cached

    def delete(self, url: str, params: Mapping[str, Any]) -> None:
        """Remove the entry, e.g. a body that turned out to be unreadable (it must not be served again)."""
        self.path(url, params).unlink(missing_ok=True)

    def put(self, url: str, params: Mapping[str, Any], status: int, text: str, fetched_at: datetime) -> Path:
        entry = {
            "format": CACHE_FORMAT,
            "url": url,
            "params": dict(params),
            "status": status,
            "fetched_at": fetched_at.astimezone(UTC).isoformat(),
            "body": text,
        }
        path = self.path(url, params)
        atomic_write_bytes(path, (json.dumps(entry, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
        return path


@dataclass(frozen=True)
class HttpResponse:
    """A successful (HTTP 200) answer. ``attempts`` counts the requests sent (0 for a cache hit)."""

    status: int
    text: str
    url: str
    params: dict[str, Any]
    from_cache: bool
    fetched_at: datetime
    elapsed_s: float
    attempts: int


def retry_after_seconds(value: str | None, *, now: datetime | None = None) -> float | None:
    """Seconds to wait from a ``Retry-After`` header (delay in seconds or an HTTP date); None if absent
    or unreadable."""
    if not value or not value.strip():
        return None
    text = value.strip()
    try:
        return max(0.0, float(text))
    except ValueError:
        pass
    try:
        moment = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return max(0.0, (moment - (now or utc_now())).total_seconds())


def _excerpt(text: str, limit: int = 300) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 3] + "..."


class HttpFetcher:
    """GET requests to one literature service: rate limit, retries with backoff, disk cache.

    ``transport`` replaces the network (tests pass ``httpx.MockTransport``); ``sleep`` and ``limiter``
    are injectable so that tests never wait. Only HTTP 200 responses are cached.
    """

    def __init__(
        self,
        service: ServiceName,
        *,
        min_interval_s: float,
        headers: Mapping[str, str] | None = None,
        cache: ResponseCache | None = None,
        limiter: RateLimiter | None = None,
        transport: httpx.BaseTransport | None = None,
        max_retries: int = config.LITERATURE_MAX_RETRIES,
        backoff_s: tuple[float, ...] = config.LITERATURE_BACKOFF_S,
        max_retry_after_s: float = config.LITERATURE_MAX_RETRY_AFTER_S,
        timeout_s: float = config.LITERATURE_TIMEOUT_S,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.service = service
        self.label = SERVICE_LABELS[service]
        self.cache = cache
        self.limiter = limiter or shared_rate_limiter(service, min_interval_s)
        self.max_retries = max_retries
        self.backoff_s = backoff_s
        self.max_retry_after_s = max_retry_after_s
        self._sleep = sleep
        base_headers = {"User-Agent": ascii_header(config.user_agent())}
        base_headers.update(headers or {})
        self._client = httpx.Client(
            headers=base_headers, timeout=timeout_s, follow_redirects=True, transport=transport
        )

    def close(self) -> None:
        self._client.close()

    def forget(self, url: str, params: Mapping[str, Any]) -> None:
        """Drop a cached response the caller could not use, so the next call asks the service again."""
        if self.cache is not None:
            self.cache.delete(url, dict(params))

    def parsed(self, url: str, params: Mapping[str, Any], parse: Callable[[HttpResponse], Any]) -> Any:
        """``parse(self.get(url, params))``; when parsing fails the cache entry is dropped and the error
        raised, so an unreadable or error answer is never served from the cache."""
        response = self.get(url, params)
        try:
            return response, parse(response)
        except LiteratureError:
            self.forget(url, params)
            raise

    def _backoff(self, attempt: int) -> float:
        return self.backoff_s[min(attempt, len(self.backoff_s) - 1)] if self.backoff_s else 0.0

    def get(self, url: str, params: Mapping[str, Any], *, use_cache: bool = True) -> HttpResponse:
        """The body of a successful GET. Raises :class:`SourceUnavailable` (429/5xx/network after the
        retries, or a Retry-After beyond the maximum), :class:`PaperNotFound` (404) or
        :class:`LiteratureRequestError` (other 4xx)."""
        params = dict(params)
        started = time.monotonic()
        if use_cache and self.cache is not None:
            cached = self.cache.get(url, params)
            if cached is not None:
                return HttpResponse(
                    status=cached.status,
                    text=cached.text,
                    url=url,
                    params=params,
                    from_cache=True,
                    fetched_at=cached.fetched_at,
                    elapsed_s=time.monotonic() - started,
                    attempts=0,
                )
        last_problem = "no request sent"
        last_status: int | None = None
        attempt = 0
        while True:
            self.limiter.wait()
            try:
                response = self._client.get(url, params=params)
            except httpx.TransportError as exc:  # timeouts, connection and protocol errors
                last_problem, last_status = f"{type(exc).__name__}: {exc}", None
                delay = self._backoff(attempt)
            else:
                status = response.status_code
                if status == 200:
                    fetched_at = utc_now()
                    text = response.text
                    if self.cache is not None:
                        self.cache.put(url, params, status, text, fetched_at)
                    return HttpResponse(
                        status=status,
                        text=text,
                        url=url,
                        params=params,
                        from_cache=False,
                        fetched_at=fetched_at,
                        elapsed_s=time.monotonic() - started,
                        attempts=attempt + 1,
                    )
                if status == 404:
                    raise PaperNotFound(
                        f"{self.label}: not found (HTTP 404) for {url}: {_excerpt(response.text)}",
                        service=self.service,
                        status=status,
                    )
                if status != 429 and status < 500:
                    raise LiteratureRequestError(
                        f"{self.label} rejected the request (HTTP {status}) for {url} with {params}: "
                        f"{_excerpt(response.text)}",
                        service=self.service,
                        status=status,
                    )
                last_status = status
                last_problem = f"HTTP {status}: {_excerpt(response.text, 200)}"
                wait = retry_after_seconds(response.headers.get("retry-after"))
                if wait is not None and wait > self.max_retry_after_s:
                    raise SourceUnavailable(
                        f"{self.label} asked us to wait {wait:.0f} s (Retry-After) after HTTP {status}; "
                        f"that is longer than the {self.max_retry_after_s:.0f} s we wait, so the request "
                        "was not retried",
                        service=self.service,
                        status=status,
                        attempts=attempt + 1,
                        retry_after_s=wait,
                    )
                delay = wait if wait is not None else self._backoff(attempt)
            if attempt >= self.max_retries:
                raise SourceUnavailable(
                    f"{self.label} is unavailable: {last_problem} (gave up after {attempt + 1} attempts "
                    f"with {self.max_retries} retries)",
                    service=self.service,
                    status=last_status,
                    attempts=attempt + 1,
                )
            attempt += 1
            self._sleep(delay)


def default_cache(service: ServiceName) -> ResponseCache:
    """The project's disk cache for ``service`` (``cache/literature/<service>/``, follows PAPERTRAIL_HOME)."""
    return ResponseCache(config.literature_cache_dir() / service)
