"""Step 12 part B: live runs from the web app (papertrail.ui.live, papertrail.ui.live_view), offline.

The pipeline is the one of tests/test_graph.py: the real stage functions with FakeLLM answers, a synthetic
arXiv feed and scripted strategy-H agents, so a whole run takes about a second. The app runs in Streamlit's
AppTest; the runner's worker threads run the graph and the Research page follows each action until it stops,
then reruns (so the final page is what a person sees once the action stopped). Every test waits for the worker
threads before it ends, so no thread outlives its temporary PAPERTRAIL_HOME. No key is real and nothing goes
over the network (conftest.py)."""

from __future__ import annotations

import shutil
import threading
import time
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from papertrail import config, llm
from papertrail.graph import read_pipeline
from papertrail.nodes import run_data
from papertrail.schemas import Event
from papertrail.store import RunStore
from papertrail.ui import live, live_view, research, state, wording
from tests.test_graph import (
    BRIEF,
    EXPECTED_O,
    THREE_IDEAS,
    answers,
    literature,
    make_deps,
    node_events,
    shown_keys,
)
from tests.test_humanizer import SCRIPTS as H_SCRIPTS
from tests.test_humanizer import Models
from tests.test_revise import INTRO_FIXED
from tests.test_ui import APP, PAGES, TIMEOUT, assert_clean, texts

EXAMPLES = ("20261203-235357-dev-01-b9fe", "20261203-235704-dev-01-c743")  # quick O, quick H (DEV-01)
REPO_EXAMPLES = config.REPO_ROOT / "examples" / "runs"


@pytest.fixture
def live_env(tmp_path, monkeypatch):
    """A key that is not real (the fake gateway never reads it), offline pipeline dependencies, and the app's
    runner replaced by one built on them."""
    monkeypatch.delenv(config.STYLE_STRATEGY_VAR, raising=False)
    monkeypatch.delenv(state.PASSCODE_VAR, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-real")
    env = literature(tmp_path)
    fake = answers()
    models = Models(H_SCRIPTS)
    runners: list[live.LiveRunner] = []

    def new_runner() -> live.LiveRunner:
        runner = live.LiveRunner(lambda: make_deps(env, fake, models=models))
        runners.append(runner)
        monkeypatch.setattr(state, "live_runner", lambda: runner)
        return runner

    yield SimpleNamespace(env=env, fake=fake, runner=new_runner(), new_runner=new_runner)
    alive = [run_id for runner in runners for run_id in runner.join_all(timeout=60)]
    assert not alive, f"worker threads still running after the test: {alive}"


def app(run_id: str | None = None) -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=TIMEOUT)
    if run_id is not None:
        at.query_params["run"] = run_id  # a new session that only has the URL: a browser refresh
    return at.run()


def last_action(at: AppTest):
    (box,) = [s for s in at.status if s.label.startswith(wording.LAST_ACTION_PREFIX)]
    return box


def outcome(at: AppTest) -> str:
    """How the last action ended, as the page says it (the label of its box, without the prefix)."""
    return last_action(at).label.removeprefix(wording.LAST_ACTION_PREFIX).strip()


def start_from_the_example(at: AppTest) -> AppTest:
    at.button(key="example_DEV-01").click().run()
    return at


def box_lines(box: Any) -> str:
    return "\n".join(h.value for h in box.html)


def choose_buttons(at: AppTest) -> dict[str, Any]:
    return {b.key: b for b in at.button if b.key and b.key.startswith("choose_")}


def prompts(fake: Any) -> list[str]:
    return [request.prompt_id for request in fake.requests]


def gated(gate: threading.Event, answer: Any) -> Callable[[llm.BackendRequest], Any]:
    def wait_then_answer(request: llm.BackendRequest) -> Any:
        assert gate.wait(30), "the test never opened the gate"
        return answer

    return wait_then_answer


def wait_until(condition: Callable[[], bool], timeout: float = 30) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "condition not reached"
        time.sleep(0.02)


def shell_events(store: RunStore, node: str, kind: str) -> list[Event]:
    return [e for e in node_events(store, node) if e.type == kind]


