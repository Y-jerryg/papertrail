"""Step 13: the commands `baseline`, `eval`, `study` and `failures` (messages and exit codes)."""

from __future__ import annotations

import argparse
import io

import pytest

from papertrail import cli, config
from papertrail.evalkit import runner, sampling
from papertrail.evalkit.commands import (
    run_baseline_command,
    run_eval_command,
    run_study_command,
)
from papertrail.store import RunStore, read_jsonl
from tests.eval_fixtures import eval_deps, known_paper
from tests.fake_llm import FakeLLM
from tests.test_draft import make_gateway
from tests.test_eval_baseline import REPLY
from tests.test_eval_study import write_human_refs
from tests.test_eval_tasks import write_task
from tests.test_scans import write_record


def ns(**values):
    return argparse.Namespace(**values)


def run(command, args, deps=None):
    out, err = io.StringIO(), io.StringIO()
    code = command(args, out=out, err=err, deps=deps)
    return code, out.getvalue(), err.getvalue()


# =========================================================================== baseline
def test_the_baseline_command_reports_what_it_stored(tmp_path):
    path = write_task(tmp_path)
    out, err = io.StringIO(), io.StringIO()
    code = run_baseline_command(
        str(path),
        out=out,
        err=err,
        gateway=make_gateway(FakeLLM({"baseline_plain": REPLY})),
        searchers={"arxiv": known_paper},
    )
    text = out.getvalue()
    assert code == 0 and err.getvalue() == ""
    assert "Structure: complete" in text and "Other part (none of the six): 'Discussion'" in text
    assert "Citation screen (automatic first pass, services: arxiv): found 1" in text
    assert "human_verdict: exists, does_not_exist, unsure" in text
    run_id = text.split("Run ")[1].split()[0]
    assert RunStore.open(run_id).read_manifest().kind == "baseline"


def test_the_baseline_command_refuses_a_bad_brief_and_reports_a_failed_call(tmp_path, capsys):
    assert cli.main(["baseline", "--brief", str(tmp_path / "missing.yaml")]) == 2
    assert "cannot use the brief" in capsys.readouterr().err
    path = write_task(tmp_path)
    fake = FakeLLM({"baseline_plain": REPLY})
    for call in range(1, 9):
        fake.fail_on_call(call)
    err = io.StringIO()
    code = run_baseline_command(str(path), out=io.StringIO(), err=err, gateway=make_gateway(fake))
    assert (
        code == 1
        and "the baseline call failed" in err.getvalue()
        and "Nothing is filled in" in err.getvalue()
    )


# =========================================================================== eval
def test_the_eval_commands_run_sample_import_and_report(tmp_path):
    deps, fake = eval_deps(tmp_path)
    code, text, err = run(
        run_eval_command,
        ns(action="run", split="dev", only="DEV-01", arms="B0,v0,O", no_citation_check=False),
        deps,
    )
    assert code == 0 and err == "" and "Arms finished: 3 of 3; failed: 0" in text
    code, text, err = run(
        run_eval_command, ns(action="audit-sample", split="dev", only=None, arm=None, edit_arms=None), deps
    )
    assert code == 0 and "support sheet:" in text and "edit sheet:" in text and "seed 20261207" in text
    assert (
        "system version = arm v0" in text and (sampling.audit_dir("dev") / sampling.SUPPORT_SHEET).is_file()
    )
    code, text, err = run(run_eval_command, ns(action="audit-import", split="dev"), deps)
    assert (
        code == 0
        and "Support (system): 0 of" in text
        and "Agreement with the automatic audit (M3a): 0/0 = n/a" in text
    )
    code, text, err = run(run_eval_command, ns(action="report", split="dev"), deps)
    assert code == 0 and "Report for split dev" in text and "3 of 3 arm result(s) available" in text
    assert (config.eval_results_dir("dev") / "report.md").is_file()


