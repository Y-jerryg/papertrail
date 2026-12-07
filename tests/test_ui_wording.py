"""Step 12B part A: the wording module (papertrail.ui.wording). Every reason code and stop reason the pipeline
can produce has a sentence, and a code without one is shown as it is. The codes are enumerated from the
pipeline modules themselves (constants, type literals and the source of the functions that reject), not from a
list kept here."""

from __future__ import annotations

import inspect
import re
from datetime import UTC, datetime
from typing import get_args

import pytest

from papertrail import config
from papertrail.agents import rewriter
from papertrail.graph import NODE_STEP
from papertrail.nodes import human_edit, humanizer, reauthor, revision, style_loop
from papertrail.schemas import (
    HUMANIZER_AUDIT_CHECKS,
    SECTION_NAMES,
    NoveltyStatus,
    RoundOutcome,
    RunMode,
    RunStatus,
    StopReason,
    SupportVerdict,
    VersionStrategy,
)
from papertrail.tools import quality
from papertrail.tools.style_lint import CATEGORIES
from papertrail.ui import live, wording

REJECT_LITERAL_RE = re.compile(r"\.reject\(\s*\"([a-z_:]+)\"")
PROBLEM_TUPLE_RE = re.compile(
    r"(?:problems\.append\(|problems\.extend\(|problems: [^=]+=\s*\[)\(\s*\"([a-z_]+)\"\s*,"
)
GUARD_CHECK_RE = re.compile(r"hard\(\s*\{\s*\"check\":\s*\"([a-z_]+)\"")


def guard_checks() -> set[str]:
    """The names of the hard checks of the quality guard, read from its source."""
    return set(GUARD_CHECK_RE.findall(inspect.getsource(quality.check_revision)))


def literal_reject_codes() -> set[str]:
    """Every code passed as a literal to ``.reject("...")`` or listed as ("code", problem) in the modules that
    review candidates."""
    codes: set[str] = set()
    for module in (revision, style_loop, humanizer, reauthor, human_edit):
        source = inspect.getsource(module)
        codes.update(REJECT_LITERAL_RE.findall(source))
        codes.update(PROBLEM_TUPLE_RE.findall(source))
    return codes


def pipeline_reason_codes() -> set[str]:
    codes = literal_reject_codes()
    codes.update(f"guard:{check}" for check in guard_checks())
    codes.update(code for _check, code in revision.AUDIT_CHECK_CODES)
    codes.add(revision.PREVIOUSLY_REJECTED)
    codes.update(reauthor.AUDIT_CHECK_CODES.values())
    codes.update({reauthor.CARDS_MISMATCH, reauthor.EXEMPLAR_OVERLAP, reauthor.NO_GAIN})
    codes.add(reauthor.AUDIT_MISSING)
    codes.update(f"audit:{check}" for check in HUMANIZER_AUDIT_CHECKS)
    codes.update(f"agent:{kind}" for kind in get_args(rewriter.FailureKind))
    return codes


def test_the_enumeration_finds_the_codes_the_step_file_names_and_more():
    codes = pipeline_reason_codes()
    # a sanity check of the enumeration itself: these exist in the code today
    assert {
        "guard:numbers",
        "guard:citations",
        "guard:terms",
        "guard:length",
        "guard:grammar",
        "guard:readability",
        "guard:status_upgrade",
        "guard:unknown_citation",
        "guard:ungrounded_number",
        "guard:unicode",
        "guard:exemplar_overlap",
        "no_gain",
        "format",
        "unchanged",
        "citation_check",
        "unflagged_changed",
        "previously_rejected",
        "cards_mismatch",
        "support_audit",
        "audit:meaning",
        "audit:citation_attachment",
        "audit:fluency",
        "audit:missing",
        "audit:claims",
        "audit:certainty",
        "audit:new_content",
        "audit:claims_preserved",
        "audit:no_uncited_new_facts",
        "agent:recursion_limit",
        "agent:no_submission",
    } <= codes
    assert len(guard_checks()) >= 10


