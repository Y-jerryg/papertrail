"""Step 05: the scout (session, budget, selection checks, scripted and agent variants, fallback) and the
gateway booking of agent turns. Offline: arXiv and Semantic Scholar answers are the frozen real captures
of step 04 (``tests/fixtures/literature/``) or bare HTTP 429s served by ``httpx.MockTransport``; model
answers come from FakeLLM (gateway calls) and ScriptedChatModel (agent turns)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from langchain_core.exceptions import ModelRateLimitError

from papertrail import config, llm
from papertrail.agents.booking import canonical_message
from papertrail.agents.scout import (
    BUDGET_USED_UP,
    ScoutSession,
    check_selection,
    contains_all_keywords,
    make_select_papers_tool,
)
from papertrail.llm import (
    BudgetExceeded,
    ExternalReply,
    LangChainBackend,
    LLMCallError,
    LLMGateway,
    LLMOutputTruncated,
    TokenUsage,
    cost_usd,
)
from papertrail.nodes.intake import start_run
from papertrail.nodes.read import run_read
from papertrail.nodes.scout import (
    AGENT_MESSAGES_FILE,
    CANDIDATES_FILE,
    SEARCH_LOG_FILE,
    SOURCES_FILE,
    ScoutOptions,
    run_scout,
)
from papertrail.schemas import (
    Brief,
    CallRecord,
    PaperChoiceDraft,
    PaperSelectionDraft,
    ScoutQueriesDraft,
    SearchQueryDraft,
    Source,
)
from papertrail.scout_command import run_scout_command
from papertrail.store import CALLS_FILE, RunStore, ledger_path, read_jsonl
from papertrail.tools import scholar
from papertrail.tools.literature import CandidateStore
from papertrail.tools.paper_tools import make_literature_tools
from tests.fake_chat import ScriptedChatModel
from tests.fake_llm import FakeLLM
from tests.test_literature import (
    FakeClock,
    Server,
    arxiv_client,
    captured,
    ok_atom,
    record,
    s2_429,
    s2_client,
)

MINI = "openai:gpt-5.4-mini"
NANO = "openai:gpt-5.4-nano"
CAPS = {
    "models": {
        MINI: {"available": "yes", "accepts_reasoning_effort": "yes", "accepts_temperature": "no"},
        NANO: {"available": "yes", "accepts_reasoning_effort": "yes", "accepts_temperature": "no"},
    },
    "fallbacks": {},
}
ARXIV_FEEDS = ("arxiv_keywords.xml", "arxiv_category.xml", "arxiv_date_range.xml")
BRIEF = Brief(
    task_id="DEV-01",
    area="Short-horizon Bitcoin return and price-direction forecasting with machine learning",
    target_venue="ICAIF",
    year_from=2018,
)
# Ids in the first two frozen feeds (arxiv_keywords.xml, arxiv_category.xml).
GOOD_CHOICES = [
    ("ARXIV:2001.03099", "method"),
    ("ARXIV:2412.02148", "method"),
    ("ARXIV:1909.01268", "evaluation"),
    ("ARXIV:2405.08089", "evaluation"),
    ("ARXIV:1812.09452", "method"),
    ("ARXIV:2607.26188", "method"),
    ("ARXIV:2301.10117", "method"),
]


def choices(pairs: list[tuple[str, str]]) -> list[dict[str, str]]:
    return [
        {"paper_id": pid, "reason": f"The abstract of {pid} states a result.", "kind": kind}
        for pid, kind in pairs
    ]


class FeedServer:
    """arXiv stand-in: the n-th request gets the n-th frozen feed (cycling); counts the requests."""

    def __init__(self, feeds: tuple[str, ...] = ARXIV_FEEDS) -> None:
        self.feeds = feeds
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return ok_atom(self.feeds[(len(self.requests) - 1) % len(self.feeds)])


class Env:
    """Offline clients and a session factory for the scout stage."""

    def __init__(self, tmp_path: Path, *, s2: str = "off") -> None:
        self.tmp_path = tmp_path
        self.clock = FakeClock()
        self.arxiv_server = FeedServer()
        self.s2_mode = s2
        if s2 == "429":
            self.s2_server = Server(s2_429())
        elif s2 == "venue":
            self.s2_server = Server(
                httpx.Response(200, content=raw_s2_venue(), headers={"content-type": "application/json"})
            )
        else:
            self.s2_server = None
        self.sessions: list[ScoutSession] = []

    def session(self, **kwargs: Any) -> ScoutSession:
        scholar_client = (
            s2_client(self.s2_server, self.tmp_path, self.clock) if self.s2_server is not None else None
        )
        session = ScoutSession(
            arxiv=arxiv_client(self.arxiv_server, self.tmp_path, self.clock), scholar=scholar_client, **kwargs
        )
        self.sessions.append(session)
        return session

    def factory(self, *, use_s2: bool, **kwargs: Any) -> ScoutSession:
        return self.session(**kwargs)


def raw_s2_venue() -> bytes:
    return (Path(__file__).parent / "fixtures" / "literature" / "s2_search_venue.json").read_bytes()


def make_gateway(fake: FakeLLM | None = None, **kwargs: Any) -> LLMGateway:
    return LLMGateway(
        backend=fake or FakeLLM(), capabilities=CAPS, sleep=lambda _s: None, warn=lambda _m: None, **kwargs
    )


def scripted_answers() -> FakeLLM:
    """FakeLLM for the scripted scout and read: three queries, a ranking of the first candidates shown,
    and evidence quoting each abstract's first sentence."""

    def rank(request: llm.BackendRequest) -> dict[str, Any]:
        text = request.messages[0][1]
        ids = re.findall(r"^(ARXIV:\S+) \|", text, flags=re.M)
        kinds = ["evaluation", "survey", "method", "method", "method", "method", "method"]
        picks = [
            {"paper_id": pid, "reason": "On topic, states a finding.", "kind": k}
            for pid, k in zip(ids, kinds, strict=False)
        ]
        return {"selections": picks, "note": "arXiv only"}

    def evidence(request: llm.BackendRequest) -> dict[str, Any]:
        text = request.messages[0][1].split('"""')[1]
        first = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
        return {
            "items": [{"quote": first, "kind": "background", "paraphrase": "The paper's first statement."}]
        }

    queries = ScoutQueriesDraft(
        queries=[
            SearchQueryDraft(query="bitcoin price prediction", source="arxiv"),
            SearchQueryDraft(query="bitcoin price prediction machine learning", source="s2"),
            SearchQueryDraft(query="bitcoin returns", source="arxiv"),
        ]
    )
    return FakeLLM({"scout_queries": queries, "scout_rank": rank, "evidence_extract": evidence})


