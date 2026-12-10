"""Step 09: the revision loop (work items, strategies O and G, the guard pipeline, the chain records) and the
`papertrail revise` command.

Offline: every model answer comes from FakeLLM (tests/fake_llm.py). The run is built directly in the
archive: sources, evidence and a chosen idea as in tests/test_draft.py, a plan, and a small frozen v0 whose
lint findings are known: the Introduction has one sentence-level finding ("In recent years", scaffolding),
Related Work three section-level findings (uniform paragraph shape, paragraph lengths and sentence lengths),
the other sections none."""

from __future__ import annotations

import io
import re
import threading
import time
from typing import Any

import pytest

from papertrail import cli, config, llm
from papertrail.nodes import run_data
from papertrail.nodes.plan import PLAN_FILE
from papertrail.nodes.revision import GuardSettings, select_work_items
from papertrail.nodes.style_loop import (
    ChainConflict,
    ReviseArgumentError,
    RevisionOptions,
    chain_final_version,
    list_chains,
    read_loop_report,
    round_accepted,
    run_revision_chain,
)
from papertrail.revise_command import run_revise_command
from papertrail.schemas import (
    CallRecord,
    DraftVersion,
    LoopReport,
    PlanDraft,
    contract_context,
    new_draft_version,
    plan_from_draft,
    section_from_text,
)
from papertrail.store import CALLS_FILE, RunStore, read_jsonl
from papertrail.tools.style_lint import combine_reports, lint, lint_markdown
from tests.fake_llm import FakeLLM
from tests.test_draft import BRIEF, BUDGETS, chosen_store, make_gateway, plan_answer

ABSTRACT = (
    "Bitcoin direction forecasts are often evaluated with different models and data. We plan a "
    "feature-set ablation that compares public data sources under one protocol and reports directional "
    "accuracy against a random walk."
)
INTRO = (
    "In recent years, Bitcoin direction forecasting has drawn sustained interest from researchers. An "
    "LSTM on daily prices reached an accuracy of 54.3% on 1,000 test days [@S01]. We propose a "
    "feature-set ablation that compares public data sources under one protocol."
)
INTRO_FIXED = INTRO.replace("In recent years, Bitcoin", "Bitcoin")
RELATED = (
    "An LSTM on daily prices reached an accuracy of 54.3% on 1,000 test days [@S01]. Weekly horizons "
    "showed no gain over a random walk in the same study [@S01].\n\n"
    "Sentiment features from 2,500 tweets improved directional accuracy by 3.2 points [@S02]. These "
    "gains were measured against technical indicators used on their own [@S02].\n\n"
    "Most studies evaluate their models on a single chronological split [@S03]. Few of them report how "
    "stable the results are across several splits [@S03]."
)
RELATED_FIXED = RELATED.replace("[@S01].\n\nSentiment", "[@S01]. Sentiment", 1)
METHOD = (
    "We will train one model per feature set on daily data. Each model will use the same walk-forward "
    "protocol, and hyperparameters will be tuned inside each training window only."
)
EXPERIMENTS = (
    "We plan to compare directional accuracy across feature sets against a random walk baseline. The "
    "hypothesis is supported if sentiment adds no gain beyond technical indicators."
)
CONCLUSION = (
    "This plan isolates the contribution of each public data source. It will show whether sentiment and "
    "on-chain data add directional signal."
)
V0_TEXTS = {
    "abstract": ABSTRACT,
    "introduction": INTRO,
    "related_work": RELATED,
    "methodology": METHOD,
    "experiments": EXPERIMENTS,
    "conclusion": CONCLUSION,
}


# =========================================================================== the run
def revisable_store() -> RunStore:
    """A run with a plan and a frozen v0 (module docstring)."""
    store = chosen_store()
    evidence = run_data.run_evidence(store)
    plan = plan_from_draft(
        PlanDraft.model_validate(plan_answer()), brief=BRIEF, evidence=evidence, word_budgets=BUDGETS
    )
    store.write_json(PLAN_FILE, plan, context=contract_context(brief=BRIEF, evidence=evidence))
    v0 = new_draft_version(
        version_id="v0",
        parent_id=None,
        round=0,
        strategy="draft",
        sections=[section_from_text(name, text) for name, text in V0_TEXTS.items()],
        accepted=True,
    )
    store.write_version(v0)
    return store


def prompt_text(request: llm.BackendRequest) -> str:
    return request.messages[0][1]


def paragraph_of(request: llm.BackendRequest) -> str:
    return re.search(r'Paragraph:\n"""(.*?)"""', prompt_text(request), flags=re.S).group(1)  # type: ignore[union-attr]


def section_name_of(request: llm.BackendRequest) -> str:
    return re.search(r"^Section: (.+)$", prompt_text(request), flags=re.M).group(1)  # type: ignore[union-attr]


def generic_text_of(request: llm.BackendRequest) -> str:
    return prompt_text(request).split("Return only the rewritten section.\n\n", 1)[1]


def pairs_of(request: llm.BackendRequest) -> list[tuple[str, str, str]]:
    """(pair id, before, after) of a revision_audit request."""
    return re.findall(
        r'^Pair (\S+) \(.*?\)\nBefore:\n"""(.*?)"""\nAfter:\n"""(.*?)"""',
        prompt_text(request),
        flags=re.S | re.M,
    )


