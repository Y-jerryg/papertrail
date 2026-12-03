"""Tests of papertrail.scans and the ``scan`` command: units, ``final``, plan, export, manual import, the
invalidation rule, the API route (``httpx.MockTransport`` only) and the before/after report.

The runs are built directly in the archive (v0 plus small revision chains). All scores here are test data:
the manual values are typed in by the tests and the API bodies are synthetic; none is GPTZero output.
"""

from __future__ import annotations

import csv
import io
import json
from datetime import date

import httpx
import pytest

from papertrail import cli, config, scans
from papertrail import text as textutils
from papertrail.scan_command import (
    run_scan_api,
    run_scan_export,
    run_scan_import,
    run_scan_plan,
    run_scan_report,
)
from papertrail.schemas import (
    SECTION_NAMES,
    Block,
    ContractViolation,
    ScoreRecord,
    Section,
    new_draft_version,
    utc_now,
)
from papertrail.store import RunStore
from papertrail.tools import detector
from tests import samples
from tests.test_detector import synthetic_gptzero_body

PNG = b"\x89PNG\r\n\x1a\n" + b"synthetic test screenshot, not a real image"
V0_TEXTS = {
    "abstract": ["We ask whether public data adds signal to one-day Bitcoin direction forecasts."],
    "introduction": [
        "Earlier studies forecast the direction of Bitcoin returns with technical indicators [@S01].",
        "We will compare **three** feature sets under one fixed protocol.",
    ],
    "related_work": ["Search interest has served as a proxy for investor attention [@S01; @S02]."],
    "methodology": ["The same classifier is trained on each feature set with walk-forward splits."],
    "experiments": ["We will report accuracy and log loss on 1,000 test days."],
    "conclusion": ["The comparison will show which public source, if any, adds signal."],
}
O_EXPERIMENTS = ["Accuracy and log loss will be reported on 1,000 test days, one split at a time."]


def sections_of(texts: dict[str, list[str]]) -> list[Section]:
    return [
        Section(name=name, blocks=[Block(id=f"{name}-p{i}", text=t) for i, t in enumerate(texts[name], 1)])
        for name in SECTION_NAMES
    ]


def add_chain(store: RunStore, chain: str, *, accepted: bool = True, strategy: str | None = None) -> None:
    """A finished one-round chain: ``<chain>-v1`` changes the experiments section; with ``accepted=False``
    the round ended at a plateau and the chain's final version is v0."""
    strategy = strategy or chain[0]
    version_id = f"{chain}-v1"
    texts = {**V0_TEXTS, "experiments": O_EXPERIMENTS}
    version = new_draft_version(
        version_id=version_id,
        parent_id="v0",
        round=1,
        strategy=strategy,
        sections=sections_of(texts),
        accepted=accepted,
    )
    store.write_version(version, folder=f"chains/{chain}/versions")
    after = samples.make_style_score(version_id, weighted_total=9.0, density=4.8)
    round_ = samples.make_round(
        version_id=version_id,
        score_after=after,
        outcome="accepted" if accepted else "plateau",
        version_accepted=accepted,
    )
    final_id = version_id if accepted else "v0"
    report = samples.make_loop_report(
        run_id=store.run_id,
        chain=chain,
        strategy=strategy,
        stage=f"style_loop/{chain}",
        rounds=[round_],
        stop_reason="max_rounds" if accepted else "plateau",
        final_version_id=final_id,
        final=after if accepted else samples.make_style_score("v0"),
    )
    store.write_json(f"chains/{chain}/loop_report.json", report)


def scan_store(*chains: str, plateau: tuple[str, ...] = ()) -> RunStore:
    store = RunStore.create(samples.make_brief())
    v0 = new_draft_version(
        version_id="v0",
        parent_id=None,
        round=0,
        strategy="draft",
        sections=sections_of(V0_TEXTS),
        accepted=True,
    )
    store.write_version(v0)
    for chain in chains:
        add_chain(store, chain, accepted=chain not in plateau)
    return store


