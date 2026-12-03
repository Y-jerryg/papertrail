"""Step 06: the ideate stage (ideation checks, re-ask, novelty check, new sources) and the run-data accessor.

Offline: model answers come from FakeLLM; the novelty searches are answered by the frozen real arXiv captures
of step 04 (``tests/fixtures/literature/``) or bare HTTP 429s for Semantic Scholar, through
``httpx.MockTransport``."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from papertrail import config, llm
from papertrail.llm import LLMGateway
from papertrail.nodes import run_data
from papertrail.nodes.ideate import (
    IDEAS_FILE,
    IDEATION_REPORT_FILE,
    NOVELTY_EVIDENCE_FILE,
    NOVELTY_FILE,
    NOVELTY_SOURCES_FILE,
    IdeateError,
    run_ideate,
    unknown_names,
)
from papertrail.nodes.intake import start_run
from papertrail.nodes.read import run_read
from papertrail.schemas import Brief, CallRecord, Evidence, Source, make_source_key
from papertrail.store import CALLS_FILE, ArchiveError, RunStore, file_sha256, read_jsonl
from papertrail.tools import arxiv
from papertrail.tools.literature import PaperRecord
from tests.fake_llm import FakeLLM
from tests.samples import make_idea
from tests.test_literature import captured
from tests.test_scout import CAPS, Env, FeedServer

BRIEF = Brief(
    task_id="DEV-01",
    area="Short-horizon Bitcoin return and price-direction forecasting with machine learning",
    target_venue="ICAIF",
    year_from=2018,
    constraints=["Public data only", "Feasible for one graduate student"],
)
GIVEN_IDEA = (
    "Many reported gains in Bitcoin direction forecasting may come from look-ahead leakage; re-evaluate "
    "model families under walk-forward splits with an embargo and compare them with a random walk."
)
REFINE_BRIEF = Brief(
    task_id="DEV-02",
    area="Evaluation methodology for Bitcoin price-direction forecasting",
    given_idea=GIVEN_IDEA,
    year_from=2018,
    constraints=["Public data only"],
)
SCOUT_HASH = "ab" * 32
# arxiv_keywords.xml: 2001.03099, 2204.13102, 2412.02148 become the sources S01-S03; 1909.01268 and
# 2405.08089 are in the feed but not sources. arxiv_category.xml: 1812.09452, 2607.26188, 2301.10117,
# 1707.07977, 1707.07618 (none is a source).
NOVELTY_FEEDS = ("arxiv_keywords.xml", "arxiv_category.xml")


def feed_records(name: str) -> list[PaperRecord]:
    papers, _, _ = arxiv.parse_feed(captured(name))
    return papers


def first_sentence_evidence(request: llm.BackendRequest) -> dict[str, Any]:
    text = request.messages[0][1].split('"""')[1]
    first = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
    return {"items": [{"quote": first, "kind": "finding", "paraphrase": "The paper's first statement."}]}


def make_gateway(fake: FakeLLM) -> LLMGateway:
    return LLMGateway(backend=fake, capabilities=CAPS, sleep=lambda _s: None, warn=lambda _m: None)


def scouted_store(brief: Brief = BRIEF, *, sources: int = 3) -> RunStore:
    """A run as `papertrail scout` leaves it: sources (S01-S03 from a frozen arXiv feed), the scout's
    candidate pool, the scout stage done, and evidence E01-1, E02-1, E03-1 from the read stage."""
    store = start_run(brief, mode="full")
    records = feed_records("arxiv_keywords.xml")
    chosen = [
        r.to_source(make_source_key(n), selected_reason="test") for n, r in enumerate(records[:sources], 1)
    ]
    store.write_json("sources.json", chosen, schema=list[Source])
    store.write_json("candidates.json", records, schema=list[PaperRecord])
    store.stage_done("scout", input_hash=SCOUT_HASH, outputs=["sources.json", "candidates.json"])
    run_read(store, make_gateway(FakeLLM({"evidence_extract": first_sentence_evidence})))
    return store


