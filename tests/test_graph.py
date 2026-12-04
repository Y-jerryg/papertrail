"""Step 11: the LangGraph pipeline (graph.py) end to end, offline.

Every node runs its real stage function. Literature comes from a synthetic arXiv feed of six made-up papers
(three carry the abstracts of tests/test_draft.py) served through ``httpx.MockTransport``; Semantic Scholar
answers HTTP 429 (the frozen real body). Model answers come from FakeLLM; the strategy-H agent turns from
ScriptedChatModel. The answers are chosen so that the pipeline produces exactly the v0 of
tests/test_revise.py, so the revision fixtures of steps 09 and 09B apply unchanged: one accepted O round, and
an H round with five accepted sections.
"""

from __future__ import annotations

import re
from typing import Any
from xml.sax.saxutils import escape

import httpx
import pytest
from langgraph.types import Command

from papertrail import config, llm
from papertrail.graph import (
    NODE_STEP,
    PIPELINE_FILE,
    PipelineDeps,
    PipelineError,
    PipelineSettings,
    compile_graph,
    continue_pipeline,
    pending_interrupt,
    read_pipeline,
    route_after_verify,
    start_pipeline,
    thread_config,
)
from papertrail.nodes import run_data
from papertrail.nodes.draft import DraftOptions
from papertrail.nodes.plan import PlanOptions
from papertrail.nodes.style_loop import RevisionOptions, read_loop_report
from papertrail.schemas import BODY_SECTION_NAMES, Brief, ScoutQueriesDraft, SearchQueryDraft
from papertrail.store import RunStore
from papertrail.tools.style_lint import DEFAULT_CONFIG
from tests.fake_llm import FakeLLM
from tests.test_draft import ABSTRACTS, QUOTES, claim, make_gateway, plan_answer, repairer
from tests.test_humanizer import SCRIPTS as H_SCRIPTS
from tests.test_humanizer import Models, h_auditor, support_auditor
from tests.test_ideate import idea, shown_keys
from tests.test_literature import ATOM
from tests.test_revise import ABSTRACT, INTRO_FIXED, RELATED_FIXED, V0_TEXTS
from tests.test_revise import auditor as revision_auditor
from tests.test_scout import Env

BRIEF = Brief(
    task_id="DEV-01",
    area="Short-horizon Bitcoin direction forecasting with machine learning",
    target_venue="ICAIF",
    year_from=2018,
    constraints=["Public data only"],
)
ABSTRACT_4 = "On-chain transaction counts are collected for 1,200 days to study Bitcoin price direction."
ABSTRACT_5 = "Gradient boosting on 40 technical indicators predicts the daily direction of Bitcoin prices."
ABSTRACT_6 = "A transformer on hourly order-book data forecasts the sign of Bitcoin returns."
# Made-up papers (test data): S01-S03 carry the abstracts of tests/test_draft.py; quick mode selects the first
# four, full mode six.
PAPERS = (
    (
        "2101.00001",
        "Paper 1 on Bitcoin direction with an LSTM",
        ABSTRACTS[1],
        ["Ann Lee", "Bo Chen"],
        "method",
    ),
    ("2101.00002", "Paper 2 on Bitcoin sentiment features", ABSTRACTS[2], ["Cy Diaz"], "method"),
    (
        "2101.00003",
        "Paper 3: a survey of evaluation",
        ABSTRACTS[3],
        ["Di Eng", "Ed Fox", "Flo Gu", "Gil Ho"],
        "survey",
    ),
    ("2101.00004", "Paper 4 on on-chain data", ABSTRACT_4, [], "method"),
    ("2101.00005", "Paper 5 on gradient boosting", ABSTRACT_5, ["Hal Ito"], "method"),
    ("2101.00006", "Paper 6 on order-book transformers", ABSTRACT_6, ["Ida Jo"], "method"),
)
EVIDENCE = {abstract: [] for _pid, _title, abstract, _authors, _kind in PAPERS}
for _eid, (_key, _quote) in QUOTES.items():
    EVIDENCE[ABSTRACTS[int(_key[1:])]].append(_quote)
for _abstract in (ABSTRACT_4, ABSTRACT_5, ABSTRACT_6):
    EVIDENCE[_abstract] = [_abstract]