def new_store(brief: Brief = BRIEF, mode: str = "full") -> RunStore:
    return start_run(brief, mode=mode)  # type: ignore[arg-type]


def ref(prompt_id: str) -> str:
    """``<id>@<version>`` of a repository prompt, as the ledger records it."""
    return llm.load_prompt(prompt_id).ref


def calls(store: RunStore) -> list[CallRecord]:
    return store.read_jsonl(CALLS_FILE, CallRecord, missing_ok=True)


def failures() -> list[dict[str, Any]]:
    return read_jsonl(config.failures_file(), missing_ok=True)


# =========================================================================== session and budget
def test_after_the_budget_is_used_up_the_tool_returns_the_hint_and_sends_nothing(tmp_path):
    env = Env(tmp_path)
    session = env.session(brief=BRIEF, min_sources=6, max_sources=12, max_tool_calls=2)
    tools = {t.name: t for t in make_literature_tools(session)}
    first = tools["search_arxiv"].invoke({"query": "bitcoin price prediction"})
    second = tools["search_arxiv"].invoke({"query": "bitcoin returns"})
    third = tools["search_arxiv"].invoke({"query": "bitcoin volatility"})
    assert "Tool calls left: 1 of 2" in first and "Tool calls left: 0 of 2" in second
    assert (
        "Queries used so far: 'bitcoin price prediction' (search_arxiv); 'bitcoin returns' (search_arxiv)"
        in second
    )
    assert third.startswith("ERROR: ") and BUDGET_USED_UP in third
    assert len(env.arxiv_server.requests) == 2  # the refused call was never sent
    assert [e["refused"] for e in session.query_log] == [False, False, True]
    assert session.tool_calls_used == 2


def test_query_log_records_filters_results_cache_and_venue_handling(tmp_path):
    env = Env(tmp_path, s2="429")
    store = new_store()
    session = env.session(brief=BRIEF, min_sources=6, max_sources=12, max_tool_calls=8, store=store)
    tools = {t.name: t for t in make_literature_tools(session)}
    tools["search_papers"].invoke({"query": "bitcoin price prediction", "venue": "ICAIF", "year_from": 2018})
    tools["search_arxiv"].invoke({"query": "bitcoin price prediction", "date_from": "2018"})
    tools["search_arxiv"].invoke({"query": "bitcoin price prediction", "date_from": "2018"})  # disk cache
    s2_entry, live, cached = session.query_log
    assert s2_entry["tool"] == "search_papers" and s2_entry["error"].startswith("SourceUnavailable")
    assert s2_entry["filters"] == {"venue": "ICAIF", "year_from": 2018, "limit": 10}
    assert s2_entry["venue"] == "applied"
    assert live["returned"] == 5 and live["total"] == 133 and live["from_cache"] is False
    assert cached["from_cache"] is True and cached["ids"] == live["ids"]
    assert live["venue"] == "not applicable on arXiv"
    messages = [e.message for e in store.read_events()]
    assert any(m.startswith("Semantic Scholar unavailable (HTTP 429 after 5 attempts)") for m in messages)
    assert "Venue filter ICAIF not applicable on arXiv; searching without it" in messages
    assert any(
        m.startswith("Searching arXiv: 'bitcoin price prediction' (2018–) → 5 results of 133")
        for m in messages
    )


