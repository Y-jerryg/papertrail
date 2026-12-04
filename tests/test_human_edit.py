"""Step 12: guarded hand edits of one paragraph (papertrail.nodes.human_edit).

Offline: the revision audit's answers come from FakeLLM (tests/fake_llm.py). The run is tests/test_revise.py's
run with a frozen v0 and, for the chain-version cases, chain O of tests/ui_archive.py."""

from __future__ import annotations

from typing import Any

import pytest

from papertrail import config, scans
from papertrail.nodes import human_edit, run_data
from papertrail.nodes.style_loop import list_chains
from papertrail.schemas import CallRecord
from papertrail.store import CALLS_FILE, RunStore, read_jsonl
from tests.fake_llm import FakeLLM
from tests.test_draft import make_gateway
from tests.test_revise import INTRO, auditor, revisable_store
from tests.ui_archive import build_archive

# v0's Introduction, paragraph 1, reworded without touching its numbers, citation, terms or claims.
REWORDED = INTRO.replace(
    "Bitcoin direction forecasting has drawn sustained interest from researchers.",
    "Bitcoin direction forecasting has attracted steady attention from researchers.",
)
NUMBER_CHANGED = INTRO.replace("54.3%", "55.3%")


def audit_answers(fail: dict[str, str] | None = None) -> FakeLLM:
    return FakeLLM({"revision_audit": auditor(fail)})


def submit(
    store: RunStore, text: str, *, gateway: Any = None, base: str = "v0", block: str = "introduction-p1"
):
    return human_edit.submit_human_edit(
        store, base_version_id=base, block_id=block, text=text, gateway=gateway
    )


def human_failures() -> list[dict[str, Any]]:
    return [f for f in read_jsonl(config.failures_file(), missing_ok=True) if f["stage"] == "human_edit"]


def test_an_edit_that_changes_a_number_is_rejected_by_the_guard_without_a_model():
    store = revisable_store()
    outcome = submit(store, NUMBER_CHANGED)  # no gateway: the guard alone refuses it
    assert outcome.status == "rejected" and not outcome.accepted and outcome.version is None
    assert "guard:numbers" in outcome.reason_codes
    assert any("numbers changed: missing ['54.3%'], added ['55.3%']" in r for r in outcome.reasons)
    assert outcome.attempt == 1 and outcome.audit_file is None
    record = store.read_json(outcome.rejected_file)
    assert record["original"] == INTRO and record["candidate"] == NUMBER_CHANGED
    assert record["base_version_id"] == "v0" and record["target"] == "introduction-p1"
    assert not store.exists("chains/human/versions")
    (attempt,) = human_edit.edit_attempts(store)
    assert attempt["outcome"] == "rejected" and attempt["version_id"] is None
    (failure,) = human_failures()
    assert failure["type"] == "revision_rejected_hard" and failure["detected_by"] == "guard"
    assert failure["summary"].startswith("Human edit of introduction-p1 rejected (guard:numbers")
    events = [e for e in store.read_events() if e.node == human_edit.STAGE]
    assert events[-1].type == "end" and "rejected" in events[-1].message
    assert run_data.read_v0(store).section("introduction").blocks[0].text == INTRO  # v0 untouched


def test_a_harmless_rewording_passes_the_guard_and_the_audit_and_becomes_human_v1():
    store = revisable_store()
    fake = audit_answers()
    outcome = submit(store, REWORDED, gateway=make_gateway(fake))
    assert outcome.status == "accepted" and outcome.version is not None
    version = outcome.version
    assert version.version_id == "human-v1" and version.parent_id == "v0" and version.strategy == "human_edit"
    assert version.accepted and version.round == 1
    (decision,) = version.block_decisions
    assert decision.target == "introduction-p1" and decision.accepted
    assert decision.guard["audit"]["verdict"] == "pass" and decision.guard["reason_codes"] == []
    stored = store.read_version("human-v1", folder="chains/human/versions")
    assert stored.section("introduction").blocks[0].text == REWORDED
    v0 = run_data.read_v0(store)
    others = [(s.name, b.id, b.text) for s in v0.sections for b in s.blocks if b.id != "introduction-p1"]
    assert others == [
        (s.name, b.id, b.text) for s in stored.sections for b in s.blocks if b.id != "introduction-p1"
    ]
    assert [r.prompt_id for r in fake.requests] == ["revision_audit"]
    pairs = store.read_json(outcome.audit_file)["pairs"]
    assert pairs[0]["before"] == INTRO and pairs[0]["after"] == REWORDED
    assert store.exists("chains/human/scores/style_human-v1.json")
    assert store.exists("chains/human/scores/style_v0.json")
    calls = store.read_jsonl(CALLS_FILE, CallRecord)
    assert {c.node for c in calls} == {"style_loop/human"}
    edits = human_edit.read_edits(store)
    assert edits["attempts"][0]["version_id"] == "human-v1"
    assert (
        edits["settings"]["guard"]["mode"] == "strict"
        and "not applied" in edits["settings"]["guard"]["no_gain"]
    )
    assert not human_failures()
    # the hand edits are not a revision chain of the pipeline, but their versions can be read and scanned
    assert list_chains(store) == []
    assert scans.read_version(store, "human-v1")[1] == "human"