@pytest.mark.parametrize("code", sorted(pipeline_reason_codes()))
def test_every_reason_code_of_the_pipeline_has_a_sentence(code):
    text = wording.reason_text(code)
    assert text != code, f"reason code {code!r} has no wording in papertrail.ui.wording.REASON_TEXT"
    assert text.endswith(".") and text[0].isupper()
    assert "_" not in text
    if ":" in code or "_" in code:
        assert code not in text


def test_a_reason_code_without_wording_is_shown_raw_never_swallowed():
    assert wording.reason_text("guard:brand_new_check") == "guard:brand_new_check"
    assert wording.reasons_text(["no_gain", "guard:brand_new_check", "no_gain"]) == [
        wording.REASON_TEXT["no_gain"],
        "guard:brand_new_check",
    ]
    assert "guard:brand_new_check" in wording.reasons_line(["guard:brand_new_check"])
    assert wording.stop_text("some_new_stop") == "some_new_stop"
    assert wording.outcome_text("some_new_outcome") == "some_new_outcome"
    assert wording.stage_name("some_new_stage") == "some_new_stage"
    assert wording.strategy_name("S9") == "S9"
    assert wording.version_label("not-a-version") == "not-a-version"
    assert wording.target_label("somewhere-else") == "somewhere-else"
    assert wording.category_name("new_category") == "new_category"
    assert wording.run_status("paused_by_moon") == "paused_by_moon"
    assert wording.support_verdict("undecided") == "undecided"
    assert wording.novelty_label("brand_new")[0] == "brand_new"


@pytest.mark.parametrize("reason", get_args(StopReason))
def test_every_stop_reason_has_a_sentence(reason):
    text = wording.stop_text(reason, min_gain=0.03)
    assert text.startswith("Stopped: ") and reason not in text
    if reason == "plateau":
        assert "3%" in text
        assert f"{100 * config.REVISION_MIN_GAIN:g}%" in wording.stop_text(reason)  # the configured rule
        assert "5%" in wording.stop_text(reason, min_gain=0.05)  # the rule of that revision's own record


@pytest.mark.parametrize("outcome", get_args(RoundOutcome))
def test_every_round_outcome_has_words(outcome):
    assert wording.outcome_text(outcome) != outcome


def test_archived_reasons_are_split_into_a_sentence_and_what_was_found():
    codes = ["guard:numbers", "audit:meaning"]
    messages = [
        "guard:numbers: numbers changed: missing ['54.3%'], added ['55.3%']",
        "audit:meaning: meaning_preserved is false (the hedge was dropped)",
    ]
    assert wording.explained_reasons(codes, messages) == [
        (wording.REASON_TEXT["guard:numbers"], "numbers changed: missing ['54.3%'], added ['55.3%']"),
        (wording.REASON_TEXT["audit:meaning"], "meaning_preserved is false (the hedge was dropped)"),
    ]
    # a code with no archived message still gets its sentence; a message with an unknown code is kept whole
    assert wording.explained_reasons(["no_gain"], []) == [(wording.REASON_TEXT["no_gain"], "")]
    assert wording.explained_reasons([], ["an odd thing happened"]) == [
        ("Rejected.", "an odd thing happened")
    ]


def test_versions_are_named_by_what_they_are():
    assert wording.version_label("v0") == "First draft (checked)"
    assert wording.version_label("O-v1", strategy="O", final=True) == "Targeted edits, round 1 (final)"
    assert wording.version_label("H-v1", strategy="H") == "Humanizer agent, round 1"
    assert wording.version_label("R-v2", strategy="R") == "Full rewrite, round 2"
    assert wording.version_label("G-v3") == "Generic rewrite (control), round 3"
    assert wording.version_label("human-v3", strategy="human_edit") == "Your edit 3"
    assert wording.version_label("human-v3") == "Your edit 3"
    plateau = wording.version_label("O-v2", strategy="O", accepted=False)
    assert plateau == "Targeted edits, round 2 (did not meet the improvement rule)"
    # an experiment keeps its own name next to the method, so two versions never share a label
    assert wording.version_label("R5-v1", strategy="R") == "Full rewrite, round 1 [experiment R5]"
    assert wording.version_label("trial-v1") == "Experiment trial, round 1"
    assert wording.short_version_label("v0") == "First draft"