BUDGETS = {name: (15, 100) for name in BODY_SECTION_NAMES}
THREE_IDEAS = {
    "ideas": [idea("Idea A", ["E01-1"]), idea("Idea B", ["E02-1"]), idea("Idea C", ["E03-1"])],
    "note": None,
}
SECTION_TITLE_RE = re.compile(r"^Section to write: (.+)$", re.M)
TITLE_TO_NAME = {
    "Introduction": "introduction",
    "Related Work": "related_work",
    "Methodology": "methodology",
    "Experiments": "experiments",
    "Conclusion": "conclusion",
}


# =========================================================================== the synthetic literature
def atom_feed() -> bytes:
    entries = []
    for number, (pid, title, abstract, authors, _kind) in enumerate(PAPERS, start=1):
        date = f"2021-01-0{number}T00:00:00Z"
        names = "".join(f"<author><name>{escape(name)}</name></author>" for name in authors)
        entries.append(
            f"<entry><id>http://arxiv.org/abs/{pid}v1</id><title>{escape(title)}</title><updated>{date}</updated>"
            f'<link href="https://arxiv.org/abs/{pid}v1" rel="alternate" type="text/html"/>'
            f'<link href="https://arxiv.org/pdf/{pid}v1" rel="related" type="application/pdf" title="pdf"/>'
            f"<summary>{escape(abstract)}</summary>"
            '<category term="q-fin.ST" scheme="http://arxiv.org/schemas/atom"/>'
            f'<published>{date}</published><arxiv:primary_category term="q-fin.ST"/>{names}</entry>'
        )
    return (
        "<?xml version='1.0' encoding='UTF-8'?>"
        '<feed xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/" xmlns:arxiv="http://arxiv.org/schemas/atom"'
        ' xmlns="http://www.w3.org/2005/Atom"><id>https://arxiv.org/api/synthetic-test-feed</id>'
        "<title>synthetic test feed</title><updated>2026-12-04T00:00:00Z</updated>"
        f"<opensearch:itemsPerPage>{len(PAPERS)}</opensearch:itemsPerPage>"
        f"<opensearch:totalResults>{len(PAPERS)}</opensearch:totalResults>"
        "<opensearch:startIndex>0</opensearch:startIndex>" + "".join(entries) + "</feed>"
    ).encode("utf-8")


class SyntheticFeed:
    """arXiv stand-in: every request gets the synthetic feed of the four test papers."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(200, content=atom_feed(), headers=ATOM)


def literature(tmp_path, *, s2: str = "429") -> Env:
    env = Env(tmp_path, s2=s2)
    env.arxiv_server = SyntheticFeed()
    return env


# =========================================================================== model answers
def rank(request: llm.BackendRequest) -> dict[str, Any]:
    """The smallest selection the mode allows, in feed order (so S01-S03 are papers 1-3)."""
    text = request.messages[0][1]
    shown = set(re.findall(r"^(ARXIV:\S+) \|", text, flags=re.M))
    least = int(re.search(r"Select between (\d+) and \d+ papers", text).group(1))  # type: ignore[union-attr]
    picks = [
        {"paper_id": f"ARXIV:{pid}", "reason": "On topic and states a finding.", "kind": kind}
        for pid, _title, _abstract, _authors, kind in PAPERS
        if f"ARXIV:{pid}" in shown
    ]
    return {"selections": picks[:least], "note": "Semantic Scholar was rate-limited; arXiv only."}


def evidence(request: llm.BackendRequest) -> dict[str, Any]:
    text = request.messages[0][1].split('"""')[1].strip()
    quotes = EVIDENCE[text]
    return {
        "items": [{"quote": q, "kind": "finding", "paraphrase": f"The paper states: {q}"} for q in quotes]
    }


def judge(request: llm.BackendRequest) -> dict[str, Any]:
    return {
        "status": "related_work_exists",
        "closest_prior": shown_keys(request)[:1],
        "rationale": "The closest paper predicts Bitcoin direction; the idea differs in its protocol.",
        "score": 3,
    }


def section_text(request: llm.BackendRequest) -> str:
    title = SECTION_TITLE_RE.search(request.messages[0][1]).group(1)  # type: ignore[union-attr]
    return V0_TEXTS[TITLE_TO_NAME[title]]


def plan() -> dict[str, Any]:
    related = [
        claim("An LSTM reached 54.3% accuracy on 1,000 test days.", "literature_fact", "E01-1"),
        claim("Weekly horizons showed no gain over a random walk.", "observed_external_result", "E01-2"),
        claim("Sentiment features improved accuracy by 3.2 points.", "literature_fact", "E02-1"),
        claim("Most studies evaluate on one chronological split.", "literature_fact", "E03-1"),
        claim("Our ablation differs by comparing sources under one protocol.", "proposal"),
    ]
    return plan_answer(related_work=related)


