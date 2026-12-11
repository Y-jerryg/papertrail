"""Step 12B part C: what the reworked pages show, on the small test archive (tests/ui_archive.py). Streamlit's
AppTest runs the app offline; widgets are found by key or by a constant of papertrail.ui.wording, never by a
label typed again here."""

from __future__ import annotations

import json
import shutil
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from papertrail import config, scans
from papertrail.store import RunStore
from papertrail.ui import common, data, evaluation, live_view, progress, research, state, wording
from tests.test_scans import PNG
from tests.test_ui import app, assert_clean, page, texts
from tests.ui_archive import copy_archive, isolated_template
from tests.ui_screen import first_screen

EXAMPLES = ("20261203-235357-dev-01-b9fe", "20261203-235704-dev-01-c743")


@pytest.fixture(autouse=True)
def _no_strategy_or_passcode(monkeypatch):
    monkeypatch.delenv(config.STYLE_STRATEGY_VAR, raising=False)
    monkeypatch.delenv(state.PASSCODE_VAR, raising=False)


@pytest.fixture(scope="module")
def _archive_template(tmp_path_factory) -> tuple[Path, str]:
    folder = tmp_path_factory.mktemp("ui-pages-template")
    return folder, isolated_template(folder)


@pytest.fixture
def archive(_archive_template) -> RunStore:
    return copy_archive(*_archive_template)


# =========================================================================== C4: comparing, in data
def test_paragraphs_are_paired_and_words_are_compared():
    runs = data.word_diff("We may use the old split here.", "We use the new split here now.")
    assert runs == [
        ("same", "We"),
        ("removed", "may"),
        ("same", "use the"),
        ("removed", "old"),
        ("added", "new"),
        ("same", "split"),
        ("removed", "here."),
        ("added", "here now."),
    ]
    pairs = data.paragraph_pairs(None, None, "abstract")
    assert pairs == []
    inline = common.word_diff_html(runs, side="inline")
    assert "<del" in inline and "line-through" in inline  # removed: background and strike-through
    assert "<ins" in inline and "text-decoration:underline" in inline  # added: background and underline
    before, after = common.word_diff_html(runs, side="before"), common.word_diff_html(runs, side="after")
    assert "<del" in before and "<ins" not in before and "<ins" in after and "<del" not in after


def test_the_copy_of_a_pair_is_a_markdown_table_for_the_report():
    pair = data.ParagraphPair("introduction", 2, "changed", "Old | text.", "New text.")
    text = data.pair_markdown(pair, "First draft (checked)", "Full rewrite, round 1 (final)")
    assert text.splitlines() == [
        "**Introduction, paragraph 2**",
        "",
        "| Before: First draft (checked) | After: Full rewrite, round 1 (final) |",
        "|---|---|",
        "| Old \\| text. | New text. |",
    ]


def test_the_summary_is_counted_from_the_archive(archive):
    catalog = data.version_catalog(archive)
    versions = {vid: data.read_version(archive, vid) for vid in ("v0", "O-v1")}
    summary = data.paper_summary(archive, catalog, versions)
    assert (summary.final_id, summary.chain, summary.strategy, summary.rounds) == ("O-v1", "O", "O", 1)
    assert summary.draft_words == data.version_words(versions["v0"])
    report = catalog.reports["O"]
    assert (summary.score_before, summary.score_after) == (report.start.density, report.final.density)
    assert summary.accepted_edits == 1 and summary.meaning_passed == 1 and summary.rejected_edits == 1
    assert summary.numbers_dropped == 0 and summary.citations_dropped == 0
    assert 0 < summary.sentences_rewritten < summary.sentences_total
    checked, verdicts = data.support_summary(archive)
    assert summary.cited_sentences == checked == sum(verdicts.values()) and set(verdicts) == {"supported"}
    # a number that goes missing is counted, not hidden
    assert data.number_counts("Accuracy was 54.3% on 1,000 days.") - data.number_counts("Accuracy was high.")