def auditor(fail: dict[str, str] | None = None, *, skip: tuple[str, ...] = ()):
    """Pass every pair, except: a pair whose 'after' text contains a key of ``fail`` gets that check false
    (``meaning_preserved``, ``citation_attachment_ok`` or ``fluency_ok``); pair ids in ``skip`` get no
    answer."""
    fail = fail or {}

    def answer(request: llm.BackendRequest) -> dict[str, Any]:
        pairs = []
        for pair_id, _before, after in pairs_of(request):
            if pair_id in skip:
                continue
            checks = {"meaning_preserved": True, "citation_attachment_ok": True, "fluency_ok": True}
            issues = []
            for marker, check in fail.items():
                if marker in after:
                    checks[check] = False
                    issues.append(f"{check} broken for the test")
            pairs.append({"pair_id": f"Pair {pair_id}", **checks, "issues": issues})
        return {"pairs": pairs}

    return answer


def answers(
    *,
    block: Any = INTRO_FIXED,
    section: Any = RELATED_FIXED,
    generic: Any = None,
    audit: Any = None,
) -> FakeLLM:
    outputs: dict[str, Any] = {
        "revise_targeted_block": block,
        "revise_targeted_section": section,
        "revise_generic": generic if generic is not None else generic_text_of,
        "revision_audit": audit if audit is not None else auditor(),
    }
    return FakeLLM(outputs)


def prompts_sent(fake: FakeLLM) -> list[str]:
    return [request.prompt_id for request in fake.requests]


def failures(stage: str = "style_loop") -> list[dict[str, Any]]:
    return [f for f in read_jsonl(config.failures_file(), missing_ok=True) if f["stage"] == stage]


def chain_file(store: RunStore, chain: str, *parts: str):
    return store.path("chains", chain, *parts)


# =========================================================================== work items
def test_work_items_paragraph_items_for_sentence_findings_and_one_section_item_per_flagged_section():
    store = revisable_store()
    v0 = run_data.read_v0(store)
    reports = {section.name: lint(section.text) for section in v0.sections}
    items = select_work_items(v0, reports, "O")
    assert [(item.target, item.kind) for item in items] == [
        ("introduction-p1", "paragraph"),
        ("section:related_work", "section"),
    ]
    intro, related = items
    assert [f.rule for f in intro.findings] == ["scaffold_phrase"] and intro.block_index == 0
    assert {f.rule for f in related.findings} == {
        "uniform_paragraph_shape",
        "paragraph_length_uniform",
        "sentence_length_uniform",
    }
    # strategy G: one section item per section, findings or not
    assert [item.target for item in select_work_items(v0, reports, "G")] == [
        f"section:{name}" for name in V0_TEXTS
    ]


def test_a_section_item_covers_its_paragraphs_so_items_never_overlap():
    store = revisable_store()
    v0 = run_data.read_v0(store)
    text = RELATED.replace("Most studies", "In recent years, most studies")
    sections = [section_from_text(s.name, text if s.name == "related_work" else s.text) for s in v0.sections]
    version = new_draft_version(
        version_id="x", parent_id=None, round=0, strategy="draft", sections=sections, accepted=True
    )
    reports = {section.name: lint(section.text) for section in version.sections}
    items = [item for item in select_work_items(version, reports, "O") if item.section == "related_work"]
    assert [item.target for item in items] == ["section:related_work"]
    assert [(f.rule, f.paragraph, f.sentence) for f in items[0].sentence_findings] == [
        ("scaffold_phrase", 2, 0)
    ]


def test_findings_with_weight_zero_are_ignored_when_choosing_work_items():
    store = revisable_store()
    v0 = run_data.read_v0(store)
    cfg = {"weights": {"scaffolding": 0.0}}
    reports = {section.name: lint(section.text, cfg) for section in v0.sections}
    assert [item.target for item in select_work_items(v0, reports, "O")] == ["section:related_work"]


