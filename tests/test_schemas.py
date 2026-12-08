"""Tests for papertrail.schemas: every model round-trips, and every contract rule is enforced."""

from __future__ import annotations

import inspect
from datetime import UTC, datetime, timedelta, timezone
from typing import Any, get_args

import pytest
from pydantic import BaseModel, ValidationError

from papertrail import config, llm
from papertrail import schemas as s
from papertrail.text import text_sha256
from tests import samples

ARCHIVE = samples.archive_samples()
DRAFTS = samples.draft_samples()


def _defined_models(base: type[BaseModel]) -> set[type[BaseModel]]:
    abstract = {s.ArchiveModel, s.FrozenArchiveModel, s.DraftModel}
    return {
        obj
        for obj in vars(s).values()
        if inspect.isclass(obj)
        and issubclass(obj, base)
        and obj not in abstract
        and obj.__module__ == s.__name__
    }


# =========================================================================== round trips
def test_every_model_has_a_round_trip_sample():
    assert {type(m) for m in ARCHIVE} == _defined_models(s.ArchiveModel)
    assert {type(m) for m in DRAFTS} == _defined_models(s.DraftModel)


@pytest.mark.parametrize("model", ARCHIVE + DRAFTS, ids=lambda m: type(m).__name__)
def test_every_model_round_trips_through_json(model):
    again = type(model).model_validate_json(model.model_dump_json())
    assert again == model
    assert again.model_dump(mode="json") == model.model_dump(mode="json")


def test_roles_match_the_configured_roles():
    # the ledger books the pipeline's three roles and the probe roles of step 09D (config.PROBE_ROLES)
    assert get_args(s.Role) == config.ALL_ROLES
    assert config.ALL_ROLES[: len(config.ROLES)] == config.ROLES == ("writer", "agent", "judge")


# =========================================================================== general rules
@pytest.mark.parametrize("placeholder", ["", "   ", "N/A", "n/a", "None", "null"])
def test_unknown_is_none_never_an_empty_string_or_placeholder(placeholder):
    brief = s.Brief(area="Bitcoin", given_idea=placeholder, target_venue=placeholder, notes=placeholder)
    assert brief.given_idea is None and brief.target_venue is None and brief.notes is None
    with pytest.raises(ValidationError):
        s.Brief(area=placeholder)
    with pytest.raises(ValidationError):
        samples.make_evidence(paraphrase=placeholder)


def test_zero_is_not_a_year_and_counts_are_not_negative():
    with pytest.raises(ValidationError):
        samples.make_source(year=0)
    with pytest.raises(ValidationError):
        samples.make_source(citation_count=-1)
    assert samples.make_source(year=None, citation_count=None).year is None


def test_datetimes_must_be_timezone_aware_and_are_stored_in_utc():
    with pytest.raises(ValidationError):
        samples.make_event(ts=datetime(2026, 12, 4, 9, 2, 3))  # naive
    singapore = timezone(timedelta(hours=8))
    event = samples.make_event(ts=datetime(2026, 12, 4, 9, 2, 3, tzinfo=singapore))
    assert event.ts == samples.T0 and event.ts.utcoffset() == timedelta(0)
    assert event.model_dump(mode="json")["ts"] == "2026-12-04T01:02:03Z"


def test_unknown_fields_are_rejected():
    with pytest.raises(ValidationError):
        s.Brief(area="Bitcoin", target_venu="ICAIF")


def test_id_helpers():
    assert [s.make_source_key(n) for n in (1, 12, 100)] == ["S01", "S12", "S100"]
    assert s.make_evidence_id("S03", 2) == "E03-2"
    assert s.make_block_id("related_work", 3) == "related_work-p3"
    assert s.make_claim_id("introduction", 1) == "introduction-c1"
    assert s.make_idea_id(2) == "I2"
    for bad in (
        lambda: s.make_source_key(0),
        lambda: s.make_evidence_id("X3", 1),
        lambda: s.make_block_id("x", 1),
    ):
        with pytest.raises(ValueError):
            bad()


