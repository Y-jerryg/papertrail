"""Step 13: `eval run` offline: the arms, the state file, reuse, failing arms, the metric rows."""

from __future__ import annotations

import io
import json

import pytest

from papertrail import config
from papertrail.evalkit import metrics, runner
from papertrail.evalkit.tasks import EvalInputError
from papertrail.nodes import run_data
from papertrail.nodes.style_loop import read_loop_report
from papertrail.schemas import SECTION_NAMES, ContractViolation
from papertrail.store import RunStore, read_jsonl
from tests.eval_fixtures import eval_deps, run_offline
from tests.test_eval_tasks import write_task
from tests.test_scans import write_record


def test_eval_run_makes_the_baseline_the_system_v0_and_the_chains_from_that_v0(tmp_path):
    result, deps, fake, text = run_offline(tmp_path)
    assert result.failed == [] and result.arms == ["B0", "v0", "O", "H"]
    arms = result.state["tasks"]["DEV-01"]["arms"]
    assert {name: record["status"] for name, record in arms.items()} == dict.fromkeys(result.arms, "done")
    # B0 is a run of its own; v0 and both chains share one system run.
    assert arms["B0"]["run_id"] != arms["v0"]["run_id"]
    assert arms["O"]["run_id"] == arms["H"]["run_id"] == arms["v0"]["run_id"]
    baseline_store = RunStore.open(arms["B0"]["run_id"])
    system = RunStore.open(arms["v0"]["run_id"])
    assert baseline_store.read_manifest().kind == "baseline" and system.read_manifest().kind == "pipeline"
    assert system.read_manifest().mode == config.EVAL_RUN_MODE == "full"
    assert arms["B0"]["citation_screen"]["found"] == 1 and arms["B0"]["structure"] == "complete"
    # The chains ran with the rounds of eval/EXPERIMENTS.md E3, from the frozen v0 of that run.
    assert read_loop_report(system, "O").max_rounds == 2 and read_loop_report(system, "H").max_rounds == 1
    assert read_loop_report(system, "O").start.text_sha256 == run_data.read_v0(system).text_sha256
    assert arms["v0"]["v0_sha256"] == run_data.read_v0(system).text_sha256
    assert set(runner.V0_STAGES) <= set(arms["v0"]["stages"])
    assert arms["v0"]["cost_usd"] > 0 and arms["v0"]["stages"]["plan"]["model_calls"] >= 1
    assert arms["O"]["stop_reason"] == read_loop_report(system, "O").stop_reason is not None
    # The state file is what the report reads; the citation table is copied out of runs/ for the review.
    state = json.loads(runner.state_path("dev").read_text(encoding="utf-8"))
    assert state["tasks"]["DEV-01"]["category"] == {"brief_type": "area_only", "domain": "bitcoin"}
    assert state["tasks"]["DEV-01"]["task_sha256"] and state["split"] == "dev"
    assert (config.eval_results_dir("dev") / "baseline_citations" / "DEV-01.csv").is_file()
    assert "Arms finished: 4 of 4; failed: 0" in text and "citation screen" in text


def test_running_again_reuses_everything_and_calls_no_model(tmp_path):
    result, deps, fake, _ = run_offline(tmp_path)
    calls = fake.calls
    first = json.loads(runner.state_path("dev").read_text(encoding="utf-8"))["tasks"]["DEV-01"]["arms"]
    again, _, _, text = run_offline(tmp_path, deps=deps)
    assert fake.calls == calls and again.failed == []
    second = again.state["tasks"]["DEV-01"]["arms"]
    assert {name: record["run_id"] for name, record in second.items()} == {
        name: record["run_id"] for name, record in first.items()
    }
    # The numbers of the first run are kept, not replaced by the near-zero numbers of the reuse.
    assert (
        second["v0"]["cost_usd"] == first["v0"]["cost_usd"]
        and second["B0"]["cost_usd"] == first["B0"]["cost_usd"]
    )
    assert second["v0"]["stages"]["plan"] == first["v0"]["stages"]["plan"]
    assert "(reused)" in text