def test_citation_markers_become_numbers_shared_by_both_versions(archive):
    v0, final = data.read_version(archive, "v0"), data.read_version(archive, "O-v1")
    numbers = data.citation_numbers(final, v0)
    assert numbers["S01"] == 1 and sorted(numbers.values()) == list(range(1, len(numbers) + 1))
    assert data.with_numbers("As shown [@S01].", numbers) == "As shown [1]."
    assert data.with_numbers("Unknown [@S99].", numbers) == "Unknown [@S99]."  # shown as written, not dropped
    link = common.cited_text_html("As shown [@S01].", numbers, {"S01": "https://example.org/p1"})
    assert link == "As shown [<a href='https://example.org/p1' target='_blank' rel='noopener'>1</a>]."


# =========================================================================== C4: the page
def test_the_draft_page_opens_with_a_summary_card_and_named_versions(archive):
    at = page(app(archive), "draft")
    assert_clean(at)
    shown = texts(at)
    summary = data.paper_summary(
        archive, data.version_catalog(archive), {v: data.read_version(archive, v) for v in ("v0", "O-v1")}
    )
    assert f"**First draft:** {summary.draft_words:,} words" in shown
    assert f"{summary.cited_sentences} cited sentences checked against their sources" in shown
    assert f"**Revision ({wording.strategy_name('O')}, 1 round):**" in shown
    assert f"{summary.sentences_rewritten} of {summary.sentences_total} sentences rewritten" in shown
    assert f"{wording.STYLE_SCORE_NAME} {summary.score_before:.1f} → {summary.score_after:.1f}" in shown
    assert "numbers kept ✓  citations kept ✓  meaning check passed ✓ · 1 edit rejected" in shown
    picker = at.selectbox(key="version_pick")
    assert picker.value == "O-v1"
    assert [picker.format_func(v) for v in picker.options] == [
        "First draft (checked)",
        "Targeted edits, round 1 (final)",
        "Humanizer agent, round 1 (final)",
    ]
    assert [tab.label for tab in at.tabs] == [
        wording.TAB_READ,
        wording.TAB_CHANGED,
        wording.TAB_SCORE,
        wording.TAB_EDIT,
    ]
    assert any(c.value.startswith("Based on: First draft · Accepted · ") for c in at.caption)


def test_what_changed_starts_with_the_score_per_round_and_why_each_revision_stopped(archive):
    at = page(app(archive), "draft")
    shown = texts(at)
    assert f"**{wording.STYLE_SCORE_NAME} per round** (round 0 is the first draft)" in shown
    catalog = data.version_catalog(archive)
    for chain in ("O", "H"):
        report = catalog.reports[chain]
        values = f"{report.start.density:.2f} → {report.rounds[0].score_after.density:.2f}"
        stop = wording.stop_text(report.stop_reason, min_gain=report.min_gain)
        assert f"**{wording.strategy_name(chain)}:** {values}. {stop}" in shown
    chart, summaries = data.score_lines(catalog)
    assert chart["Round"] == [0, 1] and set(chart) == {"Round", "Targeted edits", "Humanizer agent"}
    assert [item["stop_reason"] for item in summaries] == ["max_rounds", "max_rounds"]