# =========================================================================== selection checks
def _store_with_feeds() -> CandidateStore:
    from papertrail.tools import arxiv

    store = CandidateStore()
    for name in ARXIV_FEEDS[:2]:
        papers, _, _ = arxiv.parse_feed(captured(name))
        store.add(papers)
    return store


def test_an_id_not_in_the_candidate_store_is_removed():
    store = _store_with_feeds()
    draft = PaperSelectionDraft(
        selections=[PaperChoiceDraft(**c) for c in choices([*GOOD_CHOICES, ("ARXIV:9999.99999", "method")])],
        note=None,
    )
    check = check_selection(draft, store, min_sources=6, max_sources=12, now_year=2026)
    assert check.unknown_ids == ["ARXIV:9999.99999"]
    assert [p.record.paper_id for p in check.resolved] == [pid for pid, _ in GOOD_CHOICES]
    assert check.hard_problems == [] and check.soft_problems == []


def test_a_paper_chosen_twice_under_different_id_spellings_counts_once():
    store = _store_with_feeds()
    pairs = [*GOOD_CHOICES, ("arXiv:2001.03099v2", "method")]
    draft = PaperSelectionDraft(selections=[PaperChoiceDraft(**c) for c in choices(pairs)], note=None)
    check = check_selection(draft, store, min_sources=6, max_sources=12, now_year=2026)
    assert check.duplicate_ids == ["arXiv:2001.03099v2"] and len(check.resolved) == 7


def test_too_few_valid_papers_is_a_hard_problem_and_composition_is_checked():
    store = _store_with_feeds()
    pairs = [("ARXIV:2001.03099", "survey"), ("ARXIV:1812.09452", "survey"), ("ARXIV:404.0", "method")]
    draft = PaperSelectionDraft(selections=[PaperChoiceDraft(**c) for c in choices(pairs)], note=None)
    check = check_selection(draft, store, min_sources=6, max_sources=12, now_year=2026)
    assert len(check.hard_problems) == 1 and "only 2 valid paper(s)" in check.hard_problems[0]
    assert "ARXIV:404.0" in check.hard_problems[0]
    assert any("method paper" in p for p in check.soft_problems)
    assert any("from 2024 or later" in p for p in check.soft_problems)  # 2412.02148 etc. were available


def test_relevance_for_the_venue_rule_needs_every_query_keyword():
    """The real S2 capture for venue=ICAIF: five ICAIF papers; only one is about Bitcoin prices."""
    papers, total, _ = scholar.parse_search(captured("s2_search_venue.json"))
    assert total == 5
    relevant = [
        p.title for p in papers if contains_all_keywords(p, "bitcoin price prediction machine learning")
    ]
    assert relevant == ["Is BTC Enough? A New Perspective on Cryptocurrency Price Formation"]
    on_topic = record(title="Bitcoin price prediction with machine learning", abstract="We predict prices.")
    assert contains_all_keywords(on_topic, "bitcoin price prediction machine learning")
    assert contains_all_keywords(record(title="Predicting Bitcoin prices"), "bitcoin price prediction")


def test_select_papers_returns_problems_once_then_accepts_with_warnings(tmp_path):
    env = Env(tmp_path)
    session = env.session(brief=BRIEF, min_sources=6, max_sources=12, max_tool_calls=8)
    session.candidates.add(
        record(
            paper_id=f"ARXIV:2101.0000{i}",
            external_id=f"2101.0000{i}",
            arxiv_id=f"2101.0000{i}",
            title=f"Paper {i}",
            year=2025,
        )
        for i in range(1, 8)
    )
    select = make_select_papers_tool(session)
    pairs = [(f"ARXIV:2101.0000{i}", "survey") for i in range(1, 8)]
    first = select.invoke({"selections": choices(pairs), "note": None})
    assert first.startswith("NOT ACCEPTED YET") and "method paper" in first and session.selection is None
    second = select.invoke({"selections": choices(pairs), "note": "Only surveys matched."})
    assert second.startswith("Selection registered: 7 papers")
    assert session.selection is not None and session.selection.attempts == 2
    assert any("method paper" in w for w in session.selection.warnings)
    assert [a["outcome"] for a in session.selection_attempts] == ["returned for correction", "accepted"]
    assert session.finished


def test_select_papers_rejects_for_good_when_still_too_few_valid_ids(tmp_path):
    env = Env(tmp_path)
    session = env.session(brief=BRIEF, min_sources=6, max_sources=12, max_tool_calls=8)
    select = make_select_papers_tool(session)
    invented = choices([("ARXIV:1111.11111", "method")])
    assert select.invoke({"selections": invented, "note": None}).startswith("NOT ACCEPTED YET")
    final = select.invoke({"selections": invented, "note": None})
    assert final.startswith("REJECTED") and session.closed and session.selection is None and session.finished


