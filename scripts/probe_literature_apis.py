"""Probe the real Semantic Scholar and arXiv APIs (build step 04, part A).

Sends a few real requests to each service, prints the status code and the first title of each, saves
every raw response body to ``tests/fixtures/raw/`` and checks the interface facts of SPEC section 7
against what came back. Each body is saved exactly as received (``<name>.json`` / ``<name>.xml``; a
non-200 answer gets the status in its name, e.g. ``s2_search.status429.json``, so it never replaces a
good capture) next to ``<name>.meta.json``: URL, parameters, status, a few response headers, the status
of every attempt and the timing. Neither the API key nor the User-Agent (which may hold the user's
contact address) is ever saved or printed.

The script is deliberately independent of ``papertrail.tools``: it checks the services, not our clients.
It honours the same rate limits (Semantic Scholar 3 s between requests without a key, 1.1 s with one;
arXiv 3 s) and retries HTTP 429 and 5xx at most 4 times, waiting for Retry-After when the server sends it.

Run: ``uv run python scripts/probe_literature_apis.py``. No model calls, no cost; about a minute.
"""

from __future__ import annotations

import json
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from papertrail import config

RAW_DIR = config.REPO_ROOT / "tests" / "fixtures" / "raw"
S2 = config.S2_API_URL
ARXIV = config.ARXIV_API_URL
NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "opensearch": "http://a9.com/-/spec/opensearch/1.1/",
    "arxiv": "http://arxiv.org/schemas/atom",
}
# Fields our Semantic Scholar client requests; "tldr" is the one SPEC section 7 marks as unverified, so
# the probe asks for it separately.
S2_FIELDS = ",".join(config.S2_FIELDS)
MAIN_QUERY = "bitcoin price prediction machine learning"
HYPHEN_QUERY = "bitcoin price-prediction machine-learning"
KEPT_HEADERS = (
    "content-type",
    "retry-after",
    "x-ratelimit-limit",
    "x-ratelimit-remaining",
    "x-amzn-requestid",
)


@dataclass
class Result:
    name: str
    url: str
    params: dict[str, Any]
    status: int | None = None
    body: bytes = b""
    headers: dict[str, str] = field(default_factory=dict)
    attempts: list[dict[str, Any]] = field(default_factory=list)
    elapsed_s: float = 0.0
    final_url: str | None = None
    redirects: int = 0
    error: str | None = None

    def json(self) -> Any:
        return json.loads(self.body.decode("utf-8"))


class Prober:
    """GET with a per-service pause, retries on 429/5xx (Retry-After honoured) and raw-response saving."""

    def __init__(self, client: httpx.Client, *, min_interval_s: float, headers: dict[str, str]) -> None:
        self.client = client
        self.min_interval_s = min_interval_s
        self.headers = headers
        self._last: float | None = None

    def _pause(self) -> None:
        if self._last is not None:
            wait = self.min_interval_s - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)

    def get(self, name: str, url: str, params: dict[str, Any]) -> Result:
        result = Result(name=name, url=url, params=params)
        started = time.monotonic()
        for attempt in range(config.LITERATURE_MAX_RETRIES + 1):
            self._pause()
            self._last = time.monotonic()
            try:
                response = self.client.get(url, params=params, headers=self.headers)
            except httpx.HTTPError as exc:
                result.attempts.append({"attempt": attempt + 1, "error": f"{type(exc).__name__}: {exc}"})
                result.error = f"{type(exc).__name__}: {exc}"
                delay = config.LITERATURE_BACKOFF_S[min(attempt, len(config.LITERATURE_BACKOFF_S) - 1)]
                if attempt < config.LITERATURE_MAX_RETRIES:
                    time.sleep(delay)
                    continue
                break
            result.error = None
            result.status = response.status_code
            result.body = response.content
            result.headers = {k: v for k, v in response.headers.items() if k.lower() in KEPT_HEADERS}
            result.final_url = str(response.url.copy_with(query=None))
            result.redirects = len(response.history)
            retry_after = response.headers.get("retry-after")
            result.attempts.append(
                {"attempt": attempt + 1, "status": response.status_code, "retry_after": retry_after}
            )
            if response.status_code == 429 or response.status_code >= 500:
                if attempt < config.LITERATURE_MAX_RETRIES:
                    delay = _retry_delay(retry_after, attempt)
                    print(f"    [{name}] HTTP {response.status_code}; retrying in {delay:.1f} s", flush=True)
                    time.sleep(delay)
                    continue
            break
        result.elapsed_s = round(time.monotonic() - started, 2)
        _save(result)
        return result


