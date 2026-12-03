"""Step 05: the read stage (evidence extraction and the verbatim check), offline with FakeLLM."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from langchain_core.exceptions import ModelAuthenticationError

from papertrail import config, llm
from papertrail.llm import LLMGateway
from papertrail.nodes.intake import start_run
from papertrail.nodes.read import (
    EVIDENCE_FILE,
    EVIDENCE_REPORT_FILE,
    ReadError,
    check_evidence,
    diagnose_quote,
    run_read,
)
from papertrail.schemas import Brief, CallRecord, Evidence, EvidenceExtractionDraft, Source
from papertrail.store import CALLS_FILE, RunStore, read_jsonl
from tests.fake_llm import FakeLLM

CAPS = {
    "models": {
        "openai:gpt-5.4-nano": {
            "available": "yes",
            "accepts_reasoning_effort": "yes",
            "accepts_temperature": "no",
        }
    },
    "fallbacks": {},
}
ABSTRACT_1 = (
    "We forecast the direction of daily Bitcoin returns with gradient boosting. The model reaches an "
    "accuracy of 54.3% on 2019-2021 data, a small but stable edge over a random walk."
)
ABSTRACT_2 = "Transaction fees rose sharply in 2021. We study the “fee market” with a structural model."


def draft(*items: tuple[str, str]) -> EvidenceExtractionDraft:
    return EvidenceExtractionDraft.model_validate(
        {"items": [{"quote": q, "kind": k, "paraphrase": "What the quote says."} for q, k in items]}
    )


def source(key: str, abstract: str | None, title: str = "A paper") -> Source:
    return Source(
        key=key,
        source_db="arxiv",
        external_id=f"2101.000{key[-1]}",
        arxiv_id=f"2101.000{key[-1]}",
        title=title,
        year=2021,
        url=f"https://arxiv.org/abs/2101.000{key[-1]}",
        abstract=abstract,
        read_level="abstract" if abstract else "metadata",
        access_mode="live",
        retrieved_at=datetime(2026, 12, 4, tzinfo=UTC),
    )


# =========================================================================== the check
def test_a_non_verbatim_quote_is_dropped_and_the_kept_ones_are_renumbered():
    answer = draft(
        ("We forecast the direction of daily Bitcoin returns with gradient boosting.", "method"),
        ("The model reaches an accuracy of 54% on 2019-2021 data", "finding"),  # 54.3% in the text
        ("a small but stable edge over a random walk", "finding"),
    )
    kept, dropped = check_evidence(answer, source_key="S03", text=ABSTRACT_1, max_items=5)
    assert [e.id for e in kept] == ["E03-1", "E03-2"]  # no gap where the dropped item was
    assert all(e.verbatim_ok and e.location == "abstract" and e.source_key == "S03" for e in kept)
    assert kept[1].quote == "a small but stable edge over a random walk"
    assert len(dropped) == 1 and dropped[0]["position"] == 2 and dropped[0]["reason"] == "not_verbatim"
    assert "54%" in dropped[0]["quote"]


def test_whitespace_and_unicode_normalisation_but_nothing_looser():
    text = "Accuracy\nreaches 54.3%   on test data. Café owners trade."
    answer = draft(
        ("Accuracy reaches 54.3% on test data.", "finding"),  # line break and spaces differ: fine
        ("Café owners trade.", "background"),  # decomposed é: equal after NFC
        ("accuracy reaches 54.3% on test data.", "finding"),  # case differs: dropped
    )
    kept, dropped = check_evidence(answer, source_key="S01", text=text, max_items=5)
    assert len(kept) == 2 and [d["diagnosis"] for d in dropped] == [
        "differs from the text only in letter case"
    ]


def test_duplicates_and_items_beyond_the_limit_are_dropped_with_their_reason():
    quote = "Transaction fees rose sharply in 2021."
    answer = draft(
        (quote, "finding"),
        (quote, "finding"),
        ("We study the “fee market” with a structural model.", "method"),
    )
    kept, dropped = check_evidence(answer, source_key="S02", text=ABSTRACT_2, max_items=1)
    assert [e.id for e in kept] == ["E02-1"]
    assert [d["reason"] for d in dropped] == ["duplicate", "over_limit"]


@pytest.mark.parametrize(
    ("quote", "diagnosis"),
    [
        ("we study the “fee market”", "letter case"),
        ('We study the "fee market" with', "quote marks or dashes"),
        ("We study the fee market with a structural model", "punctuation or spacing"),
        ("Transaction fees rose ... a structural model.", "ellipsis"),
        ("Fees went up a lot in 2021.", "reworded or joined"),
    ],
)
def test_the_diagnosis_says_how_a_quote_differs(quote, diagnosis):
    assert diagnosis in diagnose_quote(quote, ABSTRACT_2)


# =========================================================================== the stage
def make_gateway(fake: FakeLLM) -> LLMGateway:
    return LLMGateway(backend=fake, capabilities=CAPS, sleep=lambda _s: None, warn=lambda _m: None)


def store_with_sources(sources: list[Source]) -> RunStore:
    store = start_run(Brief(task_id="DEV-01", area="Bitcoin return forecasting"), mode="full")
    store.write_json("sources.json", sources, schema=list[Source])
    return store


def answers(request: llm.BackendRequest) -> dict[str, Any]:
    text = request.messages[0][1]
    if "gradient boosting" in text:
        return draft(
            ("We forecast the direction of daily Bitcoin returns with gradient boosting.", "method"),
            ("The model reaches an accuracy of 54.3% on 2019-2021 data", "finding"),
            ("Accuracy was 54.3%, beating a random walk.", "finding"),  # not in the text
        ).model_dump()
    return draft(
        ("Transaction fees rose sharply in 2021.", "finding"), ("structural model", "method")
    ).model_dump()


def test_read_keeps_only_verbatim_evidence_and_reports_the_rest():
    store = store_with_sources([source("S01", ABSTRACT_1), source("S02", None), source("S03", ABSTRACT_2)])
    fake = FakeLLM({"evidence_extract": answers})
    result = run_read(store, make_gateway(fake))
    assert fake.calls == 2  # S02 has no abstract: no call
    evidence = store.read_json(EVIDENCE_FILE, list[Evidence])
    assert [e.id for e in evidence] == ["E01-1", "E01-2", "E03-1", "E03-2"] == [e.id for e in result.evidence]
    assert all(e.verbatim_ok for e in evidence)
    report = store.read_json(EVIDENCE_REPORT_FILE)
    totals = report["totals"]
    assert totals["kept"] == 4 and totals["dropped"] == 1 and totals["with_abstract"] == 2
    assert totals["kept_per_source_with_abstract"] == 2.0 and totals["all_kept_verbatim"] is True
    rows = {row["key"]: row for row in report["per_source"]}
    assert rows["S02"]["has_abstract"] is False and rows["S02"]["returned"] == 0
    assert (rows["S01"]["returned"], rows["S01"]["kept"], rows["S01"]["dropped"]) == (3, 2, 1)
    assert report["dropped"][0]["quote"] == "Accuracy was 54.3%, beating a random walk."
    failure = read_jsonl(config.failures_file())
    assert len(failure) == 1 and failure[0]["type"] == "evidence_not_verbatim"
    assert failure[0]["detected_by"] == "guard" and failure[0]["run_id"] == store.run_id
    assert failure[0]["evidence_path"] == f"runs/{store.run_id}/{EVIDENCE_REPORT_FILE}"
    lines = store.read_jsonl(CALLS_FILE, CallRecord)
    assert {(c.node, c.role, c.prompt_id) for c in lines} == {("read", "judge", "evidence_extract@v1")}
    stage = store.read_manifest().stage_status["read"]
    assert stage.status == "done" and set(stage.outputs) == {EVIDENCE_FILE, EVIDENCE_REPORT_FILE}
    messages = [e.message for e in store.read_events()]
    assert "S02 has no abstract: no evidence (read level metadata)" in messages
    assert "S01: 2 evidence item(s) kept, 1 dropped (not_verbatim)" in messages


def test_read_is_reused_and_a_replayed_failure_is_not_logged_twice():
    sources = [source("S01", ABSTRACT_1)]
    fake = FakeLLM({"evidence_extract": answers})
    first = store_with_sources(sources)
    run_read(first, make_gateway(fake))
    again = run_read(first, make_gateway(fake))
    assert again.reused and fake.calls == 1
    second = store_with_sources(sources)  # another run, same sources: the call is a cache hit
    run_read(second, make_gateway(fake))
    assert fake.calls == 1 and len(read_jsonl(config.failures_file())) == 1


def test_a_failed_extraction_fails_the_stage_and_says_which_source():
    store = store_with_sources([source("S01", ABSTRACT_1)])
    fake = FakeLLM({"evidence_extract": answers}).fail_on_call(1, ModelAuthenticationError("bad key"))
    with pytest.raises(ReadError, match="S01"):
        run_read(store, make_gateway(fake))
    assert store.read_manifest().stage_status["read"].status == "failed"
    assert not store.exists(EVIDENCE_FILE)
