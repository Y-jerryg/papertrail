"""Step 04: literature clients and tools, offline.

Every response comes either from a real capture or from ``httpx.MockTransport`` returning such a capture
or a bare HTTP status. ``tests/fixtures/literature/`` holds frozen, unmodified copies of what
``scripts/probe_literature_apis.py`` captured on 2026-12-04; the probe itself writes to
``tests/fixtures/raw/`` and may be re-run at any time (arXiv totals, rankings and S2 citation counts
change, so the tests do not read that folder). No Semantic Scholar body is made up: the real S2 captures
are one ``/paper/ARXIV:<id>`` answer, the HTTP 429 body, and one ``/paper/search`` answer with
``venue=ICAIF`` (``s2_search_venue.json``), captured when the orchestrator re-ran the probe on 2026-12-04
at 02:26 SGT; most other S2 attempts without a key got HTTP 429 (BLOCKERS B-001).
"""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from langchain_core.utils.function_calling import convert_to_openai_tool

from papertrail import cli, config
from papertrail.schemas import Source
from papertrail.store import read_jsonl
from papertrail.tools import arxiv, scholar
from papertrail.tools.arxiv import ArxivClient
from papertrail.tools.literature import (
    CandidateStore,
    HttpResponse,
    LiteratureRequestError,
    PaperNotFound,
    PaperRecord,
    RateLimiter,
    ResponseCache,
    ResponseFormatError,
    SourceUnavailable,
    canonical_id,
    dedupe_papers,
    normalize_title,
    retry_after_seconds,
)
from papertrail.tools.paper_tools import (
    LiteratureSession,
    make_get_paper_tool,
    make_literature_tools,
    make_search_arxiv_tool,
    make_search_papers_tool,
    run_search,
)
from papertrail.tools.scholar import ScholarClient

FIXTURES = Path(__file__).parent / "fixtures" / "literature"  # frozen captures of 2026-12-04
RAW = Path(__file__).parent / "fixtures" / "raw"  # the probe's latest captures
ATOM = {"content-type": "application/atom+xml; charset=utf-8"}
JSON = {"content-type": "application/json"}
FETCHED = datetime(2026, 12, 3, 17, 52, tzinfo=UTC)
S2_PAPER_ID = "dea2755b3f9515a56a4f176193652188e3e4520e"


def raw(name: str) -> bytes:
    """A frozen real capture."""
    return (FIXTURES / name).read_bytes()


def captured(name: str, *, from_cache: bool = False) -> HttpResponse:
    """A real captured body wrapped as the HTTP layer would return it."""
    return HttpResponse(
        status=200,
        text=raw(name).decode("utf-8"),
        url="https://example.invalid/captured",
        params={},
        from_cache=from_cache,
        fetched_at=FETCHED,
        elapsed_s=0.0,
        attempts=1,
    )