def idea(title: str, ids: list[str], **fields: Any) -> dict[str, Any]:
    data = {
        "title": title,
        "one_line": f"{title} beats a random walk in directional accuracy on daily Bitcoin data.",
        "gap": "The cited papers report accuracy without a walk-forward protocol.",
        "gap_evidence_ids": ids,
        "method_sketch": "Train gradient boosting on daily Bitcoin returns and compare with a random walk.",
        "planned_evaluation": "Directional accuracy against a random walk on public daily prices.",
        "risks": ["The edge may vanish after costs.", "A similar study may exist."],
    }
    return {**data, **fields}


IDEAS = {
    "ideas": [
        idea("Idea A", ["E01-1"]),
        idea("Idea B", ["E02-1", "E03-1"]),
        idea("Idea C", ["E03-1"]),
    ],
    "note": None,
}
QUERIES = {"queries": ["bitcoin price prediction", "bitcoin network analysis"]}


def shown_keys(request: llm.BackendRequest) -> list[str]:
    return re.findall(r"^(S\d{2,3}) \|", request.messages[0][1], flags=re.M)


def judge_new_first(request: llm.BackendRequest) -> dict[str, Any]:
    keys = shown_keys(request)
    new = [k for k in keys if int(k[1:]) > 3]
    return {
        "status": "related_work_exists",
        "closest_prior": [new[0], keys[0]] if new else keys[:1],
        "rationale": "The first new paper also predicts Bitcoin prices; the idea differs in its evaluation.",
        "score": 4,
    }


def answers(**overrides: Any) -> FakeLLM:
    outputs: dict[str, Any] = {
        "ideate": IDEAS,
        "novelty_queries": QUERIES,
        "novelty_judge": judge_new_first,
        "evidence_extract": first_sentence_evidence,
    }
    outputs.update(overrides)
    return FakeLLM(outputs)


def novelty_env(tmp_path: Path, *, feeds: tuple[str, ...] = NOVELTY_FEEDS, s2: str = "off") -> Env:
    env = Env(tmp_path, s2=s2)
    env.arxiv_server = FeedServer(feeds)
    return env


def ideate(store: RunStore, fake: FakeLLM, env: Env, **kwargs: Any):
    return run_ideate(store, make_gateway(fake), session_factory=env.factory, **kwargs)


def prompts_sent(fake: FakeLLM) -> list[str]:
    return [r.prompt_id for r in fake.requests]


def failures() -> list[dict[str, Any]]:
    return read_jsonl(config.failures_file(), missing_ok=True)


# =========================================================================== ideation checks
def test_three_ideas_get_ids_origins_and_a_novelty_check_each(tmp_path):
    store = scouted_store()
    fake = answers()
    result = ideate(store, fake, novelty_env(tmp_path))
    assert [i.id for i in result.ideas] == ["I1", "I2", "I3"]
    assert all(i.origin == "generated" and i.novelty is not None for i in result.ideas)
    assert prompts_sent(fake).count("ideate") == 1
    assert prompts_sent(fake).count("novelty_queries") == 3 and prompts_sent(fake).count("novelty_judge") == 3
    ideate_request = next(r for r in fake.requests if r.prompt_id == "ideate")
    text = ideate_request.messages[0][1]
    assert "Constraints: Public data only; Feasible for one graduate student" in text
    assert re.search(r'^E01-1 \| S01 \| finding \| The paper\'s first statement\. \| "', text, flags=re.M)
    stored = store.read_json(IDEAS_FILE)
    assert [i["novelty"]["status"] for i in stored] == ["related_work_exists"] * 3
    stage = store.read_manifest().stage_status["ideate"]
    assert stage.status == "done" and set(stage.outputs) == {
        IDEAS_FILE,
        IDEATION_REPORT_FILE,
        NOVELTY_FILE,
        NOVELTY_SOURCES_FILE,
        NOVELTY_EVIDENCE_FILE,
        "novelty_evidence_report.json",
    }
    lines = store.read_jsonl(CALLS_FILE, CallRecord)
    roles = {(c.prompt_id.split("@")[0], c.role) for c in lines if c.node == "ideate"}
    assert ("ideate", "writer") in roles and ("novelty_judge", "judge") in roles


