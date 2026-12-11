"""Step 12: smoke tests of the Streamlit app with Streamlit's own testing tool
(``streamlit.testing.v1.AppTest``, as in the installed Streamlit 1.66.1), on a small archive built
offline in a temporary PAPERTRAIL_HOME (tests/ui_archive.py). Every page renders without exceptions;
the passcode gate, the no-key banner, a citation click, the guarded hand edit, the GPTZero import and
the replay are exercised. No test sends anything over the network: conftest.py blocks it, and no key
is set unless a test sets a fake one. Widgets inside a form are set and submitted in one run (a run in
between would drop their staged values)."""

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from papertrail import config, graph, scans
from papertrail.nodes import human_edit
from papertrail.store import RunStore
from papertrail.ui import (
    common,
    data,
    draft_revise,
    evaluation,
    live,
    progress,
    research,
    runs_export,
    shell,
    state,
    wording,
)
from tests.fake_llm import FakeLLM
from tests.test_draft import make_gateway
from tests.test_revise import auditor
from tests.test_scans import PNG
from tests.ui_archive import CITED_INTRO, SUPPORT_REASON, copy_archive, isolated_template

APP = config.REPO_ROOT / "app.py"
PAGES = {
    "research": "src/papertrail/ui/pages/research.py",
    "draft": "src/papertrail/ui/pages/draft_revise.py",
    "evaluation": "src/papertrail/ui/pages/evaluation.py",
    "runs": "src/papertrail/ui/pages/runs_export.py",
}
TIMEOUT = 90


@pytest.fixture(autouse=True)
def _no_strategy_or_passcode(monkeypatch):
    monkeypatch.delenv(config.STYLE_STRATEGY_VAR, raising=False)
    monkeypatch.delenv(state.PASSCODE_VAR, raising=False)


@pytest.fixture(scope="module")
def _archive_template(tmp_path_factory) -> tuple[Path, str]:
    """Building the archive takes a few seconds: once per module, then copied into each test's home."""
    folder = tmp_path_factory.mktemp("ui-template")
    return folder, isolated_template(folder)


@pytest.fixture
def archive(_archive_template) -> RunStore:
    return copy_archive(*_archive_template)


def app(store: RunStore | None = None) -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=TIMEOUT)
    if store is not None:
        at.query_params["run"] = store.run_id
    return at.run()


def page(at: AppTest, name: str) -> AppTest:
    return at.switch_page(PAGES[name]).run()


def assert_clean(at: AppTest) -> None:
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error, [e.value for e in at.error]


def texts(at: AppTest) -> str:
    """Every visible text of the page, joined (markdown, captions, alerts, titles)."""
    parts: list[str] = []
    for kind in (
        "title",
        "header",
        "subheader",
        "markdown",
        "caption",
        "info",
        "warning",
        "error",
        "success",
    ):
        parts.extend(str(el.value) for el in getattr(at, kind))
    return "\n".join(parts)


def button(at: AppTest, label: str):
    return next(b for b in at.button if b.label == label)


# =========================================================================== every page
def test_every_page_renders_on_a_small_archive(archive):
    at = app(archive)
    assert_clean(at)
    assert at.title[0].value == wording.PAGE_START == "Start"
    assert at.session_state[state.RUN_KEY] == archive.run_id
    for name in ("draft", "evaluation", "runs"):
        page(at, name)
        assert_clean(at)
        assert at.title[0].value == wording.PAGE_TITLES[name]
    assert wording.PAGE_TITLES["runs"] == "History & export"
    page(at, "research")
    assert_clean(at)


def test_without_a_run_every_page_says_how_to_pick_one(archive):
    at = AppTest.from_file(str(APP), default_timeout=TIMEOUT).run()
    assert at.session_state[state.RUN_KEY] is None
    for name in ("draft", "evaluation", "runs"):
        page(at, name)
        assert not at.exception
        assert any(common.NO_PAPER_TEXT in el.value for el in at.info)  # what is missing ...
        assert common.START_LINK_LABEL in [link.label for link in at.page_link]  # ... and a next step
    page(at, "research")  # the Start page without a paper is the form itself (step 12B, C1)
    assert not at.exception
    assert [s.value for s in at.subheader] == [wording.START_HEADING]