# =========================================================================== scripted scout
def test_scripted_scout_selects_sources_and_logs_arxiv_only_when_s2_is_down(tmp_path):
    env = Env(tmp_path, s2="429")
    store = new_store()
    result = run_scout(
        store, make_gateway(scripted_answers()), ScoutOptions(scout="scripted"), session_factory=env.factory
    )
    sources = store.read_json(SOURCES_FILE, list[Source])
    assert [s.key for s in sources] == [f"S{n:02d}" for n in range(1, 8)] == [s.key for s in result.sources]
    assert all(s.title and s.year and s.url.startswith("https://arxiv.org/abs/") for s in sources)
    log = store.read_json(SEARCH_LOG_FILE)
    assert log["used_scout"] == "scripted" and log["fallback"] is None
    assert log["services"]["semantic_scholar"] == "unavailable (HTTP 429 after 5 attempts)"
    assert log["services"]["single_source_note"].endswith("this run used arXiv only.")
    assert log["venue"]["status"] == "not applied"
    tools = [(e["tool"], e["query"]) for e in log["queries"]]
    assert tools == [
        ("search_arxiv", "bitcoin price prediction"),
        ("search_papers", "bitcoin price prediction machine learning"),
        ("search_arxiv", "bitcoin price prediction machine learning"),
        ("search_arxiv", "bitcoin returns"),
    ]
    assert log["queries"][2]["note"].startswith("proposed for Semantic Scholar")
    candidates = store.read_json(CANDIDATES_FILE)
    assert {s.external_id for s in sources} <= {c["external_id"] for c in candidates}
    assert log["selection"]["composition"]["method"] == 5
    stage = store.read_manifest().stage_status["scout"]
    assert stage.status == "done" and set(stage.outputs) == {SOURCES_FILE, SEARCH_LOG_FILE, CANDIDATES_FILE}
    assert {c.prompt_id for c in calls(store)} == {ref("scout_queries"), ref("scout_rank")}


def test_scripted_scout_relaxes_the_venue_when_few_results_are_relevant(tmp_path):
    env = Env(tmp_path, s2="venue")
    store = new_store()
    run_scout(
        store, make_gateway(scripted_answers()), ScoutOptions(scout="scripted"), session_factory=env.factory
    )
    log = store.read_json(SEARCH_LOG_FILE)
    s2 = [e for e in log["queries"] if e["tool"] == "search_papers"]
    assert s2[0]["filters"]["venue"] == "ICAIF" and s2[0]["relevant"] == 1 and s2[0]["venue"] == "applied"
    assert s2[1]["relaxed_venue"] is True and "venue" not in s2[1]["filters"]
    assert "gave 1 relevant result(s) of 5" in s2[1]["relaxed_because"]
    assert log["venue"]["status"] == "relaxed"
    assert any(e.message.startswith("Venue ICAIF relaxed for") for e in store.read_events())


def test_scout_stage_is_reused_with_the_same_inputs(tmp_path):
    env = Env(tmp_path)
    store = new_store()
    gateway = make_gateway(scripted_answers())
    run_scout(store, gateway, ScoutOptions(scout="scripted"), session_factory=env.factory)
    lines = len(calls(store))
    again = run_scout(store, gateway, ScoutOptions(scout="scripted"), session_factory=env.factory)
    assert again.reused and len(calls(store)) == lines


# =========================================================================== agent scout
def agent_script(selection: list[tuple[str, str]] = GOOD_CHOICES) -> list[Any]:
    return [
        ("search_arxiv", {"query": "bitcoin price prediction", "date_from": "2018"}),
        ("search_arxiv", {"query": "bitcoin price volatility", "date_from": "2018"}),
        ("select_papers", {"selections": choices(selection), "note": "arXiv only; the venue did not apply."}),
        ("text", "should never be asked: the loop ends after the selection"),
    ]