def test_an_idea_citing_a_missing_evidence_id_is_re_asked_once_and_then_dropped(tmp_path):
    store = scouted_store()
    bad = {"ideas": [idea("Idea A", ["E01-1"]), idea("Idea B", ["E09-9"])], "note": None}
    fake = answers(ideate=bad)  # the same answer both times: the re-ask does not fix it
    result = ideate(store, fake, novelty_env(tmp_path))
    ideate_requests = [r for r in fake.requests if r.prompt_id == "ideate"]
    assert len(ideate_requests) == 2  # asked once more, not more
    retry = ideate_requests[1].messages
    assert [role for role, _ in retry] == ["user", "assistant", "user"]
    assert "E09-9" in retry[1][1]  # the previous reply, as JSON
    assert "cites E09-9, which is not in the evidence table" in retry[2][1]
    assert [i.title for i in result.ideas] == ["Idea A"] and result.ideas[0].id == "I1"
    report = store.read_json(IDEATION_REPORT_FILE)
    assert [a["attempt"] for a in report["attempts"]] == [1, 2]
    assert report["dropped"][0]["position"] == 2 and "E09-9" in report["dropped"][0]["problems"][0]
    dropped = [f for f in failures() if "dropped after one re-ask" in f["summary"]]
    assert len(dropped) == 1 and dropped[0]["detected_by"] == "guard" and dropped[0]["stage"] == "ideate"
    assert any(e.message.startswith("Dropped idea 2 ('Idea B')") for e in store.read_events())


def test_a_re_ask_that_fixes_the_ids_keeps_every_idea(tmp_path):
    store = scouted_store()
    bad = {"ideas": [idea("Idea A", ["E01-1"]), idea("Idea B", ["E9-1"])], "note": None}
    fixed = {"ideas": [idea("Idea A", ["E01-1"]), idea("Idea B", ["E02-1"])], "note": None}
    fake = answers()
    fake.set_output("ideate", bad, fixed)
    result = ideate(store, fake, novelty_env(tmp_path))
    assert [i.title for i in result.ideas] == ["Idea A", "Idea B"]
    assert result.ideas[1].gap_evidence_ids == ["E02-1"]
    report = store.read_json(IDEATION_REPORT_FILE)
    assert report["dropped"] == [] and report["attempts"][1]["problems"] == []
    assert not [f for f in failures() if f["stage"] == "ideate"]


def test_a_gap_without_evidence_ids_is_a_problem_too(tmp_path):
    store = scouted_store()
    fake = answers(ideate={"ideas": [idea("Idea A", ["E01-1"]), idea("Idea B", [])], "note": None})
    result = ideate(store, fake, novelty_env(tmp_path))
    assert [i.title for i in result.ideas] == ["Idea A"]
    assert "gap_evidence_ids is empty" in store.read_json(IDEATION_REPORT_FILE)["dropped"][0]["problems"][0]


def test_no_usable_idea_fails_the_stage(tmp_path):
    store = scouted_store()
    fake = answers(ideate={"ideas": [idea("Idea A", ["E07-1"])], "note": None})
    with pytest.raises(IdeateError, match="no idea survived"):
        ideate(store, fake, novelty_env(tmp_path))
    assert store.read_manifest().stage_status["ideate"].status == "failed"
    assert not store.exists(IDEAS_FILE)


def test_refine_restates_the_users_idea_first(tmp_path):
    store = scouted_store(REFINE_BRIEF)
    refined = {
        "ideas": [
            idea("Leakage audit of Bitcoin direction forecasts", ["E01-1"]),
            idea("Variant", ["E02-1"]),
        ],
        "note": None,
    }
    fake = answers(idea_refine=refined)
    result = ideate(store, fake, novelty_env(tmp_path))
    assert [(i.id, i.origin) for i in result.ideas] == [("I1", "user_given"), ("I2", "user_refined")]
    assert "ideate" not in prompts_sent(fake)
    request = next(r for r in fake.requests if r.prompt_id == "idea_refine")
    assert "The student's idea: Many reported gains" in request.messages[0][1]
    assert store.read_json(IDEATION_REPORT_FILE)["mode"] == "refine"


def test_refine_fails_when_the_users_own_idea_cannot_be_grounded(tmp_path):
    store = scouted_store(REFINE_BRIEF)
    refined = {"ideas": [idea("Leakage audit", ["E12-3"]), idea("Variant", ["E02-1"])], "note": None}
    with pytest.raises(IdeateError, match="restatement of the user's idea"):
        ideate(store, answers(idea_refine=refined), novelty_env(tmp_path))