def answers(**overrides: Any) -> FakeLLM:
    outputs: dict[str, Any] = {
        "scout_queries": ScoutQueriesDraft(
            queries=[
                SearchQueryDraft(query="bitcoin price prediction", source="s2"),
                SearchQueryDraft(query="bitcoin direction", source="arxiv"),
            ]
        ),
        "scout_rank": rank,
        "evidence_extract": evidence,
        "ideate": THREE_IDEAS,
        "novelty_queries": {"queries": ["bitcoin price prediction", "bitcoin evaluation split"]},
        "novelty_judge": judge,
        "plan": plan(),
        "section_write": section_text,
        "abstract_write": ABSTRACT,
        "support_audit": support_auditor(),
        "repair": repairer({}),
        "revise_targeted_block": INTRO_FIXED,
        "revise_targeted_section": RELATED_FIXED,
        "revision_audit": revision_auditor(),
        "revision_audit_h": h_auditor(),
    }
    outputs.update(overrides)
    return FakeLLM(outputs)


def make_deps(env: Env, fake: FakeLLM, *, models: Models | None = None, **overrides: Any) -> PipelineDeps:
    options: dict[str, Any] = {
        "gateway": make_gateway(fake),
        "scout": "scripted",
        "session_factory": env.factory,
        "plan_options": PlanOptions(word_budgets=BUDGETS),
        "draft_options": DraftOptions(abstract_budget=(15, 60)),
        "revision_options": RevisionOptions(agent_model=models or Models(H_SCRIPTS)),
    }
    options.update(overrides)
    return PipelineDeps(**options)


def prompts(fake: FakeLLM) -> list[str]:
    return [request.prompt_id for request in fake.requests]


def drive(graph: Any, graph_input: Any, run_id: str) -> list[str]:
    """Stream until the graph stops; returns the node names in the order they finished."""
    finished = []
    for update in graph.stream(graph_input, thread_config(run_id), stream_mode="updates"):
        finished.extend(name for name in update if name != "__interrupt__")
    return finished


def run_pipeline(tmp_path, *, strategy: str = "O", mode: str = "quick", auto: bool = True, **kwargs: Any):
    env = kwargs.pop("env", None) or literature(tmp_path)
    fake = kwargs.pop("fake", None) or answers()
    deps = make_deps(env, fake, **kwargs)
    graph = compile_graph(deps)
    store, state = start_pipeline(BRIEF, PipelineSettings(mode=mode, strategy=strategy, auto=auto))
    finished = drive(graph, state, store.run_id)
    return store, graph, finished, fake, env, deps


def node_events(store: RunStore, node: str | None = None) -> list[Any]:
    return [
        e for e in store.read_events() if e.data.get("scope") == "node" and (node is None or e.node == node)
    ]


EXPECTED_O = [
    "intake",
    "scout",
    "read",
    "ideate",
    "pick_idea",
    "plan",
    "draft",
    "verify",
    "style_loop_O",
    "finalize",
]


# =========================================================================== end to end
def test_the_whole_graph_runs_offline_with_strategy_o(tmp_path):
    store, graph, finished, fake, env, _ = run_pipeline(tmp_path, strategy="O")
    assert finished == EXPECTED_O
    values = graph.get_state(thread_config(store.run_id)).values
    assert values["final_version_id"] == "O-v1" and values["stop_reason"] == "max_rounds"
    assert values["sources"] == ["S01", "S02", "S03", "S04"] and values["idea_id"] == "I1"
    assert list(values["nodes"]) == EXPECTED_O and all(r["status"] == "ran" for r in values["nodes"].values())
    v0 = run_data.read_v0(store)
    assert {s.name: s.text for s in v0.sections} == V0_TEXTS  # the fixtures of steps 09/09B apply
    report = store.read_json("report.json")
    assert (report["final_version_id"], report["chain"], report["strategy"]) == ("O-v1", "O", "O")
    assert report["stop_reason"] == "max_rounds" and report["mode"] == "quick" and report["rounds"] == 1
    assert [row["node"] for row in report["nodes"]] == EXPECTED_O[:-1]  # finalize writes it, so not itself
    assert report["totals"]["model_calls"] == sum(row["model_calls"] for row in report["nodes"])
    assert report["targets"]["target_minutes"] == 4.0 and report["targets"]["target_cost_usd"] == 0.35
    manifest = store.read_manifest()
    assert manifest.status == "completed" and manifest.duration_s is not None
    assert manifest.stage_status["finalize"].status == "done"
    for name in ("final.md", "final_numbered.md", "references.json"):
        assert store.exists(name)
    # Every node has one start and one end event of the shell, in order, with plain English messages.
    events = node_events(store)
    assert [(e.node, e.type) for e in events] == [(n, t) for n in EXPECTED_O for t in ("start", "end")]
    assert events[2].message == (
        "Step 2 of 10 (scout): search Semantic Scholar and arXiv and select the papers."
    )
    assert re.fullmatch(
        r"Step 2 \(scout\) finished in \d+\.\d s: \$\d+\.\d{4} for 2 model call\(s\), 0 of them answered "
        r"from the cache\.",
        events[3].message,
    )
    pipeline_events = [e for e in store.read_events() if e.node == "pipeline"]
    assert [e.type for e in pipeline_events] == ["start", "end"]
    assert pipeline_events[-1].message.startswith("Pipeline completed: final version O-v1 of chain O")