# =========================================================================== start, pause, choose
def test_a_run_started_from_the_form_streams_pauses_for_a_choice_and_finishes(live_env):
    at = start_from_the_example(app())
    at.button(key=research.START_KEY).click().run()  # the person picks (the default): the run pauses
    assert_clean(at)
    run_id = at.session_state[state.RUN_KEY]
    assert at.query_params["run"] == run_id  # session state and URL: a refresh keeps the run
    store = RunStore.open(run_id)
    box = last_action(at)
    assert outcome(at).startswith(f"{wording.START_LABEL}: paused after ")
    assert outcome(at).endswith(f"{wording.WAITING_FOR_IDEA}.")
    assert live_env.runner.job(run_id).options == ("I1", "I2", "I3")
    lines = box_lines(box)  # the events' own messages, one line each, in order (under Details)
    assert "Step 1 of 10 (intake): check the brief and open the run archive." in lines
    assert lines.index("Step 2 of 10 (scout)") < lines.index("Step 4 of 10 (ideate)")
    assert "Waiting for a person to pick one of 3 idea(s) (I1, I2, I3)" in lines
    assert store.read_manifest().status == "interrupted"
    assert read_pipeline(store)["attempts"][0]["command"] == live.START_COMMAND
    assert "**The paper is waiting for you.**" in texts(at)
    assert f"! **{wording.WAITING_FOR_IDEA}**" in texts(at)  # the in-progress view names the stage
    choose = choose_buttons(at)
    assert {b.label for b in choose.values()} == {wording.USE_IDEA_LABEL}
    assert sorted(choose) == ["choose_I1", "choose_I2", "choose_I3"]
    assert not any(b.disabled for b in choose.values())

    at.button(key="choose_I2").click().run()
    assert_clean(at)
    box = last_action(at)
    assert outcome(at).startswith("Use idea 2: finished in ")
    job = live_env.runner.job(run_id)
    assert (job.final_version_id, job.stop_reason) == ("O-v1", "max_rounds")
    assert f"Final version: {wording.version_label('O-v1', final=True)}." in outcome(at)
    assert outcome(at).endswith(wording.stop_text("max_rounds"))
    assert "Step 10 of 10 (finalize)" in box_lines(box)
    assert any(live_view.FINISHED_TEXT in s.value for s in at.success)
    choice = run_data.run_choice(store)
    assert (choice.idea.id, choice.chosen_by, choice.method) == ("I2", "user", "interrupt")
    assert store.read_manifest().status == "completed" and store.exists("final.md")
    assert prompts(live_env.fake).count("ideate") == 1  # the pause cost nothing: ideate ran once
    assert [a["status"] for a in read_pipeline(store)["attempts"]] == ["completed"]
    assert not choose_buttons(at)  # the chosen idea is marked instead
    assert research.CHOSEN_BADGE in texts(at)


def test_an_automatic_run_with_strategy_h_finishes_without_asking(live_env):
    at = start_from_the_example(app())
    at.radio(key="brief_strategy").set_value("H")  # inside the form: set and submitted in one run
    at.checkbox(key="brief_auto").check()
    at.button(key=research.START_KEY).click().run()
    assert_clean(at)
    store = RunStore.open(at.session_state[state.RUN_KEY])
    assert outcome(at).startswith(f"{wording.START_LABEL}: finished in ")
    assert f"Final version: {wording.version_label('H-v1', final=True)}." in outcome(at)
    assert not [e for e in store.read_events() if e.type == "interrupt"]
    choice = run_data.run_choice(store)
    assert (choice.idea.id, choice.chosen_by) == ("I1", "auto")
    settings = read_pipeline(store)["settings"]
    assert (settings["strategy"], settings["auto"], settings["auto_reason"]) == ("H", True, live.AUTO_REASON)
    assert store.read_json("report.json")["final_version_id"] == "H-v1"


# =========================================================================== failure and continue
def failing_block(switch: dict[str, bool]) -> Callable[[llm.BackendRequest], str]:
    def answer(request: llm.BackendRequest) -> str:
        if switch["fail"]:
            raise RuntimeError("the revision service is down (test)")
        return INTRO_FIXED

    return answer


def test_a_failed_step_is_continued_from_the_breakpoint_and_the_finished_steps_are_reused(live_env):
    switch = {"fail": True}
    live_env.fake.set_output("revise_targeted_block", failing_block(switch))
    at = start_from_the_example(app())
    at.checkbox(key="brief_auto").check()
    at.button(key=research.START_KEY).click().run()
    assert not at.exception
    store = RunStore.open(at.session_state[state.RUN_KEY])
    assert store.read_manifest().status == "failed"
    assert outcome(at).startswith(f"{wording.START_LABEL}: stopped after ")
    step = wording.stage_name("style_loop/O")  # which step (under its plain name), why, what next
    failure = next(e.value for e in at.error if f"**{step} failed.**" in e.value)
    assert "the revision service is down" in failure and wording.RESUME_LABEL in failure
    assert f"✕ **{step}** · stopped with a problem" in texts(at)  # and the in-progress view marks it
    assert not at.button(key="continue_style_loop/O").disabled
    # The Draft & Revise page shows the failed chain with the same button; it continues and shows Research.
    at.switch_page(PAGES["draft"]).run()
    assert not at.button(key="continue_chain_O").disabled
    switch["fail"] = False
    calls = len(live_env.fake.requests)
    at.button(key="continue_chain_O").click().run()
    assert_clean(at)
    assert at.title[0].value == wording.PAGE_START
    box = last_action(at)
    assert outcome(at).startswith(f"{wording.RESUME_LABEL}: finished in ")
    assert wording.version_label("O-v1", final=True) in outcome(at)
    attempts = read_pipeline(store)["attempts"]
    assert [a["status"] for a in attempts] == ["failed", "completed"]
    assert attempts[1]["command"] == live.RESUME_COMMAND
    ends = {e.node: e for e in node_events(store) if e.type == "end" and e.data.get("attempt") == 2}
    assert [n for n in EXPECTED_O if ends[n].data["reused"]] == EXPECTED_O[:8]  # intake ... verify
    assert "reused its archived results" in box_lines(box)
    new = prompts(live_env.fake)[calls:]
    assert "revise_targeted_block" in new and not {"ideate", "plan", "section_write"} & set(new)
    assert store.read_json("report.json")["errors"][0]["node"] == "style_loop_O"