def test_names_missing_from_evidence_titles_and_brief_are_warned_not_removed():
    corpus = "bitcoin price prediction with lstm networks on daily data; random walk baseline"
    candidate = make_idea(
        title="LSTM versus XGBoost for Bitcoin direction",
        one_line="On Binance data, an LSTM beats XGBoost and a random walk.",
        method_sketch="We train LSTMs and XGBoost on Kaggle prices. Use CNN-LSTM as a check.",
        risks=["Results may depend on the exchange.", "Binance data may have gaps."],
    )
    assert unknown_names(candidate, corpus) == ["XGBoost", "Binance", "Kaggle", "CNN-LSTM"]


def test_our_own_ids_and_generic_metric_names_are_not_warned_about():
    """Regression (first real run, 20261203-195706-dev-01-b224): the warnings listed the evidence ids that
    the model wrote into the gap (E01-3 ...) and BTC, AUC, F1 and Sharpe."""
    corpus = "bitcoin direction prediction with logistic regression"
    candidate = make_idea(
        gap="Single splits only (Evidence: E01-3, E03-3; see S03 and I2).",
        planned_evaluation="Daily BTC/USD prices; accuracy, AUC, F1 and the Sharpe ratio after costs.",
    )
    assert unknown_names(candidate, corpus) == []


def test_a_query_with_too_many_keywords_is_re_asked_once(tmp_path):
    """Regression (first real run): novelty queries of 10 to 15 keywords found nothing on arXiv."""
    store = scouted_store()
    long = {
        "queries": ["bitcoin short horizon direction forecasting machine learning trading costs", "bitcoin"]
    }
    fake = answers(ideate={"ideas": [idea("Idea A", ["E01-1"])], "note": None})
    fake.set_output("novelty_queries", long, QUERIES)
    ideate(store, fake, novelty_env(tmp_path))
    asked = [r for r in fake.requests if r.prompt_id == "novelty_queries"]
    assert len(asked) == 2
    problems = asked[1].messages[2][1]
    assert (
        "query 1 ('bitcoin short horizon direction forecasting machine learning trading costs') has 9"
        in problems
    )
    assert "query 2 ('bitcoin') has 1 keyword(s); use 2 to 4" in problems
    novelty = store.read_json(NOVELTY_FILE)
    assert novelty["ideas"][0]["queries"] == QUERIES["queries"] and novelty["ideas"][0]["warnings"] == []
    assert [q["query"] for q in novelty["queries"]] == QUERIES["queries"]


class WordAwareFeeds(FeedServer):
    """arXiv stand-in: a query with abs:embargo gets the real empty answer (arxiv_no_results.xml); any other
    query gets the frozen feeds in turn."""

    def __call__(self, request):
        from tests.test_literature import ok_atom

        self.requests.append(request)
        if "abs:embargo" in request.url.params["search_query"]:
            return ok_atom("arxiv_no_results.xml")
        served = [r for r in self.requests if "abs:embargo" not in r.url.params["search_query"]]
        return ok_atom(self.feeds[(len(served) - 1) % len(self.feeds)])


def test_a_novelty_query_without_results_is_retried_without_one_keyword_at_a_time(tmp_path):
    """Regression (DEV-02, 20261203-200557-dev-02-d0eb): 'bitcoin leakage embargo evaluation' found nothing,
    and keeping its first three keywords kept 'embargo'; leaving out one keyword at a time finds papers."""
    store = scouted_store()
    env = novelty_env(tmp_path)
    env.arxiv_server = WordAwareFeeds(("arxiv_category.xml",))
    queries = {"queries": ["bitcoin leakage embargo evaluation", "bitcoin price prediction"]}
    fake = answers(ideate={"ideas": [idea("Idea A", ["E01-1"])], "note": None}, novelty_queries=queries)
    ideate(store, fake, env)
    log = store.read_json(NOVELTY_FILE)["queries"]
    assert [(q["query"], q["returned"]) for q in log] == [
        ("bitcoin leakage embargo evaluation", 0),
        ("bitcoin leakage embargo", 0),
        ("bitcoin leakage evaluation", 5),
        ("bitcoin price prediction", 5),
    ]
    assert log[1]["broadened_from"] == log[2]["broadened_from"] == "bitcoin leakage embargo evaluation"
    assert "run again without 'embargo'" in log[2]["broadened_because"]
    compared = store.read_json(NOVELTY_FILE)["ideas"][0]["compared"]
    assert any(c["paper_id"] == "ARXIV:1812.09452" for c in compared)  # found by the broadened query


