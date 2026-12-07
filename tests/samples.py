"""Sample objects for the tests: one valid instance of every model in papertrail.schemas.

Test data only. The texts are made up for the tests and are not real retrieved papers.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel

from papertrail import schemas as s

T0 = datetime(2026, 12, 4, 1, 2, 3, tzinfo=UTC)
RUN_ID = "20261204-010203-dev-01-ab12"
SHA = "0123456789abcdef" * 4
ABSTRACT = (
    "We train an LSTM on daily Bitcoin prices from 2015 to 2019 and reach an accuracy of 54.3% "
    "on 1,000 test days. For weekly horizons no model improves on a random-walk baseline."
)


def make_brief(**overrides: Any) -> s.Brief:
    data: dict[str, Any] = {
        "task_id": "DEV-01",
        "area": "Short-horizon Bitcoin return forecasting with machine learning",
        "target_venue": "ICAIF",
        "constraints": ["Public data only"],
    }
    return s.Brief(**{**data, **overrides})


def make_source(n: int = 1, **overrides: Any) -> s.Source:
    data: dict[str, Any] = {
        "key": s.make_source_key(n),
        "source_db": "semantic_scholar",
        "external_id": f"paper-{n}",
        "doi": f"10.1000/example.{n}",
        "title": f"Sample paper {n} on Bitcoin forecasting",
        "authors": ["A. Author", "B. Author"],
        "year": 2021,
        "venue": "ICAIF",
        "url": f"https://example.org/paper-{n}",
        "abstract": ABSTRACT,
        "citation_count": 0,
        "read_level": "abstract",
        "access_mode": "live",
        "retrieved_at": T0,
        "selected_reason": "States a concrete method and dataset.",
    }
    return s.Source(**{**data, **overrides})


def make_evidence(
    source_key: str = "S01", n: int = 1, *, verbatim_ok: bool = True, **overrides: Any
) -> s.Evidence:
    data: dict[str, Any] = {
        "id": s.make_evidence_id(source_key, n),
        "source_key": source_key,
        "kind": "finding",
        "quote": "reach an accuracy of 54.3% on 1,000 test days",
        "paraphrase": "The LSTM was right on 54.3% of 1,000 test days.",
        "location": "abstract",
        "verbatim_ok": verbatim_ok,
    }
    return s.Evidence(**{**data, **overrides})


def claim_data(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": "related_work-c1",
        "section": "related_work",
        "text": "An LSTM on daily prices was right on 54.3% of test days.",
        "kind": "literature_fact",
        "evidence_ids": ["E01-1"],
        "support_status": "unverified",
    }
    return {**data, **overrides}


def make_claim(**overrides: Any) -> s.Claim:
    return s.Claim(**claim_data(**overrides))


def make_plan() -> s.PaperPlan:
    return s.PaperPlan(
        title="A leakage audit of Bitcoin direction forecasts",
        terminology={"method": "walk-forward evaluation", "metric": "directional accuracy"},
        protected_terms=["walk-forward evaluation", "LSTM"],
        sections={
            "related_work": s.SectionPlan(
                goal="Place the audit in prior work.", claims=[make_claim()], word_budget=(350, 450)
            ),
            "experiments": s.SectionPlan(
                goal="Describe the planned evaluation.",
                claims=[
                    make_claim(
                        id="experiments-c1",
                        section="experiments",
                        text="We will compare five model families under walk-forward evaluation.",
                        kind="planned_experiment",
                        evidence_ids=[],
                        support_status="not_applicable",
                    )
                ],
                word_budget=(300, 400),
            ),
        },
    )


def make_section(name: str = "introduction", *texts: str) -> s.Section:
    texts = texts or (f"First paragraph of {name} [@S01].", f"Second paragraph of {name}.")
    blocks = [s.Block(id=s.make_block_id(name, i), text=text) for i, text in enumerate(texts, start=1)]
    return s.Section(name=name, blocks=blocks)


def make_sections() -> list[s.Section]:
    return [make_section(name) for name in s.SECTION_NAMES]


def make_version(**overrides: Any) -> s.DraftVersion:
    data: dict[str, Any] = {
        "version_id": "v0",
        "parent_id": None,
        "round": 0,
        "strategy": "draft",
        "sections": make_sections(),
        "accepted": True,
        "created_at": T0,
    }
    return s.new_draft_version(**{**data, **overrides})


def make_block_decision(**overrides: Any) -> s.BlockDecision:
    data: dict[str, Any] = {
        "target": "introduction-p2",
        "accepted": False,
        "reasons": ["no_gain"],
        "guard": {"passed": True, "hard": [], "soft": []},
        "style_before": 12.5,
        "style_after": 12.5,
    }
    return s.BlockDecision(**{**data, **overrides})


def make_score(**overrides: Any) -> s.ScoreRecord:
    data: dict[str, Any] = {
        "unit_id": f"{RUN_ID}/v0/full",
        "detector": "gptzero",
        "text_sha256": SHA,
        "words": 1800,
        "values": {"ai": 0.91, "human": 0.05, "mixed": 0.04, "predicted_class": "ai"},
        "source_mode": "manual",
        "screenshot_path": "eval/gptzero/sample/full.png",
        "scanned_at": T0,
    }
    return s.ScoreRecord(**{**data, **overrides})


def make_style_score(version_id: str = "v0", **overrides: Any) -> s.StyleScore:
    data: dict[str, Any] = {
        "version_id": version_id,
        "text_sha256": SHA,
        "words": 1883,
        "weighted_total": 13.0,
        "density": 6.903877,
        "by_category": {"scaffolding": 0.0, "triad": 1.5, "symmetry": 11.0, "construction": 0.5},
        "by_section": {"abstract": s.SectionStyle(words=177, weighted_total=2.5, density=14.124294)},
    }
    return s.StyleScore(**{**data, **overrides})


def make_round(**overrides: Any) -> s.RevisionRound:
    data: dict[str, Any] = {
        "round": 1,
        "parent_id": "v0",
        "outcome": "accepted",
        "score_before": make_style_score(),
        "score_after": make_style_score("O-v1", weighted_total=9.0, density=4.8),
        "relative_drop": 0.304724,
        "work_items": [
            {"target": "section:abstract", "kind": "section", "section": "abstract", "findings": []},
        ],
        "candidates": 2,
        "accepted": 1,
        "rejected": 1,
        "rejection_reasons": {"no_gain": 1},
        "decisions": [
            make_block_decision(),
            make_block_decision(
                target="section:abstract", accepted=True, reasons=["passed"], style_after=0.5
            ),
        ],
        "version_id": "O-v1",
        "version_accepted": True,
        "audit_file": "chains/O/audit/revision_r1.json",
        "rejected_files": ["chains/O/rejected/r1-introduction-p2.json"],
        "cost_usd": 0.0123,
        "model_calls": 3,
        "cache_hits": 0,
        "elapsed_s": 12.5,
    }
    return s.RevisionRound(**{**data, **overrides})


def make_loop_report(**overrides: Any) -> s.LoopReport:
    data: dict[str, Any] = {
        "run_id": RUN_ID,
        "chain": "O",
        "strategy": "O",
        "stage": "style_loop/O",
        "stage_version": 1,
        "input_hash": SHA,
        "status": "done",
        "max_rounds": 1,
        "min_gain": 0.03,
        "target_density": None,
        "settings": {"guard": {"mode": "strict", "length_ratio": [0.75, 1.3]}},
        "start_version_id": "v0",
        "start": make_style_score(),
        "rounds": [make_round()],
        "stop_reason": "max_rounds",
        "final_version_id": "O-v1",
        "final": make_style_score("O-v1", weighted_total=9.0, density=4.8),
        "totals": {"cost_usd": 0.0123, "model_calls": 3},
        "updated_at": T0,
    }
    return s.LoopReport(**{**data, **overrides})


def make_event(**overrides: Any) -> s.Event:
    data: dict[str, Any] = {
        "ts": T0,
        "run_id": RUN_ID,
        "node": "scout",
        "type": "progress",
        "message": "Searching Semantic Scholar for 'bitcoin return forecasting'.",
        "data": {"results": 3, "venue": "ICAIF"},
    }
    return s.Event(**{**data, **overrides})


def make_manifest(**overrides: Any) -> s.RunManifest:
    data: dict[str, Any] = {
        "run_id": RUN_ID,
        "created_at": T0,
        "brief": make_brief(),
        "mode": "quick",
        "git_commit": "515daadac73dbb018e2b353006d6316386dbcb40",
        "package_versions": {"python": "3.12.13", "pydantic": "2.13.5", "missing-package": None},
        "config_snapshot": {"run_budget_usd": 0.6, "total_budget_usd": 10.0},
        "models": {
            "writer": "openai:gpt-5.4-mini",
            "agent": "openai:gpt-5.4-mini",
            "judge": "openai:gpt-5.4-nano",
        },
        "status": "running",
        "stage_status": {
            "scout": s.StageRecord(
                status="done",
                input_hash=SHA,
                outputs={"sources.json": SHA},
                started_at=T0,
                finished_at=T0,
            )
        },
        "cost_usd": 0.0123,
        "duration_s": None,
    }
    return s.RunManifest(**{**data, **overrides})


def make_novelty(**overrides: Any) -> s.NoveltyCheck:
    data: dict[str, Any] = {
        "queries": ["bitcoin forecasting leakage", "walk forward evaluation crypto"],
        "closest_prior": ["S01"],
        "status": "related_work_exists",
        "rationale": "S01 evaluates direction forecasts but does not audit leakage.",
        "score": 4,
    }
    return s.NoveltyCheck(**{**data, **overrides})


def make_idea(**overrides: Any) -> s.Idea:
    data: dict[str, Any] = {
        "id": "I1",
        "title": "Auditing look-ahead leakage in Bitcoin direction forecasts",
        "one_line": "Reported accuracy gains shrink under walk-forward evaluation with an embargo.",
        "gap": "Prior work reports accuracy without an embargo between training and test data.",
        "gap_evidence_ids": ["E01-1"],
        "method_sketch": "Re-evaluate five model families under walk-forward splits with an embargo.",
        "planned_evaluation": "Directional accuracy against a random walk on public daily data.",
        "risks": ["The effect may be small.", "A similar audit may exist."],
        "origin": "generated",
    }
    return s.Idea(**{**data, **overrides})


def make_choice(**overrides: Any) -> s.IdeaChoice:
    data: dict[str, Any] = {
        "idea": make_idea(novelty=make_novelty()),
        "chosen_by": "auto",
        "method": "auto_rule",
        "reason": "highest novelty score (4/5) among the candidates not judged likely_already_done",
        "novelty_claim_forbidden": False,
        "warnings": [],
        "candidates_sha256": SHA,
        "chosen_at": T0,
    }
    return s.IdeaChoice(**{**data, **overrides})


def archive_samples() -> list[BaseModel]:
    """One valid instance of every archive model."""
    return [
        make_brief(),
        make_source(),
        make_evidence(),
        make_novelty(),
        make_idea(),
        make_choice(),
        make_claim(),
        s.SectionPlan(goal="Place the audit in prior work.", claims=[make_claim()], word_budget=(350, 450)),
        make_plan(),
        s.Block(id="introduction-p1", text="One paragraph [@S01]."),
        make_section(),
        make_block_decision(),
        make_version(block_decisions=[make_block_decision()]),
        make_score(),
        s.SectionStyle(words=177, weighted_total=2.5, density=14.124294),
        make_style_score(),
        make_round(),
        make_loop_report(),
        s.AuditRecord(
            auditor="support",
            target="v0/related_work-p1/s2",
            verdict="partial",
            reason="The evidence gives 54.3% but not the daily frequency.",
            model="openai:gpt-5.4-nano",
            prompt_id="support_audit@v1",
        ),
        s.CallRecord(
            ts=T0,
            run_id=RUN_ID,
            node="read",
            role="judge",
            model="openai:gpt-5.4-nano",
            prompt_id="evidence_extract@v1",
            input_tokens=1200,
            cached_input_tokens=None,
            output_tokens=300,
            reasoning_tokens=None,
            cost_usd=0.000615,
            latency_s=2.5,
            cache_hit=False,
            status="ok",
        ),
        make_event(),
        s.StageRecord(status="running", input_hash=SHA, started_at=T0),
        make_manifest(),
        s.TaskCategory(brief_type="area_only", domain="bitcoin"),
        s.TaskMeta(
            task_id="DEV-01",
            split="dev",
            category=s.TaskCategory(brief_type="area_only", domain="bitcoin"),
            author="TT",
            written_on="2026-12-03",
        ),
    ]


def draft_samples() -> list[BaseModel]:
    """One valid instance of every LLM-facing draft model."""
    query = s.SearchQueryDraft(query="bitcoin return forecasting", source="s2")
    choice = s.PaperChoiceDraft(
        paper_id="649def34f8be52c8b66281af98ae884c09aef38b", reason="A method paper.", kind="method"
    )
    item = s.EvidenceDraft(
        quote="reach an accuracy of 54.3%", kind="finding", paraphrase="Accuracy was 54.3%."
    )
    idea = s.IdeaDraft(
        title="Auditing look-ahead leakage",
        one_line="Accuracy gains shrink under an embargo.",
        gap="No embargo in prior evaluations.",
        gap_evidence_ids=["E01-1"],
        method_sketch="Re-evaluate model families with an embargo.",
        planned_evaluation="Directional accuracy against a random walk.",
        risks=["Small effect."],
    )
    term = s.TermDraft(concept="metric", name="directional accuracy")
    claim = s.ClaimDraft(
        text="An LSTM reached 54.3% accuracy.", kind="literature_fact", evidence_ids=["E01-1"]
    )
    section_plan = s.SectionPlanDraft(goal="Place the audit.", claims=[claim])
    plan_sections = s.PlanSectionsDraft.from_sections({name: section_plan for name in s.BODY_SECTION_NAMES})
    verdict = s.SupportVerdictDraft(item_id="1", verdict="supported", reason="The quote gives 54.3%.")
    rewrite = s.RepairItemDraft(item_id="P1", action="rewrite", text="An LSTM reached 54.3% accuracy [@S01].")
    pair = s.RevisionVerdictDraft(
        pair_id="1",
        meaning_preserved=True,
        citation_attachment_ok=True,
        fluency_ok=False,
        issues=["Awkward."],
    )
    return [
        query,
        s.ScoutQueriesDraft(queries=[query]),
        choice,
        s.PaperSelectionDraft(selections=[choice], note=None),
        item,
        s.EvidenceExtractionDraft(items=[item]),
        idea,
        s.IdeationDraft(ideas=[idea], note=None),
        s.NoveltyQueriesDraft(queries=["bitcoin forecasting leakage audit"]),
        s.NoveltyJudgeDraft(
            status="related_work_exists", closest_prior=["S01"], rationale="Overlap.", score=3
        ),
        term,
        claim,
        section_plan,
        plan_sections,
        s.PlanDraft(
            title="A leakage audit", terminology=[term], protected_terms=["LSTM"], sections=plan_sections
        ),
        verdict,
        s.SupportAuditDraft(items=[verdict]),
        rewrite,
        s.RepairDraft(items=[rewrite, s.RepairItemDraft(item_id="P2", action="delete", text=None)]),
        pair,
        s.RevisionAuditDraft(pairs=[pair]),
        s.HumanizerAuditDraft(
            claims_preserved=True,
            citation_attachment_ok=True,
            no_uncited_new_facts=False,
            no_off_topic_additions=True,
            fluency_ok=True,
            issues=["The added sentence about trading volume has no citation marker."],
        ),
        *reauthor_draft_samples(),
    ]


def make_card(**overrides: Any) -> s.ClaimCardDraft:
    data: dict[str, Any] = {
        "n": 1,
        "claim": "An LSTM reached 54.3% accuracy on daily Bitcoin direction",
        "cite": "[@S01]",
        "numbers": ["54.3%"],
        "status": "prior_work",
        "certainty": "states",
    }
    return s.ClaimCardDraft(**{**data, **overrides})


def reauthor_draft_samples() -> list[BaseModel]:
    """One sample of every LLM-facing model of strategy R (step 09C)."""
    card = make_card()
    paragraph = s.ParagraphCardsDraft(paragraph_id="introduction-p1", cards=[card])
    verdict = s.ReauthorVerdictDraft(
        item_id="introduction-p1",
        claims_present=True,
        certainty_preserved=False,
        no_new_content=True,
        citation_attachment_ok=True,
        fluency_ok=True,
        issues=["Card 2 says 'may'; the rewrite states it as a fact."],
    )
    return [
        card,
        paragraph,
        s.ReauthorCardsDraft(paragraphs=[paragraph]),
        s.ReauthorCandidatesDraft(candidate_1="One.", candidate_2="Two.", candidate_3="Three."),
        verdict,
        s.ReauthorAuditDraft(items=[verdict]),
    ]
