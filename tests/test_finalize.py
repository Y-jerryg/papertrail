"""Step 11: the finalize stage and the export helpers (numbered citations, the reference list from the
sources' metadata, the AI use statement setting, report.json for `papertrail scan`).

Offline: the run is the one of tests/test_revise.py (sources S01-S04, a plan, a frozen v0) with an O chain of
one accepted round made from FakeLLM answers."""

from __future__ import annotations

import pytest

from papertrail import config, llm
from papertrail.export import (
    ExportError,
    authors_text,
    build_references,
    citation_order,
    numbered_text,
    paper_markdown,
    reference_entry,
)
from papertrail.llm import load_prompt
from papertrail.nodes.finalize import (
    FINAL_FILE,
    FINAL_NUMBERED_FILE,
    REFERENCES_FILE,
    REPORT_FILE,
    FinalizeError,
    run_finalize,
)
from papertrail.nodes.style_loop import run_revision_chain
from papertrail.scans import resolve_final
from papertrail.schemas import section_from_text
from papertrail.store import RunStore
from tests.samples import make_source
from tests.test_draft import make_gateway
from tests.test_revise import INTRO_FIXED, answers, revisable_store


def finished_store() -> RunStore:
    store = revisable_store()
    run_revision_chain(store, make_gateway(answers()), "O", 1)
    return store


# =========================================================================== numbering
def test_citations_are_numbered_in_order_of_first_appearance():
    sections = [
        section_from_text("introduction", "A finding [@S03; @S01]. Another one [@S02]."),
        section_from_text("related_work", "Again [@S01]. And [@S03; @S02]."),
    ]
    assert citation_order(sections) == ["S03", "S01", "S02"]
    numbers = {"S03": 1, "S01": 2, "S02": 3}
    assert numbered_text("A finding [@S03; @S01]. Another one [@S02].", numbers) == (
        "A finding [1, 2]. Another one [3]."
    )
    assert numbered_text("Twice [@S02; @S02].", numbers) == "Twice [3]."
    with pytest.raises(ExportError, match="S09"):
        numbered_text("Unknown [@S09].", numbers)


def test_reference_entries_come_from_the_metadata_and_never_guess():
    s2 = make_source(1, authors=["A. Author", "B. Author", "C. Author", "D. Author"], arxiv_id="2101.00001")
    assert reference_entry(s2) == (
        "A. Author, B. Author, C. Author, et al. (2021). Sample paper 1 on Bitcoin forecasting. ICAIF. "
        "arXiv:2101.00001. doi:10.1000/example.1. https://example.org/paper-1"
    )
    bare = make_source(2, authors=[], year=None, venue=None, doi=None, title="A title without a full stop")
    assert reference_entry(bare) == (
        "Authors not listed (n.d.). A title without a full stop. https://example.org/paper-2"
    )
    assert authors_text(["  Ann   Lee "]) == "Ann Lee"


def test_a_draft_citing_a_key_that_is_not_a_source_cannot_be_exported():
    sections = [section_from_text("introduction", "A finding [@S07].")]
    with pytest.raises(ExportError, match="S07, which is not a source"):
        build_references(sections, [make_source(1)])


def test_paper_markdown_keeps_markers_or_numbers_them_and_appends_the_statement():
    sections = [section_from_text("introduction", "A finding [@S02]. Another [@S01].")]
    references = build_references(sections, [make_source(1), make_source(2)])
    keyed = paper_markdown("A title", sections, references, numbered=False)
    numbered = paper_markdown(
        "A title", sections, references, numbered=True, statement="AI use statement. X."
    )
    assert keyed.startswith(
        "# A title\n\n## Introduction\n\nA finding [@S02]. Another [@S01].\n\n## References"
    )
    assert "[S02] A. Author, B. Author (2021). Sample paper 2" in keyed
    assert (
        "A finding [1]. Another [2]." in numbered
        and "[1] A. Author, B. Author (2021). Sample paper 2" in numbered
    )
    assert numbered.endswith("AI use statement. X.\n")