class FakeClock:
    """Monotonic clock and sleep for the rate limiter and the backoff: tests never wait."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class Server:
    """MockTransport handler that answers with a queue of responses (the last one repeats)."""

    def __init__(self, *responses: httpx.Response) -> None:
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        index = min(len(self.requests), len(self.responses)) - 1
        return self.responses[index]


def ok_atom(name: str = "arxiv_keywords.xml") -> httpx.Response:
    return httpx.Response(200, content=raw(name), headers=ATOM)


def s2_429(retry_after: str | None = None) -> httpx.Response:
    headers = dict(JSON)
    if retry_after is not None:
        headers["retry-after"] = retry_after
    return httpx.Response(429, content=raw("s2_search_tldr.status429.json"), headers=headers)


def arxiv_client(server: Server, tmp_path: Path, clock: FakeClock, **kwargs) -> ArxivClient:
    return ArxivClient(
        transport=httpx.MockTransport(server),
        cache=ResponseCache(tmp_path / "cache" / "arxiv"),
        limiter=RateLimiter(config.ARXIV_MIN_INTERVAL_S, clock=clock.clock, sleep=clock.sleep),
        sleep=clock.sleep,
        **kwargs,
    )


def s2_client(server: Server, tmp_path: Path, clock: FakeClock, **kwargs) -> ScholarClient:
    kwargs.setdefault("use_env_key", False)
    return ScholarClient(
        transport=httpx.MockTransport(server),
        cache=ResponseCache(tmp_path / "cache" / "s2"),
        limiter=RateLimiter(config.S2_MIN_INTERVAL_NO_KEY_S, clock=clock.clock, sleep=clock.sleep),
        sleep=clock.sleep,
        **kwargs,
    )


def record(**fields) -> PaperRecord:
    """A normalised record built directly (our own model, not a service response)."""
    base = {
        "paper_id": "ARXIV:2101.00001",
        "source_db": "arxiv",
        "external_id": "2101.00001",
        "arxiv_id": "2101.00001",
        "title": "A title",
        "url": "https://arxiv.org/abs/2101.00001",
        "access_mode": "live",
        "retrieved_at": FETCHED,
    }
    return PaperRecord(**{**base, **fields})


# =========================================================================== parsing real captures
def test_arxiv_feed_capture_parses_into_records():
    papers, total, skipped = arxiv.parse_feed(captured("arxiv_keywords.xml"))
    assert total == 133 and skipped == [] and len(papers) == 5
    first = papers[0]
    assert first.paper_id == "ARXIV:2001.03099" and first.arxiv_id == "2001.03099"
    assert first.title == "Using Networks and Partial Differential Equations to Predict Bitcoin Price"
    assert first.authors == ("Yufang Wang", "Haiyan Wang")
    assert first.year == 2020 and first.doi == "10.1063/5.0002759"
    assert first.url == "https://arxiv.org/abs/2001.03099"
    assert first.pdf_url == "https://arxiv.org/pdf/2001.03099v1"
    assert first.venue is None and first.citation_count is None and first.tldr is None  # unknown, not 0
    assert first.abstract.startswith("Over the past decade") and "\n" not in first.abstract
    assert first.access_mode == "live" and first.retrieved_at == FETCHED
    assert first.read_level == "abstract"


@pytest.mark.parametrize(
    ("name", "total", "count"),
    [
        ("arxiv_category.xml", 186, 5),
        ("arxiv_date_range.xml", 284, 5),
        ("arxiv_keywords.xml", 133, 5),
        ("arxiv_id_list.xml", 1, 1),
    ],
)
def test_every_arxiv_capture_parses_without_skipping_entries(name, total, count):
    papers, reported, skipped = arxiv.parse_feed(captured(name))
    assert (reported, len(papers), skipped) == (total, count, [])
    assert all(p.title and p.abstract and p.url.startswith("https://arxiv.org/abs/") for p in papers)


def test_s2_paper_capture_parses_with_empty_values_as_none():
    paper = scholar.parse_paper(captured("s2_paper_arxiv.json"))
    assert paper.paper_id == S2_PAPER_ID and paper.source_db == "semantic_scholar"
    assert paper.arxiv_id == "1812.09452" and paper.doi == "10.2760/06822"
    assert paper.venue == "The Journal of Investment Strategies"
    assert paper.year == 2018 and paper.citation_count == 19
    assert paper.authors == ("P. Ciaian", "D. Kancs", "M. Rajčániová")
    assert paper.pdf_url is None  # the capture has "openAccessPdf": {"url": ""}
    assert paper.url == f"https://www.semanticscholar.org/paper/{S2_PAPER_ID}"


def test_record_becomes_a_valid_source_when_selected():
    paper = scholar.parse_paper(captured("s2_paper_arxiv.json", from_cache=True))
    source = paper.to_source("S01", selected_reason="GARCH model of the Bitcoin price")
    assert isinstance(source, Source)
    assert (source.key, source.read_level, source.access_mode) == ("S01", "abstract", "cache")
    assert source.external_id == S2_PAPER_ID and source.retrieved_at == FETCHED
    no_abstract = record(abstract=None).to_source("S02")
    assert no_abstract.read_level == "metadata"


def test_s2_search_capture_parses():
    """Real /paper/search answer: "bitcoin price prediction machine learning", year 2018-, venue=ICAIF."""
    body = (FIXTURES / "s2_search_venue.json").read_bytes().decode("utf-8")
    papers, total, skipped = scholar.parse_search(HttpResponse(200, body, "u", {}, False, FETCHED, 0.0, 1))
    assert (total, len(papers), skipped) == (5, 5, [])
    assert all(p.paper_id and p.title and p.url and p.abstract for p in papers)
    # The venue filter "ICAIF" matched the full venue name, which S2 reports in `venue`.
    assert {p.venue for p in papers} == {"International Conference on AI in Finance"}
    first = papers[0]
    assert first.doi == "10.1145/3604237.3626896" and first.year == 2023 and first.citation_count == 25
    assert [p.arxiv_id for p in papers] == [None, None, "2112.09015", "2310.11815", "2410.20597"]


def test_unreadable_bodies_raise_format_errors():
    for body in ("<html><body>oops", "<html></html>"):
        bad = HttpResponse(200, body, "u", {}, False, FETCHED, 0.0, 1)
        with pytest.raises(ResponseFormatError):
            arxiv.parse_feed(bad)
    with pytest.raises(ResponseFormatError):
        scholar.parse_search(HttpResponse(200, "not json", "u", {}, False, FETCHED, 0.0, 1))


# =========================================================================== queries
def test_s2_query_hyphens_become_spaces():
    assert scholar.clean_query("bitcoin price-prediction  machine–learning") == (
        "bitcoin price prediction machine learning"
    )
    with pytest.raises(ValueError):
        scholar.clean_query(" - ")


def test_s2_request_carries_the_query_without_hyphens(tmp_path):
    server = Server(s2_429())
    client = s2_client(server, tmp_path, FakeClock(), max_retries=0)
    with pytest.raises(SourceUnavailable):
        client.search("high-frequency bitcoin price-prediction", year_from=2018, venue="ICAIF", limit=50)
    sent = server.requests[0].url.params
    assert sent["query"] == "high frequency bitcoin price prediction"
    assert sent["year"] == "2018-" and sent["venue"] == "ICAIF" and sent["limit"] == "50"
    assert "tldr" not in sent["fields"].split(",")  # not requested until a probe confirms it


def test_arxiv_query_building():
    assert arxiv.keywords("Bitcoin price-prediction with Machine Learning AND trading") == [
        "bitcoin",
        "price",
        "prediction",
        "machine",
        "learning",
        "trading",
    ]
    query = arxiv.build_search_query(
        "bitcoin price prediction", category="q-fin.ST", date_from=arxiv.parse_date_from("2018")
    )
    assert query == (
        "abs:bitcoin AND abs:price AND abs:prediction AND cat:q-fin.ST "
        "AND submittedDate:[201801010000 TO 209912312359]"
    )
    with pytest.raises(ValueError, match="no keywords"):
        arxiv.build_search_query("the and of")
    with pytest.raises(ValueError, match="category"):
        arxiv.build_search_query("bitcoin", category="q-fin ST; drop")
    assert arxiv.parse_date_from("2019-07") == datetime(2019, 7, 1).date()
    with pytest.raises(ValueError):
        arxiv.parse_date_from("July 2019")


def test_ids_are_canonical_however_they_are_written():
    assert canonical_id("arXiv:2001.03099v2") == "ARXIV:2001.03099"
    assert canonical_id("2001.03099") == "ARXIV:2001.03099"
    assert canonical_id("https://arxiv.org/abs/2001.03099v1") == "ARXIV:2001.03099"
    assert canonical_id("hep-th/9901001v1") == "ARXIV:hep-th/9901001"
    assert canonical_id("doi:10.1063/5.0002759") == "DOI:10.1063/5.0002759"
    assert canonical_id("https://doi.org/10.1016/J.QREF.2022.04.003") == "DOI:10.1016/j.qref.2022.04.003"
    assert canonical_id(S2_PAPER_ID.upper()) == S2_PAPER_ID
    assert scholar.s2_path_id("corpusid:85528993") == "CorpusId:85528993"


# =========================================================================== HTTP: retries, rate limit
def test_429_then_success_retries_and_honours_retry_after(tmp_path):
    clock = FakeClock()
    server = Server(httpx.Response(429, text="slow down", headers={"retry-after": "7"}), ok_atom())
    result = arxiv_client(server, tmp_path, clock).search("bitcoin price prediction")
    assert len(server.requests) == 2
    assert clock.sleeps == [7.0]  # the server's Retry-After, not the backoff schedule
    assert result.total == 133 and len(result.papers) == 5 and not result.from_cache


def test_5xx_without_retry_after_uses_the_backoff_schedule(tmp_path):
    clock = FakeClock()
    server = Server(httpx.Response(503, text="down"), httpx.Response(502, text="down"), ok_atom())
    arxiv_client(server, tmp_path, clock).search("bitcoin price prediction")
    assert len(server.requests) == 3
    assert clock.sleeps == [3.0, 6.0] == list(config.LITERATURE_BACKOFF_S[:2])


def test_real_s2_429_gives_up_after_four_retries(tmp_path):
    clock = FakeClock()
    server = Server(s2_429())
    client = s2_client(server, tmp_path, clock)
    with pytest.raises(SourceUnavailable) as caught:
        client.search("bitcoin price prediction")
    assert len(server.requests) == 1 + config.LITERATURE_MAX_RETRIES == 5
    assert caught.value.status == 429 and caught.value.attempts == 5
    assert "Too Many Requests" in str(caught.value)
    assert clock.sleeps == [3.0, 6.0, 12.0, 24.0] == list(config.LITERATURE_BACKOFF_S)


def test_a_retry_after_beyond_the_maximum_is_not_slept_through(tmp_path):
    clock = FakeClock()
    server = Server(s2_429(retry_after="3600"))
    with pytest.raises(SourceUnavailable) as caught:
        s2_client(server, tmp_path, clock).search("bitcoin")
    assert len(server.requests) == 1 and caught.value.retry_after_s == 3600
    assert clock.sleeps == []


def test_retry_after_in_seconds_or_as_an_http_date():
    now = datetime(2015, 10, 21, 7, 27, 0, tzinfo=UTC)
    assert retry_after_seconds("12") == 12.0
    assert retry_after_seconds("Wed, 21 Oct 2015 07:28:00 GMT", now=now) == 60.0
    assert retry_after_seconds(None) is None and retry_after_seconds("soon") is None


def test_404_and_400_are_not_retried(tmp_path):
    clock = FakeClock()
    server = Server(httpx.Response(404, text="not here"))
    with pytest.raises(PaperNotFound):
        arxiv_client(server, tmp_path, clock).search("bitcoin")
    server = Server(httpx.Response(400, text="bad parameter"))
    with pytest.raises(LiteratureRequestError, match="HTTP 400"):
        arxiv_client(server, tmp_path / "b", clock).search("bitcoin")
    assert len(server.requests) == 1


def test_transport_errors_are_retried(tmp_path):
    clock = FakeClock()
    calls = []

    def flaky(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            raise httpx.ConnectTimeout("timed out", request=request)
        return ok_atom()

    result = arxiv_client(flaky, tmp_path, clock).search("bitcoin price prediction")
    assert len(calls) == 2 and len(result.papers) == 5


def test_rate_limiter_keeps_the_minimum_interval():
    clock = FakeClock()
    limiter = RateLimiter(3.0, clock=clock.clock, sleep=clock.sleep)
    assert limiter.wait() == 0.0
    clock.now += 1.0
    assert limiter.wait() == pytest.approx(2.0)
    clock.now += 5.0
    assert limiter.wait() == 0.0


def test_s2_pause_depends_on_the_key():
    with_key = ScholarClient(api_key="s2-test-key", use_cache=False)
    without = ScholarClient(use_env_key=False, use_cache=False)
    assert with_key.http.limiter.min_interval_s == config.S2_MIN_INTERVAL_WITH_KEY_S == 1.1
    assert without.http.limiter.min_interval_s == config.S2_MIN_INTERVAL_NO_KEY_S == 3.0
    assert with_key.has_key and not without.has_key


def test_user_agent_is_sent_as_ascii(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPERTRAIL_CONTACT", "研究生 <student@example.org>")
    server = Server(ok_atom())
    arxiv_client(server, tmp_path, FakeClock()).search("bitcoin")
    agent = server.requests[0].headers["user-agent"]
    assert agent.isascii() and "student@example.org" in agent and agent.startswith("PaperTrail/")


# =========================================================================== disk cache
def test_cache_hit_avoids_a_second_request(tmp_path):
    clock = FakeClock()
    server = Server(ok_atom())
    client = arxiv_client(server, tmp_path, clock)
    first = client.search("bitcoin price prediction", date_from="2018")
    second = client.search("bitcoin price prediction", date_from="2018")
    assert len(server.requests) == 1
    assert not first.from_cache and second.from_cache
    assert all(p.access_mode == "cache" for p in second.papers)
    assert second.papers[0].retrieved_at == first.papers[0].retrieved_at  # when arXiv sent it
    client.search("bitcoin price prediction", date_from="2019")  # other parameters: a new request
    assert len(server.requests) == 2


def test_cache_entries_expire_after_seven_days(tmp_path):
    now = [datetime(2026, 12, 4, tzinfo=UTC)]
    cache = ResponseCache(tmp_path, now=lambda: now[0])
    cache.put("https://x", {"q": 1}, 200, "body", now[0])
    assert cache.get("https://x", {"q": 1}).text == "body"
    now[0] += timedelta(days=7, seconds=1)
    assert cache.get("https://x", {"q": 1}) is None
    assert config.LITERATURE_CACHE_TTL_S == 7 * 24 * 3600


def test_unreadable_cache_entry_is_ignored_with_a_warning(tmp_path):
    warnings: list[str] = []
    cache = ResponseCache(tmp_path, warn=warnings.append)
    cache.path("https://x", {}).parent.mkdir(parents=True)
    cache.path("https://x", {}).write_text("{broken", encoding="utf-8")
    assert cache.get("https://x", {}) is None and "ignoring" in warnings[0]


def test_cache_and_headers_never_hold_the_key_in_the_wrong_place(tmp_path):
    server = Server(httpx.Response(200, content=raw("s2_paper_arxiv.json"), headers=JSON))
    client = s2_client(server, tmp_path, FakeClock(), api_key="s2-test-key-123")
    paper = client.get("arXiv:1812.09452v1")
    assert paper.paper_id == S2_PAPER_ID
    request = server.requests[0]
    assert request.url.path == "/graph/v1/paper/ARXIV:1812.09452"
    assert request.headers["x-api-key"] == "s2-test-key-123" and "s2-test-key-123" not in str(request.url)
    cached = list((tmp_path / "cache").rglob("*.json"))
    assert len(cached) == 1 and "s2-test-key-123" not in cached[0].read_text(encoding="utf-8")


def test_an_unreadable_answer_is_not_cached(tmp_path):
    server = Server(httpx.Response(200, text="<html>maintenance", headers=ATOM), ok_atom())
    client = arxiv_client(server, tmp_path, FakeClock())
    with pytest.raises(ResponseFormatError):
        client.search("bitcoin")
    assert client.search("bitcoin").total == 133  # asked again instead of replaying the bad body
    assert len(server.requests) == 2


# =========================================================================== deduplication
def test_dedupe_merges_the_arxiv_and_s2_records_of_one_paper():
    (from_arxiv,), _, _ = arxiv.parse_feed(captured("arxiv_id_list.xml"))
    from_s2 = scholar.parse_paper(captured("s2_paper_arxiv.json"))
    assert normalize_title(from_arxiv.title) == normalize_title(from_s2.title)  # case and hyphen differ
    (merged,) = dedupe_papers([from_arxiv, from_s2])
    assert merged.paper_id == S2_PAPER_ID  # the published version's record wins
    assert merged.venue == "The Journal of Investment Strategies" and merged.citation_count == 19
    assert merged.aliases == ("ARXIV:1812.09452",)


def test_dedupe_by_doi_and_by_title_with_compatible_authors_and_years():
    a = record(paper_id="ARXIV:2101.00001", doi="10.1/ABC", title="Deep learning for Bitcoin")
    b = record(
        paper_id="b" * 40,
        source_db="semantic_scholar",
        external_id="b" * 40,
        arxiv_id=None,
        doi="10.1/abc",
        title="Something else entirely",
        url="https://www.semanticscholar.org/paper/" + "b" * 40,
    )
    assert len(dedupe_papers([a, b])) == 1  # DOI match, case-insensitive

    smith_2020 = record(paper_id="ARXIV:2001.1", arxiv_id="2001.1", authors=("Ann Smith",), year=2020)
    smith_2021 = record(paper_id="ARXIV:2101.2", arxiv_id="2101.2", authors=("A. Smith", "B. Lee"), year=2021)
    assert len(dedupe_papers([smith_2020, smith_2021])) == 1  # same title, same first author, 1 year apart


def test_same_generic_title_by_different_authors_stays_separate():
    title = "Bitcoin Price Prediction Using Machine Learning"
    one = record(paper_id="ARXIV:2001.1", arxiv_id="2001.1", title=title, authors=("Ann Smith",), year=2020)
    two = record(paper_id="ARXIV:2101.2", arxiv_id="2101.2", title=title, authors=("Wei Zhang",), year=2020)
    far = record(paper_id="ARXIV:1801.3", arxiv_id="1801.3", title=title, authors=("Ann Smith",), year=2016)
    assert len(dedupe_papers([one, two, far])) == 3


def test_candidate_store_resolves_every_id_and_merges_transitively():
    store = CandidateStore()
    a = record(paper_id="ARXIV:2101.00001", title="Paper A", abstract="Abstract of A.")
    b = record(
        paper_id="c" * 40,
        source_db="semantic_scholar",
        external_id="c" * 40,
        arxiv_id=None,
        doi="10.5/xyz",
        title="Paper B",
        venue="Finance Research Letters",
        url="https://www.semanticscholar.org/paper/" + "c" * 40,
    )
    store.add([a, b])
    assert len(store) == 2
    bridge = record(
        paper_id="d" * 40,
        source_db="semantic_scholar",
        external_id="d" * 40,
        arxiv_id="2101.00001",
        doi="10.5/XYZ",
        title="Paper A",
        url="https://www.semanticscholar.org/paper/" + "d" * 40,
    )
    (merged,) = store.add([bridge])
    assert len(store) == 1
    for alias in ("ARXIV:2101.00001", "2101.00001v3", "c" * 40, "D" * 40, "doi:10.5/xyz"):
        assert store.get(alias) == merged, alias
    assert merged.abstract == "Abstract of A." and merged.venue == "Finance Research Letters"
    assert "unknown-id" not in store and store.get("ARXIV:9999.99999") is None

    # Regression: the same three papers in one batch. The bridge merges the slot that paper A had landed
    # in, and add() must still return the merged record for A instead of failing on the vanished slot.
    batch_store = CandidateStore()
    results = batch_store.add([a, b, bridge])
    assert len(batch_store) == 1 and results[0] == results[1] == results[2] == batch_store.records()[0]


# =========================================================================== the LangChain tools
def test_tools_have_a_manual_and_described_parameters(tmp_path):
    session = LiteratureSession(
        arxiv=ArxivClient(use_cache=False), scholar=ScholarClient(use_env_key=False, use_cache=False)
    )
    tools = make_literature_tools(session)
    assert [t.name for t in tools] == ["search_papers", "search_arxiv", "get_paper"]
    for t in tools:
        for part in ("When to use", "What you get back", "What it does not do"):
            assert part in t.description, (t.name, part)
        assert "Args:" not in t.description
        assert t.args and all(spec.get("description") for spec in t.args.values()), t.name
        if "limit" in t.args:  # the manual must state the limits config.py really applies
            assert t.args["limit"]["default"] == config.TOOL_DEFAULT_LIMIT
            assert f"1 to {config.TOOL_MAX_LIMIT}" in t.args["limit"]["description"]
            assert f"Default {config.TOOL_DEFAULT_LIMIT}." in t.args["limit"]["description"]
            assert f"first {config.ABSTRACT_PREVIEW_CHARS} characters" in t.description
        function = convert_to_openai_tool(t)["function"]
        assert function["name"] == t.name and function["parameters"]["required"]
    arxiv_only = make_literature_tools(LiteratureSession(arxiv=ArxivClient(use_cache=False)))
    assert [t.name for t in arxiv_only] == ["search_arxiv", "get_paper"]


def test_search_arxiv_tool_returns_compact_text_and_keeps_the_full_record(tmp_path):
    server = Server(ok_atom())
    session = LiteratureSession(arxiv=arxiv_client(server, tmp_path, FakeClock()))
    text = make_search_arxiv_tool(session).invoke(
        {"query": "bitcoin price prediction", "date_from": "2018", "limit": 50}
    )
    assert server.requests[0].url.params["max_results"] == "20"  # limit capped for the model
    assert text.startswith('arXiv: 5 result(s) of 133 matches for "bitcoin price prediction"')
    assert "id: ARXIV:2001.03099 | year: 2020 | venue: none (arXiv preprint) | citations: unknown" in text
    full = session.candidates.get("ARXIV:2001.03099").abstract
    assert len(full) > 300 and full[:150] in text and full[250:300] not in text
    assert len(session.candidates) == 5
    (outcome,) = session.outcomes
    assert outcome.tool == "search_arxiv" and outcome.total == 133 and outcome.from_cache is False
    assert [p.paper_id for p in outcome.papers][:2] == ["ARXIV:2001.03099", "ARXIV:2204.13102"]


def test_two_results_that_are_one_stored_paper_are_listed_once():
    from papertrail.tools.literature import SearchResult
    from papertrail.tools.paper_tools import _stored

    session = LiteratureSession()
    known = record(paper_id="ARXIV:2101.00001", doi="10.9/known", title="Known paper")
    session.candidates.add([known])
    by_arxiv = record(paper_id="ARXIV:2101.00001", title="Known paper")
    by_doi = record(paper_id="ARXIV:2202.00002", arxiv_id="2202.00002", doi="10.9/KNOWN", title="Other title")
    result = SearchResult("arxiv", "q", "abs:q", {}, [by_arxiv, by_doi], 2, False, 0.0)
    (only,) = _stored(session, result)
    assert only.paper_id == "ARXIV:2101.00001" and len(session.candidates) == 1


def test_search_papers_reports_the_rate_limit_and_the_session_stops_asking(tmp_path):
    server = Server(s2_429())
    session = LiteratureSession(
        arxiv=arxiv_client(Server(ok_atom()), tmp_path, FakeClock()),
        scholar=s2_client(server, tmp_path, FakeClock(), max_retries=1),
    )
    search_papers = make_search_papers_tool(session)
    first = search_papers.invoke({"query": "bitcoin price prediction"})
    assert first.startswith("ERROR: Semantic Scholar is unavailable") and "search_arxiv" in first
    assert len(server.requests) == 2  # one retry here; the probe and the client default allow 4
    second = search_papers.invoke({"query": "bitcoin volatility"})
    assert "unavailable earlier in this session" in second and len(server.requests) == 2
    assert [o.error is not None for o in session.outcomes] == [True, True]
    assert len(session.candidates) == 0  # nothing invented


def test_get_paper_answers_from_the_store_when_the_abstract_is_known(tmp_path):
    server = Server(ok_atom())
    session = LiteratureSession(arxiv=arxiv_client(server, tmp_path, FakeClock()))
    make_search_arxiv_tool(session).invoke({"query": "bitcoin price prediction"})
    text = make_get_paper_tool(session).invoke({"paper_id": "arXiv:2001.03099v1"})
    assert len(server.requests) == 1
    assert text.startswith("id: ARXIV:2001.03099") and session.candidates.get("2001.03099").abstract in text


def test_get_paper_fills_a_missing_s2_abstract_from_arxiv(tmp_path):
    # The real S2 capture with its abstract removed, as S2 answers for publishers that withhold abstracts.
    body = json.loads(raw("s2_paper_arxiv.json"))
    body.pop("abstract")
    s2 = Server(httpx.Response(200, json=body))
    ax = Server(ok_atom("arxiv_id_list.xml"))
    session = LiteratureSession(
        arxiv=arxiv_client(ax, tmp_path, FakeClock()), scholar=s2_client(s2, tmp_path, FakeClock())
    )
    text = make_get_paper_tool(session).invoke({"paper_id": S2_PAPER_ID})
    assert len(s2.requests) == 1 and ax.requests[0].url.params["id_list"] == "1812.09452"
    stored = session.candidates.get(S2_PAPER_ID)
    assert stored.venue == "The Journal of Investment Strategies"  # S2 metadata kept
    assert stored.abstract.startswith("This is the first paper that estimates")  # abstract from arXiv
    assert "abstract: This is the first paper" in text


def test_get_paper_falls_back_to_arxiv_when_s2_is_rate_limited(tmp_path):
    session = LiteratureSession(
        arxiv=arxiv_client(Server(ok_atom("arxiv_id_list.xml")), tmp_path, FakeClock()),
        scholar=s2_client(Server(s2_429()), tmp_path, FakeClock(), max_retries=0),
    )
    text = make_get_paper_tool(session).invoke({"paper_id": "ARXIV:1812.09452"})
    assert text.startswith("id: ARXIV:1812.09452") and "Semantic Scholar is unavailable" in text
    assert "semantic_scholar" in session.unavailable


def test_get_paper_not_found_adds_nothing(tmp_path):
    session = LiteratureSession(
        arxiv=arxiv_client(Server(ok_atom()), tmp_path, FakeClock()),
        scholar=s2_client(Server(httpx.Response(404, text="not found")), tmp_path, FakeClock()),
    )
    text = make_get_paper_tool(session).invoke({"paper_id": "f" * 40})
    assert text.startswith("NOT FOUND") and "Do not select it" in text
    assert len(session.candidates) == 0


def test_unreadable_answer_becomes_an_error_text_and_a_failure_case(tmp_path):
    server = Server(httpx.Response(200, text="<html>maintenance", headers=ATOM))
    session = LiteratureSession(arxiv=arxiv_client(server, tmp_path, FakeClock()), task_id="DEV-01")
    text = make_search_arxiv_tool(session).invoke({"query": "bitcoin"})
    assert text.startswith("ERROR:") and "logged as a failure case" in text
    (failure,) = read_jsonl(config.failures_file())
    assert failure["type"] == "infra" and failure["detected_by"] == "runtime"
    assert failure["stage"] == "search_arxiv" and failure["task_id"] == "DEV-01"


def test_unreadable_answer_evidence_goes_into_the_run(tmp_path):
    from papertrail.schemas import Brief
    from papertrail.store import RunStore

    store = RunStore.create(Brief(area="Bitcoin forecasting", task_id="DEV-99"))
    server = Server(httpx.Response(200, text="<html>maintenance", headers=ATOM))
    session = LiteratureSession(arxiv=arxiv_client(server, tmp_path, FakeClock()), store=store)
    make_search_arxiv_tool(session).invoke({"query": "bitcoin"})
    (failure,) = read_jsonl(config.failures_file())
    assert failure["run_id"] == store.run_id
    evidence = failure["evidence_path"].split(f"runs/{store.run_id}/", 1)[1]
    assert store.read_text(evidence) == "<html>maintenance"


def test_before_tool_hook_can_refuse_a_call_for_step_05(tmp_path):
    class BudgetSession(LiteratureSession):
        def __init__(self, budget: int, **kwargs) -> None:
            super().__init__(**kwargs)
            self.left = budget

        def before_tool(self, tool_name, args):
            if self.left <= 0:
                return "budget used up, call select_papers now"
            self.left -= 1
            return None

    server = Server(ok_atom())
    session = BudgetSession(1, arxiv=arxiv_client(server, tmp_path, FakeClock()))
    search_arxiv = make_search_arxiv_tool(session)
    assert search_arxiv.invoke({"query": "bitcoin price"}).startswith("arXiv: 5 result(s)")
    assert search_arxiv.invoke({"query": "bitcoin returns"}) == "budget used up, call select_papers now"
    assert len(server.requests) == 1 and session.outcomes[-1].refused


def test_invalid_tool_input_is_an_error_text(tmp_path):
    session = LiteratureSession(arxiv=arxiv_client(Server(ok_atom()), tmp_path, FakeClock()))
    search_arxiv = make_search_arxiv_tool(session)
    assert search_arxiv.invoke({"query": "bitcoin", "date_from": "last year"}).startswith("ERROR: date_from")
    assert search_arxiv.invoke({"query": "bitcoin", "category": "q fin"}).startswith("ERROR: category")


# =========================================================================== `papertrail search`
def test_cli_search_prints_a_table_and_the_second_run_comes_from_the_cache(tmp_path):
    server = Server(ok_atom())
    session = LiteratureSession(arxiv=arxiv_client(server, tmp_path, FakeClock()))
    first, second = io.StringIO(), io.StringIO()
    assert run_search("bitcoin price prediction", source="arxiv", out=first, session=session) == 0
    assert run_search("bitcoin price prediction", source="arxiv", out=second, session=session) == 0
    assert "(live request)" in first.getvalue() and "served from the disk cache" in second.getvalue()
    assert "ARXIV:2001.03099" in first.getvalue() and "Using Networks and Partial" in first.getvalue()
    assert "5 result(s) of 133 matches" in second.getvalue()
    assert len(server.requests) == 1


def test_cli_search_reports_an_unavailable_s2_with_a_hint(tmp_path):
    session = LiteratureSession(scholar=s2_client(Server(s2_429()), tmp_path, FakeClock(), max_retries=0))
    out, err = io.StringIO(), io.StringIO()
    assert run_search("bitcoin", source="s2", out=out, err=err, session=session) == 1
    assert (
        "HTTP 429" in err.getvalue() and "S2_API_KEY" in err.getvalue() and "--source arxiv" in err.getvalue()
    )


def test_cli_search_needs_a_source(capsys):
    with pytest.raises(SystemExit) as caught:
        cli.main(["search", "bitcoin"])
    assert caught.value.code == 2 and "--source" in capsys.readouterr().err
