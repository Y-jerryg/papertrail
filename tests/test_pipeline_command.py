"""Step 11: `papertrail run` and `papertrail resume` (pipeline_command.py), offline with the fixtures of
tests/test_graph.py. The brief is the repository's DEV-01 task file; nothing here waits for keyboard input."""

from __future__ import annotations

import io
import re
from typing import Any

from papertrail import cli, config
from papertrail.graph import read_pipeline
from papertrail.nodes import run_data
from papertrail.pipeline_command import resume_pipeline_command, run_pipeline_command
from papertrail.store import RunStore
from tests.test_graph import answers, failing_plan, literature, make_deps

DEV_01 = config.TASKS_DIR / "dev" / "DEV-01.yaml"
DEV_04 = config.TASKS_DIR / "dev" / "DEV-04.yaml"
RUN_ID_RE = re.compile(r"^(?:Run|Resuming) (\d{8}-\d{6}-[a-z0-9-]+-[0-9a-f]{4}) ", re.M)


def run(tmp_path, *, fake=None, env=None, **kwargs: Any) -> tuple[int, str, str, Any]:
    out, err = io.StringIO(), io.StringIO()
    env = env or literature(tmp_path)
    fake = fake or answers()
    kwargs.setdefault("mode", "quick")
    code = run_pipeline_command(
        kwargs.pop("brief", DEV_01), out=out, err=err, deps=make_deps(env, fake), **kwargs
    )
    return code, out.getvalue(), err.getvalue(), fake


def run_id_of(text: str) -> str:
    return RUN_ID_RE.search(text).group(1)  # type: ignore[union-attr]


def test_run_auto_prints_every_step_the_table_the_final_draft_and_the_targets(tmp_path):
    code, out, err, _ = run(tmp_path, auto=True, interactive=False)
    assert code == 0, err
    run_id = run_id_of(out)
    assert f"Run {run_id} (task DEV-01, mode quick, strategy O, at most 1 revision round(s))" in out
    assert "Idea choice: the --auto rule (--auto)" in out
    assert "[1/10] Step 1 of 10 (intake): check the brief and open the run archive." in out
    assert (
        "[9/10] Step 9 of 10 (style_loop_O): strategy O: lint, targeted edits, guards and audit, repeat."
        in out
    )
    assert re.search(
        r"^       Step 2 \(scout\) finished in \d+\.\d s: \$\d\.\d{4} for 2 model call", out, re.M
    )
    assert re.search(r"^  10    finalize      ran\s+\d+\.\d s\s+\$0\.000000\s+0\s+0$", out, re.M)
    assert re.search(r"^  total\s+\d+\.\d s\s+\$\d\.\d{6}\s+\d+\s+\d+$", out, re.M)
    assert (
        "Final version: O-v1 (chain O, strategy O); stop reason max_rounds: ran the maximum of 1 round(s)"
        in out
    )
    store = RunStore.open(run_id)
    assert f"Final draft: {store.path('final.md')}" in out
    assert re.search(r"Targets \(quick\): <= 4\.0 min and <= \$0\.35; measured [\d.]+ min and \$[\d.]+ ", out)
    assert store.read_manifest().status == "completed"


def test_without_auto_and_without_a_terminal_the_rule_decides_and_nothing_is_read(tmp_path):
    stdin = io.StringIO("2\n")  # would answer, but a pipe is not a terminal: it must not be read
    code, out, err, _ = run(tmp_path, stdin=stdin, interactive=False)
    assert code == 0, err
    assert "Idea choice: the --auto rule (standard input is not an interactive terminal)" in out
    assert stdin.read() == "2\n"
    choice = run_data.run_choice(RunStore.open(run_id_of(out)))
    assert (choice.idea.id, choice.chosen_by) == ("I1", "auto")


def test_an_interactive_terminal_is_asked_and_the_graph_resumes_with_the_answer(tmp_path):
    code, out, err, fake = run(tmp_path, stdin=io.StringIO("seven\n2\n"), interactive=True)
    assert code == 0, err
    assert "The pipeline waits for a choice of idea:" in out and "[2] I2  Idea B" in out
    assert "--auto rule: I1, highest novelty score (3/5)" in out
    assert out.count("Pick an idea: I1, I2, I3 or 1-3 (Enter = I1, the --auto pick); q to stop: ") == 2
    assert "Waiting for a person to pick one of 3 idea(s)" in out
    store = RunStore.open(run_id_of(out))
    choice = run_data.run_choice(store)
    assert (choice.idea.id, choice.method) == ("I2", "interrupt")
    assert [r.prompt_id for r in fake.requests].count("ideate") == 1