def test_the_revision_audit_can_still_reject_an_edit_that_passed_the_guard():
    store = revisable_store()
    outcome = submit(
        store, REWORDED, gateway=make_gateway(audit_answers({"steady attention": "meaning_preserved"}))
    )
    assert outcome.status == "rejected" and outcome.reason_codes == ["audit:meaning"]
    (failure,) = human_failures()
    assert failure["type"] == "revision_rejected_audit" and failure["detected_by"] == "audit"
    assert store.exists(outcome.audit_file) and store.exists(outcome.rejected_file)


def test_without_a_model_an_edit_that_passes_the_guard_is_not_accepted_and_nothing_is_written():
    store = revisable_store()
    outcome = submit(store, REWORDED, gateway=None)
    assert outcome.status == "audit_unavailable" and not outcome.accepted
    assert "the revision audit could not run" in outcome.reasons[0]
    assert outcome.attempt is None and outcome.version is None
    assert not store.exists("chains/human")
    assert not human_failures()


def test_an_edit_rejected_once_is_rejected_again_without_a_second_audit():
    store = revisable_store()
    fake = audit_answers({"steady attention": "meaning_preserved"})
    gateway = make_gateway(fake)
    first = submit(store, REWORDED, gateway=gateway)
    assert first.reason_codes == ["audit:meaning"] and fake.calls == 1
    second = submit(store, REWORDED + " ", gateway=gateway)  # spacing aside, the same edit
    assert second.status == "rejected" and second.reason_codes == ["previously_rejected"]
    assert fake.calls == 1 and second.attempt == 2
    assert len(human_failures()) == 1  # the same case is logged once


def test_unchanged_and_empty_texts_are_not_checked_or_recorded():
    store = revisable_store()
    assert submit(store, "  " + INTRO + "\n").status == "unchanged"
    assert submit(store, "   ").status == "empty"
    assert not store.exists("chains/human")


def test_a_moved_citation_marker_is_rejected_by_the_citation_check():
    store = revisable_store()
    moved = INTRO.replace("on 1,000 test days [@S01].", "[@S01] on 1,000 test days.")
    outcome = submit(store, moved)
    assert outcome.status == "rejected" and "citation_check" in outcome.reason_codes


def test_unknown_versions_and_paragraphs_are_refused():
    store = revisable_store()
    with pytest.raises(human_edit.HumanEditError, match="no version 'O-v9'"):
        submit(store, REWORDED, base="O-v9")
    with pytest.raises(human_edit.HumanEditError, match="no paragraph introduction-p7"):
        submit(store, REWORDED, block="introduction-p7")
    with pytest.raises(human_edit.HumanEditError, match="not a paragraph id"):
        submit(store, REWORDED, block="intro")


def test_an_edit_of_a_chain_version_has_that_version_as_parent():
    store = build_archive(with_h=False, with_scan=False)
    base = store.read_version("O-v1", folder="chains/O/versions")
    text = base.section("conclusion").blocks[0].text
    edited = text.replace("This plan isolates", "This plan separates")
    outcome = submit(store, edited, gateway=make_gateway(audit_answers()), base="O-v1", block="conclusion-p1")
    assert outcome.status == "accepted" and outcome.version.parent_id == "O-v1"
    assert outcome.version.section("introduction").text == base.section("introduction").text
    assert human_edit.read_any_version(store, outcome.version.version_id).version_id == "human-v1"


def test_a_human_folder_made_by_revise_is_never_written_into():
    store = revisable_store()
    store.write_json("chains/human/loop_report.json", {"note": "a chain named human made by revise"})
    with pytest.raises(human_edit.HumanEditError, match="holds a revision chain"):
        submit(store, REWORDED)


def test_the_same_accepted_edit_submitted_again_points_to_the_saved_version():
    store = revisable_store()
    fake = audit_answers()
    first = submit(store, REWORDED, gateway=make_gateway(fake))
    again = submit(store, REWORDED + "  ", gateway=make_gateway(fake))  # spacing aside, the same edit
    assert first.status == "accepted" and again.status == "already_saved"
    assert again.version.version_id == "human-v1" and fake.calls == 1
    assert len(human_edit.edit_attempts(store)) == 1
