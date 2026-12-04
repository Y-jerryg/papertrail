"""Step 12: the UI's archive readers (papertrail.ui.data): no Streamlit involved, offline, on the small
archive of tests/ui_archive.py and on hand-made inputs."""

from __future__ import annotations

import shutil
from datetime import date, timedelta
from pathlib import Path

import pytest

from papertrail import config
from papertrail.nodes import human_edit
from papertrail.schemas import CallRecord, Event, utc_now
from papertrail.store import RunStore
from papertrail.ui import data
from tests.fake_llm import FakeLLM
from tests.test_draft import make_gateway
from tests.test_revise import RELATED, auditor
from tests.ui_archive import CITED_INTRO, REJECTED_MARK, copy_archive, isolated_template


@pytest.fixture(scope="module")
def _archive_template(tmp_path_factory) -> tuple[Path, str]:
    folder = tmp_path_factory.mktemp("ui-data-template")
    return folder, isolated_template(folder)


@pytest.fixture
def archive(_archive_template, monkeypatch) -> RunStore:
    monkeypatch.delenv(config.STYLE_STRATEGY_VAR, raising=False)
    return copy_archive(*_archive_template)


# =========================================================================== texts
def test_the_sentence_diff_pairs_changes_and_keeps_unchanged_sentences():
    before = "One stays. Two changes here. Three goes away."
    after = "One stays. Two changed here. A new one arrives. Four is added."
    rows = data.sentence_diff(before, after)
    assert [(r.kind, r.before, r.after) for r in rows] == [
        ("same", "One stays.", "One stays."),
        ("changed", "Two changes here.", "Two changed here."),
        ("changed", "Three goes away.", "A new one arrives."),
        ("added", None, "Four is added."),
    ]
    assert [r.kind for r in data.sentence_diff("A b. C d.", "A b.\n\nC d.")] == ["same", "same"]
    assert [r.kind for r in data.sentence_diff("A b. C d.", "A b.")] == ["same", "removed"]


def test_cited_sentences_are_numbered_in_reading_order(archive):
    v0 = data.read_version(archive, "v0")
    paragraphs = data.version_paragraphs(v0)
    cited = [s for items in paragraphs.values() for p in items for s in p.sentences if s.number]
    assert [s.number for s in cited] == list(range(1, len(cited) + 1))
    first = cited[0]
    assert first.text == CITED_INTRO and first.keys == ("S01",) and first.sid == "introduction-p1-s2"
    assert all(s.number == 0 for p in paragraphs["abstract"] for s in p.sentences)


# =========================================================================== briefs
@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"area": "   "}, "Research area is empty"),
        ({"area": "Bitcoin"}, "is a single word"),
        ({"area": "Bitcoin forecasting", "year_from": "2018a"}, "must be a year such as 2018"),
        ({"area": "Bitcoin forecasting", "year_from": "1850"}, "must be between 1900 and"),
        ({"area": "N/A"}, "is a single word"),
        ({"area": "n/a forecasting", "given_idea": "N/A"}, None),
    ],
)
def test_the_brief_check_explains_problems_in_words(fields, message):
    result = data.check_brief(**fields)
    if message is None:
        assert result.ok and result.brief is not None and result.brief.given_idea is None
    else:
        assert not result.ok and any(message in problem for problem in result.problems), result.problems


def test_a_valid_brief_keeps_its_fields_and_a_future_year_is_refused():
    result = data.check_brief(
        area="Short-horizon Bitcoin forecasting",
        given_idea="",
        target_venue="ICAIF",
        year_from="2019",
        constraints="- Public data only\n\nFeasible for one student",
    )
    assert result.ok
    assert result.brief.year_from == 2019 and result.brief.target_venue == "ICAIF"
    assert result.brief.constraints == ["Public data only", "Feasible for one student"]
    next_year = str(date.today().year + 1)
    assert not data.check_brief(area="Bitcoin forecasting", year_from=next_year).ok


def test_the_three_examples_come_from_the_dev_task_files():
    examples = data.example_briefs()
    assert [e.meta.task_id for e in examples] == ["DEV-01", "DEV-02", "DEV-04"]
    assert examples[1].brief.given_idea and examples[2].meta.category.domain == "other"


# =========================================================================== events and replay
def _event(seconds: float, node: str = "scout", kind: str = "progress") -> Event:
    start = utc_now().replace(microsecond=0)
    return Event(
        ts=start + timedelta(seconds=seconds),
        run_id="20261204-010203-dev-01-ab12",
        node=node,
        type=kind,
        message=f"{node} {kind} at {seconds}",
    )


def test_replay_delays_keep_the_original_gaps_capped_and_scaled():
    events = [_event(0), _event(1.5), _event(4000), _event(4001)]
    assert data.replay_delays(events, speed=1, max_gap_s=2) == [0.0, 1.5, 2.0, 1.0]
    assert data.replay_delays(events, speed=2, max_gap_s=2) == [0.0, 0.75, 1.0, 0.5]
    assert data.replay_delays(events, speed=0, max_gap_s=2) == [0.0] * 4