def save_screenshot(store: RunStore, label: str, data: bytes = PNG, suffix: str = ".png"):
    version_id, scope = label.split("/")
    path = scans.screenshot_path(store.run_id, version_id, scope, suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def exported(store: RunStore, versions: str = "v0,final", **kwargs) -> scans.Selection:
    selection = scans.select_units(store, versions, **kwargs)
    scans.export_units(store, list(selection.units))
    return selection


def import_values(store: RunStore, label: str, values=("98", "1", "1"), klass: str = "ai", **kwargs):
    save_screenshot(store, label)
    return scans.import_manual_score(
        store,
        label,
        ai=values[0],
        human=values[1],
        mixed=values[2],
        predicted_class=klass,
        scanned_on=kwargs.pop("scanned_on", date.today().isoformat()),
        **kwargs,
    )


def statuses(store: RunStore, versions: str = "v0,final") -> dict[str, scans.UnitStatus]:
    selection = scans.select_units(store, versions)
    return {status.unit.label: status for status in scans.unit_statuses(store, selection.units)}


def fill_csv(path, entries: dict[str, dict[str, str]]) -> None:
    """Type values into the to-do CSV the way a person would (in a spreadsheet)."""
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        fields, rows = reader.fieldnames, list(reader)
    for row in rows:
        row.update(entries.get(row["unit"], {}))
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture(autouse=True)
def _default_strategy(monkeypatch):
    """The tests rely on the default strategy unless they set PAPERTRAIL_STYLE_STRATEGY themselves."""
    monkeypatch.delenv("PAPERTRAIL_STYLE_STRATEGY", raising=False)


# =========================================================================== units and names
def test_every_version_has_seven_units_with_ids_words_and_hashes():
    store = scan_store("O")
    selection = scans.select_units(store, "v0,final")
    assert [unit.label for unit in selection.units] == [
        f"{version}/{scope}" for version in ("v0", "O-v1") for scope in ("full", *SECTION_NAMES)
    ]
    unit = selection.units[0]
    assert unit.unit_id == f"{store.run_id}/v0/full"
    assert unit.stem == "v0__full" and unit.text_file == "scans/units/v0__full.txt"
    assert unit.screenshot == config.gptzero_evidence_dir() / store.run_id / "v0__full.png"
    for unit in selection.units:
        assert unit.words == textutils.word_count(unit.text) > 0
        assert unit.text_sha256 == textutils.text_sha256(unit.text)
    by_label = {unit.label: unit for unit in selection.units}
    assert by_label["v0/full"].words == sum(by_label[f"v0/{name}"].words for name in SECTION_NAMES)


def test_a_unit_can_be_named_in_three_ways():
    store = scan_store("O")
    run_id = store.run_id
    for ref in (
        f"{run_id}/O-v1/related_work",
        "O-v1/related_work",
        "O-v1__related_work",
        "O-v1__related_work.txt",
    ):
        assert scans.parse_unit_ref(run_id, ref) == ("O-v1", "related_work")
    for bad in ("v0", "v0/summary", "20261204-010203-other-ab12/v0/full", "a/b/c/d", "../v0/full"):
        with pytest.raises(scans.ScanInputError):
            scans.parse_unit_ref(run_id, bad)


def test_the_lite_tier_has_only_the_full_unit_of_each_version():
    store = scan_store("O")
    selection = scans.select_units(store, "v0,final", tier="lite")
    assert [unit.label for unit in selection.units] == ["v0/full", "O-v1/full"]
    with pytest.raises(scans.ScanInputError, match="unknown tier"):
        scans.select_units(store, "v0", tier="medium")


def test_units_with_the_same_text_are_marked_and_counted_once():
    store = scan_store("O")
    selection = scans.select_units(store, "v0,final")
    assert selection.same_text[f"{store.run_id}/O-v1/abstract"] == f"{store.run_id}/v0/abstract"
    assert f"{store.run_id}/O-v1/experiments" not in selection.same_text  # changed by the revision
    assert f"{store.run_id}/O-v1/full" not in selection.same_text
    assert len(selection.units_to_scan) == 7 + 2  # v0's 7, then O-v1's full and experiments
    plan = scans.plan_of(store, selection)
    assert plan.units_to_scan == 9 and plan.units_total == 14
    assert (
        next(u for u in plan.units if u.unit_id.endswith("O-v1/methodology")).same_text_as == "v0/methodology"
    )


# =========================================================================== which version is final
def test_final_is_the_chain_of_the_configured_strategy(monkeypatch):
    store = scan_store("O", "G", plateau=("G",))
    resolved = scans.resolve_final(store)
    assert (resolved.version_id, resolved.chain) == ("O-v1", "O")
    assert "PAPERTRAIL_STYLE_STRATEGY not set, default O" in resolved.resolution
    assert "names O-v1 as the final version" in resolved.resolution
    monkeypatch.setenv("PAPERTRAIL_STYLE_STRATEGY", "H")
    with pytest.raises(scans.ScanInputError, match=r"several chains \(G, O\)\. Pass --chain"):
        scans.resolve_final(store)
    assert scans.resolve_final(store, chain="O").version_id == "O-v1"
    monkeypatch.setenv("PAPERTRAIL_STYLE_STRATEGY", "Q")
    with pytest.raises(scans.ScanInputError, match="must be one of O, H"):
        scans.resolve_final(store)


def test_final_is_the_only_chain_when_the_strategy_has_none_and_v0_is_scanned_once():
    store = scan_store("G", plateau=("G",))
    resolved = scans.resolve_final(store)
    assert (resolved.version_id, resolved.chain) == ("v0", "G")
    assert "the only chain is G" in resolved.resolution
    selection = scans.select_units(store, "v0,final")
    assert selection.versions[1].same_as == "v0"
    assert [unit.version_id for unit in selection.units] == ["v0"] * 7


def test_final_comes_from_report_json_when_finalize_wrote_one():
    store = scan_store("O", "G", plateau=("G",))
    store.write_json("report.json", {"final_version_id": "O-v1", "chain": "O", "other": "fields are ignored"})
    resolved = scans.resolve_final(store)
    assert resolved.version_id == "O-v1" and "report.json (written by finalize)" in resolved.resolution
    assert scans.resolve_final(store, chain="G").version_id == "v0"  # --chain wins
    store.write_json("report.json", {"final": "O-v1"})
    with pytest.raises(scans.ScanInputError, match="does not name the final version"):
        scans.resolve_final(store)
    store.write_json("report.json", {"final_version_id": "G-v1"})
    with pytest.raises(scans.ScanInputError, match="not an accepted version"):
        scans.resolve_final(store)


def test_final_needs_a_finished_chain():
    store = scan_store()
    with pytest.raises(scans.ScanInputError, match="no revision chain yet"):
        scans.resolve_final(store)
    with pytest.raises(scans.ScanInputError, match="no revision chain 'X'"):
        scans.resolve_final(store, chain="X")
    add_chain(store, "O")
    report = store.read_json("chains/O/loop_report.json")
    report.update(status="running", stop_reason=None)
    store.write_json("chains/O/loop_report.json", report)
    with pytest.raises(scans.ScanInputError, match="has not finished"):
        scans.resolve_final(store)


def test_explicit_versions_and_unknown_ones():
    store = scan_store("O", "G", plateau=("G",))
    resolved = scans.resolve_versions(store, "v0,G-v1,O-v1")
    assert [item.version_id for item in resolved] == ["v0", "G-v1", "O-v1"]
    assert (
        "NOT accepted" in resolved[1].resolution and "round 1 of chain O, accepted" in resolved[2].resolution
    )
    with pytest.raises(
        scans.ScanInputError, match=r"no version 'O-v9' \(versions: v0, G-v1, O-v1; or 'final'\)"
    ):
        scans.resolve_versions(store, "v0,O-v9")
    with pytest.raises(scans.ScanInputError, match="not a version id"):
        scans.resolve_versions(store, "v0,../x")


# =========================================================================== plan and export
def test_plan_word_counts_equal_the_words_of_the_exported_files():
    store = scan_store("O")
    selection = scans.select_units(store, "v0,final")
    scans.write_plan(store, selection)
    plan = store.read_json(scans.PLAN_FILE, scans.ScanPlan)
    result = scans.export_units(store, list(selection.units))
    assert len(result.files) == 14
    for planned in plan.units:
        text = store.read_text(planned.text_file)
        assert textutils.word_count(text) == planned.words
        assert textutils.text_sha256(text) == planned.text_sha256
        assert "[@" not in text and "**" not in text and "##" not in text
    assert plan.words_total == sum(u.words for u in plan.units)
    assert plan.versions[1].requested == "final" and plan.versions[1].version_id == "O-v1"


def test_export_writes_the_index_and_a_todo_list_with_screenshot_names():
    store = scan_store("O")
    selection = exported(store)
    index = scans.read_export_index(store)
    assert index is not None and len(index.units) == 14
    entry = index.units[f"{store.run_id}/v0/full"]
    assert entry.text_sha256 == selection.units[0].text_sha256 and entry.text_rule == "scan_text@v1"
    todo = store.read_text(scans.TODO_MD_FILE)
    assert f"eval/gptzero/{store.run_id}/v0__full.png" in todo
    assert f"runs/{store.run_id}/scans/units/v0__full.txt" in todo
    assert "same text as v0/abstract: scan that unit only" in todo
    assert "by a person, by hand" in todo
    assert (config.gptzero_evidence_dir() / store.run_id).is_dir()
    header = store.read_text(scans.TODO_CSV_FILE).splitlines()[0]
    assert header.split(",") == list(scans.CSV_FIELDS)


# =========================================================================== manual import
def test_an_imported_scan_is_stored_as_a_gptzero_score_of_the_exported_text():
    store = scan_store("O")
    exported(store)
    result = import_values(store, "v0/full", detector_version="synthetic-shown-version")
    record = store.read_json("scores/gptzero/v0__full.json", ScoreRecord)
    assert record == result.record
    assert record.unit_id == f"{store.run_id}/v0/full" and record.detector == "gptzero"
    assert (
        record.source_mode == "manual" and record.values["ai"] == 0.98 and record.values["precision"] == 0.01
    )
    assert record.screenshot_path == f"eval/gptzero/{store.run_id}/v0__full.png"
    assert record.values["screenshot_sha256"] and record.detector_version == "synthetic-shown-version"
    assert record.text_sha256 == scans.current_unit(store, "v0", "full").text_sha256
    assert statuses(store)["v0/full"].state == "scanned"


def test_an_edited_text_file_is_refused_with_text_changed_export_again():
    store = scan_store("O")
    exported(store)
    path = store.path("scans/units/v0__abstract.txt")
    path.write_text(path.read_text(encoding="utf-8").replace("public data", "open data"), encoding="utf-8")
    with pytest.raises(scans.TextChangedError, match="text changed, export again"):
        import_values(store, "v0/abstract")
    assert not store.exists("scores/gptzero/v0__abstract.json")
    exported(store)  # exporting again restores the file; the import then goes through
    assert import_values(store, "v0/abstract").record.values["ai"] == 0.98


def test_an_export_of_another_text_is_refused_until_exported_again(monkeypatch):
    store = scan_store("O")
    exported(store)
    real = detector.version_scan_texts

    def changed_rule(version):  # as if the plain-text rule had changed since the export
        return {scope: text + " Changed." for scope, text in real(version).items()}

    monkeypatch.setattr(detector, "version_scan_texts", changed_rule)
    with pytest.raises(scans.TextChangedError, match="now has another text"):
        import_values(store, "v0/full")


def test_probabilities_that_do_not_sum_to_one_are_refused():
    store = scan_store("O")
    exported(store)
    with pytest.raises(scans.ScanInputError, match="must sum to 100 %"):
        import_values(store, "v0/full", values=("90", "5", "2"))
    with pytest.raises(scans.ScanInputError, match="must sum to 1"):
        import_values(store, "v0/full", values=("0.5", "0.3", "0.3"))
    assert not store.exists("scores/gptzero/v0__full.json")


def manual(store: RunStore, label: str, **kwargs) -> scans.ImportResult:
    """An import without saving a screenshot first."""
    values = {"ai": "98", "human": "1", "mixed": "1", "predicted_class": "ai"}
    values |= {"scanned_on": date.today().isoformat(), **kwargs}
    return scans.import_manual_score(store, label, **values)


def test_an_import_needs_an_export_and_a_screenshot_named_after_the_unit(tmp_path):
    store = scan_store("O")
    with pytest.raises(scans.ScanInputError, match="was never exported"):
        manual(store, "v0/full")
    exported(store)
    with pytest.raises(scans.ScanInputError, match="no screenshot for unit v0/full: save the screenshot"):
        manual(store, "v0/full")
    elsewhere = tmp_path / "Screenshot 2026-12-05.png"
    elsewhere.write_bytes(PNG)
    with pytest.raises(scans.ScanInputError, match=r"must be saved as eval/gptzero/.*/v0__full\.png"):
        manual(store, "v0/full", screenshot=elsewhere)
    save_screenshot(store, "v0/full", data=b"not an image")
    with pytest.raises(scans.ScanInputError, match="not a PNG or JPEG image"):
        manual(store, "v0/full")
    jpg = save_screenshot(store, "v0/introduction", data=b"\xff\xd8\xff" + b"synthetic", suffix=".jpg")
    result = manual(store, "v0/introduction", ai="2", human="97", predicted_class="human", screenshot=jpg)
    assert result.record.screenshot_path.endswith("v0__introduction.jpg")
    assert not store.exists("scores/gptzero/v0__full.json")


def test_scan_dates_in_the_future_or_before_the_export_are_refused():
    store = scan_store("O")
    exported(store)
    with pytest.raises(scans.ScanInputError, match="in the future"):
        import_values(store, "v0/full", scanned_on="2999-01-01")
    with pytest.raises(scans.ScanInputError, match="before the text was exported"):
        import_values(store, "v0/full", scanned_on="2020-01-01")


def test_a_second_import_of_the_same_unit_needs_replace_and_keeps_the_old_record():
    store = scan_store("O")
    exported(store)
    import_values(store, "v0/full")
    assert import_values(store, "v0/full").unchanged  # the same values again: nothing written
    with pytest.raises(scans.ScanInputError, match="already has a GPTZero score.*--replace"):
        import_values(store, "v0/full", values=("97", "2", "1"))
    result = import_values(store, "v0/full", values=("97", "2", "1"), replace=True)
    assert result.replaced is not None and result.replaced.parent == store.path("scores/gptzero/replaced")
    assert json.loads(result.replaced.read_text(encoding="utf-8"))["values"]["ai"] == 0.98
    assert store.read_json("scores/gptzero/v0__full.json", ScoreRecord).values["ai"] == 0.97


def entry(ai: str, human: str, mixed: str, klass: str = "ai", day: str | None = None) -> dict[str, str]:
    return {
        "ai": ai,
        "human": human,
        "mixed": mixed,
        "predicted_class": klass,
        "scanned_on": date.today().isoformat() if day is None else day,
    }


def test_a_filled_in_csv_is_imported_and_typed_values_survive_a_new_export():
    store = scan_store("O")
    exported(store)
    path = store.path(scans.TODO_CSV_FILE)
    fill_csv(path, {"v0/full": entry("98", "1", "1")})
    exported(store)  # rewriting the to-do keeps what was typed for an unchanged text
    rows = {row["unit"]: row for row in csv.DictReader(io.StringIO(path.read_text(encoding="utf-8")))}
    assert (rows["v0/full"]["ai"], rows["v0/full"]["predicted_class"]) == ("98", "ai")
    assert rows["v0/abstract"]["ai"] == ""
    save_screenshot(store, "v0/full")
    results = scans.import_from_csv(store, path)
    assert [r.record.unit_id for r in results] == [f"{store.run_id}/v0/full"]
    assert results[0].record.values["ai"] == 0.98
    assert scans.import_from_csv(store, path)[0].unchanged


def test_a_csv_row_filled_in_for_an_older_text_is_refused():
    store = scan_store("O")
    exported(store)
    path = store.path(scans.TODO_CSV_FILE)
    fill_csv(path, {"v0/full": {**entry("98", "1", "1"), "text_sha256": "e" * 64}})
    save_screenshot(store, "v0/full")
    with pytest.raises(scans.ScanInputError, match="filled in for an older text"):
        scans.import_from_csv(store, path)


def test_a_csv_with_a_half_filled_or_invalid_row_imports_nothing():
    store = scan_store("O")
    exported(store)
    path = store.path(scans.TODO_CSV_FILE)
    fill_csv(
        path,
        {
            "v0/full": entry("98", "1", "1"),
            "v0/abstract": entry("90", "5", "2"),
            "v0/introduction": {"ai": "98", "human": "1"},
        },
    )
    for label in ("v0/full", "v0/abstract"):
        save_screenshot(store, label)
    with pytest.raises(scans.ScanInputError, match="nothing imported") as info:
        scans.import_from_csv(store, path)
    assert "v0/abstract" in str(info.value) and "must sum to" in str(info.value)
    assert "v0/introduction): mixed, predicted_class, scanned_on missing" in str(info.value)
    assert not store.exists("scores/gptzero/v0__full.json")


# =========================================================================== invalidation and the report
def write_record(store: RunStore, label: str, **overrides) -> ScoreRecord:
    version_id, scope = label.split("/")
    unit = scans.current_unit(store, version_id, scope)
    data = {
        "unit_id": unit.unit_id,
        "detector": "gptzero",
        "text_sha256": unit.text_sha256,
        "words": unit.words,
        "values": {"ai": 0.9, "human": 0.05, "mixed": 0.05, "predicted_class": "ai", "precision": 0.01},
        "source_mode": "manual",
        "screenshot_path": f"eval/gptzero/{store.run_id}/{unit.stem}.png",
        "scanned_at": utc_now(),
        **overrides,
    }
    record = ScoreRecord(**data)
    store.write_json(unit.score_file, record)
    return record


def test_a_score_of_another_text_counts_as_missing_and_shows_rescan_needed():
    store = scan_store("O")
    write_record(store, "v0/full", text_sha256="f" * 64)
    state = statuses(store)["v0/full"]
    assert state.state == "rescan_needed" and state.record is None and state.stale is not None
    report = scans.scan_report(store)
    text = scans.render_report_markdown(report)
    assert "| full | v0 | " in text and "rescan needed" in text
    assert "was for an older text" in text
    assert "Primary metric (full unit, class_probabilities.ai): v0 rescan needed -> O-v1 pending" in text
    assert report.counts() == {"scanned": 0, "pending": 13, "rescan_needed": 1}


def test_a_mock_score_reaching_the_report_is_an_error():
    store = scan_store("O")
    write_record(store, "v0/full", detector="mock", source_mode="mock")
    with pytest.raises(ContractViolation, match="mock detector"):
        scans.scan_report(store)
    err = io.StringIO()
    assert run_scan_report(store.run_id, out=io.StringIO(), err=err) == 1
    assert "mock scores never reach a report" in err.getvalue()


def test_the_report_compares_before_and_after_and_shares_scores_of_identical_texts():
    store = scan_store("O")
    exported(store)
    import_values(store, "v0/full", values=("98", "1", "1"))
    import_values(store, "O-v1/full", values=("95", "3", "2"))
    import_values(store, "v0/abstract", values=("60", "30", "10"))
    report = scans.scan_report(store)
    rows = {(row[0], row[1]): row for row in scans.report_rows(report)}
    assert rows[("full", "v0")][3:7] == ["0.98", "0.01", "0.01", "ai"]
    assert rows[("full", "O-v1")][3] == "0.95" and rows[("full", "O-v1")][7] == "manual"
    assert rows[("abstract", "O-v1")][3] == "0.60"
    assert rows[("abstract", "O-v1")][7] == "manual (same text as v0/abstract)"
    assert rows[("experiments", "O-v1")][3] == "pending"
    assert rows[("full", "v0")][8] == date.today().isoformat() and rows[("full", "v0")][9] == "unknown"
    assert [key for key in rows][:2] == [("full", "v0"), ("full", "O-v1")]
    assert "v0 0.98 -> O-v1 0.95 (change -0.03)" in scans.primary_metric(report)
    assert report.counts() == {"scanned": 4, "pending": 10, "rescan_needed": 0}


# =========================================================================== the API route (mocked)
def test_api_scans_save_the_raw_answer_and_send_identical_texts_once():
    store = scan_store("O")
    sent: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content)["document"])
        return httpx.Response(200, json=synthetic_gptzero_body())

    client = detector.GPTZeroClient("gz-test-key-not-real", transport=httpx.MockTransport(handler))
    units = list(scans.select_units(store, "v0,final").units)
    results = scans.scan_with_api(store, units, client, max_words=10_000)
    assert len(sent) == 9  # 14 units, 5 of them repeat an earlier text
    assert sent[0] == units[0].text
    scored = [item for item in results if item.result is not None]
    record = scored[0].result.record
    assert record.source_mode == "api" and record.detector_version == "synthetic-test-version"
    assert record.raw_path.startswith("scores/gptzero/raw/v0__full-")
    assert json.loads(store.read_text(record.raw_path)) == synthetic_gptzero_body()
    assert store.exists("scans/units/v0__full.txt")  # the same text files as the manual route
    again = scans.scan_with_api(store, units, client)
    assert len(sent) == 9 and all(item.result is None for item in again)  # nothing is paid twice