# =========================================================================== the stage
def test_finalize_writes_the_paper_the_references_and_the_report():
    store = finished_store()
    result = run_finalize(
        store, chain="O", strategy="O", nodes={"intake": {"status": "ran", "duration_s": 1.5}}
    )
    assert not result.reused and result.version.version_id == "O-v1"
    final = store.read_text(FINAL_FILE)
    numbered = store.read_text(FINAL_NUMBERED_FILE)
    assert final.startswith(
        "# Which public data adds directional signal to Bitcoin forecasts?\n\n## Abstract"
    )
    assert INTRO_FIXED in final  # the accepted O edit, with the archive's markers
    assert "[@S01]" not in numbered and "54.3% on 1,000 test days [1]." in numbered
    assert "\n\n[1] A. Author, B. Author (2021). Paper 1 on Bitcoin direction. ICAIF." in numbered
    assert "AI use statement" not in final  # off by default (D-015)
    refs = store.read_json(REFERENCES_FILE)
    assert [(r["number"], r["key"]) for r in refs["references"]] == [(1, "S01"), (2, "S02"), (3, "S03")]
    assert refs["references"][0]["cited_in"] == ["introduction", "related_work"]
    assert [s["key"] for s in refs["uncited_sources"]] == ["S04"]
    report = store.read_json(REPORT_FILE)
    assert (report["final_version_id"], report["chain"], report["strategy"]) == ("O-v1", "O", "O")
    assert (
        report["stop_reason"] == "max_rounds"
        and report["stop_explanation"] == "ran the maximum of 1 round(s)"
    )
    assert report["nodes"] == [
        {
            "node": "intake",
            "stage": "intake",
            "status": "ran",
            "duration_s": 1.5,
            "cost_usd": 0.0,
            "model_calls": 0,
            "cache_hits": 0,
        }
    ]
    assert report["citations"] == {"markers": 7, "cited_sources": 3, "uncited_sources": ["S04"]}
    assert report["ai_statement"] is False and report["files"]["final"] == FINAL_FILE
    stage = store.read_manifest().stage_status["finalize"]
    assert stage.status == "done" and set(stage.outputs) == {
        FINAL_FILE,
        FINAL_NUMBERED_FILE,
        REFERENCES_FILE,
        REPORT_FILE,
    }


def test_scan_resolves_final_from_the_report_that_finalize_wrote():
    store = finished_store()
    run_finalize(store, chain="O", strategy="O")
    resolved = resolve_final(store)
    assert resolved.version.version_id == "O-v1" and resolved.chain == "O"
    assert "written by finalize" in resolved.resolution


def test_an_unchanged_finalize_is_reused_with_its_report():
    store = finished_store()
    run_finalize(store, chain="O", strategy="O", nodes={"plan": {"status": "ran", "duration_s": 2.0}})
    before = store.path(REPORT_FILE).read_bytes()
    again = run_finalize(
        store, chain="O", strategy="O", nodes={"plan": {"status": "reused", "duration_s": 0.1}}
    )
    assert again.reused and store.path(REPORT_FILE).read_bytes() == before
    assert store.read_events()[-1].message.startswith("Reusing the archived final draft and report")


def test_the_ai_use_statement_is_appended_only_when_switched_on(monkeypatch):
    store = finished_store()
    monkeypatch.setenv(config.AI_STATEMENT_VAR, "1")
    run_finalize(store, chain="O", strategy="O")
    expected = load_prompt("ai_statement").render(
        {"writer_model": "gpt-5.4-mini", "n_sources": 4, "human_check_clause": ""}
    )
    assert expected.startswith("AI use statement. This draft was produced with PaperTrail")
    assert "A large language model (gpt-5.4-mini) drafted and revised the text from 4 papers" in expected
    for name in (FINAL_FILE, FINAL_NUMBERED_FILE):
        assert store.read_text(name).endswith(expected + "\n")
    assert store.read_json(REPORT_FILE)["ai_statement"] is True
    monkeypatch.setenv(config.AI_STATEMENT_VAR, "0")
    again = run_finalize(store, chain="O", strategy="O")  # the setting is part of the input hash
    assert not again.reused and "AI use statement" not in store.read_text(FINAL_FILE)
    monkeypatch.setenv(config.AI_STATEMENT_VAR, "yes")
    with pytest.raises(ValueError, match="must be 0 or 1"):
        run_finalize(store, chain="O", strategy="O")


def test_finalize_needs_a_finished_chain():
    store = revisable_store()
    with pytest.raises(FileNotFoundError, match="no revision chain 'O'"):
        run_finalize(store, chain="O", strategy="O")
    assert not store.exists(REPORT_FILE) and "finalize" not in store.read_manifest().stage_status
    fake = answers()
    fake.reply_on_call(3, "").reply_on_call(4, "")  # the audit fails twice: the chain is marked failed
    with pytest.raises(llm.LLMSchemaError):
        run_revision_chain(store, make_gateway(fake), "O", 1)
    with pytest.raises(FinalizeError, match="has not finished"):
        run_finalize(store, chain="O", strategy="O")
    assert store.read_manifest().stage_status["finalize"].status == "failed"
    assert not store.exists(REPORT_FILE) and store.read_events()[-1].type == "error"