def test_side_by_side_inline_and_the_three_filters(archive):
    at = page(app(archive), "draft")
    assert at.radio(key="compare_view").value == wording.VIEW_SIDE_BY_SIDE
    assert at.radio(key="compare_filter").options == [
        wording.FILTER_ALL,
        wording.FILTER_CHANGED,
        wording.FILTER_REJECTED,
    ]
    title = "**Introduction, paragraph 1** · changed"
    unchanged = "##### Abstract: unchanged"
    kept = f"✓ **Kept** · {wording.target_label('introduction-p1')} · round 1"
    rejected = f"✕ **Rejected** · {wording.target_label('section:related_work')} · round 1"
    shown = texts(at)
    assert title in shown and unchanged in shown and kept in shown and rejected in shown
    changed_tab = at.tabs[1]
    assert changed_tab.label == wording.TAB_CHANGED
    side = [h.value for h in changed_tab.get("html")]
    removed = "In recent years,</del>"  # the accepted edit of the Introduction dropped this opener
    assert sum(removed in block for block in side) == 1  # struck through in the "before" column only
    # every changed paragraph can be copied as Markdown, with the versions named
    copies = [c.value for c in at.code if c.value.startswith("**Introduction, paragraph 1**")]
    assert len(copies) == 1
    assert "| Before: First draft (checked) | After: Targeted edits, round 1 (final) |" in copies[0]
    assert "[@S01]" not in copies[0] and "[1]" in copies[0]

    at.radio(key="compare_view").set_value(wording.VIEW_INLINE).run()
    assert_clean(at)
    inline = [h.value for h in at.tabs[1].get("html")]
    assert len(inline) == len(side) - 1  # one text per paragraph instead of a before and an after
    assert sum(removed in block for block in inline) == 1

    at.radio(key="compare_filter").set_value(wording.FILTER_CHANGED).run()
    shown = texts(at)
    assert title in shown and kept in shown and unchanged not in shown and rejected not in shown

    at.radio(key="compare_filter").set_value(wording.FILTER_REJECTED).run()
    shown = texts(at)
    assert rejected in shown and title not in shown and kept not in shown
    assert_clean(at)


def test_the_first_draft_has_nothing_before_it_and_offers_the_final_version(archive):
    at = page(app(archive), "draft")
    at.selectbox(key="version_pick").set_value("v0").run()
    assert any("You are reading the first draft" in i.value for i in at.info)
    assert any(c.value.startswith("The checked starting point of every revision") for c in at.caption)
    at.button(key="compare_show_final").click().run()
    assert at.selectbox(key="version_pick").value == "O-v1"


def test_the_score_tab_names_the_six_kinds_and_shows_flagged_examples(archive):
    at = page(app(archive), "draft")
    shown = texts(at)
    assert wording.STYLE_SCORE_NOTE in shown and "**Flagged examples from the text**" in shown
    report = data.version_catalog(archive).reports["O"]
    rates = data.category_rates(report.start)
    assert sum(rates.values()) == pytest.approx(report.start.density)  # the kinds add up to the score
    examples = data.style_examples(archive, "O", "v0")
    assert examples and {e.category for e in examples} <= set(wording.CATEGORY_NAMES)
    for category in {e.category for e in examples}:
        assert f"{wording.category_name(category)} (" in shown  # the course's name, not the linter's
    labels = [m.label for m in at.metric]
    assert f"{wording.STYLE_SCORE_NAME}: First draft" in labels
    assert f"{wording.STYLE_SCORE_NAME}: Targeted edits, round 1" in labels
    assert at.selectbox(key="diagnostics_chain").format_func("H") == wording.strategy_name("H")


def test_a_version_that_missed_the_improvement_rule_says_so(archive):
    info = data.VersionInfo("O-v2", "O", "O", 2, False, "O-v1", data.read_version(archive, "v0").created_at)
    assert info.label == "Targeted edits, round 2 (did not meet the improvement rule)"
    assert data.VersionCatalog((info,), {}).label("H-v9") == "Humanizer agent, round 9"  # named from the id


# =========================================================================== C5: evaluation, scan wizard
def pending(store: RunStore) -> list[scans.UnitStatus]:
    selection = scans.select_units(store, ["v0", "O-v1"])
    return [s for s in scans.unit_statuses(store, selection.units_to_scan) if s.state != "scanned"]


def fill_scan(at, stem: str, *, ai: str, mixed: str, human: str, verdict: str | None, shot: bytes | None):
    """Fill the wizard's form (set and submitted in one run: the widgets are inside a form)."""
    at.text_input(key=f"wiz_ai_{stem}").input(ai)
    at.text_input(key=f"wiz_mixed_{stem}").input(mixed)
    at.text_input(key=f"wiz_human_{stem}").input(human)
    if verdict is not None:
        at.radio(key=f"wiz_class_{stem}").set_value(verdict)
    if shot is not None:
        at.file_uploader(key=f"wiz_shot_{stem}").upload("scan.png", shot, "image/png")
    return at