def test_the_whole_graph_runs_offline_with_strategy_h(tmp_path):
    models = Models(H_SCRIPTS)
    store, graph, finished, fake, _, _ = run_pipeline(tmp_path, strategy="H", models=models)
    assert finished == [*EXPECTED_O[:8], "style_loop_H", "finalize"]
    assert sorted(models.made) == sorted(BODY_SECTION_NAMES)  # one agent session per body section
    loop = read_loop_report(store, "H")
    assert loop.strategy == "H" and loop.final_version_id == "H-v1" and loop.rounds[0].accepted == 5
    report = store.read_json("report.json")
    assert (report["final_version_id"], report["chain"], report["strategy"]) == ("H-v1", "H", "H")
    assert "revise_targeted_block" not in prompts(fake)  # strategy O never ran
    assert not store.exists("chains/O")
    final = store.read_text("final.md")
    assert (
        "A survey of 40 papers finds that most studies evaluate on a single chronological split [@S03]."
        in final
    )


def test_the_mode_sets_the_rounds_and_full_mode_runs_two_o_rounds(tmp_path):
    assert PipelineSettings(mode="quick", strategy="O").rounds == 1
    assert PipelineSettings(mode="full", strategy="O").rounds == 2
    assert PipelineSettings(mode="full", strategy="H").rounds == 1  # H: 1 round by default (SPEC §9)
    assert PipelineSettings(mode="full", strategy="H", max_rounds=2).rounds == 2
    with pytest.raises(PipelineError, match="between 1 and 2"):
        PipelineSettings(mode="quick", strategy="H", max_rounds=3)
    with pytest.raises(PipelineError, match="G is a control arm"):
        PipelineSettings(strategy="G")
    store, _, finished, _, _, _ = run_pipeline(tmp_path, mode="full")
    assert finished[-2:] == ["style_loop_O", "finalize"]
    loop = read_loop_report(store, "O")
    assert loop.max_rounds == 2 and len(loop.rounds) == 2
    assert store.read_json("report.json")["targets"]["target_minutes"] == 10.0


def test_the_route_after_verify_follows_the_strategy():
    assert route_after_verify({"strategy": "O"}) == "O" and route_after_verify({"strategy": "H"}) == "H"
    with pytest.raises(PipelineError):
        route_after_verify({"strategy": "G"})


def test_a_linter_without_weighted_findings_stops_the_loop_with_no_work_items_and_v0_is_final(tmp_path):
    # The fifth stop reason (SPEC §9, D-062): the other four are covered in tests/test_revise.py.
    zero = {"weights": dict.fromkeys(DEFAULT_CONFIG["weights"], 0.0)}
    store, _, finished, fake, _, _ = run_pipeline(
        tmp_path, revision_options=RevisionOptions(lint_config=zero)
    )
    assert finished == EXPECTED_O
    loop = read_loop_report(store, "O")
    assert loop.stop_reason == "no_work_items" and [r.outcome for r in loop.rounds] == ["no_work_items"]
    assert "revise_targeted_block" not in prompts(fake) and "revision_audit" not in prompts(fake)
    report = store.read_json("report.json")
    assert (report["final_version_id"], report["stop_reason"]) == ("v0", "no_work_items")
    assert report["stop_explanation"].startswith("the linter found nothing left to revise")
    assert report["final_version_file"] == "versions/v0.md"
    assert V0_TEXTS["introduction"] in store.read_text("final.md")


