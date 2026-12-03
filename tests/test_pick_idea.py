"""Step 06: the pick_idea stage (the --auto rule, recording the choice), the LangGraph interrupt/resume
pattern that step 11 inherits, and the `papertrail ideate` command (auto, --choice, terminal prompt).
Offline: FakeLLM and the frozen arXiv captures, as in tests/test_ideate.py."""

from __future__ import annotations

import io
import re
from typing import Any, TypedDict

import pytest

from papertrail import cli, llm
from papertrail.ideate_command import run_ideate_command
from papertrail.nodes import run_data
from papertrail.nodes.ideate import run_ideate
from papertrail.nodes.pick_idea import (
    IDEA_FILE,
    NoIdeaPicked,
    auto_decider,
    auto_pick,
    choice_request,
    fixed_decider,
    interrupt_decider,
    parse_choice,
    run_pick_idea,
)
from papertrail.schemas import IdeaChoice
from papertrail.store import RunStore
from tests.fake_llm import FakeLLM
from tests.samples import make_idea, make_novelty
from tests.test_ideate import answers, idea, make_gateway, novelty_env, scouted_store, shown_keys

THREE = {
    "ideas": [idea("Idea A", ["E01-1"]), idea("Idea B", ["E02-1"]), idea("Idea C", ["E03-1"])],
    "note": None,
}


def candidate(n: int, status: str, score: int | None):
    return make_idea(
        id=f"I{n}", title=f"Idea {n}", novelty=make_novelty(status=status, score=score, closest_prior=["S01"])
    )


def judge_by_title(verdicts: dict[str, tuple[str, int]]):
    """A novelty judge whose verdict depends on the idea's title (``Idea: <title>. ...`` in the prompt)."""

    def answer(request: llm.BackendRequest) -> dict[str, Any]:
        title = re.search(r"^Idea: (.+?)\. ", request.messages[0][1], flags=re.M).group(1)  # type: ignore[union-attr]
        status, score = verdicts[title]
        return {
            "status": status,
            "closest_prior": shown_keys(request)[:1],
            "rationale": "Judged.",
            "score": score,
        }

    return answer


def ideated_store(tmp_path, verdicts: dict[str, tuple[str, int]] | None = None) -> tuple[RunStore, FakeLLM]:
    store = scouted_store()
    overrides: dict[str, Any] = {"ideate": THREE}
    if verdicts is not None:
        overrides["novelty_judge"] = judge_by_title(verdicts)
    fake = answers(**overrides)
    run_ideate(store, make_gateway(fake), session_factory=novelty_env(tmp_path).factory)
    return store, fake


# =========================================================================== the --auto rule
def test_auto_rule_excludes_likely_already_done_and_takes_the_highest_score():
    ideas = [
        candidate(1, "related_work_exists", 3),
        candidate(2, "no_close_match_found", 4),
        candidate(3, "likely_already_done", 5),
    ]
    pick = auto_pick(ideas)
    assert pick.idea_id == "I2" and pick.excluded == ("I3",)
    assert (
        "highest novelty score (4/5)" in pick.reason and "excluded as likely_already_done: I3" in pick.reason
    )


def test_auto_rule_breaks_a_tie_in_favour_of_the_earlier_candidate():
    ideas = [
        candidate(1, "related_work_exists", 2),
        candidate(2, "related_work_exists", 4),
        candidate(3, "no_close_match_found", 4),
    ]
    pick = auto_pick(ideas)
    assert pick.idea_id == "I2" and "tie with I3, the earlier candidate wins" in pick.reason


def test_auto_rule_picks_nothing_when_every_candidate_is_excluded():
    ideas = [candidate(n, "likely_already_done", 5) for n in (1, 2, 3)]
    pick = auto_pick(ideas)
    assert pick.idea_id is None and pick.excluded == ("I1", "I2", "I3")
    assert "change the research direction" in pick.reason


def test_a_missing_score_ranks_lowest():
    ideas = [candidate(1, "related_work_exists", None), candidate(2, "related_work_exists", 1)]
    assert auto_pick(ideas).idea_id == "I2"