def test_evidence_id_must_belong_to_its_source():
    with pytest.raises(ValidationError, match="does not belong to source"):
        samples.make_evidence(id="E02-1", source_key="S01")


def test_source_read_level_needs_the_text_it_claims():
    with pytest.raises(ValidationError, match="no abstract"):
        samples.make_source(abstract=None, read_level="abstract")
    assert samples.make_source(abstract=None, read_level="metadata").abstract is None


# =========================================================================== claim rules
def test_literature_fact_without_evidence_fails():
    with pytest.raises(ValidationError, match="literature_fact claim must cite"):
        samples.make_claim(evidence_ids=[])


def test_observed_external_result_without_evidence_fails():
    with pytest.raises(ValidationError, match="observed_external_result claim must cite"):
        samples.make_claim(kind="observed_external_result", evidence_ids=[])


def test_observed_system_result_needs_user_results_in_the_brief():
    data = samples.claim_data(kind="observed_system_result", evidence_ids=[])
    # Fail-closed: without a brief in the context the rule cannot be satisfied.
    with pytest.raises(ValidationError, match="user_results"):
        s.Claim.model_validate(data)
    # A brief without user_results: still a fabricated result.
    no_results = samples.make_brief()
    with pytest.raises(ValidationError, match="user_results"):
        s.Claim.model_validate(data, context=s.contract_context(brief=no_results))
    # A brief that supplies real results allows it.
    with_results = samples.make_brief(user_results="Our pilot run reached 52% directional accuracy.")
    claim = s.Claim.model_validate(data, context=s.contract_context(brief=with_results))
    assert claim.kind == "observed_system_result"
    # The explicit check applies the same rule to objects built in code.
    with pytest.raises(s.ContractViolation, match="user_results"):
        s.check_claims([claim], brief=no_results, evidence=[])
    s.check_claims([claim], brief=with_results, evidence=[])


def test_claim_citing_unverified_evidence_fails():
    verified = samples.make_evidence("S01", 1)
    unverified = samples.make_evidence("S01", 2, verbatim_ok=False)
    data = samples.claim_data(evidence_ids=["E01-1", "E01-2"])
    ctx = s.contract_context(brief=samples.make_brief(), evidence=[verified, unverified])
    with pytest.raises(ValidationError, match="E01-2.*verbatim"):
        s.Claim.model_validate(data, context=ctx)
    # The same rule fires for a claim nested in a plan read back from JSON.
    plan_json = samples.make_plan().model_dump_json().replace('"E01-1"', '"E01-2"')
    with pytest.raises(ValidationError, match="verbatim"):
        s.PaperPlan.model_validate_json(plan_json, context=ctx)
    # And through the explicit check for claims built in code without a context.
    claim = s.Claim.model_validate(data)
    with pytest.raises(s.ContractViolation, match="E01-2"):
        s.check_claims([claim], brief=samples.make_brief(), evidence={"x": verified, "y": unverified})
    s.check_claims([samples.make_claim()], brief=samples.make_brief(), evidence=[verified, unverified])


def test_claim_citing_evidence_that_does_not_exist_fails():
    ctx = s.contract_context(brief=samples.make_brief(), evidence=[samples.make_evidence("S01", 1)])
    with pytest.raises(ValidationError, match="E07-1, which does not exist"):
        s.Claim.model_validate(samples.claim_data(evidence_ids=["E07-1"]), context=ctx)
    with pytest.raises(s.ContractViolation, match="does not exist"):
        s.check_plan(samples.make_plan(), brief=samples.make_brief(), evidence=[])


def test_claim_ids_and_sections_must_agree():
    with pytest.raises(ValidationError, match="does not belong to section"):
        samples.make_claim(id="introduction-c1")
    plan = samples.make_plan().model_dump()
    plan["sections"]["experiments"]["claims"].append(
        samples.claim_data()
    )  # related_work claim under experiments
    with pytest.raises(ValidationError, match="sits under experiments"):
        s.PaperPlan.model_validate(plan)


def test_duplicate_evidence_ids_in_a_context_are_an_error():
    with pytest.raises(ValueError, match="appears twice"):
        s.contract_context(evidence=[samples.make_evidence(), samples.make_evidence()])