# =========================================================================== strategy O
def test_an_accepted_round_writes_the_chain_layout_and_the_loop_report():
    store = revisable_store()
    fake = answers()
    result = run_revision_chain(store, make_gateway(fake), "O", 1)
    sent = prompts_sent(fake)  # the two writer calls run at the same time, in any order
    assert sorted(sent[:2]) == ["revise_targeted_block", "revise_targeted_section"]
    assert sent[2:] == ["revision_audit"]
    assert not result.reused and result.new_rounds == [1]

    report = read_loop_report(store, "O")
    assert report.strategy == "O" and report.chain == "O" and report.status == "done"
    assert report.stop_reason == "max_rounds" and report.final_version_id == "O-v1"
    (record,) = report.rounds
    assert record.outcome == "accepted" and record.parent_id == "v0" and record.version_id == "O-v1"
    assert (record.candidates, record.accepted, record.rejected) == (2, 2, 0)
    assert [item["target"] for item in record.work_items] == ["introduction-p1", "section:related_work"]
    assert record.score_before.weighted_total == 6.0 and record.score_after.weighted_total == 2.0
    assert record.relative_drop > 0.5 and record.cost_usd > 0 and record.model_calls == 3
    assert record.score_before.by_category["symmetry"] == 5.0

    version = store.read_version("O-v1", folder="chains/O/versions")
    assert version.parent_id == "v0" and version.round == 1 and version.strategy == "O" and version.accepted
    assert version.section("introduction").blocks[0].text == INTRO_FIXED
    assert [b.id for b in version.section("related_work").blocks] == ["related_work-p1", "related_work-p2"]
    decisions = {d.target: d for d in version.block_decisions}
    assert set(decisions) == {"introduction-p1", "section:related_work"}
    assert decisions["introduction-p1"].accepted and decisions["introduction-p1"].style_before == 1.0
    assert decisions["introduction-p1"].style_after == 0.0
    assert decisions["section:related_work"].guard["audit"]["verdict"] == "pass"

    # D of the version is what `papertrail lint --file` computes from its Markdown
    total = combine_reports(r for _, r in lint_markdown(version.markdown))
    assert round(record.score_after.density, 2) == total.density
    for relpath in (
        "versions/O-v1.md",
        "audit/revision_r1.json",
        "scores/style_v0.json",
        "scores/style_O-v1.json",
        "loop_report.json",
    ):
        assert chain_file(store, "O", relpath).is_file(), relpath
    assert not chain_file(store, "O", "rejected").exists()
    audit = store.read_json("chains/O/audit/revision_r1.json")
    assert [p["target"] for p in audit["pairs"]] == ["introduction-p1", "section:related_work"]
    assert store.read_manifest().stage_status["style_loop/O"].status == "done"
    calls = store.read_jsonl(CALLS_FILE, CallRecord)
    assert {c.node for c in calls} == {"style_loop/O"}
    assert chain_final_version(store, "O").version_id == "O-v1" and list_chains(store) == ["O"]
    assert run_data.read_v0(store).section("introduction").blocks[0].text == INTRO  # v0 untouched


def test_the_prompts_list_numbers_citation_markers_protected_terms_and_measurements():
    store = revisable_store()
    fake = answers()
    run_revision_chain(store, make_gateway(fake), "O", 1)
    by_prompt = {request.prompt_id: prompt_text(request) for request in fake.requests}
    block = by_prompt["revise_targeted_block"]
    assert '1 | scaffolding/scaffold_phrase | "In recent years" | State the specific fact' in block
    assert "attached to the same statement: 54.3%, 1,000" in block
    assert '[@S01] on the sentence beginning "An LSTM on daily prices reached an ..."' in block
    assert "Keep these terms unchanged: LSTM, feature-set ablation" in block
    section = by_prompt["revise_targeted_section"]
    assert "Section: Related Work" in section
    cv = "symmetry/sentence_length_uniform: sentence-length CV=0.11 (the linter flags values below 0.30)"
    assert cv in section
    assert "sentence lengths in words, in order: 14, 13, 11, 11, 10, 12" in section
    assert "sentences per paragraph: 2, 2, 2" in section
    assert "54.3%, 1,000, 2,500, 3.2; [@S01] on the sentence" in section
    assert "LSTM, directional accuracy" in section
    heading = (
        "Sentence-level problems to fix at the same time (sentence | problem | flagged text | what to do):"
    )
    assert f"{heading}\nnone" in section


def test_a_candidate_that_changes_a_number_is_rejected_and_the_original_is_kept():
    store = revisable_store()
    fake = answers(block=INTRO_FIXED.replace("54.3%", "55.3%"))
    run_revision_chain(store, make_gateway(fake), "O", 1)
    record = read_loop_report(store, "O").rounds[0]
    assert (record.accepted, record.rejected) == (1, 1)
    # the guard sees the changed number, the citation check a number its source does not have
    assert record.rejection_reasons == {"citation_check": 1, "guard:numbers": 1}
    version = store.read_version("O-v1", folder="chains/O/versions")
    assert version.section("introduction").blocks[0].text == INTRO  # the original paragraph stays
    decision = next(d for d in version.block_decisions if d.target == "introduction-p1")
    assert not decision.accepted and decision.reasons[0].startswith("guard:numbers: numbers changed")
    assert decision.guard["audit"] is None  # rejected before the audit: only one pair was audited
    assert len(pairs_of(fake.requests[-1])) == 1
    rejected = store.read_json("chains/O/rejected/r1-introduction-p1.json")
    assert rejected["original"] == INTRO and "55.3%" in rejected["candidate"]
    assert rejected["reason_codes"] == ["guard:numbers", "citation_check"]
    (logged,) = failures()
    assert logged["type"] == "revision_rejected_hard" and logged["detected_by"] == "guard"
    assert logged["evidence_path"].endswith("chains/O/rejected/r1-introduction-p1.json")
    assert "guard:numbers" in logged["summary"] and "55.3%" in logged["summary"]


def test_a_candidate_that_drops_a_citation_is_rejected():
    store = revisable_store()
    fake = answers(block=INTRO_FIXED.replace(" [@S01]", ""))
    run_revision_chain(store, make_gateway(fake), "O", 1)
    record = read_loop_report(store, "O").rounds[0]
    assert record.rejection_reasons == {"guard:citations": 1}
    decision = next(d for d in record.decisions if d.target == "introduction-p1")
    assert "missing ['S01']" in decision.reasons[0]