def test_api_scans_refuse_more_words_than_the_limit():
    store = scan_store("O")
    client = detector.GPTZeroClient("gz-test-key-not-real", transport=httpx.MockTransport(lambda r: None))
    units = list(scans.select_units(store, "v0,final").units)
    with pytest.raises(scans.ScanInputError, match="more than --max-words 10"):
        scans.scan_with_api(store, units, client, max_words=10)


# =========================================================================== the command
def test_scan_is_a_registered_command_with_five_actions():
    assert "scan" not in cli.PLANNED_COMMANDS
    parser = cli.build_parser()
    args = parser.parse_args(["scan", "plan", "--run-id", "x", "--versions", "v0,O-v1", "--tier", "lite"])
    assert (args.scan_action, args.versions, args.tier, args.chain) == ("plan", "v0,O-v1", "lite", None)
    flags = (
        "--run-id x --unit v0/full --ai 98 --human 1 --mixed 1 --predicted-class ai --scanned-on 2026-12-05"
    )
    args = parser.parse_args(["scan", "import", *flags.split()])
    assert (args.unit, args.ai, args.predicted_class, args.scanned_on) == (
        "v0/full",
        "98",
        "ai",
        "2026-12-05",
    )
    assert args.screenshot is None and args.from_csv is None and not args.replace
    for action in ("export", "api", "report"):
        assert parser.parse_args(["scan", action, "--run-id", "x"]).scan_action == action


