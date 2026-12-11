"""Step 12B part B: the five-step progress strip (papertrail.ui.progress, papertrail.ui.strip). The five
states (done, in progress, waiting for you, not started, failed) are derived from hand-made facts, from the
small test archive and from archives constructed out of it; the strip is drawn on every page of the app; the
estimates of time and cost come from past papers or, without any, from the configured targets only."""

from __future__ import annotations

import re
import shutil
import statistics
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from papertrail import config
from papertrail.graph import PIPELINE_FILE
from papertrail.store import RunStore
from papertrail.ui import data, progress, state, wording
from tests.test_ui import PAGES, app, assert_clean, page
from tests.ui_archive import copy_archive, isolated_template
from tests.ui_screen import first_screen

DONE, ACTIVE, WAITING, TODO, FAILED = (
    wording.STATE_DONE,
    wording.STATE_ACTIVE,
    wording.STATE_WAITING,
    wording.STATE_TODO,
    wording.STATE_FAILED,
)
EXAMPLES = ("20261203-235357-dev-01-b9fe", "20261203-235704-dev-01-c743")
REPO_EXAMPLES = config.REPO_ROOT / "tests" / "fixtures" / "example_runs"
EARLY = {"intake": "done", "scout": "done", "read": "done", "ideate": "done"}
DRAFTED = {**EARLY, "pick_idea": "done", "plan": "done", "draft": "done", "verify": "done"}


@pytest.fixture(autouse=True)
def _no_strategy_or_passcode(monkeypatch):
    monkeypatch.delenv(config.STYLE_STRATEGY_VAR, raising=False)
    monkeypatch.delenv(state.PASSCODE_VAR, raising=False)


@pytest.fixture(scope="module")
def _archive_template(tmp_path_factory) -> tuple[Path, str]:
    folder = tmp_path_factory.mktemp("ui-progress-template")
    return folder, isolated_template(folder)


@pytest.fixture
def archive(_archive_template) -> RunStore:
    return copy_archive(*_archive_template)


@pytest.fixture
def examples() -> list[data.RunRef]:
    for run_id in EXAMPLES:
        shutil.copytree(REPO_EXAMPLES / run_id, config.examples_runs_dir() / run_id)
    return [data.find_run(run_id) for run_id in EXAMPLES]


def states(prog: progress.Progress) -> list[str]:
    return [step.state for step in prog.steps]


def ref_of(store: RunStore) -> data.RunRef:
    ref = data.find_run(store.run_id)
    assert ref is not None
    return ref


# =========================================================================== the five states, from facts
def test_a_new_paper_is_in_progress_at_the_first_step_that_is_not_done():
    facts = progress.Facts(pipeline=True, status="running", stages={"intake": "running"})
    prog = progress.derive(facts)
    assert states(prog) == [ACTIVE, TODO, TODO, TODO, TODO] and prog.current == 1
    facts = progress.Facts(pipeline=True, status="running", stages={"intake": "done", "scout": "running"})
    prog = progress.derive(facts)
    assert states(prog) == [DONE, ACTIVE, TODO, TODO, TODO]
    assert prog.stage_now() == "scout"
    shown = progress.guide(prog, page="research", hint=progress.Hint(running_here=True))
    assert shown.text.startswith("Next: papers are being found") and wording.LEAVE_NOTE in shown.text
    assert shown.label is None  # the progress is on this page already


def test_ideas_without_a_choice_wait_for_the_person():
    facts = progress.Facts(pipeline=True, status="interrupted", stages=EARLY, idea_count=3)
    prog = progress.derive(facts)
    assert states(prog) == [DONE, WAITING, TODO, TODO, TODO]
    here = progress.guide(prog, page="research")
    assert "choose one of the 3 ideas" in here.text and here.label == "Choose an idea"
    assert here.page is None and here.anchor == progress.IDEAS_ANCHOR  # on the Start page: a link down
    elsewhere = progress.guide(prog, page="draft")
    assert (elsewhere.label, elsewhere.page) == ("Choose an idea", "research")


