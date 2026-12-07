"""Step 12B part C: what the reworked pages show, on the small test archive (tests/ui_archive.py). Streamlit's
AppTest runs the app offline; widgets are found by key or by a constant of papertrail.ui.wording, never by a
label typed again here."""

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path

import pytest

from papertrail import config, scans
from papertrail.store import RunStore
from papertrail.ui import common, data, evaluation, state, wording
from tests.test_scans import PNG
from tests.test_ui import app, assert_clean, page, texts
from tests.ui_archive import copy_archive, isolated_template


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


def page_html(at) -> str:
    return "".join(h.value for h in at.get("html"))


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