# =========================================================================== run-level Semantic Scholar memo
def test_after_the_scout_found_semantic_scholar_unavailable_ideate_goes_straight_to_arxiv(tmp_path):
    store, _, _, _, env, _ = run_pipeline(tmp_path)
    assert len(env.s2_server.requests) == 5  # the scout's one search: 1 attempt + 4 retries, then given up
    novelty = store.read_json("novelty.json")
    assert novelty["services"]["semantic_scholar"] == "unavailable (HTTP 429 after 5 attempts)"
    memo = [e for e in store.read_events() if e.node == "ideate" and e.data.get("found_in") == "scout"]
    assert len(memo) == 1 and memo[0].message.startswith(
        "Semantic Scholar was unavailable earlier in this run (HTTP 429 after 5 attempts, found by the scout "
        "stage)"
    )


def test_without_an_outage_ideate_asks_semantic_scholar_as_before(tmp_path):
    env = literature(tmp_path, s2="off")
    store, _, _, _, _, _ = run_pipeline(tmp_path, env=env)
    assert not [e for e in store.read_events() if e.data.get("found_in") == "scout"]


# =========================================================================== interrupt and resume
def test_resuming_after_the_interrupt_does_not_run_ideate_again(tmp_path):
    store, graph, finished, fake, _, _ = run_pipeline(tmp_path, auto=False)
    run_config = thread_config(store.run_id)
    assert finished == EXPECTED_O[:4]  # paused inside pick_idea
    payload = pending_interrupt(graph, run_config)
    assert payload["kind"] == "pick_idea" and payload["options"] == ["I1", "I2", "I3"]
    assert payload["auto_pick"]["idea_id"] == "I1"
    assert graph.get_state(run_config).next == ("pick_idea",)
    assert store.read_manifest().status == "interrupted" and not store.exists(run_data.IDEA_FILE)
    assert read_pipeline(store)["attempts"][0]["status"] == "waiting"
    (waiting,) = [e for e in node_events(store, "pick_idea") if e.type == "interrupt"]
    assert "Waiting for a person to pick one of 3 idea(s) (I1, I2, I3); the --auto rule would pick I1" in (
        waiting.message
    )
    ideate_calls = prompts(fake).count("ideate")
    finished = drive(graph, Command(resume="I2"), store.run_id)
    assert finished == EXPECTED_O[4:]
    assert prompts(fake).count("ideate") == ideate_calls == 1  # ideate ran once, before the pause
    choice = run_data.run_choice(store)
    assert (choice.idea.id, choice.chosen_by, choice.method) == ("I2", "user", "interrupt")
    pick = node_events(store, "pick_idea")
    assert [e.type for e in pick] == ["start", "interrupt", "end"]  # no second start after the resume
    assert store.read_manifest().status == "completed"
    assert read_pipeline(store)["attempts"][0]["status"] == "completed"


# =========================================================================== failure and resume
def failing_plan(state: dict[str, bool]):
    def answer(request: llm.BackendRequest) -> dict[str, Any]:
        if state["fail"]:
            raise RuntimeError("the plan service is down (test)")
        return plan()

    return answer


def test_a_failing_node_keeps_the_state_and_the_finished_artefacts_and_resumes(tmp_path):
    switch = {"fail": True}
    fake = answers(plan=failing_plan(switch))
    env = literature(tmp_path)
    deps = make_deps(env, fake)
    graph = compile_graph(deps)
    store, state = start_pipeline(BRIEF, PipelineSettings(mode="quick", strategy="O", auto=True))
    with pytest.raises(llm.LLMCallError, match="the plan service is down"):
        drive(graph, state, store.run_id)
    run_config = thread_config(store.run_id)
    snapshot = graph.get_state(run_config)
    assert snapshot.next == ("plan",)
    assert snapshot.values["idea_id"] == "I1" and list(snapshot.values["nodes"]) == EXPECTED_O[:5]
    manifest = store.read_manifest()
    assert manifest.status == "failed" and manifest.stage_status["plan"].status == "failed"
    for name in ("sources.json", "evidence.json", "ideas.json", "idea.json"):
        assert store.exists(name)
    (error,) = [e for e in node_events(store, "plan") if e.type == "error"]
    assert error.message.startswith("Step 6 (plan) failed after")
    assert f"resume with `uv run papertrail resume --run-id {store.run_id}`" in error.message
    attempt = read_pipeline(store)["attempts"][0]
    assert attempt["status"] == "failed" and attempt["failures"][0]["node"] == "plan"
    # The same process resumes from the checkpoint: only the failed node and the rest run.
    switch["fail"] = False
    finished = drive(graph, None, store.run_id)
    assert finished == EXPECTED_O[5:]
    assert prompts(fake).count("ideate") == 1 and store.read_manifest().status == "completed"
    report = store.read_json("report.json")
    assert (
        report["errors"][0]["node"] == "plan" and "the plan service is down" in report["errors"][0]["error"]
    )