def test_an_arm_that_fails_is_recorded_and_the_other_arms_still_run(tmp_path):
    # G fails here because its writer call fails (the test backend has no answer for revise_generic); it runs
    # before O and H, which must still run. R fails too (no answer for reauthor_cards), after O and H ran.
    result, deps, fake, text = run_offline(tmp_path, arms="B0,v0,G,O,H,R")
    arms = result.state["tasks"]["DEV-01"]["arms"]
    assert arms["G"]["status"] == "failed" and "revise_generic" in arms["G"]["error"]
    assert arms["O"]["status"] == arms["H"]["status"] == arms["B0"]["status"] == "done"
    assert ("DEV-01", "G") in [(task, arm) for task, arm, _ in result.failed]
    assert "G   FAILED" in text and f"failed: {len(result.failed)}" in text
    logged = [f for f in read_jsonl(config.failures_file()) if f["stage"] == "eval_run"]
    assert len(logged) == len(result.failed) and all(f["task_id"] == "DEV-01" for f in logged)
    assert any("arm G" in f["summary"] for f in logged)
    rows = {row["arm"]: row for row in metrics.collect_rows("dev", result.state)}
    assert rows["G"]["status"] == "failed" and rows["G"]["density"] is None and rows["G"]["reason"]
    assert rows["O"]["status"] == "done" and rows["O"]["density"] is not None
    # R (step 09C) fails for the same kind of reason: the test backend has no answer for its first prompt.
    # Written before step 09C was merged, this branch expected "unknown revision strategy 'R'".
    assert arms["R"]["status"] == "failed" and "reauthor_cards" in arms["R"]["error"]
    assert rows["R"]["status"] == "failed" and rows["R"]["density"] is None and rows["R"]["reason"]
    assert ("DEV-01", "R") in [(task, arm) for task, arm, _ in result.failed]


def test_a_failing_system_run_fails_its_chains_but_not_the_baseline(tmp_path):
    def broken_plan(_request):
        raise RuntimeError("the plan model is down")

    result, deps, fake, text = run_offline(tmp_path, plan=broken_plan)
    arms = result.state["tasks"]["DEV-01"]["arms"]
    assert arms["B0"]["status"] == "done" and arms["v0"]["status"] == "failed"
    assert "plan model is down" in arms["v0"]["error"]
    assert arms["O"]["status"] == arms["H"]["status"] == "failed" and "no frozen v0" in arms["O"]["error"]
    assert len(result.failed) == 3
    # The same command continues later: finished stages are reused, the failed one runs again.
    fixed_deps, fixed_fake = eval_deps(tmp_path)
    fixed_deps.pipeline.runs_dir = deps.pipeline.runs_dir
    again, _, _, _ = run_offline(tmp_path, deps=fixed_deps)
    assert (
        again.failed == [] and again.state["tasks"]["DEV-01"]["arms"]["v0"]["run_id"] == arms["v0"]["run_id"]
    )
    assert "scout_rank" not in [request.prompt_id for request in fixed_fake.requests]  # scout was reused


def test_heldout_arms_come_from_the_preregistration_and_are_never_guessed(tmp_path):
    deps, _ = eval_deps(tmp_path)
    write_task(deps.tasks_dir, "HO-01", split="heldout")
    with pytest.raises(EvalInputError, match="does not exist"):
        runner.run_eval("heldout", deps=deps, out=io.StringIO())
    deps.preregistration.write_text("heldout_arms: B0\n", encoding="utf-8")
    result = runner.run_eval("heldout", deps=deps, out=io.StringIO())
    assert result.arms == ["B0"] and list(result.state["tasks"]["HO-01"]["arms"]) == ["B0"]
    assert runner.state_path("heldout").is_file() and not runner.state_path("dev").is_file()


def test_a_changed_task_file_starts_the_task_again_and_keeps_the_old_runs(tmp_path):
    result, deps, _, _ = run_offline(tmp_path, arms="B0")
    old_run = result.state["tasks"]["DEV-01"]["arms"]["B0"]["run_id"]
    path = deps.tasks_dir / "dev" / "DEV-01.yaml"
    path.write_text(path.read_text(encoding="utf-8") + 'notes: "edited"\n', encoding="utf-8")
    again, _, _, text = run_offline(tmp_path, arms="B0", deps=deps)
    entry = again.state["tasks"]["DEV-01"]
    assert (
        entry["arms"]["B0"]["run_id"] != old_run and entry["superseded"][0]["arms"]["B0"]["run_id"] == old_run
    )
    assert "the task file changed" in text