def test_a_running_draft_is_in_progress_and_says_how_long_is_left_only_from_data():
    since = datetime.now(UTC) - timedelta(seconds=20)
    facts = progress.Facts(
        pipeline=True,
        status="running",
        stages={**EARLY, "pick_idea": "done", "plan": "done", "draft": "running"},
        idea_count=3,
        idea_chosen=True,
        mode="quick",
        elapsed_s=100.0,
        running_since=since,
    )
    prog = progress.derive(facts)
    assert states(prog) == [DONE, DONE, ACTIVE, TODO, TODO] and prog.stage_now() == "draft"
    none_yet = progress.Estimate("quick", 0, None, None)
    assert progress.remaining_text(facts, none_yet) is None  # no past paper: no figure is made up
    past = progress.Estimate("quick", 3, 180.0, 0.08)
    left = progress.remaining_text(facts, past, now=since + timedelta(seconds=20))
    assert left == "about 1 min left, based on 3 past runs"  # 180 - (100 + 20) = 60 s
    shown = progress.guide(prog, page="draft", hint=progress.Hint(running_here=True, remaining=left))
    assert shown.text.startswith("Next: the first draft is being written (about 1 min left, based on 3")
    assert (shown.label, shown.page) == ("Watch the progress", "research")
    stale = progress.guide(prog, page="draft")  # the archive says running; this app does not run it
    assert "this app is not running the paper" in stale.text and stale.label == wording.RESUME_LABEL


def test_a_failed_stage_marks_its_step_failed_and_points_to_the_start_page():
    facts = progress.Facts(
        pipeline=True,
        status="failed",
        stages={**DRAFTED, "style_loop/O": "failed"},
        idea_count=3,
        idea_chosen=True,
        has_draft=True,
        revision_stages=("style_loop/O",),
        revision_failed=True,
    )
    prog = progress.derive(facts)
    assert states(prog) == [DONE, DONE, DONE, FAILED, TODO] and prog.failed_stage() == "style_loop/O"
    shown = progress.guide(prog, page="draft")
    assert wording.REVISING in shown.text and (shown.label, shown.page) == ("See what happened", "research")
    # a paper that stopped with a problem outside any stage: the current step still says failed
    no_stage = progress.Facts(pipeline=True, status="failed", stages=EARLY, idea_count=3)
    assert states(progress.derive(no_stage)) == [DONE, FAILED, TODO, TODO, TODO]


def test_a_finished_paper_waits_for_its_scans_and_is_done_once_they_are_in():
    base = {
        "pipeline": True,
        "status": "completed",
        "stages": {**DRAFTED, "style_loop/R": "done", "finalize": "done"},
        "idea_count": 3,
        "idea_chosen": True,
        "has_draft": True,
        "revision_stages": ("style_loop/R",),
        "revision_done": True,
        "finalized": True,
    }
    waiting = progress.derive(progress.Facts(**base, scans_total=14, scans_done=3))
    assert states(waiting) == [DONE, DONE, DONE, DONE, WAITING]
    assert "3 of 14 texts scanned" in progress.guide(waiting, page="research").text
    assert progress.guide(waiting, page="research").label == "See what changed"
    assert progress.guide(waiting, page="draft").label == "Scan the texts"
    assert progress.guide(waiting, page="evaluation").label is None  # the page's own action is to scan
    assert progress.guide(waiting, page="runs").label is None  # and there it is the Download button
    done = progress.derive(progress.Facts(**base, scans_total=14, scans_done=14))
    assert states(done) == [DONE] * 5 and done.current is None
    assert progress.guide(done, page="evaluation").label == "Download the paper"
    example = progress.derive(progress.Facts(**base, read_only=True, scans_total=14, scans_done=0))
    assert states(example) == [DONE] * 5  # nothing can be entered on a read-only example
    assert "example paper is finished" in progress.guide(example, page="research").text


def test_a_paused_paper_waits_for_a_resume_and_a_stopped_one_is_not_started():
    paused = progress.Facts(pipeline=True, status="interrupted", stages={"intake": "done", "scout": "done"})
    prog = progress.derive(paused)
    assert states(prog) == [DONE, WAITING, TODO, TODO, TODO]
    assert progress.guide(prog, page="draft").label == wording.RESUME_LABEL
    # made step by step: the manifest status describes the last command only, so it is not used
    manual = progress.Facts(pipeline=False, status="running", stages=EARLY, idea_count=3, idea_chosen=True)
    assert states(progress.derive(manual)) == [DONE, DONE, TODO, TODO, TODO]