def test_agent_selects_sources_and_every_turn_is_in_the_ledger(tmp_path):
    env = Env(tmp_path)
    store = new_store()
    model = ScriptedChatModel(script=agent_script())
    result = run_scout(
        store, make_gateway(), ScoutOptions(scout="agent"), session_factory=env.factory, chat_model=model
    )
    assert model.calls == 3  # search, search, select; the fourth turn was ended by code without a call
    assert all(b["parallel_tool_calls"] is False for b in model.bind_calls)
    assert [s.external_id for s in result.sources] == [pid.split(":")[1] for pid, _ in GOOD_CHOICES]
    lines = calls(store)
    assert len(lines) == 3
    assert {(c.node, c.role, c.model, c.prompt_id, c.cache_hit) for c in lines} == {
        ("scout", "agent", MINI, ref("scout_agent"), False)
    }
    usage = TokenUsage(input_tokens=1200, cached_input_tokens=400, output_tokens=150, reasoning_tokens=64)
    expected = cost_usd(config.price_for(MINI), usage)
    assert all(c.cost_usd == pytest.approx(expected) for c in lines)
    assert [c.cache_key for c in read_jsonl(ledger_path(), CallRecord)][-3:] == [c.cache_key for c in lines]
    log = store.read_json(SEARCH_LOG_FILE)
    assert log["used_scout"] == "agent" and log["agent"]["model_turns"] == 3
    assert log["agent"]["stopped_by_code_after_selection"] is True
    assert log["agent"]["tool_calls_used"] == 2 and log["agent"]["tool_calls_budget"] == 8
    assert log["selection"]["note"] == "arXiv only; the venue did not apply."
    transcript = store.read_json(AGENT_MESSAGES_FILE)
    assert transcript[0]["type"] == "system" and "literature scout" in transcript[0]["data"]["content"]
    assert [m["type"] for m in transcript[1:]] == ["human", "ai", "tool", "ai", "tool", "ai", "tool"]
    turns = [e for e in store.read_events() if e.message.startswith("Agent turn")]
    assert [t.data["tool_calls"][0]["name"] for t in turns] == [
        "search_arxiv",
        "search_arxiv",
        "select_papers",
    ]


def test_rerunning_the_agent_replays_its_turns_from_the_cache_at_no_cost(tmp_path):
    env = Env(tmp_path)
    run_scout(
        new_store(),
        make_gateway(),
        ScoutOptions(scout="agent"),
        session_factory=env.factory,
        chat_model=ScriptedChatModel(script=agent_script()),
    )
    store = new_store()
    idle = ScriptedChatModel(script=[])  # raises if it is ever asked
    result = run_scout(
        store, make_gateway(), ScoutOptions(scout="agent"), session_factory=env.factory, chat_model=idle
    )
    assert idle.calls == 0 and len(result.sources) == 7
    lines = calls(store)
    assert len(lines) == 3 and all(c.cache_hit and c.cost_usd == 0 for c in lines)


def test_an_agent_that_never_calls_select_papers_falls_back_to_scripted(tmp_path):
    env = Env(tmp_path)
    store = new_store()
    model = ScriptedChatModel(
        script=[("search_arxiv", {"query": "bitcoin price prediction"}), ("text", "Here are some papers.")]
    )
    result = run_scout(
        store,
        make_gateway(scripted_answers()),
        ScoutOptions(scout="agent"),
        session_factory=env.factory,
        chat_model=model,
    )
    log = store.read_json(SEARCH_LOG_FILE)
    assert log["used_scout"] == "scripted" and log["fallback"]["kind"] == "no_selection"
    assert "without a registered selection" in log["fallback"]["reason"]
    assert log["agent"]["queries"][0]["query"] == "bitcoin price prediction"  # the agent's own search is kept
    assert len(result.sources) == 7
    failure = [f for f in failures() if f["type"] == "agent_fallback"]
    assert (
        len(failure) == 1 and failure[0]["run_id"] == store.run_id and failure[0]["detected_by"] == "runtime"
    )
    assert log["fallback"]["failure_id"] == failure[0]["id"]
    assert {c.prompt_id for c in calls(store)} == {
        ref("scout_agent"),
        ref("scout_queries"),
        ref("scout_rank"),
    }


def test_the_step_limit_ends_the_agent_and_the_scripted_scout_takes_over(tmp_path):
    env = Env(tmp_path)
    store = new_store()
    model = ScriptedChatModel(
        script=[lambda messages: ("search_arxiv", {"query": f"bitcoin q{len(messages)}"})]
    )
    run_scout(
        store,
        make_gateway(scripted_answers()),
        ScoutOptions(scout="agent", recursion_limit=9),
        session_factory=env.factory,
        chat_model=model,
    )
    log = store.read_json(SEARCH_LOG_FILE)
    assert log["fallback"]["kind"] == "recursion_limit" and "recursion_limit=9" in log["fallback"]["reason"]
    assert log["used_scout"] == "scripted"


def test_a_failed_model_call_of_the_agent_falls_back(tmp_path):
    env = Env(tmp_path)
    store = new_store()
    model = ScriptedChatModel(script=[("raise", ValueError("unexpected reply shape"))])
    run_scout(
        store,
        make_gateway(scripted_answers()),
        ScoutOptions(scout="agent"),
        session_factory=env.factory,
        chat_model=model,
    )
    log = store.read_json(SEARCH_LOG_FILE)
    assert log["fallback"]["kind"] == "model_error" and "unexpected reply shape" in log["fallback"]["reason"]
    failed = [c for c in calls(store) if c.prompt_id == ref("scout_agent")]
    assert [c.status for c in failed] == ["error"] and failed[0].cost_usd == 0