def test_a_misplaced_citation_marker_is_rejected_by_the_citation_check():
    store = revisable_store()
    moved = RELATED_FIXED.replace("on their own [@S02].", "on their own, as reported [@S02] in that work.")
    fake = answers(section=moved)
    run_revision_chain(store, make_gateway(fake), "O", 1)
    record = read_loop_report(store, "O").rounds[0]
    assert record.rejection_reasons == {"citation_check": 1}
    decision = next(d for d in record.decisions if d.target == "section:related_work")
    assert "marker_placement" in decision.reasons[0]


def test_the_revision_audit_rejects_a_meaning_change():
    store = revisable_store()
    changed = INTRO_FIXED.replace("has drawn sustained interest", "has drawn little interest")
    fake = answers(block=changed, audit=auditor({"little interest": "meaning_preserved"}))
    run_revision_chain(store, make_gateway(fake), "O", 1)
    record = read_loop_report(store, "O").rounds[0]
    assert record.rejection_reasons == {"audit:meaning": 1} and record.accepted == 1
    decision = next(d for d in record.decisions if d.target == "introduction-p1")
    assert not decision.accepted and decision.guard["audit"]["checks"]["meaning_preserved"] is False
    (logged,) = failures()
    assert logged["type"] == "revision_rejected_audit" and logged["detected_by"] == "audit"
    audit = store.read_json("chains/O/audit/revision_r1.json")
    assert [p["outcome"] for p in audit["pairs"]] == ["fail", "pass"]


def test_a_pair_without_an_answer_is_re_asked_once_and_then_rejected():
    store = revisable_store()
    fake = answers(audit=auditor(skip=("2",)))
    run_revision_chain(store, make_gateway(fake), "O", 1)
    assert prompts_sent(fake).count("revision_audit") == 2  # one re-ask with check_retry
    assert "pairs without an answer: 2" in fake.requests[-1].messages[2][1]
    record = read_loop_report(store, "O").rounds[0]
    assert record.rejection_reasons == {"audit:missing": 1}
    assert next(d for d in record.decisions if d.target == "section:related_work").accepted is False


def test_an_edit_that_does_not_lower_the_score_is_rejected_as_no_gain():
    store = revisable_store()
    swapped = INTRO.replace("In recent years, Bitcoin", "In the realm of forecasting, Bitcoin")
    fake = answers(block=swapped)
    run_revision_chain(store, make_gateway(fake), "O", 1)
    record = read_loop_report(store, "O").rounds[0]
    assert record.rejection_reasons == {"no_gain": 1}
    decision = next(d for d in record.decisions if d.target == "introduction-p1")
    assert decision.style_before == 1.0 and decision.style_after >= 1.0
    assert failures()[0]["type"] == "no_gain"


def test_a_paragraph_item_must_keep_the_sentences_the_linter_did_not_flag():
    store = revisable_store()
    rewritten = (
        "Bitcoin direction forecasting has drawn sustained interest from researchers. On 1,000 test days, an "
        "LSTM trained on daily prices was right 54.3% of the time [@S01]. Our feature-set ablation compares "
        "public data sources under one protocol."
    )
    fake = answers(block=rewritten)
    run_revision_chain(store, make_gateway(fake), "O", 1)
    record = read_loop_report(store, "O").rounds[0]
    assert "unflagged_changed" in record.rejection_reasons
    decision = next(d for d in record.decisions if d.target == "introduction-p1")
    assert decision.guard["unflagged_kept"] == {"kept": 0, "total": 2, "minimum_share": 0.5}


def test_a_paragraph_item_that_comes_back_as_two_paragraphs_is_rejected_for_its_format():
    store = revisable_store()
    fake = answers(block=INTRO_FIXED.replace(" An LSTM", "\n\nAn LSTM"))
    run_revision_chain(store, make_gateway(fake), "O", 1)
    record = read_loop_report(store, "O").rounds[0]
    assert record.rejection_reasons == {"format": 1}


def test_all_candidates_rejected_stops_with_no_accepted_changes_and_writes_no_version():
    store = revisable_store()
    fake = answers(
        block=INTRO_FIXED.replace("54.3%", "55.3%"), section=RELATED_FIXED.replace(" [@S03]", "", 1)
    )
    result = run_revision_chain(store, make_gateway(fake), "O", 2)
    report = read_loop_report(store, "O")
    assert report.stop_reason == "no_accepted_changes" and report.final_version_id == "v0"
    assert len(report.rounds) == 1 and report.rounds[0].version_id is None
    assert report.rounds[0].rejection_reasons == {
        "citation_check": 1,
        "guard:citations": 1,
        "guard:numbers": 1,
    }
    assert not chain_file(store, "O", "versions").exists()
    assert result.final_version.version_id == "v0" and chain_final_version(store, "O").version_id == "v0"
    assert "revision_audit" not in prompts_sent(fake)  # nothing passed the deterministic checks
    assert store.read_json("chains/O/audit/revision_r1.json")["skipped"].startswith("no candidate passed")