def test_validation_context_must_be_a_contract_context():
    with pytest.raises(TypeError, match="ContractContext"):
        s.Claim.model_validate(samples.claim_data(), context={"brief": samples.make_brief()})


# =========================================================================== idea rules
def test_idea_gap_must_cite_existing_verified_evidence():
    idea_draft = next(m for m in DRAFTS if isinstance(m, s.IdeaDraft))  # cites E01-1
    draft = s.IdeationDraft(ideas=[idea_draft], note=None)
    with pytest.raises(ValidationError, match="verbatim"):
        s.ideas_from_draft(draft, evidence=[samples.make_evidence(verbatim_ok=False)], refine=False)
    with pytest.raises(ValidationError, match="does not exist"):
        s.ideas_from_draft(draft, evidence=[samples.make_evidence("S02", 1)], refine=False)
    idea = next(m for m in ARCHIVE if isinstance(m, s.Idea))
    with pytest.raises(ValidationError, match="at least one evidence id"):
        s.Idea(**{**idea.model_dump(), "gap_evidence_ids": []})
    with pytest.raises(s.ContractViolation, match="idea I1"):
        s.check_ideas([idea], evidence=[samples.make_evidence(verbatim_ok=False)])
    s.check_ideas([idea], evidence=[samples.make_evidence()])


# =========================================================================== scores
def test_mock_scores_never_reach_a_report():
    real = samples.make_score()
    mock = samples.make_score(detector="mock", source_mode="mock")
    assert s.reportable_scores([real]) == [real]
    with pytest.raises(s.ContractViolation, match="mock"):
        s.reportable_scores([real, mock])
    with pytest.raises(ValidationError, match="mock"):
        s.ScoreRecord.model_validate(mock.model_dump(), context=s.contract_context(for_report=True))
    # A mock detector cannot pass itself off as a real scan, and a real detector cannot be a mock scan.
    with pytest.raises(ValidationError, match="go together"):
        samples.make_score(detector="mock", source_mode="manual")
    with pytest.raises(ValidationError, match="go together"):
        samples.make_score(detector="gptzero", source_mode="mock")


# =========================================================================== versions
def test_draft_version_hash_is_bound_to_its_text():
    version = samples.make_version()
    assert version.text_sha256 == text_sha256(version.markdown) == s.sections_sha256(version.sections)
    tampered = {**version.model_dump(), "text_sha256": "f" * 64}
    with pytest.raises(ValidationError, match="text_sha256 does not match"):
        s.DraftVersion.model_validate(tampered)
    # Whitespace-only differences keep the hash; a content change does not.
    original = samples.make_sections()
    position = [section.name for section in original].index("introduction")

    def with_introduction(*texts: str) -> list[s.Section]:
        replaced = samples.make_section("introduction", *texts)
        return [*original[:position], replaced, *original[position + 1 :]]

    second = "Second paragraph of introduction."
    spaced = with_introduction("First  paragraph of\tintroduction [@S01].", second)
    changed = with_introduction("First paragraph of introduction [@S02].", second)
    assert s.sections_sha256(spaced) == s.sections_sha256(original)
    assert s.sections_sha256(changed) != s.sections_sha256(original)


def test_versions_are_frozen_and_well_formed():
    version = samples.make_version()
    with pytest.raises(ValidationError):
        version.accepted = False
    with pytest.raises(ValidationError, match="own parent"):
        samples.make_version(parent_id="v0")
    with pytest.raises(ValidationError, match="appears twice"):
        samples.make_version(sections=[samples.make_section(), samples.make_section()])
    with pytest.raises(ValidationError):
        samples.make_version(version_id="../v0")
    assert version.markdown.startswith("## Abstract\n\nFirst paragraph of abstract [@S01].\n\n")