def test_an_invented_id_is_removed_and_logged_as_a_failure_case(tmp_path):
    env = Env(tmp_path)
    store = new_store()
    model = ScriptedChatModel(script=agent_script([*GOOD_CHOICES, ("ARXIV:2999.00001", "method")]))
    result = run_scout(
        store, make_gateway(), ScoutOptions(scout="agent"), session_factory=env.factory, chat_model=model
    )
    assert len(result.sources) == 7
    log = store.read_json(SEARCH_LOG_FILE)
    assert log["selection"]["attempts"][0]["unknown_ids"] == ["ARXIV:2999.00001"]
    assert any("ARXIV:2999.00001" in w for w in log["selection"]["warnings"])
    assert any("ARXIV:2999.00001" in f["summary"] for f in failures())


def test_the_agent_sees_the_budget_refusal_and_still_selects(tmp_path):
    env = Env(tmp_path)
    store = new_store(mode="quick")  # quick: 4-5 sources, 6 tool calls
    script = [("search_arxiv", {"query": f"bitcoin topic {i}"}) for i in range(7)]
    script.append(("select_papers", {"selections": choices(GOOD_CHOICES[:5]), "note": None}))
    model = ScriptedChatModel(script=script)
    result = run_scout(
        store,
        make_gateway(),
        ScoutOptions(scout="agent", mode="quick"),
        session_factory=env.factory,
        chat_model=model,
    )
    assert len(result.sources) == 5
    tool_messages = [m for m in model.seen[-1] if m.type == "tool"]
    assert BUDGET_USED_UP in tool_messages[-1].content
    log = store.read_json(SEARCH_LOG_FILE)
    assert [e["refused"] for e in log["queries"]] == [False] * 6 + [True]


def test_semantic_scholar_outage_is_reported_once_and_arxiv_used(tmp_path):
    env = Env(tmp_path, s2="429")
    store = new_store()
    script = [
        ("search_papers", {"query": "bitcoin price prediction", "venue": "ICAIF", "year_from": 2018}),
        ("search_papers", {"query": "bitcoin price prediction", "year_from": 2018}),
        *agent_script(),
    ]
    model = ScriptedChatModel(script=script)
    run_scout(
        store, make_gateway(), ScoutOptions(scout="agent"), session_factory=env.factory, chat_model=model
    )
    log = store.read_json(SEARCH_LOG_FILE)
    first, second = log["queries"][:2]
    assert first["error"].startswith("SourceUnavailable") and second["error"].startswith("skipped")
    assert second["venue"] == "relaxed"
    s2_requests = len(env.s2_server.requests)
    assert s2_requests == 5  # one request plus four retries, then the session stopped asking
    notices = [e.message for e in store.read_events() if e.message.startswith("Semantic Scholar unavailable")]
    assert len(notices) == 1
    assert log["services"]["semantic_scholar"].startswith("unavailable")


# =========================================================================== gateway booking
def test_call_external_books_caches_and_respects_the_cap(monkeypatch):
    gateway = make_gateway()
    sent: list[int] = []

    def send() -> ExternalReply:
        sent.append(1)
        return ExternalReply(output={"answer": 1}, usage=TokenUsage(input_tokens=100, output_tokens=10))

    output, record = gateway.call_external(
        role="agent", prompt_id="scout_agent", request={"messages": ["hi"]}, send=send, input_chars=10
    )
    again, hit = gateway.call_external(
        role="agent", prompt_id="scout_agent", request={"messages": ["hi"]}, send=send, input_chars=10
    )
    assert output == again == {"answer": 1} and sent == [1]
    assert record.cost_usd > 0 and not record.cache_hit and hit.cache_hit and hit.cost_usd == 0
    assert record.prompt_id == ref("scout_agent") and record.role == "agent"
    monkeypatch.setenv("PAPERTRAIL_TOTAL_BUDGET_USD", "0.00001")
    with pytest.raises(BudgetExceeded):
        gateway.call_external(
            role="agent", prompt_id="scout_agent", request={"other": 1}, send=send, input_chars=10
        )
    assert sent == [1] and len(read_jsonl(ledger_path())) == 2


def test_call_external_retries_rate_limits_and_books_truncation():
    gateway = make_gateway()
    replies: list[Any] = [
        ModelRateLimitError("429"),
        ExternalReply(output=[1], usage=TokenUsage(10, 0, 5, 0)),
    ]

    def send() -> ExternalReply:
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    output, _ = gateway.call_external(
        role="agent", prompt_id="scout_agent", request={"a": 1}, send=send, input_chars=5
    )
    assert output == [1]
    assert [r.status for r in read_jsonl(ledger_path(), CallRecord)] == ["rate_limited", "ok"]

    def truncated() -> ExternalReply:
        return ExternalReply(output=[2], usage=TokenUsage(10, 0, 4000, 3900), finish_reason="length")

    with pytest.raises(LLMOutputTruncated):
        gateway.call_external(
            role="agent", prompt_id="scout_agent", request={"b": 1}, send=truncated, input_chars=5
        )
    last = read_jsonl(ledger_path(), CallRecord)[-1]
    assert last.status == "truncated" and last.cost_usd > 0
    with pytest.raises(LLMOutputTruncated):  # not cached: asked again
        gateway.call_external(
            role="agent", prompt_id="scout_agent", request={"b": 1}, send=truncated, input_chars=5
        )

    def broken() -> ExternalReply:
        raise ValueError("bad")

    with pytest.raises(LLMCallError):
        gateway.call_external(
            role="agent", prompt_id="scout_agent", request={"c": 1}, send=broken, input_chars=5
        )