def test_every_rejected_candidate_is_archived_with_original_candidate_and_reasons():
    store = revisable_store()
    fake = answers(block=INTRO_FIXED.replace(" [@S01]", ""), section=RELATED_FIXED.replace("2,500", "2,600"))
    run_revision_chain(store, make_gateway(fake), "O", 1)
    record = read_loop_report(store, "O").rounds[0]
    assert record.rejected == 2 and len(record.rejected_files) == 2
    for relpath in record.rejected_files:
        archived = store.read_json(relpath)
        assert (
            archived["original"]
            and archived["candidate"]
            and archived["reasons"]
            and archived["reason_codes"]
        )
        assert archived["original"] != archived["candidate"]
    logged = failures()
    assert len(logged) == 2 and {f["evidence_path"].split("/")[-1] for f in logged} == {
        "r1-introduction-p1.json",
        "r1-section-related_work.json",
    }


def test_a_drop_below_the_minimum_gain_is_a_plateau_and_the_version_is_kept_as_not_accepted():
    store = revisable_store()

    def generic(request: llm.BackendRequest) -> str:
        text = generic_text_of(request)  # unchanged sections are rejected as "unchanged"
        return text.replace("drawn sustained interest", "drawn lasting interest")

    fake = answers(generic=generic)
    result = run_revision_chain(store, make_gateway(fake), "G", 2)
    report = read_loop_report(store, "G")
    assert report.stop_reason == "plateau" and report.final_version_id == "v0"
    (record,) = report.rounds
    assert record.outcome == "plateau" and record.version_id == "G-v1" and record.version_accepted is False
    assert record.accepted == 1 and record.rejection_reasons == {"unchanged": 5}
    assert record.score_after.density == record.score_before.density  # the same findings in the same words
    version = store.read_version("G-v1", folder="chains/G/versions")
    assert not version.accepted and version.strategy == "G"
    assert result.final_version.version_id == "v0"
    plateau = [f for f in failures() if "plateau" in f["summary"]]
    assert len(plateau) == 1 and plateau[0]["type"] == "no_gain" and plateau[0]["detected_by"] == "runtime"
    logged = len(failures())
    # Regression (DEVLOG step 09): a second chain that replays this one from the cache is the same case and
    # adds no line (the first summary named the chain's version id, so the replay was logged twice).
    copy = run_revision_chain(store, make_gateway(fake), "G", 2, chain="G-copy")
    assert copy.report.stop_reason == "plateau" and copy.report.rounds[0].version_id == "G-copy-v1"
    assert len(failures()) == logged


@pytest.mark.parametrize(
    ("before", "after", "accepted"),
    [(10.0, 9.7, True), (10.0, 9.71, False), (10.0, 10.0, False), (10.0, 10.5, False), (10.0, 2.0, True)],
)
def test_a_version_is_accepted_only_with_a_drop_of_at_least_three_percent(before, after, accepted):
    assert round_accepted(before, after, 0.03) is accepted


def test_the_chain_stops_when_the_target_density_is_reached():
    store = revisable_store()
    fake = answers()
    options = RevisionOptions(lint_config={"target_density": 10.0})
    result = run_revision_chain(store, make_gateway(fake), "O", 2, options=options)
    report = result.report
    assert report.stop_reason == "target_reached" and len(report.rounds) == 1
    assert report.final.density <= 10.0 and report.target_density == 10.0
    # a target the starting version already meets: no round at all
    store2 = revisable_store()
    fake2 = answers()
    early = run_revision_chain(
        store2, make_gateway(fake2), "O", 2, options=RevisionOptions(lint_config={"target_density": 50.0})
    )
    assert early.report.stop_reason == "target_reached" and early.report.rounds == []
    assert early.report.final_version_id == "v0" and fake2.calls == 0


def test_two_rounds_continue_from_the_accepted_version():
    store = revisable_store()
    fake = answers()
    result = run_revision_chain(store, make_gateway(fake), "O", 2)
    report = result.report
    assert [r.outcome for r in report.rounds] == ["accepted", "no_accepted_changes"]
    assert report.rounds[1].parent_id == "O-v1"
    assert report.rounds[1].rejection_reasons == {"no_gain": 1, "unchanged": 1}
    assert report.stop_reason == "no_accepted_changes" and report.final_version_id == "O-v1"
    assert [item["target"] for item in report.rounds[1].work_items] == ["section:related_work"]


def test_an_edit_rejected_once_stays_rejected_and_is_not_audited_again():
    """Regression (trial run 1 on DEV-01): round 2 asked for the unchanged Introduction again, the cache gave
    the same candidate, and the audit passed the very pair it had failed in round 1."""
    store = revisable_store()
    calls = {"audit": 0}

    def fickle_auditor(request: llm.BackendRequest) -> dict[str, Any]:
        calls["audit"] += 1
        failing = (
            {"Bitcoin direction forecasting has drawn": "meaning_preserved"} if calls["audit"] == 1 else {}
        )
        return auditor(failing)(request)

    fake = answers(audit=fickle_auditor)
    report = run_revision_chain(store, make_gateway(fake), "O", 2).report
    first, second = report.rounds
    assert first.rejection_reasons == {"audit:meaning": 1} and first.accepted == 1
    assert second.parent_id == "O-v1" and second.outcome == "no_accepted_changes"
    assert second.rejection_reasons == {"no_gain": 1, "previously_rejected": 1, "unchanged": 1}
    decision = next(d for d in second.decisions if d.target == "introduction-p1")
    assert decision.reasons[0].startswith("previously_rejected: round 1 rejected exactly this edit")
    assert prompts_sent(fake).count("revision_audit") == 1  # round 2 audited nothing
    assert store.read_json("chains/O/rejected/r2-introduction-p1.json")["reason_codes"] == [
        "previously_rejected"
    ]
    intro_failures = [f for f in failures() if "introduction-p1" in f["summary"]]
    assert len(intro_failures) == 1 and "round 1" in intro_failures[0]["summary"]  # logged once