def test_when_the_auto_rule_picks_no_idea_a_person_can_continue_and_choose(live_env):
    def judged_done(request: llm.BackendRequest) -> dict[str, Any]:
        return {
            "status": "likely_already_done",
            "closest_prior": shown_keys(request)[:1],
            "rationale": "The closest paper did this already (test).",
            "score": 1,
        }

    live_env.fake.set_output("novelty_judge", judged_done)
    job = live_env.runner.start_run(live.StartRequest(brief=BRIEF, mode="quick", strategy="O", auto=True))
    assert live_env.runner.wait(job.run_id, timeout=60).state == "failed"
    at = app(job.run_id)
    step = wording.STAGE_NAMES["pick_idea"]
    failure = next(e.value for e in at.error if f"**{step} failed.**" in e.value).replace("\\", "")
    assert "NoIdeaPicked" in failure and wording.RESUME_PICK_LABEL in failure
    # continuing with the same rule would fail the same way: the only button drops the rule
    assert [b.key for b in at.button if b.key and b.key.startswith("continue_")] == ["continue_person_picks"]
    at.button(key="continue_person_picks").click().run()
    assert_clean(at)
    assert outcome(at).startswith(f"{wording.RESUME_PICK_LABEL}: paused after ")
    store = RunStore.open(job.run_id)
    pipeline = read_pipeline(store)
    assert pipeline["settings"]["auto"] is False
    assert pipeline["attempts"][-1]["command"] == live.PERSON_PICKS_COMMAND
    assert not any(b.disabled for b in choose_buttons(at).values())


# =========================================================================== refresh and restart
def test_a_refresh_follows_the_running_run_and_a_restart_continues_it_from_the_archive(live_env, monkeypatch):
    gate = threading.Event()
    live_env.fake.set_output("ideate", gated(gate, THREE_IDEAS))
    runner = live_env.runner
    job = runner.start_run(live.StartRequest(brief=BRIEF, mode="quick", strategy="O"))
    store = RunStore.open(job.run_id)
    wait_until(lambda: bool(shell_events(store, "ideate", "start")))  # the worker waits inside ideate
    other = app()  # another session, on another page: a notice and a link, the page does not block
    other.session_state[state.RUN_KEY] = job.run_id
    other.switch_page(PAGES["draft"]).run()
    assert_clean(other)
    assert live_view.RUNNING_NOTICE in texts(other)
    assert live_view.FOLLOW_LABEL in [link.label for link in other.page_link]
    assert job.running
    follow = runner.follow

    def follow_then_open_the_gate(*args: Any, **kwargs: Any) -> live.Job:
        threading.Timer(0.3, gate.set).start()  # the run goes on only after the page follows it
        return follow(*args, **kwargs)

    monkeypatch.setattr(runner, "follow", follow_then_open_the_gate)
    at = app(job.run_id)  # a refresh in the middle of the run: a new session with the run in the URL
    assert_clean(at)
    assert [p.name for p in config.runs_dir().iterdir()] == [job.run_id]  # nothing was started again
    assert [e.type for e in store.read_events() if e.node == "pipeline"] == ["start"]
    assert len(read_pipeline(store)["attempts"]) == 1
    box = last_action(at)
    assert outcome(at).startswith(f"{wording.START_LABEL}: paused after ")
    lines = box_lines(box)
    assert "Step 1 of 10 (intake)" in lines and "Waiting for a person to pick one of 3 idea(s)" in lines
    assert not any(b.disabled for b in choose_buttons(at).values())

    # An app restart: the new process holds no paused state; the archive says the run stopped.
    calls = len(live_env.fake.requests)
    live_env.new_runner()
    at = app(job.run_id)
    assert_clean(at)
    assert live_view.NOT_HELD_TEXT in texts(at)
    assert all(b.disabled for b in choose_buttons(at).values())
    at.button(key="continue_stopped").click().run()
    assert_clean(at)
    assert outcome(at).startswith(f"{wording.RESUME_LABEL}: paused after ")
    assert len(live_env.fake.requests) == calls  # intake ... ideate reused: no model call at all
    assert [a["status"] for a in read_pipeline(store)["attempts"]] == ["stopped", "waiting"]
    assert not any(b.disabled for b in choose_buttons(at).values())