def test_likely_already_done_with_a_high_score_is_re_asked_once(tmp_path):
    """Regression (first real run): an idea judged likely_already_done got 4/5, and the rationale itself
    named the substantial difference."""
    store = scouted_store()
    contradictory = {
        "status": "likely_already_done",
        "closest_prior": ["S01"],
        "rationale": "Same data.",
        "score": 4,
    }
    consistent = {
        "status": "related_work_exists",
        "closest_prior": ["S01"],
        "rationale": "Same data.",
        "score": 4,
    }
    fake = answers(ideate={"ideas": [idea("Idea A", ["E01-1"])], "note": None})
    fake.set_output("novelty_judge", contradictory, consistent)
    result = ideate(store, fake, novelty_env(tmp_path))
    judged = [r for r in fake.requests if r.prompt_id == "novelty_judge"]
    assert len(judged) == 2 and "status likely_already_done contradicts score 4/5" in judged[1].messages[2][1]
    assert result.ideas[0].novelty.status == "related_work_exists"  # type: ignore[union-attr]


def test_warnings_reach_the_report_and_the_idea_is_kept(tmp_path):
    store = scouted_store()
    fake = answers(
        ideate={"ideas": [idea("Idea A", ["E01-1"], method_sketch="Use Binance order books.")], "note": None}
    )
    result = ideate(store, fake, novelty_env(tmp_path))
    assert len(result.ideas) == 1
    entry = store.read_json(IDEATION_REPORT_FILE)["ideas"][0]
    assert entry["unknown_names"] == ["Binance"] and "Binance" in entry["warnings"][0]


# =========================================================================== novelty check
def test_novelty_neighbours_get_new_keys_and_only_closest_prior_joins_the_sources(tmp_path):
    store = scouted_store()
    scout_fingerprint = store.read_manifest().stage_status["scout"].outputs["sources.json"]
    read_record = store.read_manifest().stage_status["read"]
    fake = answers()
    result = ideate(store, fake, novelty_env(tmp_path))
    judge = next(r for r in fake.requests if r.prompt_id == "novelty_judge")
    # Search results interleaved (query 1, query 2, ...); sources keep their keys, new papers get S04 ...
    assert shown_keys(judge) == ["S01", "S04", "S02", "S05", "S03", "S06", "S07", "S08"]
    assert "\nS04 | 2018 | " in judge.messages[0][1]
    assert [i.novelty.closest_prior for i in result.ideas] == [["S04", "S01"]] * 3  # type: ignore[union-attr]
    new_sources = store.read_json(NOVELTY_SOURCES_FILE, list[Source])
    assert [(s.key, s.external_id) for s in new_sources] == [("S04", "1812.09452")]
    assert "novelty check of I1, I2, I3" in new_sources[0].selected_reason
    assert [e.id for e in store.read_json(NOVELTY_EVIDENCE_FILE, list[Evidence])] == ["E04-1"]
    # The scout's files are untouched, so the scout and read stages stay reusable.
    assert file_sha256(store.path("sources.json")) == scout_fingerprint
    assert store.check_reuse("scout", input_hash=SCOUT_HASH).reusable
    assert store.check_reuse("read", input_hash=read_record.input_hash).reusable  # type: ignore[arg-type]
    # Later stages read the union.
    assert [s.key for s in run_data.run_sources(store)] == ["S01", "S02", "S03", "S04"]
    assert [e.id for e in run_data.run_evidence(store)] == ["E01-1", "E02-1", "E03-1", "E04-1"]
    novelty = store.read_json(NOVELTY_FILE)
    assert novelty["new_sources"] == ["S04"]
    assert sorted(novelty["shown_papers"]) == ["S04", "S05", "S06", "S07", "S08"]
    assert novelty["shown_papers"]["S04"]["joined_the_sources"] is True
    assert novelty["shown_papers"]["S05"]["joined_the_sources"] is False
    first = novelty["ideas"][0]
    assert first["queries"] == QUERIES["queries"] and len(first["compared"]) == 8
    assert first["compared"][0] == {
        "key": "S01",
        "paper_id": "ARXIV:2001.03099",
        "title": first["compared"][0]["title"],
        "year": 2020,
        "has_abstract": True,
        "existing_source": True,
        "why": ["search", "gap"],
    }
    assert all(q["idea_id"] in {"I1", "I2", "I3"} for q in novelty["queries"])