# =========================================================================== strategy G
def test_strategy_g_rewrites_every_section_with_the_naive_prompt_and_skips_no_gain():
    store = revisable_store()

    def generic(request: llm.BackendRequest) -> str:
        text = generic_text_of(request)
        if text.startswith("In recent years"):
            return INTRO_FIXED
        return text.replace(
            "Bitcoin direction forecasts are often", "Bitcoin direction forecasts are usually"
        )

    fake = answers(generic=generic)
    run_revision_chain(store, make_gateway(fake), "G", 1)
    writer = [r for r in fake.requests if r.prompt_id == "revise_generic"]
    assert len(writer) == 6
    sent = [generic_text_of(r) for r in writer]
    assert sorted(sent) == sorted(V0_TEXTS.values())  # only the section text, no findings
    assert all("linter" not in prompt_text(r) for r in writer)
    record = read_loop_report(store, "G").rounds[0]
    decisions = {d.target: d for d in record.decisions}
    abstract = decisions["section:abstract"]
    assert abstract.accepted and abstract.style_before == abstract.style_after == 0.0  # no no_gain rule for G
    assert decisions["section:introduction"].accepted


def test_at_most_three_writer_calls_are_in_flight():
    store = revisable_store()
    lock = threading.Lock()
    state = {"now": 0, "most": 0}

    def generic(request: llm.BackendRequest) -> str:
        with lock:
            state["now"] += 1
            state["most"] = max(state["most"], state["now"])
        time.sleep(0.05)
        with lock:
            state["now"] -= 1
        return generic_text_of(request) + " "

    run_revision_chain(store, make_gateway(answers(generic=generic)), "G", 1)
    assert state["most"] == 3


# =========================================================================== running a chain again
def test_a_second_run_reuses_the_archive_extends_after_max_rounds_and_refuses_other_inputs():
    store = revisable_store()
    fake = answers()
    first = run_revision_chain(store, make_gateway(fake), "O", 1)
    assert first.report.stop_reason == "max_rounds"
    calls = fake.calls

    again = run_revision_chain(store, make_gateway(fake), "O", 1)
    assert again.reused and fake.calls == calls and again.report == read_loop_report(store, "O")

    longer = run_revision_chain(store, make_gateway(fake), "O", 2)
    assert not longer.reused and longer.new_rounds == [2]
    assert prompts_sent(fake)[calls:] == ["revise_targeted_section"]  # round 1 is not repeated
    assert [r.round for r in longer.report.rounds] == [1, 2] and longer.report.max_rounds == 2

    with pytest.raises(ChainConflict, match="other inputs"):
        run_revision_chain(store, make_gateway(fake), "O", 2, options=RevisionOptions(min_gain=0.05))
    other = run_revision_chain(
        store, make_gateway(fake), "O", 1, chain="O-strict", options=RevisionOptions(min_gain=0.05)
    )
    assert other.report.chain == "O-strict" and other.report.rounds[0].version_id == "O-strict-v1"
    assert list_chains(store) == ["O", "O-strict"]
    # the second chain replayed the same requests from the cache
    assert all(
        c.cache_hit for c in store.read_jsonl(CALLS_FILE, CallRecord) if c.node == "style_loop/O-strict"
    )


def test_a_failed_call_marks_the_chain_failed_and_running_again_resumes():
    store = revisable_store()
    fake = answers()
    fake.reply_on_call(3, "").reply_on_call(4, "")  # the audit call and its schema re-ask return nothing
    with pytest.raises(llm.LLMSchemaError):
        run_revision_chain(store, make_gateway(fake), "O", 1)
    report = read_loop_report(store, "O")
    assert report.status == "failed" and report.rounds == [] and "LLMSchemaError" in report.error
    assert store.read_manifest().stage_status["style_loop/O"].status == "failed"
    good = answers()
    result = run_revision_chain(store, make_gateway(good), "O", 1)
    assert result.report.status == "done" and result.report.final_version_id == "O-v1"
    assert prompts_sent(good) == ["revision_audit"]  # the writer calls came from the cache


def toggling_generic(request: llm.BackendRequest) -> str:
    """G answer that swaps one word back and forth: accepted at the block level, D unchanged."""
    text = generic_text_of(request)
    if "drawn sustained interest" in text:
        return text.replace("drawn sustained interest", "drawn lasting interest")
    return text.replace("drawn lasting interest", "drawn sustained interest")