def test_follow_hands_over_each_event_while_the_run_goes_on(live_env):
    gate = threading.Event()
    live_env.fake.set_output("ideate", gated(gate, THREE_IDEAS))
    job = live_env.runner.start_run(live.StartRequest(brief=BRIEF, mode="quick", strategy="O"))
    seen: list[tuple[Event, bool]] = []

    def on_event(event: Event) -> None:
        seen.append((event, gate.is_set()))
        if event.node == "ideate" and event.type == "start" and event.data.get("scope") == "node":
            gate.set()  # ideate can only finish after the follower saw it start

    labels: list[str] = []
    live_env.runner.follow(
        job, on_event, on_tick=lambda j: labels.append(live.progress_label(j, None)), poll_s=0.01, tick_s=0
    )
    assert job.state == "waiting" and job.options == ("I1", "I2", "I3")
    assert labels and labels[0].startswith(f"{wording.START_LABEL}: starting · ")  # the label ticks
    events = [event for event, _ in seen]
    assert events == RunStore.open(job.run_id).read_events() == live.job_events(job)  # all, in order, once
    assert not seen[0][1] and seen[-1][1]  # the first events came while the run was held inside ideate
    assert events[-1].type == "interrupt" and "paused after" in live.outcome_label(job)
    with pytest.raises(live.LiveRunsUnavailable, match="I9 is not one of the candidates"):
        live_env.runner.choose_idea(job.run_id, "I9")
    live_env.runner.choose_idea(job.run_id, "I3")
    with pytest.raises(live.LiveRunsUnavailable, match=live.ONE_AT_A_TIME):
        live_env.runner.start_run(live.StartRequest(brief=BRIEF, mode="quick", strategy="O"))
    assert live_env.runner.wait(job.run_id, timeout=60).state == "completed"


def test_the_event_tail_returns_only_complete_lines(tmp_path):
    path = tmp_path / "events.jsonl"
    event = Event.model_validate(
        {
            "ts": "2026-12-04T00:00:00Z",
            "run_id": "20261204-000000-dev-01-abcd",
            "node": "scout",
            "type": "start",
            "message": "go",
        }
    )
    line = event.model_dump_json().encode("utf-8")
    tail = live.EventTail(path)
    assert tail.read() == []  # no file yet
    path.write_bytes(line[:20])
    assert tail.read() == [] and tail.offset == 0  # a line still being written waits
    path.write_bytes(line + b"\n" + line[:10])
    assert tail.read() == [event] and tail.offset == len(line) + 1
    path.write_bytes(line + b"\n" + line + b"\n")
    assert tail.read() == [event] and tail.read() == []


# =========================================================================== examples
def test_the_example_runs_are_listed_read_only_and_replay_without_network_or_key(monkeypatch):
    monkeypatch.delenv(config.STYLE_STRATEGY_VAR, raising=False)
    monkeypatch.delenv(state.PASSCODE_VAR, raising=False)
    for run_id in EXAMPLES:  # the committed copies, into this test's PAPERTRAIL_HOME
        shutil.copytree(REPO_EXAMPLES / run_id, config.examples_runs_dir() / run_id)
    at = app(EXAMPLES[1])
    assert_clean(at)
    assert "No OPENAI_API_KEY found" in at.warning[0].value  # no key in tests: the banner, and replay works
    assert "examples/runs (read-only)" in "\n".join(c.value for c in at.sidebar.caption)
    assert "This is an example paper that comes with PaperTrail" in texts(at)
    assert not [b for b in at.button if b.key and b.key.startswith(("choose_", "continue_"))]
    at.switch_page(PAGES["draft"]).run()
    assert_clean(at)
    assert at.selectbox(key="version_pick").value == "H-v1"
    assert any(e.label == wording.AGENT_DETAILS_LABEL for e in at.expander)
    at.switch_page(PAGES["runs"]).run()
    for run_id in EXAMPLES:
        at.selectbox(key="replay_run").set_value(run_id).run()
        at.select_slider(key="replay_speed").set_value("instant").run()
        at.button(key="replay_start").click().run()
        assert_clean(at)
        events = RunStore.open(run_id, runs_dir=config.examples_runs_dir()).read_events()
        assert any(f"Replay finished: {len(events)} events" in s.value for s in at.success)