def test_request_identity_ignores_langchain_message_ids():
    from langchain_core.messages import AIMessage, ToolMessage

    a = AIMessage(content="", tool_calls=[{"name": "t", "args": {"q": 1}, "id": "call_1"}], id="run-1")
    b = AIMessage(content="", tool_calls=[{"name": "t", "args": {"q": 1}, "id": "call_1"}], id="run-2")
    assert canonical_message(a) == canonical_message(b)
    tool_a = ToolMessage(content="x", tool_call_id="call_1", id="u1")
    tool_b = ToolMessage(content="x", tool_call_id="call_1", id="u2")
    assert canonical_message(tool_a) == canonical_message(tool_b)


def _completion(tool: str | None, args: dict[str, Any] | None = None, *, n: int = 1) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": None if tool else "done", "refusal": None}
    if tool:
        message["tool_calls"] = [
            {"id": f"call_{n}", "type": "function", "function": {"name": tool, "arguments": json.dumps(args)}}
        ]
    return {
        "id": f"chatcmpl-{n}",
        "object": "chat.completion",
        "created": 1,
        "model": "gpt-5.4-mini-test",
        "choices": [{"index": 0, "finish_reason": "tool_calls" if tool else "stop", "message": message}],
        "usage": {
            "prompt_tokens": 900,
            "completion_tokens": 120,
            "total_tokens": 1020,
            "prompt_tokens_details": {"cached_tokens": 512},
            "completion_tokens_details": {"reasoning_tokens": 64},
        },
    }


def test_the_real_chat_model_class_works_offline_and_sends_no_parallel_tool_calls(tmp_path):
    """create_agent with the gateway's own ChatOpenAI (offline HTTP): request body and booked usage."""
    env = Env(tmp_path)
    bodies: list[dict[str, Any]] = []
    answers = [
        _completion("search_arxiv", {"query": "bitcoin price prediction"}, n=1),
        _completion("search_arxiv", {"query": "bitcoin price volatility"}, n=2),
        _completion("select_papers", {"selections": choices(GOOD_CHOICES), "note": None}, n=3),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json=answers.pop(0))

    backend = LangChainBackend(
        model_kwargs={
            "api_key": "sk-offline-test-0000",
            "http_client": httpx.Client(transport=httpx.MockTransport(handler)),
        }
    )
    gateway = LLMGateway(backend=backend, capabilities=CAPS, warn=lambda _m: None)
    store = new_store()
    result = run_scout(store, gateway, ScoutOptions(scout="agent"), session_factory=env.factory)
    assert len(result.sources) == 7 and len(bodies) == 3
    body = bodies[0]
    assert body["model"] == "gpt-5.4-mini" and body["parallel_tool_calls"] is False
    assert body["reasoning_effort"] == "none"  # tools on Chat Completions need "none" (D-049)
    assert [t["function"]["name"] for t in body["tools"]] == ["search_arxiv", "get_paper", "select_papers"]
    assert body["messages"][0]["role"] == "system" and body["messages"][1]["role"] == "user"
    assert bodies[1]["messages"][-1]["role"] == "tool"
    lines = calls(store)
    assert [(c.input_tokens, c.cached_input_tokens, c.output_tokens, c.reasoning_tokens) for c in lines] == [
        (900, 512, 120, 64)
    ] * 3
    assert lines[0].cost_usd == pytest.approx((388 * 0.75 + 512 * 0.075 + 120 * 4.5) / 1e6)


# =========================================================================== the command
def test_scout_command_prints_sources_evidence_queries_and_cost(tmp_path, capsys):
    env = Env(tmp_path, s2="429")
    brief_file = config.TASKS_DIR / "dev" / "DEV-01.yaml"
    code = run_scout_command(
        brief_file,
        scout="agent",
        gateway=make_gateway(scripted_answers()),
        session_factory=env.factory,
        chat_model=ScriptedChatModel(
            script=[
                ("search_papers", {"query": "bitcoin price prediction", "venue": "ICAIF", "year_from": 2018}),
                *agent_script(),
            ]
        ),
    )
    out = capsys.readouterr().out
    assert code == 0
    run_id = re.search(r"^Run (\S+) \(task DEV-01, mode full, scout agent\)", out, flags=re.M).group(1)
    store = RunStore.open(run_id)
    assert store.read_manifest().status == "interrupted"
    assert "Semantic Scholar: unavailable (HTTP 429 after 5 attempts)" in out
    assert "this run used arXiv only" in out
    assert "Selected 7 sources" in out and "S07" in out and "https://arxiv.org/abs/2001.03099" in out
    assert re.search(r"Evidence: 7 kept \(all verbatim: True\), 0 dropped", out)
    assert re.search(
        r"Cost: scout \$\d+\.\d{6} \(4 calls, 0 from the cache\); read \$\d+\.\d{6} \(7 calls", out
    )
    assert "Time:" in out
    stages = store.read_manifest().stage_status
    assert [name for name in stages] == ["intake", "scout", "read"]
    assert all(stage.status == "done" for stage in stages.values())