# =========================================================================== from archives
def test_the_test_archive_is_revised_and_waits_for_its_scans(archive):
    prog = progress.compute(ref_of(archive))
    assert states(prog) == [DONE, DONE, DONE, DONE, WAITING]
    facts = prog.facts
    assert not facts.pipeline and facts.revision_done and facts.idea_count == 1 and facts.idea_chosen
    assert set(facts.revision_stages) == {"style_loop/O", "style_loop/H"}
    assert facts.scans_done == 1 and facts.scans_total and facts.scans_total > 1
    assert [step.page for step in prog.steps] == ["research", "research", "draft", "draft", "evaluation"]


def test_constructed_archives_give_waiting_failed_in_progress_and_not_started(archive):
    ref = ref_of(archive)
    for name in ("chains", "versions", "scans", "scores"):
        shutil.rmtree(archive.path(name))
    assert states(progress.compute(ref)) == [DONE, DONE, TODO, TODO, TODO]  # an idea, no draft yet
    archive.stage_failed("plan", error="LLMCallError: HTTP 500 from the provider", input_hash="a" * 64)
    failed = progress.compute(ref)
    assert states(failed) == [DONE, DONE, FAILED, TODO, TODO] and failed.failed_stage() == "plan"
    assert wording.STAGE_NAMES["plan"] in progress.guide(failed, page="draft").text
    archive.path("idea.json").unlink()
    waiting = progress.compute(ref)
    assert states(waiting) == [DONE, WAITING, TODO, TODO, TODO]  # an idea and no choice
    assert "look at the idea and confirm it" in progress.guide(waiting, page="evaluation").text
    # the same folder as a paper of the app that is still running
    archive.write_json(
        PIPELINE_FILE,
        {
            "run_id": archive.run_id,
            "settings": {"mode": "full", "strategy": "O", "auto": True, "chain": "O", "rounds": 2},
            "attempts": [],
        },
    )
    archive.path("ideas.json").unlink()
    running = progress.compute(ref)
    assert running.facts.pipeline and running.facts.status == "running"
    assert states(running) == [DONE, ACTIVE, TODO, TODO, TODO]
    assert running.facts.revision_stages == ("style_loop/O",)


def test_the_example_papers_are_finished_and_read_only(examples):
    for ref in examples:
        prog = progress.compute(ref)
        assert states(prog) == [DONE] * 5, ref.run_id
        assert prog.facts.pipeline and prog.facts.finalized and prog.facts.read_only
    assert examples[0].read_only


def test_the_strip_is_computed_once_per_state_of_the_archive(archive, monkeypatch):
    ref = ref_of(archive)
    calls = []
    real = progress.compute

    def counted(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(progress, "compute", counted)
    state._paper_progress.clear()
    first = state.paper_progress(ref)
    assert state.paper_progress(ref) == first and len(calls) == 1  # same folder stamp: from the cache
    archive.write_json("scratch.json", {"changed": True})
    state.invalidate(ref)
    state.paper_progress(ref)
    assert len(calls) == 2  # a new file changes the stamp (count, newest mtime, size): computed again


# =========================================================================== on the pages
STEP_LINE_RE = re.compile(r"\**[✓●!○✕] [1-5] ")


def strip_lines(at) -> list[str]:
    return [line for line in first_screen(at, sidebar=False) if STEP_LINE_RE.match(line)]


def test_every_page_shows_the_same_strip_for_the_selected_paper(archive):
    at = app(archive)
    assert_clean(at)
    expected = [
        "✓ 1 Brief",
        "✓ 2 Papers & idea",
        "✓ 3 First draft",
        "✓ 4 Revision",
        "**! 5 Evaluation & export**",
    ]
    assert strip_lines(at)[:5] == expected
    assert "waiting for you" in [c.value for c in at.caption]
    for name in ("draft", "evaluation", "runs"):
        page(at, name)
        assert_clean(at)
        assert strip_lines(at)[:5] == expected, name
    links = {link.label for link in at.page_link}  # the finished steps open their pages
    assert {"✓ 1 Brief", "✓ 3 First draft"} <= links
    assert archive.run_id in [code.value for code in at.code]  # the paper's id, with a copy button


def test_the_next_button_of_the_strip_opens_the_next_page(archive):
    at = app(archive)
    at.button(key="strip_next_research").click().run()
    assert_clean(at)
    assert at.title[0].value == wording.PAGE_DRAFT
    assert at.session_state[state.RUN_KEY] == archive.run_id
    assert at.button(key="strip_next_draft").label == "Scan the texts"
    at.button(key="strip_next_draft").click().run()
    assert at.title[0].value == wording.PAGE_EVALUATION
    assert not [b for b in at.button if b.key == "strip_next_evaluation"]  # scanning is this page's action


def test_without_a_paper_there_is_no_strip(archive):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(config.REPO_ROOT / "app.py"), default_timeout=90).run()
    for name in PAGES:
        page(at, name)
        assert not strip_lines(at)


