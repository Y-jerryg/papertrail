"""Step 09B: strategy H, the humanizer rewrite agent (the six tools and their budget, the checks after the
submission in their fixed order, the chain records, the ledger, the cache replay, the command).

Offline: every model turn of the agent comes from ScriptedChatModel (tests/fake_chat.py), one scripted model
per section; the support audit and the H revision audit come from FakeLLM (tests/fake_llm.py). The run is the
one of tests/test_revise.py: sources S01-S03 with abstracts and S04 without, verified evidence E01-1 ...
E03-1, a plan and a small frozen v0. The six additive golden cases of the quality guard stay in
tests/test_quality.py.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
from typing import Any

import httpx
import pytest

from papertrail import cli, config, llm
from papertrail.agents.rewriter import (
    SUBMIT_NOW,
    HumanizerSettings,
    RewriteSession,
    SkillFileError,
    skill_text,
    system_prompt,
)
from papertrail.llm import LangChainBackend
from papertrail.nodes import humanizer, run_data
from papertrail.nodes.revision import added_sentences
from papertrail.nodes.style_loop import (
    ReviseArgumentError,
    ReviseError,
    RevisionOptions,
    chain_final_version,
    chain_input_hash,
    read_loop_report,
    run_revision_chain,
)
from papertrail.revise_command import run_revise_command
from papertrail.schemas import HUMANIZER_AUDIT_CHECKS, CallRecord, Evidence
from papertrail.store import CALLS_FILE, RunStore
from papertrail.text import word_count
from papertrail.tools.style_lint import resolve_config
from tests.fake_chat import ScriptedChatModel
from tests.fake_llm import FakeLLM
from tests.test_draft import ABSTRACTS, make_gateway
from tests.test_revise import (
    ABSTRACT,
    CONCLUSION,
    EXPERIMENTS,
    INTRO,
    METHOD,
    RELATED,
    failures,
    prompt_text,
    revisable_store,
)
from tests.test_revise import answers as o_answers

BODY = ("introduction", "related_work", "methodology", "experiments", "conclusion")
ADDED_INTRO = "A survey of 40 papers finds that most studies evaluate on a single chronological split [@S03]."
INTRO_H = (
    "Bitcoin direction forecasting has drawn sustained interest from researchers. An LSTM on daily prices "
    f"reached an accuracy of 54.3% on 1,000 test days [@S01]. {ADDED_INTRO} We propose a feature-set "
    "ablation that compares public data sources under one protocol."
)
RELATED_H = RELATED.replace(
    "Weekly horizons showed no gain over a random walk in the same study [@S01].",
    "In the same study, weekly horizons showed no gain over a random walk [@S01].",
)
SUPPORTED = "Weekly horizons show no gain over a random walk [@S01]."
UNSUPPORTED = "Daily models beat weekly ones [@S01]."
METHOD_H = (
    f"We will train one model per feature set on daily data. {SUPPORTED} {UNSUPPORTED} Each model will use "
    "the same walk-forward protocol, and hyperparameters will be tuned inside each training window only."
)
EXPERIMENTS_H = EXPERIMENTS.replace("The hypothesis is supported if", "The hypothesis holds if")
CONCLUSION_H = CONCLUSION.replace(
    "isolates the contribution of each public data source",
    "isolates what each public data source contributes",
)
UNSOURCED = "Trading volume tripled to 30 billion dollars a day [@S01]."
RELATED_BAD = RELATED.replace("Few of them report", f"{UNSOURCED} Few of them report")


def script(text: str, *, before: tuple[Any, ...] = ()) -> list[Any]:
    """Steps of a session that checks ``text`` and submits it (the last step is never reached)."""
    return [
        *before,
        ("check_draft", {"text": text}),
        ("submit_section", {"text": text}),
        ("text", "never asked: the loop ends right after the submission"),
    ]


SCRIPTS: dict[str, list[Any]] = {
    "introduction": script(
        INTRO_H,
        before=(
            ("lint_style", {"text": INTRO}),
            ("search_evidence", {"query": "survey chronological split"}),
            ("get_source_text", {"source_key": "S03"}),
        ),
    ),
    "related_work": script(RELATED_H),
    "methodology": script(METHOD_H),
    "experiments": script(EXPERIMENTS_H),
    "conclusion": script(CONCLUSION_H),
}


class Models:
    """The ``agent_model`` factory: a new scripted model per section and round, kept for inspection."""

    def __init__(self, scripts: dict[str, list[Any]]) -> None:
        self.scripts = scripts
        self.made: dict[str, ScriptedChatModel] = {}

    def __call__(self, section: str) -> ScriptedChatModel:
        model = ScriptedChatModel(script=list(self.scripts[section]))
        self.made[section] = model
        return model


def support_auditor(unsupported: tuple[str, ...] = (UNSUPPORTED,)):
    """Every item supported, except the sentences listed in ``unsupported``."""

    def answer(request: llm.BackendRequest) -> dict[str, Any]:
        items = re.findall(r"^Item (\S+)\nSentence: (.*)$", prompt_text(request), flags=re.M)
        return {
            "items": [
                {
                    "item_id": item_id,
                    "verdict": "unsupported" if sentence in unsupported else "supported",
                    "reason": "Decided by the test.",
                }
                for item_id, sentence in items
            ]
        }

    return answer


def h_auditor(fail: dict[str, str] | None = None):
    """Every check true, except: a revision containing a key of ``fail`` gets that check false."""

    def answer(request: llm.BackendRequest) -> dict[str, Any]:
        after = re.search(r'Revision:\n"""(.*?)"""', prompt_text(request), flags=re.S).group(1)  # type: ignore[union-attr]
        checks = dict.fromkeys(HUMANIZER_AUDIT_CHECKS, True)
        issues = []
        for marker, check in (fail or {}).items():
            if marker in after:
                checks[check] = False
                issues.append(f"{check} is broken for the test")
        return {**checks, "issues": issues}

    return answer


def judge(*, unsupported: tuple[str, ...] = (UNSUPPORTED,), fail: dict[str, str] | None = None) -> FakeLLM:
    return FakeLLM({"support_audit": support_auditor(unsupported), "revision_audit_h": h_auditor(fail)})


def run_h(
    store: RunStore,
    scripts: dict[str, list[Any]] | None = None,
    *,
    fake: FakeLLM | None = None,
    chain: str | None = None,
    rounds: int = 1,
    settings: HumanizerSettings | None = None,
):
    models = Models({**SCRIPTS, **(scripts or {})})
    fake = fake or judge()
    options = RevisionOptions(agent_model=models, humanizer=settings or HumanizerSettings())
    result = run_revision_chain(store, make_gateway(fake), "H", rounds, chain=chain, options=options)
    return result, models, fake


def decision_of(store: RunStore, section: str, version_id: str = "H-v1", chain: str = "H"):
    version = store.read_version(version_id, folder=f"chains/{chain}/versions")
    return next(d for d in version.block_decisions if d.target == f"section:{section}")


def h_failures() -> list[dict[str, Any]]:
    return [f for f in failures() if f["summary"].startswith("Strategy H")]


# =========================================================================== the round and its records
def test_an_h_round_accepts_checked_sections_and_writes_the_chain_layout():
    store = revisable_store()
    result, models, fake = run_h(store)
    report = read_loop_report(store, "H")
    assert report.strategy == "H" and report.status == "done" and report.stop_reason == "max_rounds"
    assert report.min_gain == 0.0 and report.final_version_id == "H-v1" and result.new_rounds == [1]
    assert report.settings["guard"]["mode"] == "additive" and report.settings["guard"]["length_ratio"] == [
        0.75,
        1.5,
    ]
    assert report.settings["upstream_skill"]["commit"] == config.HUMANIZER_COMMIT
    (record,) = report.rounds
    assert (record.candidates, record.accepted, record.rejected) == (5, 5, 0)
    assert [item["target"] for item in record.work_items] == [f"section:{name}" for name in BODY]
    assert sorted(models.made) == sorted(BODY)  # the abstract never reaches the agent (D-069)

    version = chain_final_version(store, "H")
    assert version.version_id == "H-v1" and version.strategy == "H" and version.parent_id == "v0"
    assert version.section("abstract").text == ABSTRACT
    assert version.section("introduction").text == INTRO_H
    assert version.section("related_work").text == RELATED_H
    assert version.section("methodology").text == METHOD_H.replace(f" {UNSUPPORTED}", "")
    assert run_data.read_v0(store).section("introduction").text == INTRO  # v0 untouched

    new = store.read_json("chains/H/new_sentences/r1.json")
    assert new["version_id"] == "H-v1" and set(new["sections"]) == set(BODY)
    (added,) = new["sections"]["introduction"]
    assert (added["text"], added["kind"], added["keys"], added["verdict"]) == (
        ADDED_INTRO,
        "added",
        ["S03"],
        "supported",
    )
    assert added["evidence"] == ["E03-1"] and added["spot_check"] is False
    assert [entry["kind"] for entry in new["sections"]["related_work"]] == ["reworded"]
    assert new["sections"]["experiments"] == [] and new["sections"]["conclusion"] == []

    for relpath in (
        "versions/H-v1.json",
        "versions/H-v1.md",
        "audit/revision_r1.json",
        "scores/style_v0.json",
        "scores/style_H-v1.json",
        "loop_report.json",
        "system_prompt.md",
        *(f"agent_traces/{name}.jsonl" for name in BODY),
        *(f"agent_messages/r1-{name}.json" for name in BODY),
    ):
        assert store.exists("chains", "H", relpath), relpath
    assert not store.exists("chains", "H", "rejected")
    assert store.read_manifest().stage_status["style_loop/H"].status == "done"

    trace = store.read_jsonl("chains/H/agent_traces/introduction.jsonl")
    tools = [line for line in trace if line["type"] == "tool"]
    assert [line["tool"] for line in tools] == [
        "lint_style",
        "search_evidence",
        "get_source_text",
        "check_draft",
        "submit_section",
    ]
    assert tools[0]["args"]["words"] == word_count(INTRO) and tools[0]["score"] > 0
    assert tools[3]["result"]["passed"] is True and tools[3]["score"] is not None
    assert tools[1]["result"]["evidence_ids"] == ["E03-1"]
    assert [line["turn"] for line in trace if line["type"] == "turn"] == [1, 2, 3, 4, 5]
    assert models.made["introduction"].calls == 5  # the sixth turn was ended by code, without a call
    messages = store.read_json("chains/H/agent_messages/r1-introduction.json")
    assert messages[0]["type"] == "human" and all(m["type"] != "system" for m in messages)

    decision = decision_of(store, "introduction")
    assert decision.accepted and decision.guard["agent"]["tool_calls"] == 5
    assert decision.guard["agent"]["trace_file"] == "chains/H/agent_traces/introduction.jsonl"
    assert decision.guard["added_sentences"] == 1 and decision.style_before > 0
    sent = [request.prompt_id for request in fake.requests]
    assert sent.count("support_audit") == 3 and sent.count("revision_audit_h") == 5


def test_every_agent_turn_is_booked_in_the_ledger():
    store = revisable_store()
    _, models, _ = run_h(store)
    agent_ref = llm.load_prompt("rewrite_agent_h").ref
    calls = store.read_jsonl(CALLS_FILE, CallRecord)
    turns = [c for c in calls if c.prompt_id == agent_ref]
    assert len(turns) == sum(model.calls for model in models.made.values()) == 13
    assert {(c.node, c.role, c.model, c.cache_hit) for c in turns} == {
        ("style_loop/H", "agent", config.model_for("agent"), False)
    }
    assert all(c.cost_usd > 0 for c in turns)
    assert {c.node for c in calls} == {"style_loop/H"}
    report = read_loop_report(store, "H")
    assert report.rounds[0].model_calls == len(calls)
    assert report.rounds[0].cost_usd == pytest.approx(sum(c.cost_usd for c in calls), abs=1e-6)


def test_a_submission_with_an_unsourced_number_rolls_the_whole_section_back():
    store = revisable_store()
    _, _, fake = run_h(store, {"related_work": script(RELATED_BAD)})
    record = read_loop_report(store, "H").rounds[0]
    assert (record.accepted, record.rejected) == (4, 1)
    # the quality guard and the citation check (number not in the cited abstract) both catch it
    assert record.rejection_reasons == {"citation_check": 1, "guard:ungrounded_number": 1}
    assert chain_final_version(store, "H").section("related_work").text == RELATED
    decision = decision_of(store, "related_work")
    assert not decision.accepted and "30" in " ".join(decision.reasons)
    rejected = store.read_json("chains/H/rejected/r1-section-related_work.json")
    assert rejected["original"] == RELATED and rejected["submitted"] == RELATED_BAD
    assert rejected["reason_codes"] == ["guard:ungrounded_number", "citation_check"]
    assert not any(UNSOURCED in prompt_text(request) for request in fake.requests)  # never audited
    (logged,) = [f for f in h_failures() if "section:related_work" in f["summary"]]
    assert logged["type"] == "number_mismatch" and logged["detected_by"] == "guard"
    assert logged["evidence_path"] == f"runs/{store.run_id}/chains/H/rejected/r1-section-related_work.json"


def test_a_new_sentence_judged_unsupported_is_deleted_and_the_rest_of_the_section_kept():
    store = revisable_store()
    run_h(store)
    decision = decision_of(store, "methodology")
    assert decision.accepted
    assert decision.guard["deleted_sentences"] == [
        {"sentence": UNSUPPORTED, "keys": ["S01"], "verdict": "unsupported", "reason": "Decided by the test."}
    ]
    kept = chain_final_version(store, "H").section("methodology").text
    assert UNSUPPORTED not in kept and SUPPORTED in kept and kept.startswith("We will train one model")
    new = store.read_json("chains/H/new_sentences/r1.json")["sections"]["methodology"]
    assert [(entry["text"], entry["verdict"]) for entry in new] == [(SUPPORTED, "supported")]
    (logged,) = [f for f in h_failures() if f["type"] == "claim_unsupported"]
    assert UNSUPPORTED in logged["summary"] and logged["detected_by"] == "audit" and logged["severity"] == 1


def test_a_section_whose_rest_fails_after_the_deletion_is_rolled_back():
    store = revisable_store()
    # The only change is the unsupported sentence: once it is deleted, nothing of the rewrite is left.
    run_h(store, {"methodology": script(f"{METHOD} {UNSUPPORTED}")}, fake=judge(unsupported=(UNSUPPORTED,)))
    decision = decision_of(store, "methodology")
    assert not decision.accepted
    assert decision.guard["reason_codes"] == ["support_audit", "unchanged"]
    assert decision.guard["revision_audit"] is None  # rolled back before the revision audit
    assert chain_final_version(store, "H").section("methodology").text == METHOD
    rejected = store.read_json("chains/H/rejected/r1-section-methodology.json")
    assert (
        rejected["after_deletions"] == METHOD and rejected["deleted_sentences"][0]["sentence"] == UNSUPPORTED
    )


def test_the_revision_audit_rolls_a_section_back_when_a_check_fails():
    store = revisable_store()
    run_h(store, fake=judge(fail={"holds if": "claims_preserved"}))
    decision = decision_of(store, "experiments")
    assert not decision.accepted and decision.guard["reason_codes"] == ["audit:claims_preserved"]
    assert decision.guard["revision_audit"]["checks"]["claims_preserved"] is False
    assert chain_final_version(store, "H").section("experiments").text == EXPERIMENTS
    (logged,) = [f for f in h_failures() if "section:experiments" in f["summary"]]
    assert logged["type"] == "revision_rejected_audit" and logged["detected_by"] == "audit"


def test_an_agent_that_never_submits_keeps_the_original_and_is_logged():
    store = revisable_store()
    quits = [("lint_style", {"text": CONCLUSION}), ("text", "The section already reads well.")]
    run_h(store, {"conclusion": quits})
    record = read_loop_report(store, "H").rounds[0]
    assert record.rejection_reasons == {"agent:no_submission": 1} and record.accepted == 4
    assert chain_final_version(store, "H").section("conclusion").text == CONCLUSION
    rejected = store.read_json("chains/H/rejected/r1-section-conclusion.json")
    assert rejected["submitted"] is None and "without calling submit_section" in rejected["reasons"][0]
    (logged,) = [f for f in h_failures() if "section:conclusion" in f["summary"]]
    assert logged["type"] == "agent_fallback" and logged["detected_by"] == "runtime"


def test_the_step_limit_ends_a_session_and_keeps_the_original():
    store = revisable_store()
    looping = [lambda messages: ("lint_style", {"text": CONCLUSION})]
    run_h(
        store,
        {"conclusion": looping, "introduction": script(INTRO_H)},
        settings=HumanizerSettings(recursion_limit=7),
    )
    record = read_loop_report(store, "H").rounds[0]
    assert record.rejection_reasons == {"agent:recursion_limit": 1}
    assert "recursion_limit=7" in " ".join(decision_of(store, "conclusion").reasons)


def test_every_turn_must_call_a_tool_and_tools_run_one_at_a_time():
    store = revisable_store()
    _, models, _ = run_h(store)
    binds = [bind for model in models.made.values() for bind in model.bind_calls]
    assert binds and all(b["tool_choice"] == "required" and b["parallel_tool_calls"] is False for b in binds)
    assert binds[0]["tools"] == [
        "lint_style",
        "search_evidence",
        "list_evidence",
        "get_source_text",
        "check_draft",
        "submit_section",
    ]


def _completion(tool: str, args: dict[str, Any], n: int) -> dict[str, Any]:
    call = {"id": f"call_{n}", "type": "function", "function": {"name": tool, "arguments": json.dumps(args)}}
    return {
        "id": f"chatcmpl-{n}",
        "object": "chat.completion",
        "created": 1,
        "model": "gpt-5.4-mini-test",
        "choices": [
            {
                "index": 0,
                "finish_reason": "tool_calls",
                "message": {"role": "assistant", "content": None, "refusal": None, "tool_calls": [call]},
            }
        ],
        "usage": {
            "prompt_tokens": 11000,
            "completion_tokens": 300,
            "total_tokens": 11300,
            "prompt_tokens_details": {"cached_tokens": 9216},
            "completion_tokens_details": {"reasoning_tokens": 0},
        },
    }


def test_the_real_chat_model_class_sends_required_tool_calls_offline():
    """The gateway's own ChatOpenAI behind create_agent (offline HTTP): every agent request carries the
    system prompt, the six tools, tool_choice "required", no parallel tool calls and reasoning effort
    "none"."""
    revised = {
        "Introduction": INTRO_H,
        "Related Work": RELATED_H,
        "Methodology": METHOD_H,
        "Experiments": EXPERIMENTS_H,
        "Conclusion": CONCLUSION_H,
    }
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        bodies.append(body)
        section = re.search(r"^Section: (.+)$", body["messages"][1]["content"], flags=re.M).group(1)  # type: ignore[union-attr]
        done = sum(1 for message in body["messages"] if message["role"] == "tool")
        tool = "check_draft" if done == 0 else "submit_section"
        return httpx.Response(200, json=_completion(tool, {"text": revised[section]}, done + 1))

    backend = LangChainBackend(
        model_kwargs={
            "api_key": "sk-offline-test-0000",
            "http_client": httpx.Client(transport=httpx.MockTransport(handler)),
        }
    )
    gateway = make_gateway(judge())
    agent_model = gateway.model_for("agent")
    chat = backend.chat_model(agent_model, gateway.params_for("agent", agent_model))
    store = revisable_store()
    options = RevisionOptions(agent_model=lambda _section: chat)
    result = run_revision_chain(store, gateway, "H", 1, options=options)
    assert result.report.rounds[0].accepted == 5 and len(bodies) == 10
    for body in bodies:
        assert body["model"] == "gpt-5.4-mini" and body["tool_choice"] == "required"
        assert body["parallel_tool_calls"] is False and body["reasoning_effort"] == "none"
        assert [tool["function"]["name"] for tool in body["tools"]] == [
            "lint_style",
            "search_evidence",
            "list_evidence",
            "get_source_text",
            "check_draft",
            "submit_section",
        ]
        assert body["messages"][0] == {"role": "system", "content": system_prompt(HumanizerSettings())}
    turns = [c for c in store.read_jsonl(CALLS_FILE, CallRecord) if c.role == "agent"]
    assert len(turns) == 10 and {(c.input_tokens, c.cached_input_tokens, c.output_tokens) for c in turns} == {
        (11000, 9216, 300)
    }


# =========================================================================== tools and budget
def test_after_the_tool_budget_every_tool_answers_submit_now():
    store = revisable_store()
    context = humanizer.context_for_run(store, RevisionOptions(humanizer=HumanizerSettings(max_tool_calls=2)))
    session = RewriteSession(context=context, section="conclusion", original=CONCLUSION)
    first = session.lint_style(CONCLUSION)
    second = session.get_source_text("S01")
    third = session.search_evidence("random walk")
    fourth = session.check_draft(CONCLUSION_H)
    assert "[Tool calls left: 1 of 2.]" in first
    assert f"[Tool calls left: 0 of 2. {SUBMIT_NOW}.]" in second
    for refused in (third, fourth):
        assert refused.startswith("ERROR: tool budget used up (2 of 2 calls)") and SUBMIT_NOW in refused
    assert session.submit_section(CONCLUSION_H).startswith("Submitted")  # never counted, never refused
    lines = [line for line in session.lines if line["type"] == "tool"]
    assert [line["refused"] for line in lines] == [False, False, True, True, False]
    assert session.counted_calls == 2 and session.refused_calls == 2 and session.submission == CONCLUSION_H


def test_the_agent_sees_the_submit_now_answer_and_its_submission_still_counts():
    store = revisable_store()
    steps = [("lint_style", {"text": CONCLUSION})] * 3 + [("submit_section", {"text": CONCLUSION_H})]
    _, models, _ = run_h(store, {"conclusion": steps}, settings=HumanizerSettings(max_tool_calls=2))
    last = [message for message in models.made["conclusion"].seen[-1] if message.type == "tool"]
    assert SUBMIT_NOW in last[-1].content and "not run" in last[-1].content
    assert decision_of(store, "conclusion").accepted
    agent = decision_of(store, "conclusion").guard["agent"]
    assert (agent["counted_tool_calls"], agent["refused_tool_calls"]) == (2, 1)


def test_the_evidence_tools_return_only_verified_evidence_and_the_abstracts():
    store = revisable_store()
    evidence = run_data.run_evidence(store)
    unverified = Evidence(
        id="E03-2",
        source_key="S03",
        kind="finding",
        quote="blockchain transaction graphs predict prices",
        paraphrase="Not in the abstract.",
        location="abstract",
        verbatim_ok=False,
    )
    store.write_json("evidence.json", [*evidence, unverified], schema=list[Evidence])
    session = RewriteSession(context=humanizer.context_for_run(store), section="introduction", original=INTRO)
    found = session.search_evidence("chronological split survey")
    assert "E03-1" in found and "most studies evaluate on a single chronological split" in found
    assert "No verified evidence matches" in session.search_evidence("blockchain transaction graphs")
    listed = session.list_evidence("S03")
    assert "E03-1" in listed and "E03-2" not in listed and "cite as [@S03]" in listed
    assert "not a source of this draft" in session.list_evidence("S09")
    assert "no verified evidence" in session.list_evidence("S04")
    assert ABSTRACTS[1] in session.get_source_text("S01")
    assert "We hold no abstract" in session.get_source_text("S04")


def test_check_draft_reports_what_the_submission_would_fail():
    store = revisable_store()
    session = RewriteSession(
        context=humanizer.context_for_run(store), section="related_work", original=RELATED
    )
    bad = session.check_draft(RELATED_BAD)
    assert bad.startswith("FAIL") and "guard:ungrounded_number" in bad and "30 in 'Trading volume" in bad
    good = session.check_draft(RELATED_H)
    assert good.startswith("PASS") and "Cited sentences that are new or reworded: 1." in good
    assert "Sentences that look newly added: 0 (rule 3 allows at most 3)." in good
    malformed = session.check_draft(RELATED.replace("[@S03]. Few", "[@S03, @S01]. Few"))
    assert "citation_check" in malformed and "malformed" in malformed
    unchanged = session.check_draft(RELATED)  # the original itself: said plainly, not reported as a failure
    assert unchanged.startswith("UNCHANGED: this is the original section, not a revision")
    assert "Rewrite it following the SKILL document" in unchanged


def test_a_number_from_the_abstract_that_no_quote_holds_is_grounded_for_strategy_h():
    # "1,000" is in S01's abstract and quote; "2015" is in no abstract: the citation check of the additive
    # mode reads the whole abstract (D-067), so only the second sentence is a problem.
    store = revisable_store()
    session = RewriteSession(
        context=humanizer.context_for_run(store), section="related_work", original=RELATED
    )
    grounded = RELATED.replace("Few of them", "The LSTM study used 1,000 test days [@S01]. Few of them")
    assert session.check_draft(grounded).startswith("PASS")
    ungrounded = RELATED.replace("Few of them", "The LSTM study started in 2015 [@S01]. Few of them")
    assert "guard:ungrounded_number" in session.check_draft(ungrounded)


# =========================================================================== prompts and the upstream skill
def test_the_system_prompt_is_the_wrapper_then_the_unmodified_skill_and_the_same_for_every_section():
    store = revisable_store()
    _, models, _ = run_h(store)
    raw = (config.HUMANIZER_DIR / "SKILL.md").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == config.HUMANIZER_SKILL_SHA256
    prompt = system_prompt(HumanizerSettings())
    assert prompt.startswith("You are revising one section of a research paper draft")
    assert prompt.endswith(raw.decode("utf-8"))
    assert prompt.index("Rules that override the SKILL document") < prompt.index("--- SKILL document")
    assert "at most 10 calls of the first five tools" in prompt and "Add at most 3 new sentences" in prompt
    assert "the text of your replies is never read" in prompt and 'What to return" does not apply' in prompt
    assert {model.seen[0][0].content for model in models.made.values()} == {prompt}
    assert store.read_text("chains/H/system_prompt.md") == prompt
    first = models.made["introduction"].seen[0][1].content
    sources, section = first.split("\n\nSection: ")
    assert "S03 | " in sources and "S04" not in sources  # S04 has no evidence, so it cannot be cited
    assert section.startswith("Introduction\nSources this section already cites: S01\n")
    assert "Terms that must stay exactly as written: LSTM, feature-set ablation" in section
    assert first.endswith(INTRO)


def test_a_changed_skill_file_stops_strategy_h_before_anything_runs(tmp_path, monkeypatch):
    copy = tmp_path / "humanizer"
    copy.mkdir()
    for name in ("SKILL.md", "LICENSE"):
        (copy / name).write_bytes((config.HUMANIZER_DIR / name).read_bytes())
    (copy / "SKILL.md").write_bytes((copy / "SKILL.md").read_bytes() + b"\nOne more rule.\n")
    monkeypatch.setattr(config, "HUMANIZER_DIR", copy)
    with pytest.raises(SkillFileError, match="not the pinned upstream file"):
        skill_text()
    store = revisable_store()
    with pytest.raises(ReviseError, match="SHA-256"):
        run_h(store)
    assert not store.exists("chains", "H")
    (copy / "LICENSE").unlink()
    with pytest.raises(SkillFileError, match="missing"):
        skill_text()


def test_the_support_audit_judges_new_sentences_against_the_cited_abstracts():
    store = revisable_store()
    _, _, fake = run_h(store)
    audits = [prompt_text(request) for request in fake.requests if request.prompt_id == "support_audit"]
    intro = next(text for text in audits if ADDED_INTRO in text)
    assert ABSTRACTS[3] in intro and "the abstract we hold, verbatim" in intro
    h_audits = [prompt_text(r) for r in fake.requests if r.prompt_id == "revision_audit_h"]
    intro_audit = next(text for text in h_audits if "Section: Introduction" in text)
    assert f"- {ADDED_INTRO}" in intro_audit and f'Original:\n"""{INTRO}"""' in intro_audit


# =========================================================================== chains: cache, rounds, hashes
def test_a_second_chain_replays_every_agent_turn_and_audit_from_the_cache():
    store = revisable_store()
    first, _, _ = run_h(store)
    idle = {name: [] for name in BODY}  # a model with an empty script raises if it is ever asked
    second, models, fake = run_h(store, idle, chain="H-copy")
    assert all(model.calls == 0 for model in models.made.values()) and fake.calls == 0
    calls = [c for c in store.read_jsonl(CALLS_FILE, CallRecord) if c.node == "style_loop/H-copy"]
    assert calls and all(c.cache_hit and c.cost_usd == 0 for c in calls)
    assert second.final_version.markdown == first.final_version.markdown
    assert [f for f in h_failures()] == [f for f in h_failures() if "H-copy" not in f["summary"]]


def test_a_second_round_starts_from_the_accepted_version_and_the_trace_keeps_both_rounds():
    store = revisable_store()
    run_h(store, rounds=2)
    report = read_loop_report(store, "H")
    assert [r.outcome for r in report.rounds] == ["accepted", "no_accepted_changes"]
    assert report.rounds[1].parent_id == "H-v1" and report.stop_reason == "no_accepted_changes"
    assert report.final_version_id == "H-v1"
    trace = store.read_jsonl("chains/H/agent_traces/introduction.jsonl")
    assert {line["round"] for line in trace} == {1, 2}
    assert store.exists("chains", "H", "agent_messages", "r2-introduction.json")


def test_strategy_h_allows_one_or_two_rounds_and_the_cli_offers_it():
    store = revisable_store()
    with pytest.raises(ReviseArgumentError, match="between 1 and 2 for strategy H"):
        run_revision_chain(store, make_gateway(judge()), "H", 3)
    args = cli.build_parser().parse_args(["revise", "--run-id", "x", "--strategy", "H"])
    assert args.strategy == "H" and args.rounds is None


def test_the_input_hash_of_o_chains_ignores_the_h_settings():
    store = revisable_store()
    gateway = make_gateway(FakeLLM())
    cfg = resolve_config(None)
    other = RevisionOptions(humanizer=HumanizerSettings(max_tool_calls=3))
    o_default = chain_input_hash(store, gateway, strategy="O", chain="O", options=RevisionOptions(), cfg=cfg)
    assert chain_input_hash(store, gateway, strategy="O", chain="O", options=other, cfg=cfg) == o_default
    h_default = chain_input_hash(store, gateway, strategy="H", chain="H", options=RevisionOptions(), cfg=cfg)
    assert chain_input_hash(store, gateway, strategy="H", chain="H", options=other, cfg=cfg) != h_default


def test_evidence_used_for_new_sentences_in_two_sections_is_logged():
    store = revisable_store()
    reused = EXPERIMENTS + " Most studies evaluate on one chronological split [@S03]."
    run_h(store, {"experiments": script(reused)})
    assert decision_of(store, "experiments").accepted
    usage = store.read_json("chains/H/audit/revision_r1.json")["evidence_usage"]
    assert usage == {"E01-2": ["methodology"], "E03-1": ["introduction", "experiments"]}
    (logged,) = [f for f in h_failures() if f["type"] == "other"]
    assert "E03-1" in logged["summary"] and "2 sections" in logged["summary"]


# =========================================================================== small pieces
def test_added_sentences_tell_new_content_from_rewording():
    assert added_sentences(INTRO, INTRO_H) == [ADDED_INTRO]
    assert added_sentences(RELATED, RELATED_H) == []
    assert humanizer.delete_sentences(METHOD_H, [UNSUPPORTED]) == METHOD_H.replace(f" {UNSUPPORTED}", "")


@pytest.mark.parametrize(
    ("codes", "expected"),
    [
        (["agent:no_submission"], ("agent_fallback", "runtime")),
        (["unchanged"], ("no_gain", "runtime")),
        (["guard:ungrounded_number", "citation_check"], ("number_mismatch", "guard")),
        (["support_audit", "guard:length"], ("claim_unsupported", "audit")),
        (["audit:no_uncited_new_facts", "audit:fluency_ok"], ("revision_rejected_audit", "audit")),
        (["format", "guard:numbers"], ("revision_rejected_hard", "guard")),
    ],
)
def test_failure_types_of_rolled_back_sections(codes, expected):
    assert humanizer.failure_type(codes) == expected


# =========================================================================== the command
def test_revise_command_prints_each_section_and_the_o_vs_h_table():
    store = revisable_store()
    run_revision_chain(store, make_gateway(o_answers()), "O", 1)  # an O chain on the same v0
    out, err = io.StringIO(), io.StringIO()
    code = run_revise_command(
        store.run_id,
        strategy="H",
        out=out,
        err=err,
        gateway=make_gateway(judge()),
        options=RevisionOptions(agent_model=Models(SCRIPTS)),
    )
    text = out.getvalue()
    assert code == 0, err.getvalue()
    assert "at most 1 round(s)" in text and "Round acceptance (strategy H)" in text
    assert re.search(r"section:introduction\s+accepted: 1 new sentence\(s\), 0 reworded", text)
    assert "1 deleted as unsupported" in text
    assert "5 tool call(s) (check_draft 1, get_source_text 1, lint_style 1, search_evidence 1, " in text
    assert "Sections 5: accepted 5, rolled back 0" in text
    assert "O vs H on the same v0" in text
    rows = {
        line.split()[0]: line
        for line in text.splitlines()
        if line.startswith("  O ") or line.startswith("  H ")
    }
    assert "O-v1" in rows["O"] and "work items" in rows["O"]
    assert "H-v1" in rows["H"] and "5/5 sections (100%)" in rows["H"]
    assert "agent_traces/, agent_messages/, new_sentences/, system_prompt.md" in text


def test_revise_command_says_when_there_is_no_o_chain_to_compare_with():
    store = revisable_store()
    out, err = io.StringIO(), io.StringIO()
    code = run_revise_command(
        store.run_id,
        strategy="H",
        rounds=1,
        out=out,
        err=err,
        gateway=make_gateway(judge()),
        options=RevisionOptions(agent_model=Models(SCRIPTS)),
    )
    assert code == 0, err.getvalue()
    assert "has no chain O to compare with" in out.getvalue()