def test_every_strategy_mode_status_stage_verdict_and_category_has_words():
    for strategy in get_args(VersionStrategy):
        if strategy in ("S3", "S4"):  # never built (SPEC section 9): shown raw if they ever appear
            continue
        assert wording.strategy_name(strategy) != strategy
    for strategy in config.STYLE_STRATEGIES:
        assert strategy in wording.STRATEGY_OPTIONS
    for mode in get_args(RunMode):
        assert wording.mode_name(mode) != mode
    for status in get_args(RunStatus):
        assert wording.run_status(status) != status
    for stage in (*NODE_STEP, *live.FIXED_STAGES, *(f"style_loop/{s}" for s in config.STYLE_STRATEGIES)):
        assert wording.stage_name(stage) != stage, stage
    assert wording.stage_name("style_loop/G") == "Revising (Generic rewrite (control))"
    assert wording.stage_name("style_loop/human") == wording.STAGE_NAMES["human_edit"]
    assert wording.stage_name("pick_idea", waiting=True) == "Waiting for you: choose an idea"
    for verdict in get_args(SupportVerdict):
        assert wording.support_verdict(verdict) != verdict
    for status in get_args(NoveltyStatus):
        assert wording.novelty_label(status)[0] != status
    for category in CATEGORIES:
        assert wording.category_name(category) != category
    assert [wording.category_name(c) for c in wording.COURSE_CATEGORIES] == [
        "Empty scaffolding",
        "Hedge stacking",
        "Rule of three",
        "Promotional adjectives",
        "Symmetrical paragraphs",
        "Contentless transitions",
    ]
    for name in SECTION_NAMES:
        assert wording.target_label(f"section:{name}").endswith("(whole section)")
    assert wording.target_label("related_work-p2") == "Related Work, paragraph 2"


def test_the_recommended_strategy_is_the_configured_default_not_a_fixed_letter(monkeypatch):
    assert wording.recommended_strategy() == config.DEFAULT_STYLE_STRATEGY
    for strategy in config.STYLE_STRATEGIES:
        monkeypatch.setattr(config, "DEFAULT_STYLE_STRATEGY", strategy)
        options = [
            wording.strategy_option(s, recommended=s == wording.recommended_strategy())
            for s in config.STYLE_STRATEGIES
        ]
        marked = [option for option in options if wording.RECOMMENDED in option]
        assert len(marked) == 1 and marked[0].startswith(wording.STRATEGY_NAMES[strategy])


def test_the_five_step_states_have_a_symbol_and_words():
    states = (
        wording.STATE_DONE,
        wording.STATE_ACTIVE,
        wording.STATE_WAITING,
        wording.STATE_TODO,
        wording.STATE_FAILED,
    )
    assert [wording.step_symbol(s) for s in states] == ["✓", "●", "!", "○", "✕"]
    assert [wording.step_state_words(s) for s in states] == [
        "done",
        "in progress",
        "waiting for you",
        "not started",
        "failed",
    ]
    assert len(wording.STEP_TITLES) == 5


def test_times_are_local_and_durations_readable():
    moment = datetime(2026, 12, 9, 6, 5, tzinfo=UTC)
    local = moment.astimezone()
    assert wording.local_time(moment) == f"{local.day} {local:%b %Y}, {local:%H:%M}"
    assert wording.utc_time(moment) == "2026-12-09 06:05:00 UTC"
    assert wording.duration(45) == "45 s" and wording.duration(125) == "2 min 05 s"
    assert wording.duration(3780) == "1 h 03 min"
    assert wording.minutes_text(170) == "about 3 min" and wording.minutes_text(42) == "about 40 s"
    assert wording.percent(0.994) == "99%" and wording.percent(None) == "not scanned"
    assert wording.form_error("--ai '90' is above 100 %") == "AI '90' is above 100 %"