def test_a_new_process_resumes_from_the_archive_and_reuses_every_finished_stage(tmp_path):
    switch = {"fail": True}
    fake = answers(plan=failing_plan(switch))
    env = literature(tmp_path)
    graph = compile_graph(make_deps(env, fake))
    store, state = start_pipeline(BRIEF, PipelineSettings(mode="quick", strategy="O", auto=True))
    with pytest.raises(llm.LLMCallError):
        drive(graph, state, store.run_id)
    calls_before = fake.calls
    switch["fail"] = False
    fresh = compile_graph(make_deps(env, fake))  # a new checkpointer: as after a restart
    store, state = continue_pipeline(store.run_id)
    assert state["attempt"] == 2 and state["errors"][0]["node"] == "plan"
    finished = drive(fresh, state, store.run_id)
    assert finished == EXPECTED_O
    nodes = fresh.get_state(thread_config(store.run_id)).values["nodes"]
    assert [n for n, r in nodes.items() if r["status"] == "reused"] == EXPECTED_O[:5]
    assert all(nodes[n]["model_calls"] == 0 and nodes[n]["cost_usd"] == 0 for n in EXPECTED_O[:5])
    new_prompts = [r.prompt_id for r in fake.requests[calls_before:]]
    assert "ideate" not in new_prompts and "scout_rank" not in new_prompts and "plan" in new_prompts
    attempts = read_pipeline(store)["attempts"]
    assert [a["status"] for a in attempts] == ["failed", "completed"]


def test_running_the_same_run_again_shows_every_stage_as_reused_and_costs_nothing(tmp_path):
    store, _, _, fake, env, _ = run_pipeline(tmp_path)
    report = store.path("report.json").read_bytes()
    calls = fake.calls
    graph = compile_graph(make_deps(env, fake))
    store, state = continue_pipeline(store.run_id)
    finished = drive(graph, state, store.run_id)
    assert finished == EXPECTED_O and fake.calls == calls
    nodes = graph.get_state(thread_config(store.run_id)).values["nodes"]
    assert all(record["status"] == "reused" for record in nodes.values())
    ends = [e for e in node_events(store) if e.type == "end" and e.data.get("attempt") == 2]
    assert len(ends) == 10 and all(e.data["reused"] for e in ends)
    assert all("reused its archived results" in e.message for e in ends)
    assert store.path("report.json").read_bytes() == report  # finalize reused too
    assert store.read_manifest().status == "completed"


def test_a_run_made_step_by_step_has_no_pipeline_record_and_resumes_with_defaults(tmp_path, monkeypatch):
    from papertrail.nodes.intake import start_run

    store = start_run(BRIEF, mode="quick")
    assert read_pipeline(store) == {"run_id": store.run_id, "settings": None, "attempts": []}
    monkeypatch.setenv(config.STYLE_STRATEGY_VAR, "H")
    _, state = continue_pipeline(store.run_id)
    assert state["strategy"] == "H" and state["mode"] == "quick" and state["auto"] is False
    assert store.exists(PIPELINE_FILE)
    with pytest.raises(PipelineError, match="created in mode quick"):
        continue_pipeline(store.run_id, PipelineSettings(mode="full"))


def test_every_node_has_a_step_number_and_a_description():
    from papertrail.graph import NODE_DESCRIPTIONS, build_graph

    graph = build_graph(PipelineDeps())
    assert set(graph.nodes) == set(NODE_STEP) == set(NODE_DESCRIPTIONS)


def test_the_architecture_diagram_is_the_current_graph():
    from papertrail.graph import ARCHITECTURE_FILE, mermaid

    # A Windows checkout with core.autocrlf may turn the file's LF into CRLF; the text is what must match.
    assert ARCHITECTURE_FILE.read_bytes().decode("utf-8").replace("\r\n", "\n") == mermaid(), (
        'docs/architecture.mmd is out of date: run `uv run python -c "from papertrail.graph import '
        'write_architecture_diagram; write_architecture_diagram()"`'
    )
