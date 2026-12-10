"""Step 13: `eval report`: the tables, missing data, the E6 tables, failures, charts, mock scores."""

from __future__ import annotations

import csv
import json

import pytest

from papertrail import config
from papertrail.evalkit import baseline, metrics, report, runner, sampling
from papertrail.evalkit.tasks import EvalInputError
from papertrail.nodes import run_data
from papertrail.nodes.style_loop import read_chain_version, read_loop_report
from papertrail.schemas import ContractViolation
from papertrail.store import RunStore, append_failure
from tests.eval_fixtures import run_offline
from tests.test_eval_study import write_human_refs
from tests.test_scans import write_record


def test_a_report_needs_runs():
    with pytest.raises(EvalInputError, match="nothing has been run for split dev"):
        report.build_report("dev")
    with pytest.raises(EvalInputError, match="unknown split"):
        report.build_report("test")


def test_the_report_has_every_table_and_says_what_is_missing_instead_of_filling_it_in(tmp_path):
    result, _, _, _ = run_offline(tmp_path, arms="B0,v0,R,O,H")
    built = report.build_report("dev")
    text = built["report"].read_text(encoding="utf-8")
    folder = config.eval_results_dir("dev")
    assert built["report"] == folder / "report.md" and built["tasks"] == ["DEV-01"]
    assert "DEVELOPMENT set" in text and "Not a held-out result" in text
    for heading in (
        "## 1. What ran",
        "## 2. Structure and length (M1)",
        "## 3. Citations (M2)",
        "## 4. Style diagnostics (M4) and readability (M6)",
        "## 5. GPTZero (M5)",
        "## 6. Content preservation, automatic part (M7a)",
        "## 7. Cost and time (M8)",
        "## 8. Human spot checks (M3, M3a, M7b)",
        "## 9. Breakdowns (per category)",
        "## 10. Our diagnostic against human text and against GPTZero (E6)",
        "## 11. Reader study (M9)",
        "## 12. Failures",
    ):
        assert heading in text
    assert "It is not an AI-detector score" in text
    arms = result.state["tasks"]["DEV-01"]["arms"]
    if arms["R"]["status"] == "failed":  # before step 09C is merged, R is a recorded failure, not a gap
        assert "| DEV-01 | done | done | done | done | FAILED |" in text
        assert "- DEV-01 / R: failed: " in text and "counts as a failure" in text
    # Nothing was scanned: the cells are empty and the report says why, with no zero in their place.
    assert (
        "pending: not scanned yet" in text and "0.0%" not in text.split("## 5. GPTZero")[1].split("## 6.")[0]
    )
    assert "cannot be judged: 0 scanned unit(s)" in text
    assert "not reviewed by a person yet" in text and "Not available: the samples are not drawn yet" in text
    assert "Not available: no scored reader study" in text
    assert "AUC not available" in text  # no human reference paragraphs in this test home
    rows = json.loads((folder / report.METRICS_JSON).read_text(encoding="utf-8"))["rows"]
    done = [row for row in rows if row["status"] == "done"]
    assert {row["arm"] for row in done} >= {"B0", "v0", "O", "H"}
    system = RunStore.open(arms["v0"]["run_id"])
    o_final = read_loop_report(system, "O").final.density
    assert f"{o_final:.2f}" in text and next(r for r in done if r["arm"] == "O")["density"] == o_final
    # the rule set of every D is named; the changed-sentence share of each chain is its own table
    assert "style rule set v2" in text and "a supplement to Wikipedia's literal list" in text
    o_row = next(r for r in done if r["arm"] == "O")
    o_version = read_chain_version(system, "O", read_loop_report(system, "O").final_version_id)
    assert o_row["changed_share"] == metrics.changed_share(o_version, run_data.read_v0(system))
    assert next(r for r in done if r["arm"] == "v0")["changed_share"] is None
    changed = text.split("Changed sentences:")[1].split("By symptom category")[0]
    assert "| Task | O | H | R |" in changed and f"{100 * o_row['changed_share']:.1f}%" in changed
    csv_text = (folder / report.METRICS_CSV).read_text(encoding="utf-8")
    assert (
        csv_text.splitlines()[0].startswith("task_id,brief_type,domain,arm,status")
        and "DEV-01,area_only,bitcoin,B0" in csv_text
    )
    assert [path.name for path in built["charts"]] == ["density_by_arm.svg", "categories_by_arm.svg"]
    chart = (folder / "charts" / "density_by_arm.svg").read_text(encoding="utf-8")
    assert chart.startswith("<svg") and "DEV-01" in chart and "not a detector score" in chart
    assert (folder / report.CANDIDATES_FILE).is_file()