def test_the_run_is_kept_in_the_url_so_a_refresh_shows_the_same_run(archive):
    at = app()
    at.selectbox(key=state.RUN_KEY).set_value(archive.run_id).run()
    assert at.query_params["run"] == archive.run_id
    refreshed = app(archive)  # a refresh: a new session that only has the URL
    assert refreshed.session_state[state.RUN_KEY] == archive.run_id
    assert archive.run_id in [code.value for code in refreshed.code]  # the paper's id, under its title


def test_an_unknown_run_in_the_url_is_reported_not_guessed(archive):
    at = AppTest.from_file(str(APP), default_timeout=TIMEOUT)
    at.query_params["run"] = "20991231-000000-nothing-0000"
    at.run()
    assert at.session_state[state.RUN_KEY] is None
    assert any("was not found" in w.value for w in at.sidebar.warning)


# =========================================================================== keys, passcode, live seam
def test_without_a_key_a_banner_says_so_and_the_live_start_is_disabled(archive):
    at = app(archive)
    banner = at.warning[0].value
    assert wording.NO_KEY_TEXT in banner and "OPENAI_API_KEY" in banner
    replay = at.button(key=shell.BANNER_REPLAY_KEY)
    assert replay.label == wording.REPLAY_EXAMPLE_LABEL and replay.disabled  # no example in this home
    start = at.button(key=research.START_KEY)
    assert start.label == wording.START_LABEL and start.disabled
    assert "Starting a paper needs OPENAI_API_KEY: add it to .env and restart the app" in texts(at)
    assert live.LIVE_RUNS_WIRED  # the reason is the key, not missing wiring (step 12 part B)