def test_blocks_are_single_paragraphs_with_matching_ids():
    with pytest.raises(ValidationError, match="blank line"):
        s.Block(id="introduction-p1", text="One.\n\nTwo.")
    with pytest.raises(ValidationError, match="heading"):
        s.Block(id="introduction-p1", text="## Introduction")
    with pytest.raises(ValidationError, match="do not belong to section"):
        s.Section(name="methodology", blocks=[s.Block(id="introduction-p1", text="One.")])
    with pytest.raises(ValidationError, match="duplicate block ids"):
        s.Section(name="introduction", blocks=[s.Block(id="introduction-p1", text="A.")] * 2)


def test_block_decision_targets_are_blocks_or_sections():
    assert samples.make_block_decision(target="section:related_work").target == "section:related_work"
    with pytest.raises(ValidationError):
        samples.make_block_decision(target="section:appendix")


# =========================================================================== audits
def test_audit_verdicts_must_fit_the_auditor():
    with pytest.raises(ValidationError, match="is not one of"):
        s.AuditRecord(auditor="support", target="x", verdict="pass", model="m", prompt_id="p")
    with pytest.raises(ValidationError, match="contradicts the checks"):
        s.AuditRecord(
            auditor="revision",
            target="x",
            verdict="pass",
            checks={"fluency_ok": False},
            model="m",
            prompt_id="p",
        )


def test_support_audit_records_follow_the_asked_items():
    draft = s.SupportAuditDraft(
        items=[
            s.SupportVerdictDraft(
                item_id="2", verdict="unsupported", reason="The quote is about weekly data."
            ),
            s.SupportVerdictDraft(item_id="1", verdict="supported", reason="The quote gives 54.3%."),
        ]
    )
    targets = {"1": "v0/related_work-p1/s1", "2": "v0/related_work-p1/s2"}
    records = s.support_audit_records(
        draft, targets=targets, model="openai:gpt-5.4-nano", prompt_id="support_audit@v1"
    )
    assert [(r.target, r.verdict) for r in records] == [
        ("v0/related_work-p1/s1", "supported"),
        ("v0/related_work-p1/s2", "unsupported"),
    ]
    with pytest.raises(ValueError, match="without an answer"):
        s.support_audit_records(draft, targets={**targets, "3": "x"}, model="m", prompt_id="p")
    with pytest.raises(ValueError, match="not asked"):
        s.support_audit_records(draft, targets={"1": "x"}, model="m", prompt_id="p")


def test_revision_audit_passes_only_when_every_check_holds():
    draft = next(m for m in DRAFTS if isinstance(m, s.RevisionAuditDraft))  # fluency_ok=False
    (record,) = s.revision_audit_records(draft, targets={"1": "introduction-p2"}, model="m", prompt_id="p")
    assert record.verdict == "fail" and record.checks["fluency_ok"] is False and record.issues == ["Awkward."]
    ok = s.RevisionAuditDraft(
        pairs=[
            s.RevisionVerdictDraft(
                pair_id="1", meaning_preserved=True, citation_attachment_ok=True, fluency_ok=True, issues=[]
            )
        ]
    )
    (record,) = s.revision_audit_records(ok, targets={"1": "introduction-p2"}, model="m", prompt_id="p")
    assert record.verdict == "pass"


# =========================================================================== drafts -> archive
def test_evidence_from_draft_numbers_items_and_checks_quotes_by_code():
    draft = s.EvidenceExtractionDraft(
        items=[
            s.EvidenceDraft(
                quote="daily Bitcoin prices from 2015\n to 2019", kind="dataset", paraphrase="Daily data."
            ),
            s.EvidenceDraft(quote="reach an accuracy of 55%", kind="finding", paraphrase="Accuracy was 55%."),
        ]
    )
    items = s.evidence_from_draft(draft, source_key="S03", text=samples.ABSTRACT, location="abstract")
    assert [(e.id, e.source_key, e.verbatim_ok) for e in items] == [
        ("E03-1", "S03", True),
        ("E03-2", "S03", False),
    ]