def test_plan_export_and_report_commands_print_what_final_resolved_to():
    store = scan_store("O")
    out, err = io.StringIO(), io.StringIO()
    assert run_scan_plan(store.run_id, out=out, err=err) == 0, err.getvalue()
    text = out.getvalue()
    assert "final -> O-v1 (chain O): no report.json yet" in text
    assert "Total: 14 units" in text and "To scan: 9 units" in text
    out = io.StringIO()
    assert run_scan_export(store.run_id, out=out, err=err) == 0, err.getvalue()
    assert "exported 14 unit text(s)" in out.getvalue() and "v0__full.png" in out.getvalue()
    out = io.StringIO()
    assert run_scan_report(store.run_id, out=out, err=err) == 0, err.getvalue()
    assert "| full | v0 | " in out.getvalue() and "pending" in out.getvalue()
    assert "| pending | - | - | - | same text as v0/abstract | - | - |" in out.getvalue()
    assert store.exists(scans.REPORT_MD_FILE)


def test_import_command_takes_flags_and_never_asks():
    store = scan_store("O")
    run_scan_export(store.run_id, out=io.StringIO(), err=io.StringIO())
    err = io.StringIO()
    assert run_scan_import(store.run_id, unit="v0/full", ai="98", out=io.StringIO(), err=err) == 2
    assert "missing --human, --mixed, --predicted-class, --scanned-on" in err.getvalue()
    assert "never asks" in err.getvalue()
    save_screenshot(store, "v0/full")
    out, err = io.StringIO(), io.StringIO()
    code = run_scan_import(store.run_id, unit="v0/full", **entry("98", "1", "1"), out=out, err=err)
    assert code == 0, err.getvalue()
    assert "v0/full: manual scan of" in out.getvalue() and "ai 0.98, human 0.01, mixed 0.01" in out.getvalue()
    err = io.StringIO()
    code = run_scan_import(
        store.run_id, unit="v0/abstract", **entry("90", "5", "2"), out=io.StringIO(), err=err
    )
    assert code == 2 and "must sum to 100 %" in err.getvalue()