def test_end_of_input_leaves_the_run_waiting_and_resume_lets_the_rule_decide(tmp_path):
    env = literature(tmp_path)
    fake = answers()
    code, out, err, _ = run(tmp_path, env=env, fake=fake, stdin=io.StringIO(""), interactive=True)
    assert code == 2
    run_id = run_id_of(out)
    assert (
        f"The run waits at step 5 (pick_idea). Resume with: uv run papertrail resume --run-id {run_id}" in err
    )
    store = RunStore.open(run_id)
    assert store.read_manifest().status == "interrupted" and not store.exists(run_data.IDEA_FILE)
    out2, err2 = io.StringIO(), io.StringIO()
    code = resume_pipeline_command(
        run_id, out=out2, err=err2, stdin=io.StringIO(""), interactive=False, deps=make_deps(env, fake)
    )
    assert code == 0, err2.getvalue()
    text = out2.getvalue()
    assert f"Resuming {run_id}" in text and "Idea choice: the --auto rule (standard input is not" in text
    assert "Step 4 (ideate) reused its archived results" in text
    assert run_data.run_choice(store).chosen_by == "auto"
    assert [a["status"] for a in read_pipeline(store)["attempts"]] == ["stopped", "completed"]


def test_a_failed_step_exits_1_with_the_step_the_reason_and_the_resume_command(tmp_path):
    env = literature(tmp_path)
    switch = {"fail": True}
    fake = answers(plan=failing_plan(switch))
    code, out, err, _ = run(tmp_path, env=env, fake=fake, auto=True)
    assert code == 1
    run_id = run_id_of(out)
    assert "error: run: step 6 of 10 (plan) failed: LLMCallError:" in err
    assert "the plan service is down" in err
    assert f"Resume with: uv run papertrail resume --run-id {run_id}" in err
    assert "Step 6 (plan) failed after" in out  # the error event, printed while running
    switch["fail"] = False
    out2, err2 = io.StringIO(), io.StringIO()
    code = resume_pipeline_command(run_id, out=out2, err=err2, interactive=False, deps=make_deps(env, fake))
    assert code == 0, err2.getvalue()
    table = out2.getvalue()
    for node in ("intake", "scout", "read", "ideate", "pick_idea"):
        assert re.search(rf"^  \d+\s+{node}\s+reused\s+\d+\.\d s\s+\$0\.000000\s+0\s+0$", table, re.M), node
    assert re.search(r"^  6\s+plan\s+ran ", table, re.M)
    report = RunStore.open(run_id).read_json("report.json")
    assert report["errors"][0]["node"] == "plan" and len(report["attempts"]) == 2


def test_unusable_input_exits_2(tmp_path):
    bad = tmp_path / "DEV-99.yaml"
    bad.write_text("task_id: DEV-99\n", encoding="utf-8")
    code, _, err, _ = run(tmp_path, brief=bad, auto=True)
    assert code == 2 and "cannot use the brief" in err
    code, _, err, _ = run(tmp_path, auto=True, strategy="H", max_rounds=3)
    assert code == 2 and "--max-rounds must be between 1 and 2 for strategy H" in err
    code, _, err, _ = run(tmp_path, auto=True, run_id="20990101-000000-nothing-0000")
    assert code == 2 and "not found" in err
    out = io.StringIO()
    assert resume_pipeline_command("20990101-000000-nothing-0000", out=out, err=out) == 2


def test_run_with_a_run_id_continues_that_run_only_with_the_same_brief_and_mode(tmp_path):
    env = literature(tmp_path)
    fake = answers()
    code, out, err, _ = run(tmp_path, env=env, fake=fake, auto=True)
    assert code == 0, err
    run_id = run_id_of(out)
    calls = fake.calls
    code, out, err, _ = run(tmp_path, env=env, fake=fake, auto=True, run_id=run_id)
    assert code == 0, err
    assert f"Resuming {run_id}" in out and fake.calls == calls
    assert out.count(" reused its archived results ") == 10
    code, _, err, _ = run(tmp_path, env=env, fake=fake, auto=True, run_id=run_id, brief=DEV_04)
    assert code == 2 and "was made from another brief" in err
    code, _, err, _ = run(tmp_path, env=env, fake=fake, auto=True, run_id=run_id, mode="full")
    assert code == 2 and "created in mode quick" in err


def test_run_and_resume_are_real_commands_now(capsys):
    assert "run" not in cli.PLANNED_COMMANDS and "resume" not in cli.PLANNED_COMMANDS
    parser = cli.build_parser()
    args = parser.parse_args(
        ["run", "--brief", "b.yaml", "--mode", "full", "--strategy", "H", "--auto", "--max-rounds", "2"]
    )
    assert (args.brief, args.mode, args.strategy, args.auto, args.max_rounds, args.run_id) == (
        "b.yaml",
        "full",
        "H",
        True,
        2,
        None,
    )
    assert parser.parse_args(["resume", "--run-id", "x"]).run_id == "x"
    assert cli.main(["resume", "--run-id", "20990101-000000-nothing-0000"]) == 2
    assert "not found" in capsys.readouterr().err