# =========================================================================== estimates
def test_estimates_are_medians_of_past_papers_of_the_same_depth(examples):
    summaries = [data.run_summary(ref) for ref in examples]
    quick = progress.estimate(summaries, "quick")
    assert quick.papers == 2
    assert quick.seconds == statistics.median(s.duration_s for s in summaries)
    assert quick.cost_usd == statistics.median(s.cost_usd for s in summaries)
    text = progress.depth_text(quick)
    usual = f"{wording.minutes_text(quick.seconds)} and {wording.money(quick.cost_usd)}"
    assert text == f"Quick: usually {usual} (based on 2 past runs)"
    assert usual.startswith("about ") and " min and $0.0" in usual  # minutes and cents, as measured


def test_without_past_papers_only_the_configured_targets_are_shown(examples):
    full = progress.estimate([data.run_summary(ref) for ref in examples], "full")
    assert full.papers == 0 and not full.known
    params = config.mode_params("full")
    text = progress.depth_text(full)
    assert f"at most {params.target_minutes:g} min and ${params.target_cost_usd:.2f}" in text
    assert f"${config.run_budget_usd():.2f} per paper" in text and "usually" not in text


def test_a_paper_made_again_from_the_cache_does_not_count_as_a_past_paper():
    """The papers that come with the repository were rebuilt from saved model answers: seconds and $0. They
    are marked as such, and the depth choice does not present that as what a new paper takes."""
    bundled = config.REPO_ROOT / "examples" / "runs"
    run_ids = sorted(p.name for p in bundled.iterdir() if (p / "manifest.json").is_file())
    for run_id in run_ids:
        shutil.copytree(bundled / run_id, config.examples_runs_dir() / run_id)
    summaries = [data.run_summary(data.find_run(run_id)) for run_id in run_ids]
    assert summaries and all(s.from_cache and s.cost_usd == 0.0 and s.mode == "full" for s in summaries)
    full = progress.estimate(summaries, "full")
    assert full.papers == 0 and "usually" not in progress.depth_text(full)


def test_a_paper_with_paid_model_calls_is_not_marked_as_made_from_the_cache(examples):
    summaries = [data.run_summary(ref) for ref in examples]
    assert not any(s.from_cache for s in summaries)
    assert progress.estimate(summaries, "quick").papers == 2


def test_the_time_left_of_a_running_paper_is_measured_time_against_the_median():
    now = datetime(2026, 12, 8, 10, 0, 30, tzinfo=UTC)
    rows = [
        data.StageRow("scout", "done", None, None, 59.5, None),
        data.StageRow("read", "running", now - timedelta(seconds=10.5), None, None, None),
        data.StageRow("ideate", "failed", None, None, None, "an earlier attempt"),
    ]
    assert progress.rows_elapsed(rows, now=now) == 70.0  # finished stages and the one that is running
    past = progress.Estimate("quick", 2, 190.0, 0.08)
    assert progress.remaining_after(70.0, past) == "about 2 min left, based on 2 past runs"
    late = progress.remaining_after(400.0, past)
    assert late == "taking longer than usual, which is about 3 min, based on 2 past runs"
    assert progress.remaining_after(70.0, progress.Estimate("quick", 0, None, None)) is None