def test_the_scan_wizard_saves_one_scan_with_its_screenshot_and_moves_to_the_next_text(archive):
    waiting = pending(archive)
    first, second = waiting[0].unit, waiting[1].unit
    assert (first.version_id, first.scope) == ("v0", "abstract")
    at = page(app(archive), "evaluation")
    at.button(key="wizard_open").click().run()
    assert_clean(at)
    total = len(waiting) + 1  # one text of the archive is scanned already
    assert f"**Text 2 of {total}** · First draft · Abstract · {first.words:,} words" in texts(at)
    assert first.text in [c.value for c in at.code]  # the text to copy, exactly the exported text
    assert wording.SCAN_STEPS in [c.value for c in at.caption]
    assert at.date_input(key=f"wiz_day_{first.stem}").value == date.today()

    fill_scan(at, first.stem, ai="12", mixed="8", human="80", verdict="human", shot=PNG)
    at.button(key=f"wiz_save_{first.stem}").click().run()
    assert_clean(at)
    assert any("Saved the scan of “First draft · Abstract”: 12% AI." in s.value for s in at.success)
    shot = scans.screenshot_path(archive.run_id, "v0", "abstract")
    assert shot.read_bytes() == PNG and shot.parent == config.gptzero_evidence_dir() / archive.run_id
    assert shot.name == "v0__abstract.png"  # the existing naming rule: <version>__<scope>
    record = scans.load_scores(archive)[first.unit_id]
    assert record.source_mode == "manual" and record.text_sha256 == first.text_sha256
    assert record.values["ai"] == pytest.approx(0.12) and record.values["predicted_class"] == "human"
    assert record.screenshot_path == scans.project_relative(shot)
    # the wizard moved on, and the count above went up
    label = f"First draft · {wording.scope_label(second.scope)}"
    assert f"**Text 3 of {total}** · {label} · {second.words:,} words" in texts(at)
    assert f"**2 of {total} done**" in texts(at)
    assert [s.unit.unit_id for s in pending(archive)] == [s.unit.unit_id for s in waiting[1:]]


def test_the_wizard_refuses_numbers_that_do_not_add_up_and_saves_nothing(archive):
    first = pending(archive)[0].unit
    at = page(app(archive), "evaluation")
    at.button(key="wizard_open").click().run()
    fill_scan(at, first.stem, ai="90", mixed="2", human="5", verdict="ai", shot=PNG)
    at.button(key=f"wiz_save_{first.stem}").click().run()
    assert not at.exception
    failure = next(e.value for e in at.error if "Saving the scan of" in e.value).replace("\\", "")
    assert "must sum to 100" in failure and "What to do next" in failure and "--ai" not in failure
    assert first.unit_id not in scans.load_scores(archive)
    assert not scans.screenshot_path(archive.run_id, first.version_id, first.scope).exists()
    assert "**Text 2 of" in texts(at)  # still the same text


@pytest.mark.parametrize(
    ("verdict", "shot", "reason"),
    [
        (None, PNG, "GPTZero's verdict is not chosen"),
        ("ai", None, "there is no screenshot"),
        ("ai", b"GIF89a not a png", "not a PNG or JPEG image"),
    ],
)
def test_the_wizard_asks_for_the_verdict_and_a_real_screenshot(archive, verdict, shot, reason):
    first = pending(archive)[0].unit
    at = page(app(archive), "evaluation")
    at.button(key="wizard_open").click().run()
    fill_scan(at, first.stem, ai="98", mixed="1", human="1", verdict=verdict, shot=shot)
    at.button(key=f"wiz_save_{first.stem}").click().run()
    assert not at.exception
    failure = next(e.value for e in at.error if "Saving the scan of" in e.value)
    assert reason in failure and "What to do next" in failure  # what, why, and what to do now
    assert first.unit_id not in scans.load_scores(archive)
    assert not list(scans.screenshot_folder(archive.run_id).glob(f"{first.stem}.*"))