# =========================================================================== recording the choice
def test_auto_decider_records_idea_json(tmp_path):
    verdicts = {
        "Idea A": ("related_work_exists", 3),
        "Idea B": ("no_close_match_found", 4),
        "Idea C": ("likely_already_done", 5),
    }
    store, _ = ideated_store(tmp_path, verdicts)
    result = run_pick_idea(store, auto_decider)
    choice = store.read_json(IDEA_FILE, IdeaChoice)
    assert result.choice == choice and not result.reused
    assert (choice.idea.id, choice.chosen_by, choice.method) == ("I2", "auto", "auto_rule")
    assert choice.novelty_claim_forbidden is False
    assert choice.warnings and "not proof of novelty" in choice.warnings[0]  # no_close_match_found
    assert store.read_manifest().stage_status["pick_idea"].status == "done"
    end = [e for e in store.read_events() if e.node == "pick_idea"][-1]
    assert end.type == "end" and end.message.startswith("Chose I2 'Idea B' by the --auto rule")


def test_all_excluded_stops_without_writing_anything(tmp_path):
    verdicts = {t: ("likely_already_done", 5) for t in ("Idea A", "Idea B", "Idea C")}
    store, _ = ideated_store(tmp_path, verdicts)
    with pytest.raises(NoIdeaPicked, match="change the research direction"):
        run_pick_idea(store, auto_decider)
    assert not store.exists(IDEA_FILE) and "pick_idea" not in store.read_manifest().stage_status


def test_a_person_may_pick_an_already_done_idea_with_a_warning(tmp_path):
    verdicts = {t: ("likely_already_done", 5) for t in ("Idea A", "Idea B", "Idea C")}
    store, _ = ideated_store(tmp_path, verdicts)
    result = run_pick_idea(store, fixed_decider("2"))
    choice = result.choice
    assert (choice.idea.id, choice.chosen_by, choice.method) == ("I2", "user", "choice_option")
    assert choice.novelty_claim_forbidden is True
    assert "must not claim novelty" in choice.warnings[0]
    assert run_data.run_choice(store).novelty_claim_forbidden is True


def test_a_recorded_choice_is_reused_and_only_an_override_replaces_it(tmp_path):
    store, _ = ideated_store(tmp_path)

    def never(_request):
        raise AssertionError("decide must not be called when the choice is reused")

    first = run_pick_idea(store, auto_decider)
    again = run_pick_idea(store, never)
    assert again.reused and again.choice == first.choice
    changed = run_pick_idea(store, fixed_decider("I3"), override=True)
    assert changed.choice.idea.id == "I3" and changed.previous_idea_id == "I1"
    assert run_data.run_choice(store).idea.id == "I3"


def test_answers_are_parsed_in_several_forms(tmp_path):
    store, _ = ideated_store(tmp_path)
    request = choice_request(store)
    assert [parse_choice(v, request) for v in ("I2", "i3", 1, "2", {"idea_id": "I3"}, {"choice": 1})] == [
        "I2",
        "I3",
        "I1",
        "I2",
        "I3",
        "I1",
    ]
    for bad in ("I9", 0, 4, "two", None, True):
        with pytest.raises(ValueError, match="does not name a candidate"):
            parse_choice(bad, request)


# =========================================================================== LangGraph: interrupt and resume
class PipelineState(TypedDict, total=False):
    run_id: str
    candidates: list[str]
    chosen: str


def two_node_graph(gateway, env, runs: dict[str, int]):
    """The pattern for step 11: generation (paid) and the wait for a person are two nodes; the second calls
    interrupt() through pick_idea's interrupt_decider."""
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.graph import END, START, StateGraph

    def ideate_node(state: PipelineState) -> dict[str, Any]:
        runs["ideate"] += 1
        result = run_ideate(RunStore.open(state["run_id"]), gateway, session_factory=env.factory)
        return {"candidates": [i.id for i in result.ideas]}

    def pick_node(state: PipelineState) -> dict[str, Any]:
        runs["pick_idea"] += 1
        picked = run_pick_idea(RunStore.open(state["run_id"]), interrupt_decider)
        return {"chosen": picked.choice.idea.id}

    builder = StateGraph(PipelineState)
    builder.add_node("ideate", ideate_node)
    builder.add_node("pick_idea", pick_node)
    builder.add_edge(START, "ideate")
    builder.add_edge("ideate", "pick_idea")
    builder.add_edge("pick_idea", END)
    return builder.compile(checkpointer=InMemorySaver())