def test_scout_command_rejects_a_bad_brief(tmp_path, capsys):
    bad = tmp_path / "DEV-77.yaml"
    bad.write_text("task_id: DEV-77\nsplit: dev\n", encoding="utf-8")
    assert run_scout_command(bad, scout="scripted") == 2
    assert "cannot use the brief" in capsys.readouterr().err


def test_read_runs_on_the_scout_output(tmp_path):
    env = Env(tmp_path)
    store = new_store()
    gateway = make_gateway(scripted_answers())
    run_scout(store, gateway, ScoutOptions(scout="scripted"), session_factory=env.factory)
    result = run_read(store, gateway)
    assert len(result.evidence) == 7 and all(e.verbatim_ok for e in result.evidence)
    assert [e.id for e in result.evidence][:2] == ["E01-1", "E02-1"]


class LengthAwareFeeds(FeedServer):
    """arXiv stand-in: a query with more than three ``abs:`` terms gets the real empty answer captured in
    the first real scripted run (arxiv_no_results.xml); shorter queries get the frozen feeds in turn."""

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.params["search_query"].count("abs:") > 3:
            return ok_atom("arxiv_no_results.xml")
        short = [r for r in self.requests if r.url.params["search_query"].count("abs:") <= 3]
        return ok_atom(self.feeds[(len(short) - 1) % len(self.feeds)])


def test_a_long_arxiv_query_without_results_is_broadened_once_and_logged(tmp_path):
    env = Env(tmp_path)
    env.arxiv_server = LengthAwareFeeds()
    fake = scripted_answers().set_output(
        "scout_queries",
        ScoutQueriesDraft(
            queries=[
                SearchQueryDraft(
                    query="bitcoin short horizon return forecasting machine learning", source="arxiv"
                ),
                SearchQueryDraft(query="bitcoin price prediction", source="arxiv"),
            ]
        ),
    )
    store = new_store()
    run_scout(store, make_gateway(fake), ScoutOptions(scout="scripted"), session_factory=env.factory)
    log = store.read_json(SEARCH_LOG_FILE)
    first, broadened, second = log["queries"]
    assert first["returned"] == 0 and first["total"] == 0
    assert broadened["query"] == "bitcoin short horizon"
    assert broadened["broadened_from"] == "bitcoin short horizon return forecasting machine learning"
    assert broadened["returned"] == 5 and second["query"] == "bitcoin price prediction"
    assert "broadened_from" not in second  # 3 keywords: never broadened
    assert any(e.message.startswith("Broadened 'bitcoin short horizon return") for e in store.read_events())


def test_arxiv_only_is_not_claimed_when_semantic_scholar_answered_before_it_failed(tmp_path):
    """Regression (step 05, run 20261203-191023-dev-01-8757): S2 answered two searches and then 429'd, and
    the log still said "this run used arXiv only" although half of the sources came from S2."""
    env = Env(tmp_path)
    venue_answer = httpx.Response(200, content=raw_s2_venue(), headers={"content-type": "application/json"})
    env.s2_server = Server(venue_answer, s2_429())  # first request answered, every later one 429
    store = new_store()
    script = [
        ("search_papers", {"query": "bitcoin price prediction", "venue": "ICAIF", "year_from": 2018}),
        ("search_papers", {"query": "bitcoin return prediction", "year_from": 2018}),
        *agent_script(),
    ]
    run_scout(
        store,
        make_gateway(),
        ScoutOptions(scout="agent"),
        session_factory=env.factory,
        chat_model=ScriptedChatModel(script=script),
    )
    services = store.read_json(SEARCH_LOG_FILE)["services"]
    assert services["semantic_scholar_searches_answered"] == 1
    assert (
        services["semantic_scholar"] == "used for 1 search(es), then unavailable (HTTP 429 after 5 attempts)"
    )
    assert "answered 1 search(es), then became unavailable" in services["single_source_note"]
    assert "this run used arXiv only" not in services["single_source_note"]
    notices = [e.message for e in store.read_events() if e.message.startswith("Semantic Scholar unavailable")]
    assert notices == [
        "Semantic Scholar unavailable (HTTP 429 after 5 attempts): it answered 1 search(es) before; "
        "the rest of this run uses arXiv only"
    ]