def test_skipping_moves_on_and_identical_texts_are_explained_not_scanned_twice(archive):
    waiting = pending(archive)
    at = page(app(archive), "evaluation")
    selection = scans.select_units(archive, ["v0", "O-v1"])
    assert selection.same_text  # the revision left some sections as they were
    note = next(c.value for c in at.caption if "exactly the same as another one" in c.value)
    assert note.startswith(f"{len(selection.same_text)} texts skipped")
    assert "Targeted edits, round 1 · Abstract = First draft · Abstract" in note
    at.button(key="wizard_open").click().run()
    for index, status in enumerate(waiting):
        assert f"**Text {index + 2} of {len(waiting) + 1}**" in texts(at)
        at.button(key=f"wiz_skip_{status.unit.stem}").click().run()
        assert_clean(at)
    assert any(f"You skipped {len(waiting)} texts" in i.value for i in at.info)
    at.button(key="wizard_restart").click().run()
    assert f"**Text 2 of {len(waiting) + 1}**" in texts(at)
    assert not scans.load_scores(archive).keys() - {f"{archive.run_id}/v0/full"}  # skipping saves nothing


def test_the_wizard_prepares_texts_that_were_never_exported(archive):
    shutil.rmtree(archive.path("scans"))
    first = pending(archive)[0].unit
    at = page(app(archive), "evaluation")
    assert not archive.exists(scans.EXPORT_INDEX_FILE)  # looking at the page writes nothing
    at.button(key="wizard_open").click().run()
    assert_clean(at)
    index = scans.read_export_index(archive)
    assert index is not None and index.units[first.unit_id].text_sha256 == first.text_sha256
    fill_scan(at, first.stem, ai="0.97", mixed="0.02", human="0.01", verdict="ai", shot=PNG)
    at.button(key=f"wiz_save_{first.stem}").click().run()
    assert_clean(at)
    assert scans.load_scores(archive)[first.unit_id].values["ai"] == pytest.approx(0.97)


def test_results_of_the_evaluation_tooling_are_shown_when_they_exist(archive):
    folder = config.eval_results_dir("dev")
    folder.mkdir(parents=True)
    rows = [
        {"task_id": "DEV-01", "arm": "B0", "status": "done", "run_id": "20261207-000000-dev-01-b0b0"},
        {"task_id": "DEV-01", "arm": "O", "status": "done", "run_id": archive.run_id},
    ]
    rows[0].update(
        {"words_total": 1800, "density": 12.5, "gptzero": {"full": {"state": "scanned", "ai": 1.0}}}
    )
    rows[1].update(
        {"words_total": 1900, "density": 6.25, "gptzero": {"full": {"state": "pending", "ai": None}}}
    )
    payload = {"split": "dev", "arms": ["B0", "O"], "tasks": ["DEV-01"], "rows": rows}
    (folder / "metrics.json").write_text(json.dumps(payload), encoding="utf-8")
    study = config.study_dir()
    study.mkdir(parents=True)
    judged = {name: {"text": text} for name, text in (("human", "70%"), ("A0", "20%"), ("A1", "35%"))}
    score = {"readers_scored": 3, "trial": False, "meets_minimum_readers": True, "limits": "small sample"}
    score["pooled"] = {"judgements": 72, "judged_human": judged, "a1_minus_a0": 0.15}
    (study / "score.json").write_text(json.dumps(score), encoding="utf-8")
    at = page(app(archive), "evaluation")
    assert_clean(at)
    notes = [i.value for i in at.info]
    assert evaluation.BASELINE_NOT_RUN not in notes and evaluation.READERS_NOT_RUN not in notes
    table = next(d.value for d in at.dataframe if "Draft" in d.value.columns)
    assert list(table["Draft"]) == [wording.BASELINE_NAME, wording.strategy_name("O")]
    assert list(table["Task"]) == ["DEV-01 (this paper)", "DEV-01 (this paper)"]
    assert list(table[wording.STYLE_SCORE_NAME]) == [12.5, 6.25]
    assert list(table["GPTZero: whole paper AI"]) == ["100%", ""]  # an empty cell, never a made-up value
    readers = next(d.value for d in at.dataframe if "Paragraphs" in d.value.columns)
    assert list(readers["Judged as written by a person"]) == ["70%", "20%", "35%"]
    assert "+15.0 percentage points" in texts(at) and "3 readers judged 72 paragraphs." in texts(at)


