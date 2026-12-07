"""Step 13: the human spot-check sheets (M3, M3a, M7b): fixed-seed samples, sheets, import."""

from __future__ import annotations

import csv
import json

import pytest

from papertrail import config
from papertrail.evalkit import sampling
from papertrail.evalkit.tasks import EvalInputError
from papertrail.nodes import run_data
from papertrail.nodes.style_loop import read_loop_report
from papertrail.schemas import SECTION_NAMES
from papertrail.store import RunStore
from tests.eval_fixtures import run_offline


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_rows(path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def test_the_same_seed_gives_the_same_sample_in_the_original_order():
    items = [f"s{n}" for n in range(40)]
    first = sampling.sample_items(items, 10, "support", "DEV-01", "v0")
    assert first == sampling.sample_items(items, 10, "support", "DEV-01", "v0")
    assert len(first) == 10 and first == sorted(first, key=items.index)
    assert first != sampling.sample_items(items, 10, "support", "DEV-02", "v0")  # another task, another draw
    assert sampling.sample_items(items[:4], 10, "x") == items[:4]  # fewer than asked: all of them


def test_the_support_sheet_holds_sentences_with_evidence_and_no_automatic_verdict(tmp_path):
    result, _, _, _ = run_offline(tmp_path)
    drawn = sampling.build_samples("dev", result.state)
    folder = sampling.audit_dir("dev")
    assert drawn["support_arm"] == "v0" and "automatic audit" in drawn["support_arm_reason"]
    rows = read_rows(folder / sampling.SUPPORT_SHEET)
    assert tuple(rows[0]) == sampling.SUPPORT_FIELDS
    system = [row for row in rows if row["arm"] == "v0"]
    baseline_rows = [row for row in rows if row["arm"] == "B0"]
    store = RunStore.open(result.state["tasks"]["DEV-01"]["arms"]["v0"]["run_id"])
    population = sampling.cited_sentences(store, run_data.read_v0(store))
    assert len(system) == min(len(population), config.AUDIT_SAMPLE_MAX) and len(baseline_rows) == 3
    assert drawn["populations"]["DEV-01"]["system"]["cited_sentences"] == len(population)
    for row in system:
        assert "[@S" in row["sentence"] and row["cited_sources"].startswith("S0") and row["evidence_quotes"]
        assert row["human_verdict"] == "" and row["human_notes"] == ""
    assert all("screen:" in row["evidence_quotes"] for row in baseline_rows)
    assert "supported" not in "".join(rows[0].keys())  # the sheet has no automatic verdict column
    key = json.loads((folder / sampling.SUPPORT_KEY).read_text(encoding="utf-8"))
    verdicts = {item["sample_id"]: item["auto_verdict"] for item in key["rows"]}
    assert key["seed"] == config.EVAL_SAMPLE_SEED and set(verdicts) == {row["sample_id"] for row in rows}
    assert all(verdicts[row["sample_id"]] in ("supported", "partial") for row in system)
    assert all(verdicts[row["sample_id"]] is None for row in baseline_rows)
    # Drawing again gives the same sheet, byte for byte.
    before = (folder / sampling.SUPPORT_SHEET).read_bytes()
    sampling.build_samples("dev", result.state)
    assert (folder / sampling.SUPPORT_SHEET).read_bytes() == before


def test_the_edit_sheet_holds_accepted_edits_of_the_final_versions(tmp_path):
    result, _, _, _ = run_offline(tmp_path)
    drawn = sampling.build_samples("dev", result.state)
    rows = read_rows(sampling.audit_dir("dev") / sampling.EDITS_SHEET)
    store = RunStore.open(result.state["tasks"]["DEV-01"]["arms"]["v0"]["run_id"])
    for arm in ("O", "H"):
        accepted = sum(
            item.accepted for item in read_loop_report(store, arm).rounds if item.outcome == "accepted"
        )
        mine = [row for row in rows if row["arm"] == arm]
        assert len(mine) == min(accepted, config.EDIT_SAMPLE_SIZE) >= 1
        assert drawn["populations"]["DEV-01"]["edits"][arm]["accepted_edits"] == accepted
        assert all(row["before"] != row["after"] and row["human_verdict"] == "" for row in mine)
    assert all(row["section"] in SECTION_NAMES for row in rows)


def test_the_support_sample_can_take_another_arm_and_unknown_tasks_are_errors(tmp_path):
    result, _, _, _ = run_offline(tmp_path)
    drawn = sampling.build_samples("dev", result.state, arm="H", edit_arms=["O"])
    rows = read_rows(sampling.audit_dir("dev") / sampling.SUPPORT_SHEET)
    assert drawn["support_arm"] == "H" and {row["version_id"] for row in rows if row["arm"] == "H"} == {
        "H-v1"
    }
    assert {row["arm"] for row in read_rows(sampling.audit_dir("dev") / sampling.EDITS_SHEET)} == {"O"}
    with pytest.raises(EvalInputError, match="DEV-09"):
        sampling.build_samples("dev", result.state, only=["DEV-09"])
    with pytest.raises(EvalInputError, match="--arm 'B0'"):
        sampling.build_samples("dev", result.state, arm="B0")
    with pytest.raises(EvalInputError, match="no runs recorded"):
        sampling.build_samples("dev", {"split": "dev", "tasks": {}})


def test_the_preregistered_arm_is_the_default_of_the_support_sample(tmp_path):
    path = tmp_path / "PREREGISTRATION.md"
    assert sampling.resolve_sample_arm(None, path)[0] == "v0"
    path.write_text("selected_arm: O\n", encoding="utf-8")
    assert sampling.resolve_sample_arm(None, path) == ("O", "selected_arm of PREREGISTRATION.md")
    assert sampling.resolve_sample_arm("R", path) == ("R", "--arm")


def test_filled_sheets_are_imported_with_counts_and_agreement_and_are_never_overwritten(tmp_path):
    result, _, _, _ = run_offline(tmp_path)
    sampling.build_samples("dev", result.state)
    folder = sampling.audit_dir("dev")
    rows = read_rows(folder / sampling.SUPPORT_SHEET)
    system = [row for row in rows if row["arm"] == "v0"]
    key = json.loads((folder / sampling.SUPPORT_KEY).read_text(encoding="utf-8"))
    auto = {item["sample_id"]: item["auto_verdict"] for item in key["rows"]}
    # The person agrees with the automatic audit everywhere except on the first sentence, and leaves the
    # last system sentence without a verdict.
    for row in system[:-1]:
        row["human_verdict"] = auto[row["sample_id"]]
    system[0]["human_verdict"] = "unsupported"
    for row in rows:
        if row["arm"] == "B0":
            row["human_verdict"] = "Unsupported"  # capitals are accepted
    write_rows(folder / sampling.SUPPORT_SHEET, rows)
    edits = read_rows(folder / sampling.EDITS_SHEET)
    for row in edits:
        row["human_verdict"] = "same"
    edits[0]["human_verdict"] = "changed"
    write_rows(folder / sampling.EDITS_SHEET, edits)

    summary = sampling.import_samples("dev")
    support = summary["support"]
    judged = len(system) - 1
    assert support["system"]["judged"] == judged and support["system"]["not_judged"] == 1
    assert (
        support["system"]["counts"]["unsupported"] == 1
        and sum(support["system"]["counts"].values()) == judged
    )
    assert support["baseline"]["counts"] == {"supported": 0, "partial": 0, "unsupported": 3}
    agreement = support["agreement_with_auto"]
    assert (agreement["compared"], agreement["agree"]) == (judged, judged - 1)
    assert agreement["share"] == pytest.approx((judged - 1) / judged)
    by_arm = summary["edits"]["by_arm"]
    assert sum(group["counts"]["changed"] for group in by_arm.values()) == 1
    assert sum(group["judged"] for group in by_arm.values()) == len(edits)
    assert sampling.read_summary("dev")["support"]["system"]["judged"] == judged
    # A sheet with verdicts is kept when the sample is drawn again.
    again = sampling.build_samples("dev", result.state)
    assert again["support_sheet"].startswith("kept") and again["edits_sheet"].startswith("kept")
    assert read_rows(folder / sampling.SUPPORT_SHEET)[0]["human_verdict"] == "unsupported"


def test_an_unknown_verdict_and_a_missing_sheet_are_errors(tmp_path):
    with pytest.raises(EvalInputError, match="no sample sheet"):
        sampling.import_samples("dev")
    result, _, _, _ = run_offline(tmp_path, arms="v0")
    sampling.build_samples("dev", result.state)
    path = sampling.audit_dir("dev") / sampling.SUPPORT_SHEET
    rows = read_rows(path)
    rows[0]["human_verdict"] = "mostly"
    write_rows(path, rows)
    with pytest.raises(EvalInputError, match="human_verdict 'mostly'"):
        sampling.import_samples("dev")