def test_with_a_key_there_is_no_banner_and_start_is_enabled(archive, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-real")
    at = app(archive)
    assert not any(wording.NO_KEY_TEXT in w.value for w in at.warning)
    assert not [b for b in at.button if b.key == shell.BANNER_REPLAY_KEY]
    assert not at.button(key=research.START_KEY).disabled  # part B wired live runs in (papertrail.ui.live)
    assert "test-key-not-real" not in texts(at)


def test_the_passcode_gate_asks_first_and_never_shows_the_passcode(archive, monkeypatch):
    monkeypatch.setenv(state.PASSCODE_VAR, "letmein-42")
    at = app(archive)
    assert not at.exception
    assert [t.value for t in at.title] == ["PaperTrail"]  # no page is rendered behind the gate
    at.text_input(key="passcode_input").input("wrong")
    button(at, "Enter").click().run()
    assert any("passcode is not right" in e.value for e in at.error)
    assert "letmein-42" not in texts(at)
    at.text_input(key="passcode_input").input("letmein-42")
    button(at, "Enter").click().run()
    assert not at.exception
    assert at.title[0].value == wording.PAGE_START
    assert "letmein-42" not in texts(at)


# =========================================================================== research page
def test_the_brief_form_explains_an_empty_area_and_accepts_an_example(archive):
    at = app(archive)  # with a paper selected the form is folded into "Start another paper"
    assert any(e.label == wording.START_ANOTHER for e in at.expander)
    assert at.button(key=research.CHECK_KEY).label == wording.CHECK_BRIEF_LABEL
    at.button(key=research.CHECK_KEY).click().run()
    assert any("Research area is empty" in e.value for e in at.error)
    at.button(key="example_DEV-01").click().run()
    assert at.text_area(key="brief_area").value.startswith("Short-horizon Bitcoin return")
    assert at.text_input(key="brief_venue").value == "ICAIF"
    at.button(key=research.CHECK_KEY).click().run()
    assert any(research.BRIEF_OK in s.value for s in at.success)
    at.text_input(key="brief_year").input("twenty")
    at.button(key=research.CHECK_KEY).click().run()
    assert any("must be a year such as 2018" in e.value for e in at.error)


def test_the_research_page_shows_progress_sources_and_idea_cards(archive):
    at = app(archive)
    assert_clean(at)
    shown = texts(at)
    assert f"#### {research.PAPERS_HEADING} (4)" in shown
    assert [s.value for s in at.subheader][-1] == research.IDEAS_HEADING
    sources = next(d.value for d in at.dataframe if "Why it was chosen" in d.value.columns)
    assert list(sources["Title"]) == [row.title for row in data.source_rows(archive)]
    assert "Key" not in sources.columns  # the archive's keys are under Details, not in the table
    assert research.CHOSEN_BADGE in shown  # the chosen idea is marked
    assert research.NEW_LABEL in shown and "**Closest existing work:**" in shown
    assert "**How defensible is it?" in shown
    # the steps with their times, under plain names; the internal names and the log are under Details
    steps = next(e for e in at.expander if e.label.startswith("How long each step took"))
    listed = " ".join(m.value for m in steps.markdown)
    assert f"✓ {wording.STAGE_NAMES['scout']} · " in listed and f"✓ {wording.REVISING} · " in listed
    details = next(e for e in at.expander if e.label == research.DETAILS_LABEL)
    assert "style_loop/O" in "".join(h.value for h in details.get("html"))
    assert "style_loop/O" in list(details.dataframe[0].value["Stage"])


def test_a_failed_stage_is_shown_with_its_step_reason_and_next_step(archive):
    archive.stage_failed(
        "style_loop/G", error="LLMCallError: HTTP 500 from the provider", input_hash="a" * 64
    )
    at = app(archive)
    assert not at.exception
    step = wording.stage_name("style_loop/G")  # the stage under its plain name
    failure = next(e.value for e in at.error if f"**{step} failed.**" in e.value)
    assert "HTTP 500" in failure and "What to do next" in failure
    assert "uv run papertrail revise --run-id" in failure and "--strategy G" in failure


# =========================================================================== draft & revise page
def test_a_citation_click_shows_the_evidence_the_source_and_the_audit_verdict(archive):
    at = page(app(archive), "draft")
    at.selectbox(key="version_pick").set_value("v0").run()
    cite = next(b for b in at.button if b.key and b.key.startswith("cite_v0_introduction-p1"))
    assert cite.label == "Show evidence 1" and cite.help == "Show the evidence for sentence 1"
    cite.click().run()
    assert_clean(at)
    shown = texts(at)
    assert "reach an accuracy of 54.3% on 1,000 test days" in shown.replace("\\", "")
    assert "Paper 1 on Bitcoin direction" in shown
    assert f"**{draft_revise.SUPPORT_HEADING}**" in shown
    assert f"✓ {wording.support_verdict('supported')}" in shown and SUPPORT_REASON in shown.replace("\\", "")
    picked = at.session_state["_sentence_pick"]
    assert picked[0] == "v0"
    page_html = "".join(h.value for h in at.get("html"))
    assert CITED_INTRO.split(" [@")[0][:30] in page_html
    # the citation marker is a numbered link to the cited paper, not the archive's key
    assert "[@S01]" not in page_html and "target='_blank' rel='noopener'>1</a>]" in page_html


def test_a_reworded_sentence_explains_which_version_introduced_it(archive):
    at = page(app(archive), "draft")
    at.selectbox(key="version_pick").set_value("H-v1").run()
    assert_clean(at)
    assert any(e.label == wording.AGENT_DETAILS_LABEL for e in at.expander)  # the agent's tool calls
    assert draft_revise.H_LEGEND in texts(at)
    paragraphs = data.version_paragraphs(data.read_version(archive, "H-v1"))
    added = next(
        s
        for items in paragraphs.values()
        for p in items
        for s in p.sentences
        if "A survey of 40 papers" in s.text
    )
    at.button(key=f"cite_H-v1_{added.sid}").click().run()
    shown = texts(at)
    agent = wording.strategy_name("H")
    assert f"Checked when the {agent} added or reworded it in round 1." in shown  # judged in that revision
    record = "support audit of chain H, round 1 (strategy H)"  # the record's own words, under Details
    assert record in shown.replace("\\", "")
    assert f"The {agent} added this sentence in round 1." in shown
    # a sentence the targeted edits left alone keeps the verdict of the first draft's check
    at.selectbox(key="version_pick").set_value("O-v1").run()
    at.button(key="cite_O-v1_introduction-p1-s2").click().run()
    assert "Checked with the first draft." in texts(at) and "support audit of v0" in texts(at)


def test_the_comparison_lists_accepted_and_rejected_edits_with_reasons(archive):
    at = page(app(archive), "draft")
    at.selectbox(key="version_pick").set_value("O-v1").run()
    assert at.selectbox(key="compare_before").value == "v0"
    shown = texts(at)
    assert f"✓ **Kept** · {wording.target_label('introduction-p1')} · round 1" in shown
    why = wording.REASON_TEXT["audit:meaning"]
    assert f"✕ **Rejected** · {wording.target_label('section:related_work')} · round 1: {why}" in shown
    rejected = next(
        e for e in at.expander if e.label == wording.rejected_expander_label("section:related_work", 1)
    )
    assert why in "\n".join(m.value for m in rejected.markdown)  # the reason as a sentence, not a code
    assert "Sentiment" in "".join(h.value for h in rejected.get("html"))  # the rejected text itself
    assert wording.STYLE_SCORE_NOTE in shown and "per 1,000 words" in wording.STYLE_SCORE_NOTE
    assert "AI probability" not in shown and "not an AI detector" in shown


def test_a_hand_edit_that_changes_a_number_is_refused_with_its_reason(archive):
    at = page(app(archive), "draft")
    at.selectbox(key="version_pick").set_value("v0").run()
    at.selectbox(key="edit_block").set_value("introduction-p1").run()
    area = next(t for t in at.text_area if t.key == "edit_text_v0_introduction-p1")
    area.input(area.value.replace("54.3%", "55.3%")).run()
    at.button(key="edit_submit").click().run()
    assert not at.exception
    refusal = next(e.value for e in at.error if wording.edit_outcome("rejected") in e.value)
    assert wording.REASON_TEXT["guard:numbers"] in refusal  # the reason as a sentence
    found = refusal.replace("\\", "")
    assert "numbers changed" in found and "54.3%" in found  # and what exactly the check found
    assert not archive.exists("chains/human/versions")


def test_a_harmless_hand_edit_is_audited_and_saved_as_a_new_version(archive, monkeypatch):
    fake = FakeLLM({"revision_audit": auditor()})
    monkeypatch.setattr(state, "audit_gateway", lambda: make_gateway(fake))
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-real")  # the fake gateway never uses it
    at = page(app(archive), "draft")
    at.selectbox(key="version_pick").set_value("v0").run()
    at.selectbox(key="edit_block").set_value("introduction-p1").run()
    area = next(t for t in at.text_area if t.key == "edit_text_v0_introduction-p1")
    old = "Bitcoin direction forecasting has drawn sustained interest from researchers."
    area.input(
        area.value.replace(
            old, "Bitcoin direction forecasting has attracted steady attention from researchers."
        )
    ).run()
    at.button(key="edit_submit").click().run()
    assert_clean(at)
    saved_as = wording.version_label("human-v1")
    assert any(f"**Saved as {saved_as}.**" in s.value for s in at.success)
    assert [r.prompt_id for r in fake.requests] == ["revision_audit"]
    at.button(key="show_human-v1").click().run()
    assert at.selectbox(key="version_pick").value == "human-v1"
    assert human_edit.edit_attempts(archive)[0]["outcome"] == "accepted"


def test_without_a_key_a_hand_edit_that_passes_the_guard_is_not_saved(archive):
    at = page(app(archive), "draft")
    at.selectbox(key="version_pick").set_value("v0").run()
    at.selectbox(key="edit_block").set_value("introduction-p1").run()
    area = next(t for t in at.text_area if t.key == "edit_text_v0_introduction-p1")
    old = "Bitcoin direction forecasting has drawn sustained interest from researchers."
    area.input(
        area.value.replace(
            old, "Bitcoin direction forecasting has attracted steady attention from researchers."
        )
    ).run()
    at.button(key="edit_submit").click().run()
    assert not at.exception
    note = next(w.value for w in at.warning if wording.edit_outcome("audit_unavailable") in w.value)
    assert wording.EDIT_NO_MODEL in note and "no API key was found" in note
    assert not archive.exists("chains/human")


# =========================================================================== evaluation page
def test_the_evaluation_table_shows_scores_pending_units_and_no_baseline_yet(archive):
    at = page(app(archive), "evaluation")
    assert_clean(at)
    table = at.dataframe[0].value
    assert list(table.columns) == list(scans.REPORT_HEADERS)
    full_v0 = table[(table["Scope"] == "full") & (table["Version"] == "v0")].iloc[0]
    assert full_v0["AI"] == "0.98" and full_v0["Source"] == "manual"
    assert (table["AI"] == "pending").any()
    shown = texts(at)
    # the conclusion first, in plain figures; the scan commands' own line is under Details
    assert f"**{wording.MAIN_RESULT}**" in shown
    figures = {m.label: m.value for m in at.metric}
    assert figures["Before: First draft"] == "98% AI"
    assert figures["After: Targeted edits, round 1"] == "not scanned yet"
    assert "Primary metric (full unit, class_probabilities.ai): v0 0.98 -> O-v1 pending" in shown
    total, done = progress.scan_counts(data.find_run(archive.run_id))
    assert done == 1 and f"**{done} of {total} done**" in shown
    assert at.button(key="wizard_open").label == wording.SCAN_CONTINUE
    notes = [i.value for i in at.info]
    assert evaluation.BASELINE_NOT_RUN in notes and evaluation.READERS_NOT_RUN in notes  # said, not faked


def test_a_manual_scan_is_imported_with_its_screenshot_from_the_form(archive):
    at = page(app(archive), "evaluation")
    at.selectbox(key="eval_unit").set_value("O-v1/full")  # inside the form: sent with the submit
    at.text_input(key="eval_ai").input("12%")
    at.text_input(key="eval_human").input("80%")
    at.text_input(key="eval_mixed").input("8%")
    at.selectbox(key="eval_class").set_value("human")
    at.date_input(key="eval_day").set_value(date.today())
    at.file_uploader(key="eval_screenshot").upload("scan.png", PNG, "image/png")
    at.button(key="eval_submit").click().run()
    assert_clean(at)
    name = "Targeted edits, round 1 · Whole paper"
    assert at.selectbox(key="eval_unit").format_func("O-v1/full") == name
    assert any(f"Saved the scan of “{name}”: 12% AI." in s.value for s in at.success)
    shot = scans.screenshot_path(archive.run_id, "O-v1", "full")
    assert shot.read_bytes() == PNG
    record = scans.load_scores(archive)[f"{archive.run_id}/O-v1/full"]
    assert record.values["ai"] == pytest.approx(0.12) and record.source_mode == "manual"
    table = at.dataframe[0].value  # the page ran again: the table shows the new score
    row = table[(table["Scope"] == "full") & (table["Version"] == "O-v1")].iloc[0]
    assert row["AI"] == "0.12" and row["Class"] == "human"


def test_a_bad_manual_scan_is_refused_and_nothing_is_saved(archive):
    at = page(app(archive), "evaluation")
    at.selectbox(key="eval_unit").set_value("O-v1/full")  # inside the form: sent with the submit
    at.text_input(key="eval_ai").input("90")
    at.text_input(key="eval_human").input("5")
    at.text_input(key="eval_mixed").input("2")
    at.file_uploader(key="eval_screenshot").upload("scan.png", PNG, "image/png")
    at.button(key="eval_submit").click().run()
    assert not at.exception
    failure = next(e.value for e in at.error if "Saving the scan of" in e.value)
    assert "must sum to 100" in failure.replace("\\", "") and "What to do next" in failure
    assert not scans.screenshot_path(archive.run_id, "O-v1", "full").exists()
    assert f"{archive.run_id}/O-v1/full" not in scans.load_scores(archive)


# =========================================================================== runs & export page
def test_the_runs_page_lists_runs_offers_downloads_and_costs(archive):
    at = page(app(archive), "runs")
    assert_clean(at)
    history = at.dataframe[0].value  # under Details: every paper with its identifiers
    assert archive.run_id in list(history["Run"])
    title = data.plan_title(archive)
    assert f"**{title}**" in texts(at).replace("\\", "")  # the list itself names the paper by its title
    labels = {b.key: b.label for b in at.button if b.key}
    assert labels[f"open_{archive.run_id}"] == wording.OPEN_LABEL
    assert labels[f"replay_{archive.run_id}"] == wording.REPLAY_LABEL
    downloads = {d.key: d.label for d in at.download_button}
    assert downloads[f"download_row_{archive.run_id}"] == wording.DOWNLOAD_LABEL
    final = "Download the final version as Markdown (Targeted edits, round 1)"
    assert downloads["download_final_version"] == final
    by_step = next(d.value for d in at.dataframe if "Step" in d.value.columns)
    revising = {wording.stage_name(f"style_loop/{s}", detailed=True) for s in ("O", "H")}
    assert revising <= set(by_step["Step"])  # the steps under their plain names
    costs = next(d.value for d in at.dataframe if "Node" in d.value.columns)  # under Details
    assert {"style_loop/O", "style_loop/H"} <= set(costs["Node"])


def test_a_replay_shows_every_event_without_network_or_key(archive):
    at = page(app(archive), "runs")
    at.selectbox(key="replay_run").set_value(archive.run_id).run()
    at.select_slider(key="replay_speed").set_value("instant").run()
    start_replay(at)
    assert_clean(at)
    events = archive.read_events()
    assert any(f"Replay finished: {len(events)} events" in s.value for s in at.success)
    assert len(at.status) >= 3
    result = f"{wording.strategy_name('O')}: {wording.STYLE_SCORE_NAME} "
    assert any(result in c.value for s in at.status for c in s.caption)  # what the step produced
    assert wording.REPLAY_NOTE in [c.value for c in at.caption]  # no model is called, nothing is spent


def choose_replay_idea(at: AppTest) -> AppTest:
    """When a replay has stopped to ask for the idea, choose the one idea it offers (the saved paper's), so
    that the replay runs to its end. Nothing to do when the replay did not stop."""
    offered = [b for b in at.button if str(b.key).startswith("replay_choose_") and not b.disabled]
    if offered:
        assert len(offered) == 1  # only the idea the paper was written about
        offered[0].click().run()
    return at


def start_replay(at: AppTest) -> AppTest:
    """Press "Replay this paper" and let the replay run to its end (see :func:`choose_replay_idea`)."""
    at.button(key="replay_start").click().run()
    return choose_replay_idea(at)


def with_whole_paper_events(archive, *, stop_after: int | None = None) -> str | None:
    """Wrap the archive's record in the two events about the whole paper, as a pipeline run has them (the
    test archive is built step by step, without them). With ``stop_after`` the record is cut right after the
    first step start at or after that line; returns the step that was cut, else None."""
    path = archive.root / "events.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    events = [json.loads(line) for line in lines]
    whole = {"node": graph.PIPELINE_NODE, "data": {}}
    start = json.dumps({**events[0], **whole, "type": "start", "message": "Pipeline started"})
    end = json.dumps({**events[-1], **whole, "type": "end", "message": "Pipeline finished"})
    if stop_after is None:
        path.write_text("\n".join([start, *lines, end]) + "\n", encoding="utf-8")
        return None
    cut = next(i for i, event in enumerate(events) if i >= stop_after and event["type"] == "start")
    path.write_text("\n".join([start, *lines[: cut + 1]]) + "\n", encoding="utf-8")
    return events[cut]["node"]


def replay_labels(archive) -> tuple[AppTest, list[str]]:
    at = page(app(archive), "runs")
    at.selectbox(key="replay_run").set_value(archive.run_id).run()
    at.select_slider(key="replay_speed").set_value("instant").run()
    start_replay(at)
    assert_clean(at)
    return at, [s.label for s in at.status]


def test_a_replay_leaves_no_box_busy_and_shows_the_whole_paper_in_one_box(archive):
    """The events about the whole paper come first and last. They share one box, which is busy while the
    steps run and done at the end; a second box at the bottom would leave the first one spinning."""
    assert runs_export.WHOLE_PAPER_NODE == graph.PIPELINE_NODE
    with_whole_paper_events(archive)
    at, labels = replay_labels(archive)
    whole = wording.stage_name(graph.PIPELINE_NODE, detailed=True)
    assert [label for label in labels if label.startswith(whole)] == [f"{whole}: done"]
    assert labels[0] == f"{whole}: done"  # at the top, above the steps
    assert all(s.state != "running" for s in at.status), labels


def test_a_replay_of_a_stopped_paper_says_which_step_did_not_finish(archive):
    """A record that ends in the middle of a step: its box and the paper's box say so and stop spinning."""
    node = with_whole_paper_events(archive, stop_after=4)
    at, labels = replay_labels(archive)
    whole = wording.stage_name(graph.PIPELINE_NODE, detailed=True)
    assert f"{whole}: {runs_export.NOT_FINISHED}" in labels
    assert labels[-1] == f"{wording.stage_name(node, detailed=True)}: {runs_export.NOT_FINISHED}"
    assert all(s.state != "running" for s in at.status), labels


def test_example_runs_are_listed_replayable_and_read_only(archive):
    example_home = config.examples_runs_dir()
    example_home.mkdir(parents=True)
    shutil.copytree(archive.root, example_home / archive.root.name)
    shutil.rmtree(archive.root)  # only the example copy is left
    at = app(archive)
    assert at.session_state[state.RUN_KEY] == archive.run_id
    assert "read-only" in "\n".join(c.value for c in at.sidebar.caption)
    page(at, "draft")
    assert any(i.value == draft_revise.READ_ONLY_EDIT for i in at.info)
    page(at, "evaluation")
    assert any("read-only" in i.value for i in at.info)
    page(at, "runs")
    at.selectbox(key="replay_run").set_value(archive.run_id).run()
    at.select_slider(key="replay_speed").set_value("instant").run()
    start_replay(at)
    assert any("Replay finished" in s.value for s in at.success)