def test_api_command_without_a_key_points_to_the_manual_route():
    store = scan_store("O")
    err = io.StringIO()
    assert run_scan_api(store.run_id, units="v0/full", out=io.StringIO(), err=err) == 2
    assert "GPTZERO_API_KEY is not set" in err.getvalue() and "scan export" in err.getvalue()


def test_api_command_reports_an_http_error_and_exits_1():
    store = scan_store("O")
    client = detector.GPTZeroClient(
        "gz-test-key-not-real", transport=httpx.MockTransport(lambda r: httpx.Response(401, text="synthetic"))
    )
    out, err = io.StringIO(), io.StringIO()
    assert run_scan_api(store.run_id, units="v0/full", out=out, err=err, client=client) == 1
    assert "HTTP 401" in err.getvalue() and "manual route" in err.getvalue()
    assert not store.exists("scores/gptzero/v0__full.json")


def test_api_command_scores_the_named_units_and_prints_the_model_version():
    store = scan_store("O")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=synthetic_gptzero_body())

    client = detector.GPTZeroClient("gz-test-key-not-real", transport=httpx.MockTransport(handler))
    out, err = io.StringIO(), io.StringIO()
    assert run_scan_api(store.run_id, units="v0/full,O-v1/abstract", out=out, err=err, client=client) == 0
    text = out.getvalue()
    assert "Sending 2 request(s)" in text
    assert "v0/full: ai 0.250, human 0.500, mixed 0.250, predicted class human" in text
    assert "model version synthetic-test-version" in text
    assert store.exists("scores/gptzero/O-v1__abstract.json")
    err = io.StringIO()
    assert run_scan_api(store.run_id, units="v0/full", versions="v0", out=io.StringIO(), err=err) == 2
    assert "either --units or --versions" in err.getvalue()