def test_resuming_after_the_interrupt_does_not_run_ideate_again(tmp_path):
    from langgraph.types import Command

    store = scouted_store()
    fake = answers(ideate=THREE)
    runs = {"ideate": 0, "pick_idea": 0}
    graph = two_node_graph(make_gateway(fake), novelty_env(tmp_path), runs)
    config = {"configurable": {"thread_id": store.run_id}}
    first = graph.invoke({"run_id": store.run_id}, config)
    (pending,) = first["__interrupt__"]
    payload = pending.value
    assert payload["kind"] == "pick_idea" and payload["options"] == ["I1", "I2", "I3"]
    assert payload["candidates"][0]["novelty"]["closest_prior"][0]["key"] == "S04"
    assert payload["auto_pick"]["idea_id"] == "I1"
    assert graph.get_state(config).next == ("pick_idea",)
    assert not store.exists(IDEA_FILE) and not [e for e in store.read_events() if e.node == "pick_idea"]
    calls = fake.calls
    second = graph.invoke(Command(resume="I2"), config)
    assert second["chosen"] == "I2"
    assert runs == {"ideate": 1, "pick_idea": 2}  # the pick node ran again from its start; ideate did not
    assert fake.calls == calls  # no model call after the resume
    choice = run_data.run_choice(store)
    assert (choice.idea.id, choice.chosen_by, choice.method) == ("I2", "user", "interrupt")
    assert len([e for e in store.read_events() if e.node == "pick_idea"]) == 1


def test_a_new_process_resumes_from_the_archive_without_asking_again(tmp_path):
    from langgraph.types import Command

    store = scouted_store()
    fake = answers(ideate=THREE)
    env = novelty_env(tmp_path)
    runs = {"ideate": 0, "pick_idea": 0}
    graph = two_node_graph(make_gateway(fake), env, runs)
    config = {"configurable": {"thread_id": store.run_id}}
    graph.invoke({"run_id": store.run_id}, config)
    graph.invoke(Command(resume={"idea_id": "I3"}), config)
    calls = fake.calls
    fresh = two_node_graph(make_gateway(fake), env, runs)  # a new checkpointer: as after a restart
    out = fresh.invoke({"run_id": store.run_id}, {"configurable": {"thread_id": store.run_id}})
    assert "__interrupt__" not in out and out["chosen"] == "I3"
    assert fake.calls == calls  # ideate reused its archived outputs; pick_idea reused the recorded choice


# =========================================================================== `papertrail ideate`
def run_command(store: RunStore, tmp_path, fake: FakeLLM | None = None, **kwargs: Any) -> int:
    return run_ideate_command(
        store.run_id,
        gateway=make_gateway(fake or answers(ideate=THREE)),
        session_factory=novelty_env(tmp_path).factory,
        **kwargs,
    )


def test_ideate_command_auto_prints_candidates_choice_cost_and_time(tmp_path, capsys):
    store = scouted_store()
    assert run_command(store, tmp_path, auto=True) == 0
    out = capsys.readouterr().out
    assert f"Run {store.run_id} (task DEV-01, mode full): ideate" in out
    assert "[1] I1  Idea A" in out and "[3] I3  Idea C" in out
    assert "    Claim: Idea A beats a random walk" in out
    assert (
        "    Gap: The cited papers report accuracy without a walk-forward protocol. (evidence: E01-1)" in out
    )
    assert "    Novelty: related_work_exists, score 4/5; queries: 'bitcoin price prediction'" in out
    assert re.search(r"    Closest prior: S04 \(2018, added by the novelty check\) \S", out)
    assert "Semantic Scholar: switched off" in out and "joined the sources: S04" in out
    assert "Auto rule (exclude likely_already_done; highest score; ties -> earlier): I1" in out
    assert "Choice: I1 'Idea A' by the --auto rule: highest novelty score (4/5)" in out
    assert re.search(r"Cost of this command: \$\d+\.\d{6} \(\d+ model call\(s\), 0 from the cache\)", out)
    assert "Time:" in out and f"Next: uv run papertrail draft --run-id {store.run_id}" in out
    assert run_data.run_choice(store).idea.id == "I1"
    assert store.read_manifest().status == "interrupted"


def test_choice_option_reuses_the_ideas_at_no_cost_and_changes_the_choice(tmp_path, capsys):
    store = scouted_store()
    run_command(store, tmp_path, auto=True)
    capsys.readouterr()
    idle = FakeLLM()  # has no answers: any model call would fail the test
    assert run_command(store, tmp_path, idle, choice="2") == 0
    out = capsys.readouterr().out
    assert idle.calls == 0
    assert "Ideas (ideate@v1, generate; reused from the archive)" in out
    assert (
        "Choice: I2 'Idea B' by the user (choice_option): picked by the user (--choice 2); replaces I1" in out
    )
    assert "Cost of this command: $0.000000 (0 model call(s), 0 from the cache)" in out
    assert run_command(store, tmp_path, idle, choice="I2") == 0
    assert "recorded earlier by the user (choice_option); kept" in capsys.readouterr().out
    assert run_command(store, tmp_path, idle, auto=True) == 0  # --auto keeps a recorded choice
    assert run_data.run_choice(store).idea.id == "I2"