def test_a_chain_stopped_between_its_report_and_its_stage_record_is_finished_without_any_call():
    store = revisable_store()
    fake = answers()
    run_revision_chain(store, make_gateway(fake), "O", 1)
    calls = fake.calls
    stage = store.read_manifest().stage_status["style_loop/O"]
    store.stage_started("style_loop/O", input_hash=stage.input_hash)  # as if the process stopped right here
    result = run_revision_chain(store, make_gateway(fake), "O", 1)
    assert fake.calls == calls and result.report.stop_reason == "max_rounds" and not result.new_rounds
    assert store.read_manifest().stage_status["style_loop/O"].status == "done"


def test_resuming_with_a_lower_round_limit_keeps_the_archived_rounds():
    store = revisable_store()
    fake = answers(generic=toggling_generic)
    options = RevisionOptions(min_gain=0.0)  # D stays the same, so every round is accepted
    first = run_revision_chain(store, make_gateway(fake), "G", 2, options=options)
    assert [r.outcome for r in first.report.rounds] == ["accepted", "accepted"]
    assert first.report.stop_reason == "max_rounds" and first.report.final_version_id == "G-v2"
    # as if the process had failed after round 2 was archived
    data = store.read_json("chains/G/loop_report.json")
    store.write_json(
        "chains/G/loop_report.json", {**data, "status": "failed", "stop_reason": None}, schema=LoopReport
    )
    store.stage_failed("style_loop/G", error="simulated", input_hash=data["input_hash"])
    calls = fake.calls
    again = run_revision_chain(store, make_gateway(fake), "G", 1, options=options)
    assert fake.calls == calls and again.new_rounds == []
    assert again.report.status == "done" and again.report.max_rounds == 2 and len(again.report.rounds) == 2
    assert again.final_version.version_id == "G-v2"


def test_unusable_arguments_are_refused():
    store = revisable_store()
    gateway = make_gateway(answers())
    with pytest.raises(ReviseArgumentError, match="unknown revision strategy 'S3'"):
        run_revision_chain(store, gateway, "S3", 1)  # P2, not implemented (H exists since step 09B)
    with pytest.raises(ReviseArgumentError, match="rounds"):
        run_revision_chain(store, gateway, "O", 6)
    with pytest.raises(ReviseArgumentError, match="chain name"):
        run_revision_chain(store, gateway, "O", 1, chain="../x")
    with pytest.raises(ReviseArgumentError, match="chain name"):
        run_revision_chain(store, gateway, "O", 1, chain="v0")


def test_the_loop_report_contract_is_checked():
    store = revisable_store()
    run_revision_chain(store, make_gateway(answers()), "O", 1)
    data = store.read_json("chains/O/loop_report.json")
    assert {"strategy", "rounds", "stop_reason", "final_version_id"} <= set(data)
    broken = {**data, "final_version_id": "v0", "final": data["start"]}
    with pytest.raises(ValueError, match="last accepted version"):
        LoopReport.model_validate(broken)
    with pytest.raises(ValueError, match="stop_reason"):
        LoopReport.model_validate({**data, "stop_reason": None})


def test_guard_settings_reach_the_quality_guard():
    store = revisable_store()
    fake = answers()
    options = RevisionOptions(guard=GuardSettings(length_ratio=(0.95, 1.05)))
    run_revision_chain(store, make_gateway(fake), "O", 1, options=options)
    record = read_loop_report(store, "O").rounds[0]
    assert record.rejection_reasons == {"guard:length": 1}  # INTRO_FIXED is 3 words shorter (ratio 0.92)


# =========================================================================== the command
def test_revise_command_prints_every_round_and_the_stop_reason():
    store = revisable_store()
    out, err = io.StringIO(), io.StringIO()
    code = run_revise_command(
        store.run_id, strategy="O", rounds=2, out=out, err=err, gateway=make_gateway(answers())
    )
    text = out.getvalue()
    assert code == 0, err.getvalue()
    assert (
        "revision chain O, strategy O (targeted edits of the linter's findings), at most 2 round(s)" in text
    )
    assert "Start (v0): density 27.52 per 1,000 words (6 weighted issue(s) in 218 words)" in text
    assert "by category: scaffolding 1, hedge_stack 0, triad 0, promo 0, symmetry 5" in text
    assert "Round 1 (from v0, D 27.52): 2 work item(s) (1 paragraph, 1 section)" in text
    assert "Candidates 2: accepted 2, rejected 0" in text
    assert "O-v1: D 27.52 -> 9.30 (-66.2%); accepted" in text
    assert "Candidates 1: accepted 0, rejected 1 (reasons: no_gain 1, unchanged 1)" in text
    assert "Stop: no_accepted_changes - no candidate of round 2 passed" in text
    assert "Final version: O-v1" in text and "chains" in text
    assert "Cost of this command: $" in text
    again = io.StringIO()
    assert (
        run_revise_command(store.run_id, strategy="O", rounds=2, out=again, gateway=make_gateway(answers()))
        == 0
    )
    assert "already run with the same inputs" in again.getvalue()
    assert store.read_manifest().status == "interrupted"