# =========================================================================== C1: the Start page's two states
def fresh_app() -> AppTest:
    return AppTest.from_file(str(config.REPO_ROOT / "app.py"), default_timeout=90).run()


def test_without_a_paper_the_start_page_is_the_form(archive):
    at = fresh_app()
    assert_clean(at)
    assert at.title[0].value == wording.PAGE_START
    assert [s.value for s in at.subheader] == [wording.START_HEADING]
    assert not [line for line in first_screen(at, sidebar=False) if line.startswith("✓ 1 ")]  # no strip
    labels = {b.key: b.label for b in at.button if b.key}
    assert labels[research.START_KEY] == wording.START_LABEL
    assert labels[research.CHECK_KEY] == wording.CHECK_BRIEF_LABEL
    assert [labels[f"example_{task}"] for task in ("DEV-01", "DEV-02", "DEV-04")] == [
        "Bitcoin forecasting",
        "Hard case: an idea that already exists",
        "Not Bitcoin: RAG citations",
    ]
    assert at.checkbox(key="brief_auto").label == wording.AUTO_PICK_LABEL
    assert at.radio(key="brief_strategy").label == wording.REVISION_QUESTION
    assert wording.WHAT_HAPPENS_NEXT in [c.value for c in at.caption]
    more = next(e for e in at.expander if e.label.startswith(wording.MORE_OPTIONS))
    assert more.label == f"{wording.MORE_OPTIONS}: no venue · papers from 2018 · 0 constraints"
    at.button(key="example_DEV-01").click().run()
    more = next(e for e in at.expander if e.label.startswith(wording.MORE_OPTIONS))
    assert more.label == f"{wording.MORE_OPTIONS}: venue ICAIF · papers from 2018 · 2 constraints"


def test_selecting_a_paper_shows_the_paper_first_and_folds_the_form(archive):
    at = fresh_app()
    assert not any(e.label == wording.START_ANOTHER for e in at.expander)
    at.selectbox(key=state.RUN_KEY).set_value(archive.run_id).run()
    assert_clean(at)
    title = data.plan_title(archive)
    assert [s.value for s in at.subheader] == [
        title,
        research.IDEAS_HEADING,
    ]  # the paper, not "Start a paper"
    assert any(e.label == wording.START_ANOTHER for e in at.expander)
    assert at.button(key=research.START_KEY).label == wording.START_LABEL  # the form is still there, folded
    assert [line for line in first_screen(at, sidebar=False) if line.startswith("✓ 1 ")]
    at.selectbox(key=state.RUN_KEY).set_value(None).run()
    assert [s.value for s in at.subheader] == [wording.START_HEADING]


def test_the_recommended_revision_is_the_configured_default(archive, monkeypatch):
    for default in config.STYLE_STRATEGIES:
        monkeypatch.setattr(config, "DEFAULT_STYLE_STRATEGY", default)
        at = fresh_app()
        options = at.radio(key="brief_strategy").options
        assert len(options) == len(config.STYLE_STRATEGIES) == 3
        marked = [option for option in options if wording.RECOMMENDED in option]
        assert marked == [wording.strategy_option(default, recommended=True)]
        assert at.radio(key="brief_strategy").value == default
    assert {wording.strategy_option(s).split(":")[0] for s in config.STYLE_STRATEGIES} == {
        "Targeted edits",
        "Humanizer agent",
        "Full rewrite",
    }