def test_sources_cited_by_the_gap_stay_in_the_comparison_when_the_search_misses_them(tmp_path):
    store = scouted_store()
    fake = answers(ideate={"ideas": [idea("Idea B", ["E02-1"])], "note": None})
    env = novelty_env(tmp_path, feeds=("arxiv_category.xml", "arxiv_date_range.xml"))
    ideate(store, fake, env)
    judge = next(r for r in fake.requests if r.prompt_id == "novelty_judge")
    keys = shown_keys(judge)
    assert len(keys) == 8 and keys[-1] == "S02"  # 7 search results + the source the gap cites
    compared = store.read_json(NOVELTY_FILE)["ideas"][0]["compared"]
    assert compared[-1]["why"] == ["gap"] and compared[-1]["existing_source"] is True


def test_an_unknown_closest_prior_key_is_re_asked_once_and_then_removed(tmp_path):
    store = scouted_store()
    verdict = {
        "status": "no_close_match_found",
        "closest_prior": ["S99"],
        "rationale": "Nothing listed is close.",
        "score": 3,
    }
    fake = answers(ideate={"ideas": [idea("Idea A", ["E01-1"])], "note": None}, novelty_judge=verdict)
    result = ideate(store, fake, novelty_env(tmp_path))
    judge_requests = [r for r in fake.requests if r.prompt_id == "novelty_judge"]
    assert len(judge_requests) == 2
    assert "closest_prior names S99, which is not in the candidate list" in judge_requests[1].messages[2][1]
    check = result.ideas[0].novelty
    assert check is not None and check.closest_prior == [] and check.status == "no_close_match_found"
    entry = store.read_json(NOVELTY_FILE)["ideas"][0]
    assert any("S99" in w for w in entry["warnings"]) and len(entry["judge_attempts"]) == 2
    assert [f["type"] for f in failures() if f["stage"] == "ideate"] == ["novelty_miss"]
    assert store.read_json(NOVELTY_SOURCES_FILE) == []


def test_semantic_scholar_is_tried_once_then_the_novelty_searches_use_arxiv(tmp_path):
    store = scouted_store()
    env = novelty_env(tmp_path, s2="429")
    ideate(store, answers(ideate={"ideas": [idea("Idea A", ["E01-1"])], "note": None}), env)
    assert len(env.s2_server.requests) == 5  # one request plus four retries, then never again
    novelty = store.read_json(NOVELTY_FILE)
    tools = [(q["tool"], q["query"], bool(q["error"])) for q in novelty["queries"]]
    assert tools == [
        ("search_papers", "bitcoin price prediction", True),
        ("search_arxiv", "bitcoin price prediction", False),
        ("search_arxiv", "bitcoin network analysis", False),
    ]
    assert novelty["services"]["semantic_scholar"] == "unavailable (HTTP 429 after 5 attempts)"
    assert novelty["queries"][1]["filters"].get("date_from") is None  # no year filter for prior work
    messages = [e.message for e in store.read_events()]
    assert any(m.startswith("Semantic Scholar unavailable (HTTP 429 after 5 attempts)") for m in messages)


def test_the_stage_is_reused_without_a_single_model_call(tmp_path):
    store = scouted_store()
    fake = answers()
    env = novelty_env(tmp_path)
    ideate(store, fake, env)
    calls = fake.calls
    again = ideate(store, fake, env)
    assert again.reused and fake.calls == calls
    assert [i.id for i in again.ideas] == ["I1", "I2", "I3"]
    assert [s.key for s in again.new_sources] == ["S04"]


def test_novelty_files_that_the_stage_did_not_write_are_refused(tmp_path):
    store = scouted_store()
    ideate(store, answers(), novelty_env(tmp_path))
    path = store.path(NOVELTY_SOURCES_FILE)
    path.write_text(path.read_text(encoding="utf-8").replace("1812.09452", "1812.09453"), encoding="utf-8")
    with pytest.raises(ArchiveError, match="not the file the ideate stage wrote"):
        run_data.run_sources(store)
