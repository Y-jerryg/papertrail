"""Step 13: task files with their hashes, the template check, the arms of `eval run`."""

from __future__ import annotations

import hashlib

import pytest

from papertrail import config
from papertrail.evalkit import tasks
from papertrail.evalkit.tasks import EvalInputError

TASK = """\
task_id: {task_id}
split: {split}
category:
  brief_type: area_only
  domain: bitcoin
area: "Short-horizon Bitcoin direction forecasting with machine learning"
given_idea: null
target_venue: "ICAIF"
year_from: 2018
constraints:
  - "Public data only"
"""


def write_task(folder, task_id="DEV-01", split="dev", text=TASK):
    target = folder / split
    target.mkdir(parents=True, exist_ok=True)
    path = target / f"{task_id}.yaml"
    path.write_text(text.format(task_id=task_id, split=split), encoding="utf-8")
    return path


def test_the_repository_dev_tasks_load_with_the_hash_of_their_bytes():
    loaded = tasks.load_split("dev")
    assert [task.task_id for task in loaded] == ["DEV-01", "DEV-02", "DEV-03", "DEV-04"]
    for task in loaded:
        assert task.sha256 == hashlib.sha256(task.path.read_bytes()).hexdigest()
        assert task.meta.split == "dev" and task.brief.task_id == task.task_id
    assert {task.meta.category.domain for task in loaded} == {"bitcoin", "other"}


def test_only_keeps_the_named_tasks_and_unknown_ones_are_errors(tmp_path):
    write_task(tmp_path, "DEV-01")
    write_task(tmp_path, "DEV-02")
    assert [t.task_id for t in tasks.load_split("dev", tasks_dir=tmp_path, only=["DEV-02"])] == ["DEV-02"]
    with pytest.raises(EvalInputError, match="no task DEV-09"):
        tasks.load_split("dev", tasks_dir=tmp_path, only=["DEV-09"])
    with pytest.raises(EvalInputError, match="unknown split"):
        tasks.load_split("test", tasks_dir=tmp_path)


def test_a_split_without_tasks_and_a_malformed_task_are_errors(tmp_path):
    (tmp_path / "heldout").mkdir()
    with pytest.raises(EvalInputError, match="no task file"):
        tasks.load_split("heldout", tasks_dir=tmp_path)
    write_task(tmp_path, "DEV-01", text=TASK.replace("area_only", "idea_given"))  # idea_given without an idea
    with pytest.raises(EvalInputError, match="does not fit given_idea"):
        tasks.load_split("dev", tasks_dir=tmp_path)
    write_task(tmp_path, "DEV-01", text=TASK + "surprise: 1\n")
    with pytest.raises(EvalInputError, match="surprise"):
        tasks.load_split("dev", tasks_dir=tmp_path)


def test_the_brief_template_keeps_the_fields_the_loader_knows(tmp_path):
    assert tasks.template_problems() == []
    broken = tmp_path / "BRIEF_TEMPLATE.yaml"
    broken.write_text(
        'task_id: HO-0X\nsplit: dev\ncategory:\n  brief_type: area_only\ntopic: "x"\n', encoding="utf-8"
    )
    problems = " | ".join(tasks.template_problems(broken))
    assert "unknown field 'topic'" in problems and "missing field 'area'" in problems
    assert "split must be 'heldout'" in problems and "category must have exactly" in problems


def test_arms_are_parsed_in_canonical_order_and_a_chain_brings_v0():
    assert tasks.parse_arms("R, b0 ,G") == ["B0", "v0", "G", "R"]
    assert tasks.parse_arms(["O"]) == ["v0", "O"]
    assert tasks.parse_arms("B0") == ["B0"]
    with pytest.raises(EvalInputError, match="unknown arm 'S3'"):
        tasks.parse_arms("O,S3")
    with pytest.raises(EvalInputError, match="listed twice"):
        tasks.parse_arms("O,o")
    with pytest.raises(EvalInputError, match="no arm given"):
        tasks.parse_arms(" , ")


def test_dev_runs_every_arm_by_default_and_heldout_needs_the_preregistration(tmp_path):
    assert tasks.resolve_arms("dev", None) == list(config.EVAL_ARMS)
    assert tasks.resolve_arms("dev", "B0,O") == ["B0", "v0", "O"]
    missing = tmp_path / "PREREGISTRATION.md"
    with pytest.raises(EvalInputError, match="does not exist"):
        tasks.resolve_arms("heldout", None, preregistration=missing)
    missing.write_text("# Pre-registration\n\nPrimary metric: ...\n", encoding="utf-8")
    with pytest.raises(EvalInputError, match="no `heldout_arms:` line"):
        tasks.resolve_arms("heldout", None, preregistration=missing)
    missing.write_text(
        "# Pre-registration\n\n- **heldout_arms**: `B0, v0, R, G`\n- selected_arm: R (lowest mean D)\n",
        encoding="utf-8",
    )
    assert tasks.resolve_arms("heldout", None, preregistration=missing) == ["B0", "v0", "G", "R"]
    assert tasks.read_preregistration(missing) == {
        "heldout_arms": ["B0", "v0", "G", "R"],
        "selected_arm": "R",
    }
    assert tasks.resolve_arms("heldout", "B0", preregistration=missing) == ["B0"]  # --arms wins


def test_a_preregistration_with_an_unknown_arm_is_an_error(tmp_path):
    path = tmp_path / "PREREGISTRATION.md"
    path.write_text("heldout_arms: B0, v0, X\n", encoding="utf-8")
    with pytest.raises(EvalInputError, match="unknown arm 'X'"):
        tasks.read_preregistration(path)
    path.write_text("selected_arm: G\n", encoding="utf-8")  # G is a control, not a candidate
    with pytest.raises(EvalInputError, match="selected_arm"):
        tasks.read_preregistration(path)