def test_ideas_from_draft_assigns_ids_and_origins():
    idea = next(m for m in DRAFTS if isinstance(m, s.IdeaDraft))
    draft = s.IdeationDraft(ideas=[idea, idea], note=None)
    evidence = [samples.make_evidence()]
    generated = s.ideas_from_draft(draft, evidence=evidence, refine=False)
    assert [(i.id, i.origin) for i in generated] == [("I1", "generated"), ("I2", "generated")]
    refined = s.ideas_from_draft(draft, evidence=evidence, refine=True)
    assert [i.origin for i in refined] == ["user_given", "user_refined"]


def test_novelty_from_draft_only_names_sources_the_judge_saw():
    with pytest.raises(ValidationError, match="between 1 and 5"):
        s.NoveltyJudgeDraft(
            status="no_close_match_found", closest_prior=[], rationale="Nothing close.", score=0
        )
    draft = s.NoveltyJudgeDraft(
        status="related_work_exists", closest_prior=["S02"], rationale="Overlap.", score=3
    )
    check = s.novelty_from_draft(draft, queries=["q1", "q2"], candidate_keys=["S01", "S02"])
    assert check.closest_prior == ["S02"] and check.score == 3 and check.queries == ["q1", "q2"]
    with pytest.raises(ValueError, match="not shown"):
        s.novelty_from_draft(draft, queries=["q1"], candidate_keys=["S01"])


BUDGETS = {
    "introduction": (350, 450),
    "related_work": (350, 450),
    "methodology": (350, 450),
    "experiments": (300, 400),
    "conclusion": (120, 180),
}


def _plan_draft(**sections: s.SectionPlanDraft) -> s.PlanDraft:
    """A plan draft with these sections; every other body section has a goal and no claims."""
    empty = {name: s.SectionPlanDraft(goal=f"Goal of {name}.", claims=[]) for name in s.BODY_SECTION_NAMES}
    return s.PlanDraft(
        title="A leakage audit",
        terminology=[s.TermDraft(concept="metric", name="directional accuracy")],
        protected_terms=["LSTM"],
        sections=s.PlanSectionsDraft.from_sections({**empty, **sections}),
    )


def _claim(kind: str, evidence_ids: list[str] | None = None) -> s.ClaimDraft:
    return s.ClaimDraft(text=f"A {kind} claim.", kind=kind, evidence_ids=evidence_ids or [])


def test_plan_from_draft_assigns_ids_statuses_and_budgets():
    draft = _plan_draft(
        related_work=s.SectionPlanDraft(goal="Prior work.", claims=[_claim("literature_fact", ["E01-1"])]),
        experiments=s.SectionPlanDraft(
            goal="Planned evaluation.", claims=[_claim("planned_experiment"), _claim("hypothesis")]
        ),
    )
    plan = s.plan_from_draft(
        draft, brief=samples.make_brief(), evidence=[samples.make_evidence()], word_budgets=BUDGETS
    )
    assert list(plan.sections) == list(s.BODY_SECTION_NAMES)  # every body section, in canonical order
    assert plan.terminology == {"metric": "directional accuracy"}
    assert [(c.id, c.support_status) for c in plan.all_claims()] == [
        ("related_work-c1", "unverified"),
        ("experiments-c1", "not_applicable"),
        ("experiments-c2", "not_applicable"),
    ]
    assert plan.sections["experiments"].word_budget == (300, 400)


def test_plan_from_draft_enforces_the_contract():
    evidence = [samples.make_evidence(), samples.make_evidence("S01", 2, verbatim_ok=False)]
    brief = samples.make_brief()
    cases = {
        "literature_fact claim must cite": [_claim("literature_fact")],
        "user_results": [_claim("observed_system_result")],
        "verbatim": [_claim("literature_fact", ["E01-2"])],
    }
    for message, claims in cases.items():
        draft = _plan_draft(related_work=s.SectionPlanDraft(goal="Prior work.", claims=claims))
        with pytest.raises(ValidationError, match=message) as excinfo:
            s.plan_from_draft(draft, brief=brief, evidence=evidence, word_budgets=BUDGETS)
        assert "sections.related_work.claims.0" in str(excinfo.value)
    with pytest.raises(ValueError, match="no word budget"):
        s.plan_from_draft(_plan_draft(), brief=brief, evidence=evidence, word_budgets={})