def test_depth_estimates_come_from_past_papers_or_only_from_the_configured_targets(archive):
    at = fresh_app()  # the archive is a paper made step by step: no finished paper to measure
    options = at.radio(key="brief_mode").options
    assert options == [
        research.depth_option(progress.depth_text(progress.Estimate(mode, 0, None, None)))
        for mode in ("quick", "full")
    ]
    assert all(option.count("\\$") == 2 and "$" not in option.replace("\\$", "") for option in options)
    assert all("target at most" in option and "usually" not in option for option in options)
    for run_id in EXAMPLES:  # two finished quick papers
        shutil.copytree(
            config.REPO_ROOT / "tests" / "fixtures" / "example_runs" / run_id,
            config.examples_runs_dir() / run_id,
        )
    at = fresh_app()
    quick, full = at.radio(key="brief_mode").options
    assert quick.startswith("Quick: usually about ") and quick.endswith("(based on 2 past runs)")
    assert "target at most" in full  # no finished full paper yet


# =========================================================================== C2: the in-progress view
def stage_row(stage: str, status: str, seconds: float | None = None, started: datetime | None = None):
    return data.StageRow(stage, status, started, None, seconds, None)


def test_the_stage_list_names_every_stage_with_its_state_and_time():
    now = datetime(2026, 12, 8, 10, 0, 30, tzinfo=UTC)
    rows = [
        stage_row("intake", "done", 0.02),
        stage_row("scout", "done", 59.4),
        stage_row("read", "running", started=now - timedelta(seconds=12)),
    ]
    order = ("intake", "scout", "read", "ideate", "pick_idea", "plan", "draft", "verify", "style_loop/R")
    lines = progress.stage_lines(
        rows, order, waiting_idea=False, running_here=True, now_line="Read one paper.", now=now
    )
    assert lines == [
        "✓ Checking the brief · 0 s",
        "✓ Finding papers · 59 s",
        "● **Reading and extracting evidence** · 12 s so far",
        "&nbsp;&nbsp;&nbsp;↳ Read one paper.",
        "○ Proposing ideas",
        "○ Choosing the idea",
        "○ Planning the paper",
        "○ Writing",
        "○ Checking every cited sentence",
        "○ Revising",
    ]
    done = [*rows[:2], stage_row("read", "done", 3), stage_row("ideate", "done", 70)]
    waiting = progress.stage_lines(done, order, waiting_idea=True, running_here=False)
    assert waiting[4] == f"! **{wording.WAITING_FOR_IDEA}**"
    failed = progress.stage_lines(
        [*done, stage_row("plan", "failed")], order, waiting_idea=False, running_here=False
    )
    assert failed[5] == "✕ **Planning the paper** · stopped with a problem"
    stale = progress.stage_lines(rows, order, waiting_idea=False, running_here=False, now=now)
    assert stale[2].startswith("● Reading and extracting evidence · started at ")
    assert stale[2].endswith("not being written in this app now")


def test_what_is_being_done_is_said_in_sentences_built_from_the_events():
    search = {"tool_calls": [{"name": "search_papers", "args": {"query": "bitcoin forecasting"}}]}
    text = wording.activity_text(search)
    assert text.startswith("Searching Semantic Scholar for “bitcoin forecasting”.")
    assert f"tried again up to {config.LITERATURE_MAX_RETRIES} times; after that arXiv is used" in text
    arxiv = {"tool_calls": [{"name": "search_arxiv", "args": {"query": "bitcoin"}}]}
    assert wording.activity_text(arxiv) == "Searching arXiv for “bitcoin”."
    gave_up = {
        "service": "semantic_scholar",
        "reason": "unavailable: HTTP 429: {...} (gave up after 5 attempts)",
    }
    assert wording.activity_text(gave_up) == (
        "Semantic Scholar is limiting requests and did not answer after 5 attempts. The search goes on with "
        "arXiv only."
    )
    found = {"tool": "search_arxiv", "query": "bitcoin", "returned": 5, "error": None}
    assert wording.activity_text(found) == "arXiv: 5 papers found for “bitcoin”."
    wrote = {"section": "related_work", "words": 423, "attempts": 1}
    assert wording.activity_text(wrote) == "Wrote the Related Work: 423 words."
    rejected = {
        "round": 1,
        "target": "conclusion-p1",
        "reasons": ["audit:meaning: meaning_preserved is false"],
    }
    assert wording.activity_text(rejected) == (
        f"Revision round 1: Conclusion, paragraph 1 was not changed. {wording.REASON_TEXT['audit:meaning']}"
    )
    assert wording.activity_text({"scope": "node", "step": 2}) is None  # the stage line itself says it
    assert wording.activity_text({"something": "else"}) is None  # kept in the log under Details


