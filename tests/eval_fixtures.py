"""Shared setup of the step-13 tests: an offline ``eval run`` on one task.

The system run uses the synthetic literature, FakeLLM answers and scripted strategy-H agents of
tests/test_graph.py (every stage function is the real one); the baseline reply is the fixture of
tests/test_eval_baseline.py; the citation screen gets a searcher that knows one paper. Test code only.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from papertrail.evalkit import runner
from papertrail.schemas import utc_now
from papertrail.tools.literature import PaperRecord
from tests.fake_llm import FakeLLM
from tests.test_eval_baseline import REPLY
from tests.test_eval_tasks import write_task
from tests.test_graph import answers, literature, make_deps

DEFAULT_ARMS = "B0,v0,O,H"


def known_paper(title: str) -> list[PaperRecord]:
    return [
        PaperRecord(
            paper_id="ARXIV:2001.00001",
            source_db="arxiv",
            external_id="2001.00001",
            title="Deep learning for bitcoin price prediction",
            authors=("Jane Smith",),
            year=2020,
            url="https://arxiv.org/abs/2001.00001",
            access_mode="live",
            retrieved_at=utc_now(),
        )
    ]


def eval_deps(tmp_path: Path, **fake_outputs: Any) -> tuple[runner.EvalDeps, FakeLLM]:
    """Dependencies of an offline evaluation run; ``fake_outputs`` override FakeLLM answers by prompt id."""
    fake = answers(baseline_plain=REPLY, **fake_outputs)
    tasks_dir = tmp_path / "tasks"
    if not (tasks_dir / "dev" / "DEV-01.yaml").is_file():
        write_task(tasks_dir, "DEV-01")
    deps = runner.EvalDeps(
        pipeline=make_deps(literature(tmp_path), fake),
        searchers={"arxiv": known_paper},
        tasks_dir=tasks_dir,
        preregistration=tmp_path / "PREREGISTRATION.md",
    )
    return deps, fake


def run_offline(
    tmp_path: Path, *, arms: str = DEFAULT_ARMS, deps: runner.EvalDeps | None = None, **fake_outputs: Any
):
    """One offline ``eval run`` on DEV-01. Returns (result, deps, fake, printed text)."""
    fake = None
    if deps is None:
        deps, fake = eval_deps(tmp_path, **fake_outputs)
    out = io.StringIO()
    result = runner.run_eval("dev", arms=arms, deps=deps, out=out)
    return result, deps, fake, out.getvalue()