def test_scores_reviews_and_samples_enter_the_report(tmp_path):
    result, _, _, _ = run_offline(tmp_path)
    arms = result.state["tasks"]["DEV-01"]["arms"]
    system = RunStore.open(arms["v0"]["run_id"])
    final = read_loop_report(system, "O").final_version_id
    write_record(system, "v0/full")
    write_record(
        system, f"{final}/full", values={"ai": 0.8, "human": 0.15, "mixed": 0.05, "predicted_class": "ai"}
    )
    # A person reviews the baseline's references: one exists, two do not.
    table = config.eval_results_dir("dev") / runner.CITATION_TABLES_DIR / "DEV-01.csv"
    rows = baseline.read_citation_rows(table)
    for row, verdict in zip(rows, ["exists", "does_not_exist", "does_not_exist"], strict=True):
        row["human_verdict"] = verdict
    with table.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(baseline.CSV_FIELDS), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    sampling.build_samples("dev", result.state)
    write_human_refs(config.human_refs_dir())
    text = report.build_report("dev")["report"].read_text(encoding="utf-8")
    gptzero = text.split("## 5. GPTZero")[1].split("## 6.")[0]
    assert "90.0% (manual" in gptzero and "80.0% (manual" in gptzero
    assert "DEV-01 -10.0" in gptzero and "1 down, 0 up, 0 same" in gptzero
    assert "3/3: exists 1, does not exist 2, unsure 0" in text and "33.3%" in text
    assert "Not available: the samples are drawn but not imported" in text
    e6 = text.split("## 10.")[1].split("## 11.")[0]
    assert "cannot be judged: 2 scanned unit(s), fewer than 5" in e6
    assert "moved the same way in" in e6 and "AUC not available" not in e6
    assert "gptzero_by_arm.svg" in text


def test_a_mock_score_stops_the_report(tmp_path):
    result, _, _, _ = run_offline(tmp_path, arms="v0,O")
    system = RunStore.open(result.state["tasks"]["DEV-01"]["arms"]["v0"]["run_id"])
    write_record(system, "v0/full", detector="mock", source_mode="mock")
    with pytest.raises(ContractViolation, match="mock detector"):
        report.build_report("dev")
    assert not (config.eval_results_dir("dev") / "report.md").exists()


def test_failures_are_grouped_by_type_and_candidates_cover_the_types():
    for number in range(4):
        append_failure(
            stage="style_loop", type="no_gain", summary=f"no gain {number}", detected_by="guard", severity=1
        )
    append_failure(
        stage="verify", type="claim_unsupported", summary="unsupported", detected_by="audit", severity=3
    )
    append_failure(
        stage="scout", type="retrieval_irrelevant", summary="off topic", detected_by="human", task_id="DEV-01"
    )
    lines, failures, candidates = report.failure_summary(set(), {"DEV-01"})
    text = "\n".join(lines)
    assert "holds 6 case(s); 1 belong to this split" in text
    assert "| no_gain | 4 | 0 | guard 4 | open 4 | 1 |" in text
    assert [item["type"] for item in candidates[:3]] == [
        "no_gain",
        "claim_unsupported",
        "retrieval_irrelevant",
    ]
    assert len(candidates) == 6 and len({item["id"] for item in candidates}) == 6
    markdown = report.candidates_markdown("dev", candidates)
    assert "## 1. no_gain" in markdown and "Analysis (to be written by a person)" in markdown