def test_metric_rows_are_read_from_the_archives(tmp_path):
    result, _, _, _ = run_offline(tmp_path)
    rows = {row["arm"]: row for row in metrics.collect_rows("dev", result.state)}
    assert list(rows) == ["B0", "v0", "O", "H"] and all(row["status"] == "done" for row in rows.values())
    system = RunStore.open(rows["v0"]["run_id"])
    report = read_loop_report(system, "O")
    assert rows["v0"]["density"] == report.start.density and rows["O"]["density"] == report.final.density
    assert rows["O"]["version_id"] == report.final_version_id and rows["v0"]["six_sections"] is True
    assert rows["v0"]["words_total"] == report.start.words and set(rows["v0"]["words_by_section"]) == set(
        SECTION_NAMES
    )
    assert rows["v0"]["cite_key_validity"] == 1.0 and rows["v0"]["cite_keys"] > 0
    assert rows["v0"]["support_audit"]["verdicts"]["supported"] >= 1
    chain = rows["O"]["chain"]
    assert chain["candidates"] == chain["accepted"] + chain["rejected"]
    assert (
        chain["rejected"]
        == chain["rejected_by_guard"] + chain["rejected_by_audit"] + chain["rejected_no_gain"]
    )
    assert rows["O"]["run_cost_usd"] == pytest.approx(rows["O"]["cost_usd"] + rows["v0"]["cost_usd"])
    # B0: structure and length from the reply as written; style numbers from its draft version.
    assert (
        rows["B0"]["version_id"] == "B0"
        and rows["B0"]["six_sections"] is True
        and rows["B0"]["density"] is not None
    )
    assert (
        rows["B0"]["baseline_citations"]["auto"]["found"] == 1
        and rows["B0"]["baseline_citations"]["human"]["reviewed"] == 0
    )
    assert (
        rows["B0"]["cite_key_validity"] is None
    )  # the baseline has no retrieved sources to resolve keys against
    for row in rows.values():
        assert row["gptzero"]["full"]["ai"] is None and "pending" in row["gptzero"]["full"]["reason"]


def test_gptzero_scores_enter_the_rows_and_a_mock_score_raises(tmp_path):
    result, _, _, _ = run_offline(tmp_path, arms="v0,O")
    system = RunStore.open(result.state["tasks"]["DEV-01"]["arms"]["v0"]["run_id"])
    write_record(system, "v0/full")
    rows = {row["arm"]: row for row in metrics.collect_rows("dev", result.state)}
    assert rows["v0"]["gptzero"]["full"]["ai"] == 0.9 and rows["v0"]["gptzero"]["full"]["mode"] == "manual"
    assert rows["v0"]["gptzero"]["abstract"]["ai"] is None
    write_record(system, "v0/abstract", detector="mock", source_mode="mock")
    with pytest.raises(ContractViolation, match="mock detector"):
        metrics.collect_rows("dev", result.state)


def test_a_rerun_arm_goes_into_another_chain_and_the_earlier_result_is_kept(tmp_path):
    """After the audit pair-id fix (D-105) the arms O and G were run again as chains O-fix and G-fix in the
    same system runs: the archived chains stay, the state file keeps the earlier result, and the metrics read
    the chain the state names."""
    first, deps, _fake, _text = run_offline(tmp_path, arms="B0,v0,O")
    before = dict(first.state["tasks"]["DEV-01"]["arms"]["O"])
    assert before["chain"] == "O" and before["status"] == "done"
    again = runner.run_eval(
        "dev", only=["DEV-01"], arms="O", deps=deps, out=io.StringIO(), chains={"O": "O-fix"}
    )
    record = again.state["tasks"]["DEV-01"]["arms"]["O"]
    assert record["chain"] == "O-fix" and record["status"] == "done" and record["run_id"] == before["run_id"]
    (earlier,) = record["earlier"]
    assert earlier["chain"] == "O" and earlier["final_version_id"] == before["final_version_id"]
    store = RunStore.open(record["run_id"], runs_dir=deps.pipeline.runs_dir)
    assert store.exists("chains/O/loop_report.json") and store.exists("chains/O-fix/loop_report.json")
    rows = {row["arm"]: row for row in metrics.collect_rows("dev", again.state)}
    assert rows["O"]["status"] == "done" and rows["O"]["version_id"] == record["final_version_id"]
    assert record["final_version_id"] in ("v0",) or record["final_version_id"].startswith("O-fix-v")