def test_a_finished_paper_folds_its_steps_and_a_stopped_one_shows_them(archive):
    at = app(archive)
    folded = next(e for e in at.expander if e.label.startswith("How long each step took"))
    assert f"✓ {wording.STAGE_NAMES['scout']}" in folded.markdown[0].value
    for name in ("chains", "versions", "scans", "scores"):
        shutil.rmtree(archive.path(name))
    archive.stage_failed("plan", error="LLMCallError: HTTP 500 from the provider", input_hash="a" * 64)
    state.invalidate(data.find_run(archive.run_id))  # changed outside the app, within the stamp's second
    at = app(archive)
    assert not at.exception
    shown = texts(at)
    assert f"**{live_view.STAGES_HEADING}**" in shown
    assert f"✕ **{wording.STAGE_NAMES['plan']}** · stopped with a problem" in shown
    assert f"○ {wording.STAGE_NAMES['draft']}" in shown
    assert "**✕ 3 First draft**" in shown  # and the strip says the same


# =========================================================================== C3: the idea cards
def test_idea_cards_say_what_is_new_how_defensible_and_which_one_is_suggested():
    for run_id in EXAMPLES:
        shutil.copytree(
            config.REPO_ROOT / "tests" / "fixtures" / "example_runs" / run_id,
            config.examples_runs_dir() / run_id,
        )
    ref = data.find_run(EXAMPLES[0])
    view = data.ideas_view(ref.store())
    suggested, why = research.suggestion(view)
    assert suggested == "I2" == view.choice.idea.id
    assert why == (
        "Suggested because it has the highest defensibility score (3/5) and is the only idea that does not "
        "seem to exist already."
    )
    at = AppTest.from_file(str(config.REPO_ROOT / "app.py"), default_timeout=90)
    at.query_params["run"] = EXAMPLES[0]
    at.run()
    assert_clean(at)
    shown = texts(at).replace("\\", "")
    for idea in view.ideas:
        assert f"**{wording.idea_name(idea.id)}: {idea.title}**" in shown
        assert f"**How defensible is it? {idea.novelty.score}/5**" in shown
        assert f"{research.NEW_LABEL} {data.without_evidence_ids(idea.gap)}" in shown
        assert idea.gap_evidence_ids[0] not in data.without_evidence_ids(idea.gap)
    assert shown.count(f"★ {wording.SUGGESTED_BADGE}") == 1 and shown.count(research.CHOSEN_BADGE) == 1
    assert shown.count(":red-badge[May already exist]") == 2 and ":orange-badge[Related work exists]" in shown
    first_link = view.urls[view.ideas[0].novelty.closest_prior[0]]
    assert f"]({first_link})" in shown and "**Closest existing work:**" in shown
    assert "PaperTrail picked this idea for you." in shown
    assert not [b for b in at.button if b.key and b.key.startswith("choose_")]  # a choice is recorded


def test_an_idea_that_cannot_be_used_says_why(archive):
    for name in ("chains", "versions", "scans", "scores"):
        shutil.rmtree(archive.path(name))
    archive.path("idea.json").unlink()
    at = app(archive)
    assert not at.exception
    (use,) = [b for b in at.button if b.key and b.key.startswith("choose_")]
    assert use.label == wording.USE_IDEA_LABEL and use.disabled
    why = next(c.value for c in at.caption if c.value.startswith("Cannot be used now: "))
    assert "OPENAI_API_KEY" in why  # no key in tests: the reason is written under the button
    assert any("No idea has been chosen for this paper yet." in i.value for i in at.info)
    assert "**! 2 Papers & idea**" in texts(at)