def _sent_plan_sections_schema() -> dict[str, Any]:
    """The ``sections`` object of the PlanDraft schema as the gateway sends it to the model."""
    schema = llm.response_format_for(s.PlanDraft)["schema"]
    node = schema["properties"]["sections"]
    if "$ref" in node:
        node = schema["$defs"][node["$ref"].rsplit("/", 1)[1]]
    return node


def test_plan_sections_are_one_required_field_per_body_section():
    """D-097: the schema sent to the model names every body section once, all required and nothing else, so a
    reply can neither repeat a section nor leave one out (the check of plan_from_draft for a section given
    twice went away with the list it guarded)."""
    assert list(s.PLAN_SECTION_FIELDS) == list(s.BODY_SECTION_NAMES)
    assert list(s.PlanSectionsDraft.model_fields) == list(s.PLAN_SECTION_FIELDS.values())
    node = _sent_plan_sections_schema()
    assert set(node["properties"]) == set(node["required"]) == set(s.PLAN_SECTION_FIELDS.values())
    assert node["additionalProperties"] is False
    data = _plan_draft().model_dump(mode="json")
    del data["sections"]["sec3_methodology"]
    with pytest.raises(ValidationError, match="sec3_methodology"):
        s.PlanDraft.model_validate(data)
    data = _plan_draft().model_dump(mode="json")
    data["sections"]["sec6_discussion"] = {"goal": "An extra section.", "claims": []}
    with pytest.raises(ValidationError, match="sec6_discussion"):
        s.PlanDraft.model_validate(data)
    sections = _plan_draft().sections
    assert [name for name, _ in sections.in_order()] == list(s.BODY_SECTION_NAMES)
    assert sections.section("related_work") is sections.sec2_related_work


def test_plan_section_keys_in_alphabetical_order_are_the_order_of_the_paper():
    """Structured output writes an object's keys in the schema's order, and the gateway sends every schema
    with its keys sorted alphabetically. The sec1_ ... sec5_ prefixes make that order the order of the
    paper, so the model plans the introduction first and the conclusion last (D-097)."""
    sent = list(_sent_plan_sections_schema()["properties"])
    assert sent == sorted(sent)  # what the gateway sends today: keys sorted
    by_field = {field_name: name for name, field_name in s.PLAN_SECTION_FIELDS.items()}
    assert [by_field[field_name] for field_name in sorted(sent)] == list(s.BODY_SECTION_NAMES)


def test_section_from_text_splits_paragraphs_into_blocks():
    section = s.section_from_text(
        "methodology", "## Methodology\n\nFirst paragraph\ncontinues here.\n\nSecond one [@S01]."
    )
    assert [(b.id, b.text) for b in section.blocks] == [
        ("methodology-p1", "First paragraph continues here."),
        ("methodology-p2", "Second one [@S01]."),
    ]
    with pytest.raises(ValueError, match="no paragraph"):
        s.section_from_text("methodology", "## Methodology\n\n")


# =========================================================================== draft schemas
_FORBIDDEN_KEYWORDS = {
    "default",
    "minLength",
    "maxLength",
    "pattern",
    "format",
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "multipleOf",
    "minItems",
    "maxItems",
    "uniqueItems",
    "prefixItems",
    "patternProperties",
    "propertyNames",
    "minProperties",
    "maxProperties",
    "allOf",
    "oneOf",
    "not",
}


def _strictness_problems(node: Any, where: str) -> list[str]:
    problems: list[str] = []
    if isinstance(node, list):
        for i, item in enumerate(node):
            problems += _strictness_problems(item, f"{where}[{i}]")
        return problems
    if not isinstance(node, dict):
        return problems
    for key in _FORBIDDEN_KEYWORDS & node.keys():
        problems.append(f"{where}: uses {key!r}")
    if node.get("type") == "object" or "properties" in node:
        properties = node.get("properties") or {}
        if not properties:
            problems.append(f"{where}: free-form object")
        if node.get("additionalProperties") is not False:
            problems.append(f"{where}: additionalProperties is not false")
        if set(node.get("required", [])) != set(properties):
            problems.append(f"{where}: not every property is required")
        for name, sub in properties.items():
            problems += _strictness_problems(sub, f"{where}.{name}")
    if node.get("type") == "array" and not isinstance(node.get("items"), dict):
        problems.append(f"{where}: array without a single item schema")
    for key in ("items", "anyOf", "$defs"):
        if key in node:
            sub = node[key]
            problems += _strictness_problems(list(sub.values()) if key == "$defs" else sub, f"{where}.{key}")
    return problems