def _retry_delay(retry_after: str | None, attempt: int) -> float:
    backoff = config.LITERATURE_BACKOFF_S[min(attempt, len(config.LITERATURE_BACKOFF_S) - 1)]
    if not retry_after:
        return backoff
    try:
        seconds = float(retry_after)
    except ValueError:
        try:
            seconds = (parsedate_to_datetime(retry_after) - datetime.now(UTC)).total_seconds()
        except (TypeError, ValueError):
            return backoff
    return max(0.0, min(seconds, config.LITERATURE_MAX_RETRY_AFTER_S))


def _save(result: Result) -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    extension = "xml" if result.url.startswith(ARXIV) else "json"
    stem = result.name if result.status == 200 else f"{result.name}.status{result.status or 'none'}"
    if result.body:
        (RAW_DIR / f"{stem}.{extension}").write_bytes(result.body)
    meta = {
        "name": result.name,
        "request": {"method": "GET", "url": result.url, "params": result.params},
        "status": result.status,
        "final_url": result.final_url,
        "redirects": result.redirects,
        "response_headers": result.headers,
        "attempts": result.attempts,
        "elapsed_s": result.elapsed_s,
        "error": result.error,
        "body_file": f"{stem}.{extension}" if result.body else None,
        "body_bytes": len(result.body),
        "fetched_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "note": "Saved by scripts/probe_literature_apis.py. No API key or User-Agent is recorded.",
    }
    (RAW_DIR / f"{stem}.meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


# --------------------------------------------------------------------------- reading the answers
def s2_papers(result: Result) -> list[dict[str, Any]]:
    if result.status != 200:
        return []
    data = result.json()
    return data.get("data") or [] if isinstance(data, dict) else []


def atom_entries(result: Result) -> tuple[ET.Element | None, list[ET.Element]]:
    if result.status != 200 or not result.body:
        return None, []
    root = ET.fromstring(result.body)
    return root, root.findall("atom:entry", NS)


def entry_text(entry: ET.Element, tag: str) -> str:
    node = entry.find(tag, NS)
    return " ".join((node.text or "").split()) if node is not None else ""


def arxiv_id(entry: ET.Element) -> str:
    raw = entry_text(entry, "atom:id").rsplit("/abs/", 1)[-1]
    base, _, version = raw.rpartition("v")
    return base if base and version.isdigit() else raw


def first_title(result: Result) -> str:
    try:
        if result.url.startswith(ARXIV):
            _, entries = atom_entries(result)
            return entry_text(entries[0], "atom:title") if entries else "(no entries)"
        data = result.json() if result.status == 200 else None
        if isinstance(data, dict) and "data" in data:
            return data["data"][0]["title"] if data["data"] else "(no papers)"
        if isinstance(data, dict) and "title" in data:
            return data["title"]
    except (ValueError, ET.ParseError, KeyError, IndexError) as exc:
        return f"(could not read the body: {type(exc).__name__})"
    return "(no title: request failed)" if result.status != 200 else "(no title)"


def report(result: Result) -> None:
    statuses = ", ".join(str(a.get("status", a.get("error"))) for a in result.attempts)
    where = f" -> {result.final_url} after {result.redirects} redirect(s)" if result.redirects else ""
    print(
        f"[{result.name}] HTTP {result.status} in {result.elapsed_s} s (attempts: {statuses}){where}\n"
        f"    first title: {first_title(result)}",
        flush=True,
    )


# --------------------------------------------------------------------------- the probe
def probe_semantic_scholar(client: httpx.Client, facts: list[tuple[str, str, str]]) -> dict[str, Result]:
    key = config.s2_api_key()
    headers = {"User-Agent": agent()}
    if key:
        headers["x-api-key"] = key
    interval = config.S2_MIN_INTERVAL_WITH_KEY_S if key else config.S2_MIN_INTERVAL_NO_KEY_S
    print(f"\n== Semantic Scholar (key: {'set' if key else 'not set'}; {interval} s between requests)")
    prober = Prober(client, min_interval_s=interval, headers=headers)
    results: dict[str, Result] = {}

    def fact(what: str, verdict: str, evidence: str) -> None:
        facts.append((f"S2: {what}", verdict, evidence))

    search = f"{S2}/paper/search"
    base = {"query": MAIN_QUERY, "year": "2018-", "limit": 5}
    r = prober.get("s2_search_tldr", search, {**base, "fields": S2_FIELDS + ",tldr"})
    report(r)
    results["search_tldr"] = r
    if r.status == 400:
        fact("tldr can be requested in /paper/search", "DIFFERS", f"HTTP 400: {r.body[:200]!r}")
        r = prober.get("s2_search", search, {**base, "fields": S2_FIELDS})
        report(r)
        results["search"] = r
    elif r.status == 200:
        papers = s2_papers(r)
        with_tldr = sum(1 for p in papers if isinstance(p.get("tldr"), dict) and p["tldr"].get("text"))
        fact(
            "tldr can be requested in /paper/search",
            "OK (was unverified)",
            f"HTTP 200; 'tldr' key in {sum('tldr' in p for p in papers)}/{len(papers)} papers, "
            f"with text in {with_tldr}",
        )
        results["search"] = r
    else:
        fact("tldr can be requested in /paper/search", "NOT CHECKED", f"HTTP {r.status}")
        results["search"] = r

    main = results["search"]
    if main.status == 200:
        data = main.json()
        keys = sorted(data) if isinstance(data, dict) else []
        has_all = {"total", "offset", "data"} <= set(keys)
        fact(
            "search returns total / offset / next / data",
            "OK" if has_all else "DIFFERS",
            f"top-level keys {keys} ('next' appears only when more results exist)",
        )
        papers = s2_papers(main)
        years = [p.get("year") for p in papers]
        fact(
            "year=2018- filters by year",
            "OK" if all(y is None or y >= 2018 for y in years) else "DIFFERS",
            f"years {years}",
        )
        returned = sorted({k for p in papers for k in p})
        fact("fields is a comma-separated list", "OK", f"fields returned: {returned}")
        no_abstract = sum(1 for p in papers if not p.get("abstract"))
        fact("abstracts present", "INFO", f"{no_abstract}/{len(papers)} papers without an abstract")
        venues = [(p.get("venue"), (p.get("publicationVenue") or {}).get("name")) for p in papers]
        fact("venue / publicationVenue look like", "INFO", f"(venue, publicationVenue.name): {venues}")
    else:
        fact("search endpoint", "NOT CHECKED", f"HTTP {main.status} after {len(main.attempts)} attempt(s)")

    r = prober.get("s2_search_venue", search, {**base, "venue": "ICAIF", "fields": S2_FIELDS})
    report(r)
    results["venue"] = r
    if r.status == 200:
        data = r.json()
        found = [(p.get("venue"), (p.get("publicationVenue") or {}).get("name")) for p in s2_papers(r)]
        fact("venue=ICAIF (an abbreviation) matches", "INFO", f"total={data.get('total')}; venues {found}")

    r = prober.get(
        "s2_search_icaif_names",
        search,
        {"query": "ICAIF", "fields": "title,year,venue,publicationVenue", "limit": 10},
    )
    report(r)
    results["icaif_names"] = r
    if r.status == 200:
        names = []
        for p in s2_papers(r):
            pv = p.get("publicationVenue") or {}
            names.append((p.get("venue"), pv.get("name"), pv.get("alternate_names")))
        fact("how ICAIF papers name their venue", "INFO", f"(venue, name, alternate_names): {names[:6]}")

    r = prober.get(
        "s2_search_hyphen",
        search,
        {"query": HYPHEN_QUERY, "year": "2018-", "fields": "paperId,title", "limit": 5},
    )
    report(r)
    results["hyphen"] = r
    if r.status == 200 and main.status == 200:
        hyphen_total, plain_total = r.json().get("total"), main.json().get("total")
        verdict = "OK" if hyphen_total == 0 and plain_total else "DIFFERS"
        fact(
            "a hyphenated query returns no results (replace hyphens by spaces)",
            verdict,
            f"total {hyphen_total} for {HYPHEN_QUERY!r} vs {plain_total} for {MAIN_QUERY!r}",
        )

    papers = s2_papers(main)
    if papers:
        paper_id = papers[0]["paperId"]
        r = prober.get("s2_paper", f"{S2}/paper/{paper_id}", {"fields": S2_FIELDS + ",tldr"})
        report(r)
        results["paper"] = r
        if r.status == 200:
            same = r.json().get("paperId") == paper_id
            fact("GET /paper/{paperId}", "OK" if same else "DIFFERS", f"HTTP 200, same paperId: {same}")
        elif r.status == 400:
            fact("tldr can be requested in /paper/{id}", "DIFFERS", f"HTTP 400: {r.body[:200]!r}")
    arxiv_ids = [p["externalIds"]["ArXiv"] for p in papers if (p.get("externalIds") or {}).get("ArXiv")]
    results["_arxiv_ids"] = arxiv_ids  # type: ignore[assignment]
    return results


def probe_arxiv(client: httpx.Client, facts: list[tuple[str, str, str]]) -> dict[str, Result]:
    print(f"\n== arXiv ({config.ARXIV_MIN_INTERVAL_S} s between requests)")
    prober = Prober(client, min_interval_s=config.ARXIV_MIN_INTERVAL_S, headers={"User-Agent": agent()})
    results: dict[str, Result] = {}

    def fact(what: str, verdict: str, evidence: str) -> None:
        facts.append((f"arXiv: {what}", verdict, evidence))

    r = prober.get(
        "arxiv_category",
        ARXIV,
        {"search_query": "all:bitcoin AND cat:q-fin.ST", "start": 0, "max_results": 5},
    )
    report(r)
    results["category"] = r
    fact(
        "https://export.arxiv.org/api/query answers without a redirect",
        "OK" if r.status == 200 and not r.redirects else "DIFFERS",
        f"HTTP {r.status}, {r.redirects} redirect(s), content-type {r.headers.get('content-type')}",
    )
    root, entries = atom_entries(r)
    if root is not None:
        total = root.findtext("opensearch:totalResults", namespaces=NS)
        fact(
            "Atom XML with atom / opensearch / arxiv namespaces",
            "OK" if total is not None and entries else "DIFFERS",
            f"opensearch:totalResults={total}; {len(entries)} entries",
        )
        cats = [sorted(c.get("term") for c in e.findall("atom:category", NS)) for e in entries]
        ok = all("q-fin.ST" in c for c in cats)
        fact("cat:q-fin.ST AND all:bitcoin", "OK" if ok else "DIFFERS", f"categories per entry: {cats}")
        extras = sorted(
            {child.tag.split("}")[1] for e in entries for child in e if "arxiv.org/schemas" in child.tag}
        )
        fact("arxiv-namespace fields seen", "INFO", ", ".join(extras))

    query = "all:bitcoin AND submittedDate:[202301010000 TO 202412312359]"
    r = prober.get("arxiv_date_range", ARXIV, {"search_query": query, "start": 0, "max_results": 5})
    report(r)
    results["date"] = r
    _, entries = atom_entries(r)
    if entries:
        published = [entry_text(e, "atom:published")[:10] for e in entries]
        ok = all("2023-01-01" <= p <= "2024-12-31" for p in published)
        fact(
            "submittedDate:[YYYYMMDDTTTT TO YYYYMMDDTTTT]",
            "OK" if ok else "DIFFERS",
            f"published {published}",
        )

    # The form our client builds for keyword queries: every keyword in the abstract, open-ended date.
    query = "abs:bitcoin AND abs:price AND abs:prediction AND submittedDate:[201801010000 TO 209912312359]"
    r = prober.get("arxiv_keywords", ARXIV, {"search_query": query, "start": 0, "max_results": 5})
    report(r)
    results["keywords"] = r
    root, entries = atom_entries(r)
    if root is not None:
        total = root.findtext("opensearch:totalResults", namespaces=NS)
        published = [entry_text(e, "atom:published")[:10] for e in entries]
        fact(
            "abs: per keyword AND an open-ended date range (TO 209912312359)",
            "OK" if entries else "DIFFERS",
            f"totalResults={total}; published {published}",
        )

    ids = [arxiv_id(e) for e in atom_entries(results["category"])[1]]
    if ids:
        r = prober.get("arxiv_id_list", ARXIV, {"id_list": ids[0], "start": 0, "max_results": 1})
        report(r)
        results["id_list"] = r
        _, entries = atom_entries(r)
        got = arxiv_id(entries[0]) if entries else None
        fact(
            "id_list=<id> returns that paper",
            "OK" if got == ids[0] else "DIFFERS",
            f"asked {ids[0]}, got {got}",
        )
    results["_ids"] = ids  # type: ignore[assignment]
    return results


def probe_s2_arxiv_lookup(
    client: httpx.Client, arxiv_ids: list[str], facts: list[tuple[str, str, str]]
) -> Result | None:
    if not arxiv_ids:
        facts.append(("S2: GET /paper/ARXIV:<id>", "NOT CHECKED", "no arXiv id available"))
        return None
    key = config.s2_api_key()
    headers = {"User-Agent": agent(), **({"x-api-key": key} if key else {})}
    interval = config.S2_MIN_INTERVAL_WITH_KEY_S if key else config.S2_MIN_INTERVAL_NO_KEY_S
    prober = Prober(client, min_interval_s=interval, headers=headers)
    time.sleep(interval)  # the previous S2 request may have been a moment ago
    arxiv = arxiv_ids[0]
    r = prober.get("s2_paper_arxiv", f"{S2}/paper/ARXIV:{arxiv}", {"fields": S2_FIELDS})
    report(r)
    if r.status == 200:
        got = (r.json().get("externalIds") or {}).get("ArXiv")
        fact = ("S2: GET /paper/ARXIV:<id>", "OK" if got == arxiv else "DIFFERS", f"asked {arxiv}, got {got}")
    else:
        fact = ("S2: GET /paper/ARXIV:<id>", "NOT CHECKED", f"HTTP {r.status} for ARXIV:{arxiv}")
    facts.append(fact)
    return r


def agent() -> str:
    """The project's User-Agent with non-ASCII characters dropped (HTTP headers must be ASCII)."""
    return " ".join(config.user_agent().encode("ascii", "ignore").decode("ascii").split())


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # titles may hold characters a GBK console cannot show
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")
    config.load_env()
    facts: list[tuple[str, str, str]] = []
    print(f"Raw responses go to {RAW_DIR}")
    with httpx.Client(timeout=config.LITERATURE_TIMEOUT_S, follow_redirects=True) as client:
        s2 = probe_semantic_scholar(client, facts)
        arxiv = probe_arxiv(client, facts)
        candidates = list(s2.get("_arxiv_ids") or []) + list(arxiv.get("_ids") or [])  # type: ignore[arg-type]
        lookup = probe_s2_arxiv_lookup(client, candidates, facts)

    print("\n== Interface facts (SPEC section 7) against the real responses")
    for what, verdict, evidence in facts:
        print(f"[{verdict}] {what}\n    {evidence}")
    s2_statuses = [res.status for res in [*s2.values(), lookup] if isinstance(res, Result)]
    arxiv_statuses = [res.status for name, res in arxiv.items() if isinstance(res, Result)]
    print(f"\nSemantic Scholar final statuses: {s2_statuses}; arXiv final statuses: {arxiv_statuses}")
    return 0 if arxiv_statuses and all(s == 200 for s in arxiv_statuses) else 1


if __name__ == "__main__":
    sys.exit(main())