def test_an_out_of_range_choice_is_refused(tmp_path, capsys):
    store = scouted_store()
    assert run_command(store, tmp_path, choice="7") == 2
    assert "does not name a candidate" in capsys.readouterr().err
    assert not store.exists(IDEA_FILE)


def test_the_terminal_prompt_asks_again_after_a_bad_answer(tmp_path, capsys):
    store = scouted_store()
    stdin = io.StringIO("seven\n3\n")
    assert run_command(store, tmp_path, stdin=stdin, interactive=True) == 0
    out = capsys.readouterr().out
    assert out.count("Pick an idea: I1, I2, I3 or 1-3 (Enter = I1, the --auto pick); q to stop: ") == 2
    assert "'seven' does not name a candidate" in out
    choice = run_data.run_choice(store)
    assert (choice.idea.id, choice.method) == ("I3", "terminal")


def test_the_terminal_prompt_needs_a_confirmation_for_an_already_done_idea(tmp_path, capsys):
    store = scouted_store()
    fake = answers(
        ideate=THREE,
        novelty_judge=judge_by_title(
            {
                "Idea A": ("likely_already_done", 5),
                "Idea B": ("related_work_exists", 3),
                "Idea C": ("related_work_exists", 2),
            }
        ),
    )
    assert run_command(store, tmp_path, fake, stdin=io.StringIO("1\nn\n1\ny\n"), interactive=True) == 0
    out = capsys.readouterr().out
    assert out.count("Pick it anyway? [y/N]: ") == 2
    choice = run_data.run_choice(store)
    assert choice.idea.id == "I1" and choice.novelty_claim_forbidden is True
    assert "Warning: The novelty check judged this idea likely_already_done" in out


def test_end_of_input_stops_with_a_hint_instead_of_waiting(tmp_path, capsys):
    store = scouted_store()
    assert run_command(store, tmp_path, stdin=io.StringIO(""), interactive=True) == 2
    err = capsys.readouterr().err
    assert "no answer (end of input): use --auto or pass --choice N" in err
    assert store.exists("ideas.json") and not store.exists(IDEA_FILE)


def test_a_non_interactive_terminal_is_never_asked(tmp_path, capsys):
    store = scouted_store()
    stdin = io.StringIO("1\n")  # would answer, but a pipe is not a terminal: it must not be read
    assert run_command(store, tmp_path, stdin=stdin, interactive=False) == 2
    captured = capsys.readouterr()
    assert "standard input is not an interactive terminal: use --auto or pass --choice N" in captured.err
    assert "[1] I1  Idea A" in captured.out  # the candidates are shown, so that --choice N can follow
    assert stdin.read() == "1\n" and not store.exists(IDEA_FILE)
    events = [e for e in store.read_events() if e.node == "pick_idea"]
    assert events and events[-1].type == "interrupt"


def test_auto_with_every_candidate_excluded_stops_and_says_to_change_direction(tmp_path, capsys):
    store = scouted_store()
    fake = answers(
        ideate=THREE,
        novelty_judge=judge_by_title({t: ("likely_already_done", 4) for t in ("Idea A", "Idea B", "Idea C")}),
    )
    assert run_command(store, tmp_path, fake, auto=True) == 1
    captured = capsys.readouterr()
    assert "No idea picked: all 3 candidate(s) were judged likely_already_done" in captured.err
    assert "change the research direction" in captured.err
    assert not store.exists(IDEA_FILE)


def test_ideate_needs_a_scouted_run(capsys):
    from papertrail.nodes.intake import start_run
    from tests.test_ideate import BRIEF

    store = start_run(BRIEF, mode="full")
    assert run_ideate_command(store.run_id, auto=True, gateway=make_gateway(FakeLLM())) == 2
    assert "has not finished the scout and read stage(s)" in capsys.readouterr().err
    assert run_ideate_command("20990101-000000-nothing-0000", auto=True) == 2
    assert "not found" in capsys.readouterr().err


def test_the_cli_refuses_auto_together_with_choice(capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["ideate", "--run-id", "20990101-000000-nothing-0000", "--auto", "--choice", "1"])
    assert exit_info.value.code == 2
    assert "not allowed with argument" in capsys.readouterr().err