def test_a_failed_arm_makes_eval_run_exit_1_and_bad_input_exit_2(tmp_path):
    def broken(_request):
        raise RuntimeError("down")

    deps, _ = eval_deps(tmp_path, plan=broken)
    code, text, _ = run(
        run_eval_command, ns(action="run", split="dev", only=None, arms="v0,O", no_citation_check=True), deps
    )
    assert code == 1 and "FAILED" in text
    code, _, err = run(
        run_eval_command, ns(action="run", split="dev", only=None, arms="X", no_citation_check=True), deps
    )
    assert code == 2 and "unknown arm 'X'" in err
    code, _, err = run(run_eval_command, ns(action="report", split="heldout"), deps)
    assert code == 2 and "nothing has been run for split heldout" in err
    code, _, err = run(run_eval_command, ns(action="audit-import", split="heldout"), deps)
    assert code == 2 and "no sample sheet" in err


def test_a_mock_score_makes_the_report_command_refuse(tmp_path):
    deps, _ = eval_deps(tmp_path)
    run(run_eval_command, ns(action="run", split="dev", only=None, arms="v0", no_citation_check=True), deps)
    state = runner.read_state("dev")
    store = RunStore.open(state["tasks"]["DEV-01"]["arms"]["v0"]["run_id"])
    write_record(store, "v0/full", detector="mock", source_mode="mock")
    code, _, err = run(run_eval_command, ns(action="report", split="dev"), deps)
    assert code == 2 and "mock" in err and "never enters a report" in err


def test_the_cli_knows_the_eval_commands_and_refuses_what_cannot_run(capsys):
    # The repository's held-out folder is empty before the freeze: nothing to run, exit code 2.
    assert cli.main(["eval", "run", "--split", "heldout"]) == 2
    assert "no task file" in capsys.readouterr().err
    assert cli.main(["eval", "report", "--split", "dev"]) == 2
    assert "nothing has been run" in capsys.readouterr().err
    assert cli.main(["study", "build", "--dry-run"]) == 2
    assert "no recorded Bitcoin task" in capsys.readouterr().err
    assert cli.main(["study", "score"]) == 2
    assert "build the study first" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        cli.main(["eval", "run", "--split", "everything"])
    with pytest.raises(SystemExit):
        cli.main(["eval"])


# =========================================================================== study
def test_the_study_commands_build_a_trial_and_score_it(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "STUDY_WORD_RANGE", (10, 200))
    deps, _ = eval_deps(tmp_path)
    run(run_eval_command, ns(action="run", split="dev", only=None, arms="v0,O", no_citation_check=True), deps)
    write_human_refs(config.human_refs_dir())
    code, text, err = run(
        run_study_command, ns(action="build", split=None, arm=None, readers=3, dry_run=True), deps
    )
    assert code == 0 and err == ""
    assert "TRIAL sheets (dry run; not the real study) from split dev, A1 = final version of arm O" in text
    assert "answer key (private, do not send to readers)" in text and "warning:" in text
    code, _, err = run(run_study_command, ns(action="score", dry_run=True), deps)
    assert code == 2 and "responses" in err  # no returned sheet yet
    code, _, err = run(
        run_study_command, ns(action="build", split=None, arm=None, readers=3, dry_run=False), deps
    )
    assert code == 2 and "no recorded Bitcoin task" in err  # a real build reads the held-out split


# =========================================================================== failures
def test_failures_add_appends_one_validated_line(capsys):
    code = cli.main(
        [
            "failures",
            "add",
            "--stage",
            "ui",
            "--type",
            "ui",
            "--summary",
            "The progress bar stayed at step 3 after the run finished.",
            "--detected-by",
            "human",
            "--severity",
            "1",
            "--run-id",
            "20261204-064358-deep-reinforcement-673d",
        ]
    )
    assert code == 0 and "Added F-" in capsys.readouterr().out
    records = read_jsonl(config.failures_file())
    assert len(records) == 1 and records[0]["type"] == "ui" and records[0]["status"] == "open"
    assert records[0]["run_id"] == "20261204-064358-deep-reinforcement-673d" and records[0]["severity"] == 1
    with pytest.raises(SystemExit):  # an unknown type never enters the log
        cli.main(
            ["failures", "add", "--stage", "x", "--type", "typo", "--summary", "s", "--detected-by", "human"]
        )
    assert (
        cli.main(
            ["failures", "add", "--stage", " ", "--type", "ui", "--summary", "s", "--detected-by", "human"]
        )
        == 2
    )
    assert len(read_jsonl(config.failures_file())) == 1