def test_revise_command_exit_codes_for_unusable_input():
    err = io.StringIO()
    assert run_revise_command("20261204-010203-nope-ab12", strategy="O", out=io.StringIO(), err=err) == 2
    assert "not found" in err.getvalue()
    store = chosen_store()  # no v0
    err = io.StringIO()
    assert run_revise_command(store.run_id, strategy="O", out=io.StringIO(), err=err) == 2
    assert "no frozen v0" in err.getvalue()
    store = revisable_store()
    run_revise_command(
        store.run_id, strategy="O", rounds=1, out=io.StringIO(), gateway=make_gateway(answers())
    )
    err = io.StringIO()
    code = run_revise_command(
        store.run_id,
        strategy="O",
        rounds=1,
        out=io.StringIO(),
        err=err,
        gateway=make_gateway(answers()),
        options=RevisionOptions(min_gain=0.1),
    )
    assert code == 2 and "--chain" in err.getvalue()


def test_cli_registers_revise_with_its_options():
    parser = cli.build_parser()
    args = parser.parse_args(
        ["revise", "--run-id", "x", "--strategy", "G", "--rounds", "2", "--chain", "G-2"]
    )
    assert (args.strategy, args.rounds, args.chain) == ("G", 2, "G-2")
    assert parser.parse_args(["revise", "--run-id", "x", "--strategy", "H"]).strategy == "H"  # step 09B
    with pytest.raises(SystemExit):
        parser.parse_args(["revise", "--run-id", "x", "--strategy", "S3"])
    assert "revise" not in cli.PLANNED_COMMANDS


def test_a_version_of_a_chain_is_write_once():
    store = revisable_store()
    run_revision_chain(store, make_gateway(answers()), "O", 1)
    version = store.read_version("O-v1", folder="chains/O/versions")
    with pytest.raises(Exception, match="immutable"):
        store.write_version(version, folder="chains/O/versions")
    assert isinstance(chain_final_version(store, "O"), DraftVersion)


# =========================================================================== regression: audit ids (D-105)
def heading_auditor(fail: dict[str, str] | None = None, *, rename: dict[str, str] | None = None):
    """Like :func:`auditor`, but the pair id comes back as the whole heading the pair was shown under, the way
    the real judge answered in run 20261207-162649-dev-02-8aad ("Pair 1 (Introduction, paragraph 2)").
    ``rename`` replaces the id of single pairs."""
    fail, rename = fail or {}, rename or {}

    def answer(request: llm.BackendRequest) -> dict[str, Any]:
        headings = re.findall(r"^(Pair (\S+) \(.*?\))$", prompt_text(request), flags=re.M)
        pairs = []
        for (heading, pair_id), (_id, _before, after) in zip(headings, pairs_of(request), strict=True):
            checks = {"meaning_preserved": True, "citation_attachment_ok": True, "fluency_ok": True}
            issues = []
            for marker, check in fail.items():
                if marker in after:
                    checks[check] = False
                    issues.append(f"{check} broken for the test")
            pairs.append({"pair_id": rename.get(pair_id, heading), **checks, "issues": issues})
        return {"pairs": pairs}

    return answer


def test_a_verdict_whose_pair_id_is_the_whole_heading_is_used_not_discarded():
    store = revisable_store()
    fake = answers(audit=heading_auditor({"[@S01]. Sentiment": "meaning_preserved"}))
    result = run_revision_chain(store, make_gateway(fake), "O", 1)
    record = result.report.rounds[0]
    # the passing verdict accepts introduction-p1; the failing one rejects related_work for what the audit
    # said (audit:meaning), not as audit:missing; and nothing is re-asked
    assert record.accepted == 1 and record.rejection_reasons == {"audit:meaning": 1}
    assert prompts_sent(fake).count("revision_audit") == 1
    log = store.read_json("chains/O/audit/revision_r1.json")
    assert [pair["outcome"] for pair in log["pairs"]] == ["pass", "fail"] and log["problems_left"] == []


@pytest.mark.parametrize(
    ("answered", "expected"),
    [
        ("Pair 1 (Introduction, paragraph 2)", "1"),
        ("Pair 12 (Related Work, whole section)", "12"),
        ("pair 3", "3"),
        ("#3", "3"),
        ("3.", "3"),
        (" 3 ", "3"),
        ("Item 4:", "4"),
        ("Introduction, paragraph 2", "Introduction, paragraph 2"),  # no number: matches nothing
        ("Pair one", "Pair one"),
        ("3rd pair", "3rd pair"),  # the number must end where it ends
        ("Pair 1a", "Pair 1a"),
    ],
)
def test_pair_ids_are_read_by_the_number_they_start_with(answered, expected):
    from papertrail.nodes.revision import normalize_pair_id

    assert normalize_pair_id(answered) == expected


@pytest.mark.parametrize("answered", ["Introduction, paragraph 1", "Pair 7 (Introduction, paragraph 1)"])
def test_an_id_that_names_no_asked_pair_still_leaves_the_pair_without_a_verdict(answered):
    """The fix reads more ids; it does not pass anything the audit did not answer. A heading without a number
    and a number that was not asked are still rejected as audit:missing, after one re-ask."""
    store = revisable_store()
    fake = answers(audit=heading_auditor(rename={"1": answered}))
    result = run_revision_chain(store, make_gateway(fake), "O", 1)
    record = result.report.rounds[0]
    assert record.rejection_reasons == {"audit:missing": 1} and record.accepted == 1
    assert prompts_sent(fake).count("revision_audit") == 2  # asked, and re-asked once
    (decision,) = [d for d in record.decisions if not d.accepted]
    assert decision.target == "introduction-p1"