@pytest.mark.parametrize(
    "model", sorted(_defined_models(s.DraftModel), key=lambda m: m.__name__), ids=lambda m: m.__name__
)
def test_draft_schemas_suit_openai_strict_structured_outputs(model):
    assert _strictness_problems(model.model_json_schema(), model.__name__) == []


def test_draft_models_carry_no_ids_hashes_timestamps_or_costs():
    banned = {
        "id",
        "key",
        "version_id",
        "text_sha256",
        "created_at",
        "ts",
        "retrieved_at",
        "cost_usd",
        "verbatim_ok",
    }
    for model in _defined_models(s.DraftModel):
        assert banned.isdisjoint(model.model_fields), model.__name__


# =========================================================================== task files
def test_dev_tasks_load_and_split_into_brief_and_metadata():
    tasks = s.load_tasks(config.TASKS_DIR / "dev")
    assert [meta.task_id for _, meta in tasks] == ["DEV-01", "DEV-02", "DEV-03", "DEV-04"]
    for brief, meta in tasks:
        assert meta.split == "dev" and brief.task_id == meta.task_id and brief.user_results is None
    by_id = {meta.task_id: (brief, meta) for brief, meta in tasks}
    brief, meta = by_id["DEV-01"]
    assert brief.target_venue == "ICAIF" and brief.year_from == 2018 and brief.given_idea is None
    assert brief.constraints == ["Public data only", "Feasible for one graduate student"]
    assert meta.category == s.TaskCategory(brief_type="area_only", domain="bitcoin")
    brief, meta = by_id["DEV-02"]
    assert meta.category.brief_type == "idea_given" and brief.given_idea.startswith("Many reported gains")
    assert brief.target_venue is None
    brief, meta = by_id["DEV-03"]
    assert brief.year_from == 2019 and brief.target_venue == "KDD"
    brief, meta = by_id["DEV-04"]
    assert meta.category.domain == "other" and brief.constraints == [] and brief.year_from == 2020


def _write_task(folder, name: str, *replacements: tuple[str, str]):
    """A copy of DEV-01.yaml (in a temporary folder) with some text replaced."""
    text = (config.TASKS_DIR / "dev" / "DEV-01.yaml").read_text(encoding="utf-8")
    for old, new in replacements:
        assert old in text
        text = text.replace(old, new)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def test_task_loader_rejects_inconsistent_files(tmp_path):
    good = _write_task(tmp_path / "dev", "DEV-01.yaml")
    assert s.load_task(good)[1].task_id == "DEV-01"
    cases = [
        (_write_task(tmp_path / "a", "DEV-01.yaml", ("notes:", "remarks:")), "Extra inputs"),
        (_write_task(tmp_path / "b", "DEV-09.yaml"), "does not match task_id"),
        (_write_task(tmp_path / "heldout", "DEV-01.yaml"), "declares split"),
        (
            _write_task(tmp_path / "c", "DEV-01.yaml", ("given_idea: null", "given_idea: An idea.")),
            "brief_type",
        ),
    ]
    for path, message in cases:
        with pytest.raises(s.TaskFileError, match=message):
            s.load_task(path)


def test_the_brief_template_is_not_a_valid_task():
    with pytest.raises(s.TaskFileError):
        s.load_task(config.TASKS_DIR / "BRIEF_TEMPLATE.yaml")


def test_now_helper_is_utc():
    now = s.utc_now()
    assert now.tzinfo is UTC
    assert abs((datetime.now(UTC) - now).total_seconds()) < 5