def test_pending_units_and_the_todo_follow_the_imports():
    store = scan_store("O")
    assert [s.unit.label for s in scans.pending_units(store, "v0,final", tier="lite")] == [
        "v0/full",
        "O-v1/full",
    ]
    assert len(scans.pending_units(store)) == 9  # identical texts are listed once
    run_scan_export(store.run_id, out=io.StringIO(), err=io.StringIO())
    save_screenshot(store, "v0/abstract")
    code = run_scan_import(store.run_id, unit="v0/abstract", **entry("40", "50", "10", "human"))
    assert code == 0
    pending = [s.unit.label for s in scans.pending_units(store)]
    assert "v0/abstract" not in pending and len(pending) == 8
    todo = store.read_text(scans.TODO_MD_FILE)
    assert f"| v0/abstract | {scans.current_unit(store, 'v0', 'abstract').words} |" in todo
    assert f"scanned {date.today().isoformat()} (manual)" in todo
    assert "same text as v0/abstract, scanned" in todo  # O-v1/abstract shares the score
    err = io.StringIO()
    assert run_scan_import(store.run_id, unit="v0/full", from_csv="x.csv", out=io.StringIO(), err=err) == 2
    assert "either --from-csv or the values of one unit" in err.getvalue()


def test_unknown_runs_and_versions_exit_2():
    err = io.StringIO()
    assert run_scan_plan("20261204-010203-nope-ab12", out=io.StringIO(), err=err) == 2
    assert "not found" in err.getvalue()
    store = scan_store("O")
    err = io.StringIO()
    assert run_scan_plan(store.run_id, versions="v0,O-v7", out=io.StringIO(), err=err) == 2
    assert "no version 'O-v7'" in err.getvalue()