def test_events_are_grouped_by_stretches_of_one_node_with_their_state():
    events = [
        _event(0, "scout", "start"),
        _event(1, "scout"),
        _event(2, "scout", "end"),
        _event(3, "read", "start"),
        _event(4, "read", "error"),
        _event(5, "scout", "start"),
    ]
    groups = data.group_events(events)
    assert [(g.node, g.state, len(g.events)) for g in groups] == [
        ("scout", "complete", 3),
        ("read", "error", 2),
        ("scout", "running", 1),
    ]
    assert groups[0].headline == "scout end at 2" and groups[0].seconds == 2


def test_the_next_step_after_a_failure_names_the_command_that_resumes():
    run = "20261204-010203-dev-01-ab12"
    assert f"revise --run-id {run} --strategy O --chain O-trial1" in data.next_step_for(
        "style_loop/O-trial1", run
    )
    assert f"draft --run-id {run}" in data.next_step_for("verify", run)
    assert f"ideate --run-id {run}" in data.next_step_for("pick_idea", run)
    assert "doctor --online" in data.next_step_for("scout", run)


# =========================================================================== runs and versions
def test_runs_come_from_runs_and_examples_and_runs_wins_on_the_same_id(archive):
    examples = config.examples_runs_dir()
    examples.mkdir(parents=True)
    shutil.copytree(archive.root, examples / archive.run_id)
    (refs,) = [data.run_folders()]
    assert [(r.run_id, r.origin) for r in refs] == [(archive.run_id, data.ORIGIN_RUNS)]
    shutil.rmtree(archive.root)
    ref = data.find_run(archive.run_id)
    assert ref.origin == data.ORIGIN_EXAMPLES and ref.read_only
    assert data.find_run("not-a-run-id") is None


def test_the_version_catalog_lists_v0_and_every_chain_with_the_final_version(archive):
    catalog = data.version_catalog(archive)
    assert catalog.ids() == ["v0", "O-v1", "H-v1"]
    info = catalog.get("O-v1")
    assert info.chain == "O" and info.chain_final and info.parent_id == "v0"
    assert data.final_version_id(archive, catalog) == (
        "O-v1",
        "final version of chain O (the configured strategy)",
    )
    assert data.ancestry(catalog, "O-v1") == ["O-v1", "v0"]
    assert data.latest_hand_edit_id(catalog) is None
    archive.write_json(data.FINALIZE_REPORT_FILE, {"final_version_id": "H-v1", "chain": "H"})
    assert data.final_version_id(archive, data.version_catalog(archive))[0] == "H-v1"


def test_a_run_summary_reports_status_cost_stages_and_chains(archive):
    summary = data.run_summary(data.find_run(archive.run_id))
    assert summary.has_v0 and summary.chains == ("O", "H") and summary.task_id == "DEV-01"
    assert summary.cost_usd and summary.cost_usd > 0
    assert {"style_loop/O", "style_loop/H"} <= {row.stage for row in summary.stages}
    row = data.history_rows([summary])[0]
    assert row["Run"] == archive.run_id and row["Draft v0"] == "yes" and row["Chains"] == "O, H"


def test_support_verdicts_come_from_v0_and_from_the_h_chain(archive):
    index = data.support_index(archive)
    assert index[data.norm(CITED_INTRO)].where == "support audit of v0"
    added = "A survey of 40 papers finds that most studies evaluate on a single chronological split [@S03]."
    assert index[data.norm(added)].where == "support audit of chain H, round 1 (strategy H)"
    news = data.new_sentences(archive, "H", 1)
    assert news[data.norm(added)].kind == "added" and news[data.norm(added)].keys == ("S03",)


def test_a_reworded_cited_sentence_is_traced_to_the_version_that_introduced_it(archive):
    reworded = "On 1,000 test days, an LSTM on daily prices reached an accuracy of 54.3% [@S01]."
    v0 = data.read_version(archive, "v0")
    paragraph = v0.section("introduction").blocks[0].text
    outcome = human_edit.submit_human_edit(
        archive,
        base_version_id="O-v1",
        block_id="introduction-p1",
        text=data.read_version(archive, "O-v1")
        .section("introduction")
        .blocks[0]
        .text.replace(CITED_INTRO, reworded),
        gateway=make_gateway(FakeLLM({"revision_audit": auditor()})),
    )
    assert outcome.accepted, outcome.reasons
    assert paragraph != outcome.version.section("introduction").blocks[0].text
    catalog = data.version_catalog(archive)
    assert catalog.ids()[-1] == "human-v1" and data.latest_hand_edit_id(catalog) == "human-v1"
    assert data.ancestry(catalog, "human-v1") == ["human-v1", "O-v1", "v0"]
    versions = {vid: data.read_version(archive, vid) for vid in ("human-v1", "O-v1", "v0")}
    sentence = next(
        s
        for p in data.version_paragraphs(versions["human-v1"])["introduction"]
        for s in p.sentences
        if s.text == reworded
    )
    origin = data.sentence_origin(versions, catalog, "human-v1", sentence)
    assert origin.version_id == "human-v1" and origin.strategy == "human_edit"
    assert origin.decision.guard["audit"]["checks"]["citation_attachment_ok"] is True
    assert data.norm(reworded) not in data.support_index(archive)  # this wording was never support-audited
    old = next(
        s for p in data.version_paragraphs(versions["v0"])["introduction"] for s in p.sentences if s.number
    )
    assert data.sentence_origin(versions, catalog, "O-v1", old).version_id == "v0"


