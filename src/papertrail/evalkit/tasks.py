"""Task files of the evaluation (STEP_13 item 1; eval/PROTOCOL.md section 2).

``eval/tasks/<split>/*.yaml`` are loaded and validated by :func:`papertrail.schemas.load_task`; this module
adds the SHA-256 of every file (the held-out hashes are recorded when the files arrive), the check of
``BRIEF_TEMPLATE.yaml`` (the template a teammate copies must keep the field names the loader knows), and the
reading of the pre-registered arms from ``eval/PREREGISTRATION.md``.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from papertrail import config
from papertrail.schemas import Brief, TaskCategory, TaskFileError, TaskMeta, load_task
from papertrail.store import file_sha256

TEMPLATE_FILE = "BRIEF_TEMPLATE.yaml"
#: ``heldout_arms: B0, v0, R, G`` and ``selected_arm: R`` lines of eval/PREREGISTRATION.md (a list marker,
#: bold marks and backticks around the key or the value are accepted).
_PREREG_LINE_RE = re.compile(
    r"^\s*(?:[-*]\s*)?[*`]*(?P<key>heldout_arms|selected_arm)[*`]*\s*[:：]\s*(?P<value>.+?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)


class EvalInputError(ValueError):
    """Unusable input of an evaluation command (the message says what and how to fix it)."""


@dataclass(frozen=True)
class TaskFile:
    """One task file: the brief, its evaluation categories, where it is and the hash of its bytes."""

    brief: Brief
    meta: TaskMeta
    path: Path
    sha256: str

    @property
    def task_id(self) -> str:
        return self.meta.task_id


def load_task_file(path: str | Path) -> TaskFile:
    path = Path(path)
    brief, meta = load_task(path)
    return TaskFile(brief=brief, meta=meta, path=path, sha256=file_sha256(path))


def split_dir(split: str, tasks_dir: Path | None = None) -> Path:
    if split not in config.EVAL_SPLITS:
        raise EvalInputError(f"unknown split {split!r}; expected one of {', '.join(config.EVAL_SPLITS)}")
    return (tasks_dir or config.TASKS_DIR) / split


def load_split(
    split: str, *, tasks_dir: Path | None = None, only: Sequence[str] | None = None
) -> list[TaskFile]:
    """Every task of a split, sorted by file name; ``only`` keeps the named task ids (all must exist). A split
    without any task file is an error: there is nothing to evaluate, and an empty report would look like a
    result."""
    folder = split_dir(split, tasks_dir)
    try:
        tasks = [load_task_file(path) for path in sorted(folder.glob("*.yaml"))]
    except TaskFileError as exc:
        raise EvalInputError(str(exc)) from exc
    wrong = [task.task_id for task in tasks if task.meta.split != split]
    if wrong:
        raise EvalInputError(f"{folder}: task(s) {', '.join(wrong)} do not declare split {split!r}")
    if not tasks:
        raise EvalInputError(f"no task file (*.yaml) in {folder}")
    if only:
        wanted = [item.strip() for item in only if item and item.strip()]
        known = {task.task_id for task in tasks}
        unknown = [item for item in wanted if item not in known]
        if unknown:
            raise EvalInputError(
                f"split {split} has no task {', '.join(unknown)} (tasks: {', '.join(sorted(known))})"
            )
        tasks = [task for task in tasks if task.task_id in wanted]
    return tasks


def template_problems(path: Path | None = None) -> list[str]:
    """Problems of ``eval/tasks/BRIEF_TEMPLATE.yaml`` (empty: fine). The template holds placeholders
    ("HO-0X", "2026-12-0X"), so it is not loaded as a task; what must hold is that it is a YAML mapping, uses
    only field names the loader knows, has every required field, declares the held-out split, and its
    category has exactly the two keys of :class:`TaskCategory`."""
    path = path or config.TASKS_DIR / TEMPLATE_FILE
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        return [f"{path}: cannot be read as YAML: {exc}"]
    if not isinstance(data, dict):
        return [f"{path}: expected a mapping of task fields"]
    allowed = set(Brief.model_fields) | set(TaskMeta.model_fields)
    problems = [f"unknown field {key!r}" for key in data if key not in allowed]
    required = {"task_id", "split", "category", "area"}
    problems += [f"missing field {key!r}" for key in sorted(required - set(data))]
    if data.get("split") != "heldout":
        problems.append(f"split must be 'heldout' in the template, got {data.get('split')!r}")
    category = data.get("category")
    if not isinstance(category, dict) or set(category) != set(TaskCategory.model_fields):
        problems.append(f"category must have exactly the keys {sorted(TaskCategory.model_fields)}")
    return [f"{path.name}: {problem}" for problem in problems]


# --------------------------------------------------------------------------- pre-registration
def read_preregistration(path: Path | None = None) -> dict[str, Any]:
    """The machine-readable lines of ``eval/PREREGISTRATION.md``: ``heldout_arms`` (list of arm codes) and
    ``selected_arm`` (one of the candidate arms), each present only when the file has the line. Raises
    :class:`EvalInputError` when the file does not exist or a line names an unknown arm."""
    path = path or config.preregistration_file()
    if not path.is_file():
        raise EvalInputError(
            f"{path} does not exist: the held-out arms come from the pre-registration file, written before "
            "the freeze tag (a line `heldout_arms: B0, v0, <selected arm>, G`); they are never guessed"
        )
    found: dict[str, Any] = {}
    for match in _PREREG_LINE_RE.finditer(path.read_text(encoding="utf-8")):
        key = match["key"].lower()
        value = match["value"].strip().strip("`*").strip()
        if key in found:
            raise EvalInputError(f"{path}: the line `{key}:` appears more than once")
        if key == "heldout_arms":
            found[key] = parse_arms(value, source=f"{path.name} heldout_arms")
        else:
            arm = value.split()[0].strip("`*.,;") if value else ""
            if arm not in config.EVAL_CANDIDATE_ARMS:
                raise EvalInputError(
                    f"{path}: selected_arm {value!r} is not one of {', '.join(config.EVAL_CANDIDATE_ARMS)}"
                )
            found[key] = arm
    return found


def parse_arms(value: str | Sequence[str], *, source: str = "--arms") -> list[str]:
    """``"B0,v0,G"`` -> ``["B0", "v0", "G"]`` in the canonical order of ``config.EVAL_ARMS``; unknown or
    repeated arms are errors. A chain arm needs v0, so v0 is added when a chain arm is asked for without
    it."""
    parts = value.replace("、", ",").replace("，", ",").split(",") if isinstance(value, str) else list(value)
    names = [part.strip().strip("`*") for part in parts if part and part.strip()]
    if not names:
        raise EvalInputError(f"{source}: no arm given (arms: {', '.join(config.EVAL_ARMS)})")
    lookup = {arm.lower(): arm for arm in config.EVAL_ARMS}
    arms: list[str] = []
    for name in names:
        arm = lookup.get(name.lower())
        if arm is None:
            raise EvalInputError(f"{source}: unknown arm {name!r} (arms: {', '.join(config.EVAL_ARMS)})")
        if arm in arms:
            raise EvalInputError(f"{source}: arm {arm} is listed twice")
        arms.append(arm)
    if any(arm in config.EVAL_CHAIN_ARMS for arm in arms) and "v0" not in arms:
        arms.append("v0")
    return [arm for arm in config.EVAL_ARMS if arm in arms]


def resolve_arms(
    split: str, arms: str | Sequence[str] | None, *, preregistration: Path | None = None
) -> list[str]:
    """The arms of ``eval run``: ``--arms`` when given; otherwise every arm on the development split and the
    pre-registered arms on the held-out split (no file or no ``heldout_arms`` line: an error, never a
    guess)."""
    if arms:
        return parse_arms(arms)
    if split == "dev":
        return list(config.EVAL_ARMS)
    registered = read_preregistration(preregistration)
    if "heldout_arms" not in registered:
        raise EvalInputError(
            f"{preregistration or config.preregistration_file()} has no `heldout_arms:` line; add one "
            "such as "
            "`heldout_arms: B0, v0, R, G` before running the held-out split, or pass --arms"
        )
    return list(registered["heldout_arms"])


__all__ = [
    "EvalInputError",
    "TaskFile",
    "load_split",
    "load_task_file",
    "parse_arms",
    "read_preregistration",
    "resolve_arms",
    "split_dir",
    "template_problems",
]