def test_the_edits_between_two_versions_include_rejected_candidates_and_their_text(archive):
    catalog = data.version_catalog(archive)
    versions = {vid: data.read_version(archive, vid) for vid in ("O-v1", "v0")}
    decisions = data.edits_between(archive, catalog, versions, "v0", "O-v1")
    by_target = {d.target: d for d in decisions}
    assert by_target["introduction-p1"].accepted
    rejected = by_target["section:related_work"]
    assert not rejected.accepted and rejected.codes == ("audit:meaning",)
    assert REJECTED_MARK in rejected.candidate and rejected.original == RELATED
    assert rejected.rejected_file == "chains/O/rejected/r1-section-related_work.json"
    h = data.chain_decisions(archive, catalog.reports["H"])
    assert {d.section for d in h} == {
        "introduction",
        "related_work",
        "methodology",
        "experiments",
        "conclusion",
    }


def test_chain_series_and_categories_feed_the_style_diagnostics(archive):
    report = data.version_catalog(archive).reports["O"]
    series = data.chain_series(report)
    assert [(p["Round"], p["Version"], p["Accepted"]) for p in series] == [(0, "v0", True), (1, "O-v1", True)]
    assert series[1]["D"] < series[0]["D"]
    table = data.category_table(report)
    assert set(table) == {"Category", "v0", "O-v1"} and "symmetry" in table["Category"]
    (row,) = data.round_rows(report)
    assert row["Outcome"] == "accepted" and row["Accepted"] == 1 and row["Rejected"] == 1


def test_traces_of_strategy_h_become_table_rows(archive):
    rows = data.trace_rows(data.agent_trace(archive, "H", "introduction"))
    tools = [row["Tool"] for row in rows if row["Step"].startswith("call")]
    # submit_section does not count towards the agent's tool budget (D-066), and the table says so
    assert tools == [
        "lint_style",
        "search_evidence",
        "get_source_text",
        "check_draft",
        "submit_section (not counted)",
    ]


def test_costs_are_grouped_by_node_and_model():
    record = {
        "ts": utc_now(),
        "run_id": None,
        "role": "judge",
        "model": "openai:gpt-5.4-nano",
        "prompt_id": "revision_audit@v1",
        "input_tokens": 10,
        "cached_input_tokens": 0,
        "output_tokens": 5,
        "latency_s": 0.1,
        "status": "ok",
    }
    calls = [
        CallRecord(**record, node="style_loop/O", cost_usd=0.002, cache_hit=False),
        CallRecord(**record, node="style_loop/O", cost_usd=0.0, cache_hit=True),
        CallRecord(**{**record, "status": "rate_limited"}, node="verify", cost_usd=0.001, cache_hit=False),
    ]
    rows = data.cost_rows(calls)
    assert [(r["Node"], r["Calls"], r["Cache hits"], r["Failed"], r["Cost (USD)"]) for r in rows] == [
        ("style_loop/O", 2, 1, 0, 0.002),
        ("verify", 1, 0, 1, 0.001),
    ]


def test_the_download_lists_the_cited_sources_and_keeps_the_markers(archive):
    sources, _ = data.sources_and_evidence(archive)
    version = data.read_version(archive, "O-v1")
    text = data.version_markdown_for_download(version, sources, "A title")
    assert text.startswith("# A title\n") and "## Introduction" in text and "[@S01]" in text
    assert "- [@S01]: Paper 1 on Bitcoin direction" in text


def test_the_folder_stamp_changes_when_a_file_is_written(archive):
    before = data.folder_stamp(archive.root)
    archive.write_json("scratch.json", {"x": 1})
    assert data.folder_stamp(archive.root) != before


def test_a_run_whose_manifest_cannot_be_read_still_gets_a_history_row(archive):
    broken = config.runs_dir() / "20261204-000000-broken-0000"
    broken.mkdir()
    (broken / "manifest.json").write_text("{not json", encoding="utf-8")
    summary = data.run_summary(data.find_run(broken.name))
    assert summary.problem and "manifest.json cannot be read" in summary.problem
    assert data.history_rows([summary])[0]["Status"].startswith("manifest.json cannot be read")


def test_a_run_stopped_before_the_read_step_shows_its_sources_without_evidence(archive):
    archive.path("evidence.json").unlink()  # as the early runs of step 04: sources.json, no evidence.json
    rows = data.source_rows(archive)
    assert [row.key for row in rows] == ["S01", "S02", "S03", "S04"]
    assert all(row.evidence == 0 for row in rows)
    assert data.sources_and_evidence(archive)[1] == []
