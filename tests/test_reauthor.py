"""Tests for strategy R (build step 09C): claim cards, candidates, checks, ranking, audit, the chain's
records, and the ``revise --keep-going`` experiment switch. No network and no real model: FakeLLM answers
every call, and the human example paragraphs are made up in a temporary folder.

The fake judge writes one card per sentence whose claim is the sentence itself (marker and final period
removed), so the fake writer can rebuild the paragraph from the cards it is shown. By default its three
candidates are the paragraph with its sentences in reverse order: the same numbers, markers, terms and
words, a different text, and the same style score.
"""

from __future__ import annotations

import io
import json
import math
import re
from pathlib import Path
from typing import Any

import pytest

from papertrail import cli, config, human_refs, llm
from papertrail.nodes import reauthor, run_data
from papertrail.nodes.revision import terms_in
from papertrail.nodes.style_loop import (
    ChainConflict,
    ReviseArgumentError,
    RevisionOptions,
    _stop_after,
    read_loop_report,
    revision_protected_terms,
    run_revision_chain,
)
from papertrail.refs_command import run_refs_attribution, run_refs_check
from papertrail.revise_command import run_revise_command
from papertrail.schemas import ClaimCardDraft, LoopReport
from papertrail.store import RunStore
from papertrail.text import CITE_RE, cite_keys, split_sentences, word_count
from tests.fake_llm import FakeLLM
from tests.samples import make_loop_report, make_round, make_style_score
from tests.test_draft import make_gateway
from tests.test_revise import INTRO, INTRO_FIXED, V0_TEXTS, failures, generic_text_of, revisable_store

BLOCKS = [
    "abstract-p1",
    "introduction-p1",
    "related_work-p1",
    "related_work-p2",
    "related_work-p3",
    "methodology-p1",
    "experiments-p1",
    "conclusion-p1",
]


# =========================================================================== human example paragraphs
def filler(seed: str, words: int = 90) -> str:
    """A made-up paragraph of ``words`` words, different for every seed. Letters only: a digit inside a
    word would count as a number for the quality guard."""
    stem = "".join(chr(97 + int(c)) if c.isdigit() else c for c in seed.lower())
    tokens = [f"{stem}{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(words - 1)]
    return " ".join(tokens) + f" {stem}end."


def ref_text(row_id: str) -> str:
    """The default text of a reference paragraph made by :func:`make_refs`."""
    return filler(row_id)


def make_refs(
    root: Path,
    *,
    calib: dict[str, tuple[str, str]] | None = None,
    study: dict[str, tuple[str, str]] | None = None,
    licence: str = "CC BY 4.0",
    texts: dict[str, str] | None = None,
) -> Path:
    """A human_refs folder. ``calib`` / ``study`` map an id to (section type, paper); default: two calib
    paragraphs per section type from three papers and one study paragraph."""
    calib = calib or {
        "H001": ("introduction", "paper-a"),
        "H002": ("introduction", "paper-b"),
        "H003": ("related_work", "paper-b"),
        "H004": ("related_work", "paper-c"),
        "H005": ("methodology", "paper-a"),
        "H006": ("methodology", "paper-c"),
    }
    study = study if study is not None else {"H101": ("introduction", "paper-a")}
    texts = texts or {}
    rows = [",".join(human_refs.MANIFEST_COLUMNS)]
    for split, entries in (("calib", calib), ("study", study)):
        (root / split).mkdir(parents=True, exist_ok=True)
        for row_id, (section_type, paper) in entries.items():
            text = texts.get(row_id, ref_text(row_id))
            (root / split / f"{row_id}.txt").write_text(text, encoding="utf-8")
            rows.append(
                f"{row_id},{split},Title of {paper},A. Author; B. Author,2019,Journal,"
                f"https://doi.org/10.0000/{paper},2019-06-14,{licence},{'2026-12-07' if licence else ''},"
                f"{section_type},Section 1 paragraph 2,90,{split}/{row_id}.txt"
            )
    (root / human_refs.MANIFEST_FILE).write_text("\n".join(rows) + "\n", encoding="utf-8")
    return root


@pytest.fixture
def refs(tmp_path) -> Path:
    return make_refs(tmp_path / "human_refs")


def options_for(refs: Path, **overrides: Any) -> RevisionOptions:
    return RevisionOptions(human_refs_dir=refs, **overrides)


# =========================================================================== fake judge and writer
def prompt_text(request: llm.BackendRequest) -> str:
    return request.messages[0][1]


def card_for(number: int, sentence: str) -> dict[str, Any]:
    markers = CITE_RE.findall(sentence)
    claim = CITE_RE.sub("", sentence).strip().rstrip(".").strip()
    return {
        "n": number,
        "claim": claim,
        "cite": " ".join(markers),
        "numbers": re.findall(r"\d[\d,.]*%?", claim),
        "status": "prior_work" if markers else "our_plan",
        "certainty": "states" if markers else "planned",
    }


def cards_answer(request: llm.BackendRequest) -> dict[str, Any]:
    """One faithful card per numbered sentence of every paragraph in the request."""
    paragraphs = []
    for block_id, body in re.findall(
        r"^\[([a-z_]+-p\d+)\]\n(.*?)(?=\n\n|\Z)", prompt_text(request), re.S | re.M
    ):
        sentences = [line.split(". ", 1)[1] for line in body.strip().splitlines() if line.strip()]
        cards = [card_for(n, s) for n, s in enumerate(sentences, start=1)]
        paragraphs.append({"paragraph_id": block_id, "cards": cards})
    return {"paragraphs": paragraphs}


def sentences_from_cards(request: llm.BackendRequest) -> list[str]:
    """The original sentences, rebuilt from the card lines of a ``reauthor_write`` request."""
    lines = re.findall(r"^\d+\. (.*?) \| status: .*? \| cite: (.*?) \| numbers: ", prompt_text(request), re.M)
    return [f"{claim}{'' if cite == 'none' else ' ' + cite}." for claim, cite in lines]


def block_of(request: llm.BackendRequest) -> str:
    """The block id a ``reauthor_write`` request is about (found by its sentences in the test's v0)."""
    paragraph = " ".join(sentences_from_cards(request))
    for name, text in V0_TEXTS.items():
        for index, block in enumerate(text.split("\n\n"), start=1):
            if " ".join(block.split()) == paragraph:
                return f"{name}-p{index}"
    raise AssertionError(f"no paragraph of the test's v0 has these cards: {paragraph!r}")


def reversed_paragraph(request: llm.BackendRequest) -> str:
    return " ".join(reversed(sentences_from_cards(request)))


def writer(rewrites: dict[str, list[str]] | None = None):
    """Three candidates per paragraph: those given for its block id in ``rewrites``, padded with the paragraph
    in reverse sentence order."""
    rewrites = rewrites or {}

    def answer(request: llm.BackendRequest) -> dict[str, str]:
        default = reversed_paragraph(request)
        texts = [*rewrites.get(block_of(request), []), default, default, default][:3]
        return {f"candidate_{n}": text for n, text in enumerate(texts, start=1)}

    return answer


def items_of(request: llm.BackendRequest) -> list[tuple[str, str]]:
    """(item id, rewrite) of a ``reauthor_audit`` request."""
    return re.findall(
        r'^Item (\S+)\nOriginal paragraph:\n""".*?"""\nClaim cards:\n.*?\nRewrite:\n"""(.*?)"""',
        prompt_text(request),
        re.S | re.M,
    )


def auditor(fail: dict[str, str] | None = None, *, skip: tuple[str, ...] = ()):
    """Pass every item, except: an item whose rewrite contains a key of ``fail`` gets that check false; ids in
    ``skip`` get no answer."""
    fail = fail or {}

    def answer(request: llm.BackendRequest) -> dict[str, Any]:
        items = []
        for item_id, rewrite in items_of(request):
            if item_id in skip:
                continue
            checks = dict.fromkeys(reauthor.REAUTHOR_AUDIT_CHECKS, True)
            issues = []
            for marker, check in fail.items():
                if marker in rewrite:
                    checks[check] = False
                    issues.append(f"{check} broken for the test")
            items.append({"item_id": item_id, **checks, "issues": issues})
        return {"items": items}

    return answer


def answers(*, cards: Any = None, write: Any = None, audit: Any = None) -> FakeLLM:
    return FakeLLM(
        {
            "reauthor_cards": cards if cards is not None else cards_answer,
            "reauthor_write": write if write is not None else writer(),
            "reauthor_audit": audit if audit is not None else auditor(),
        }
    )


def run_r(store: RunStore, fake: FakeLLM, refs: Path, rounds: int = 1, **kwargs: Any):
    return run_revision_chain(store, make_gateway(fake), "R", rounds, options=options_for(refs), **kwargs)


def candidates_file(store: RunStore, block_id: str, number: int = 1, chain: str = "R") -> dict[str, Any]:
    return store.read_json(f"chains/{chain}/candidates/r{number}/{block_id}.json")


def by_prompt(fake: FakeLLM, prompt_id: str) -> list[llm.BackendRequest]:
    return [request for request in fake.requests if request.prompt_id == prompt_id]


# =========================================================================== a whole round
def test_round_one_rewrites_every_paragraph_and_writes_the_chain_layout(refs):
    store = revisable_store()
    fake = answers(write=writer({"introduction-p1": [INTRO_FIXED]}))
    result = run_r(store, fake, refs)
    report = read_loop_report(store, "R")
    assert report.strategy == "R" and report.status == "done" and report.stop_reason == "max_rounds"
    assert report.final_version_id == "R-v1" and result.final_version.version_id == "R-v1"
    (record,) = report.rounds
    assert record.outcome == "accepted" and record.version_accepted is True
    assert [item["target"] for item in record.work_items] == BLOCKS
    assert record.candidates == 8 and record.accepted == 8 and record.rejected == 0
    assert record.candidates_generated == 24 and record.candidates_passed_checks == 24
    assert record.score_after.density < record.score_before.density  # "In recent years" is gone
    assert record.rewrite_ratio is not None and 0 < record.rewrite_ratio <= 1
    assert record.audit_file == "chains/R/audit/reauthor_r1.json"
    # one cards call and one audit call per section, one writer call per paragraph
    assert len(by_prompt(fake, "reauthor_cards")) == 6
    assert len(by_prompt(fake, "reauthor_write")) == 8
    assert len(by_prompt(fake, "reauthor_audit")) == 6
    version = store.read_version("R-v1", folder="chains/R/versions")
    assert version.strategy == "R" and version.accepted and version.parent_id == "v0"
    assert [b.id for s in version.sections for b in s.blocks] == BLOCKS  # paragraphs stay in their place
    assert version.section("introduction").blocks[0].text == INTRO_FIXED
    for name in V0_TEXTS:
        cards = store.read_json(f"chains/R/cards/r1/{name}.json")
        assert cards["strategy"] == "R" and all(p["cards"] for p in cards["paragraphs"].values())
    intro = candidates_file(store, "introduction-p1")
    assert intro["accepted_candidate"] == 1 and len(intro["candidates"]) == 3
    assert intro["original_v0"] == INTRO and len(intro["exemplars"]) == 2
    assert [c["status"] for c in intro["candidates"]] == ["accepted", "not_audited", "not_audited"]
    audit = store.read_json("chains/R/audit/reauthor_r1.json")
    assert set(audit["sections"]) == set(V0_TEXTS) and audit["sections"]["introduction"][0]["pass"] == 1
    settings = report.settings
    assert settings["candidates_per_paragraph"] == 3 and settings["max_audits_per_paragraph"] == 2
    assert settings["exemplar_pool"]["introduction"] == ["H001", "H002"]
    assert set(settings["prompts"]) == {"reauthor_cards", "reauthor_write", "reauthor_audit", "check_retry"}
    assert store.read_manifest().stage_status["style_loop/R"].status == "done"
    assert failures() == []  # nothing was rejected


def test_every_accepted_paragraph_keeps_the_numbers_and_the_citation_keys_of_the_original(refs):
    store = revisable_store()
    run_r(store, answers(), refs)
    v0 = run_data.read_v0(store)
    version = store.read_version("R-v1", folder="chains/R/versions")
    for old, new in zip(v0.sections, version.sections, strict=True):
        for before, after in zip(old.blocks, new.blocks, strict=True):
            assert before.text != after.text
            assert reauthor.number_counts(after.text) == reauthor.number_counts(before.text)
            assert sorted(cite_keys(after.text)) == sorted(cite_keys(before.text))


def test_the_writer_gets_cards_examples_and_constraints_but_never_the_old_sentences(refs):
    store = revisable_store()
    protected = revision_protected_terms(store)

    def terse_cards(request: llm.BackendRequest) -> dict[str, Any]:
        answer = cards_answer(request)
        for paragraph in answer["paragraphs"]:
            for card in paragraph["cards"]:
                kept = " ".join([*card["numbers"], *terms_in(card["claim"], protected)])  # what code checks
                card["claim"] = f"note {card['n']} of {paragraph['paragraph_id']} {kept}".strip()
        return answer

    fixed = {f"candidate_{n}": "A candidate that fits no paragraph." for n in (1, 2, 3)}
    fake = answers(cards=terse_cards, write=fixed)
    result = run_r(store, fake, refs)
    assert result.report.stop_reason == "no_accepted_changes"
    requests = {
        re.search(r"Claim cards:\n1\. note 1 of (\S+)", prompt_text(r)).group(1): prompt_text(r)  # type: ignore[union-attr]
        for r in by_prompt(fake, "reauthor_write")
    }
    assert set(requests) == set(BLOCKS)
    intro = requests["introduction-p1"]
    for sentence in split_sentences(INTRO):
        assert CITE_RE.sub("", sentence).strip() not in intro  # the old wording is not shown
    assert "Section: Introduction. This is paragraph 1 of 1 in the section." in intro
    assert "nothing; this is the first paragraph of the section" in intro
    assert "nothing; this is the last paragraph of the section" in intro
    assert "exactly as written on its card: 54.3%, 1,000" in intro
    assert "Allowed markers: [@S01]. No other marker anywhere." in intro
    terms = terms_in(INTRO, revision_protected_terms(store))
    assert "LSTM" in terms and f"Keep these terms unchanged: {', '.join(terms)}\n" in intro
    assert ref_text("H001") in intro and ref_text("H002") in intro  # the two introduction examples
    words = word_count(INTRO)
    low, high = config.REAUTHOR_PROMPT_LENGTH_RATIO  # asked for inside the guard's 0.75-1.30
    assert (low, high) == (0.95, 1.20)
    assert f"Between {math.ceil(words * low)} and {math.floor(words * high)} words." in intro
    assert reauthor.AVOID_HEADER not in intro  # round 1 has nothing to avoid
    middle = requests["related_work-p2"]
    assert "The paragraph before it is about: note 1 of related_work-p1" in middle
    assert "The paragraph after it is about: note 1 of related_work-p3" in middle
    assert ref_text("H003") in middle and ref_text("H004") in middle  # related-work examples


# =========================================================================== claim cards
def test_card_problems_names_a_wrong_count_a_wrong_marker_and_a_missing_number():
    sentences = ["An LSTM reached 54.3% on 1,000 days [@S01].", "We plan an ablation."]
    good = [ClaimCardDraft.model_validate(card_for(n, s)) for n, s in enumerate(sentences, start=1)]
    assert reauthor.card_problems("introduction-p1", sentences, good) == []
    assert "1 card(s) for 2 sentence(s)" in reauthor.card_problems("introduction-p1", sentences, good[:1])[0]
    moved = [good[0].model_copy(update={"cite": ""}), good[1].model_copy(update={"cite": "[@S01]"})]
    problems = reauthor.card_problems("introduction-p1", sentences, moved)
    assert len(problems) == 2 and "sentence 1 has [@S01]" in problems[0] and "no marker" in problems[1]
    dropped = [good[0].model_copy(update={"claim": "An LSTM did well", "numbers": ["54.3%"]}), good[1]]
    (problem,) = reauthor.card_problems("introduction-p1", sentences, dropped)
    assert "the number(s) 1000 of sentence 1 are not on the card" in problem
    renumbered = [good[0], good[1].model_copy(update={"n": 5})]
    assert "card 2 has n = 5" in reauthor.card_problems("introduction-p1", sentences, renumbered)[0]
    # a protected term or an acronym of the sentence must be on its card, word for word
    reworded = [
        good[0].model_copy(update={"claim": "A recurrent network reached 54.3% on 1,000 days"}),
        good[1],
    ]
    (problem,) = reauthor.card_problems("introduction-p1", sentences, reworded, ["ablation"])
    assert "the term(s) LSTM of sentence 1 are not in the claim" in problem
    dropped_term = [good[0], good[1].model_copy(update={"claim": "We plan a comparison"})]
    (problem,) = reauthor.card_problems("introduction-p1", sentences, dropped_term, ["ablation"])
    assert "the term(s) ablation of sentence 2" in problem
    assert reauthor.card_problems("introduction-p1", sentences, dropped_term) == []  # not protected: fine
    # planned work recorded as a plain statement is how "we will compare" became "are compared"
    stated = [good[0], good[1].model_copy(update={"certainty": "states"})]
    (problem,) = reauthor.card_problems("introduction-p1", sentences, stated)
    assert "status is our_plan but certainty is 'states'" in problem
    hedged = [good[0], good[1].model_copy(update={"certainty": "may"})]
    assert reauthor.card_problems("introduction-p1", sentences, hedged) == []


def test_cards_that_still_do_not_match_after_one_re_ask_leave_the_paragraph_as_it_is(refs):
    store = revisable_store()

    def merged(request: llm.BackendRequest) -> dict[str, Any]:
        answer = cards_answer(request)
        for paragraph in answer["paragraphs"]:
            if paragraph["paragraph_id"] == "related_work-p2":
                paragraph["cards"] = paragraph["cards"][:1]  # two sentences merged into one card, twice
        return answer

    fake = answers(cards=merged)
    result = run_r(store, fake, refs)
    record = result.report.rounds[0]
    assert record.accepted == 7 and record.rejected == 1
    assert record.rejection_reasons == {"cards_mismatch": 1}
    related = [r for r in by_prompt(fake, "reauthor_cards") if "[related_work-p1]" in prompt_text(r)]
    assert len(related) == 2  # asked once, re-asked once with the problem
    assert "1 card(s) for 2 sentence(s)" in related[1].messages[2][1]
    assert len(by_prompt(fake, "reauthor_write")) == 7  # no candidates without cards
    version = store.read_version("R-v1", folder="chains/R/versions")
    assert version.section("related_work").blocks[1].text == V0_TEXTS["related_work"].split("\n\n")[1]
    cards = store.read_json("chains/R/cards/r1/related_work.json")
    assert cards["paragraphs"]["related_work-p2"]["cards"] is None
    assert cards["paragraphs"]["related_work-p1"]["cards"]  # the other paragraphs of the section go on
    (decision,) = [d for d in record.decisions if not d.accepted]
    assert decision.target == "related_work-p2" and decision.guard["reason_codes"] == ["cards_mismatch"]
    rejected = store.read_json("chains/R/rejected/r1-related_work-p2.json")
    assert rejected["reason_codes"] == ["cards_mismatch"] and rejected["candidate"] == ""
    (failure,) = failures()
    assert failure["type"] == "other" and "cards_mismatch" in failure["summary"]
    # a neighbour without cards has no gist to offer
    after = [r for r in by_prompt(fake, "reauthor_write") if block_of(r) == "related_work-p1"]
    assert "The paragraph after it is about: not available" in prompt_text(after[0])


# =========================================================================== deterministic checks
def test_a_candidate_that_copies_six_words_of_an_example_is_rejected(refs):
    store = revisable_store()
    copied = " ".join(ref_text("H001").split()[10:16])  # six consecutive words of example H001
    abstract = V0_TEXTS["abstract"]
    bad = abstract.replace("We plan a", f"As in {copied.upper()}, we plan a")
    fake = answers(write=writer({"abstract-p1": [bad]}))
    result = run_r(store, fake, refs)
    record = candidates_file(store, "abstract-p1")
    first, second, _third = record["candidates"]
    assert first["status"] == "rejected" and reauthor.EXEMPLAR_OVERLAP in first["reason_codes"]
    assert first["checks"]["exemplar_overlap"] == {"H001": [copied]}
    assert second["status"] == "accepted" and record["accepted_candidate"] == 2
    assert result.report.rounds[0].candidates_passed_checks == 23
    (failure,) = failures()
    assert failure["type"] == "revision_rejected_hard" and "guard:exemplar_overlap" in failure["summary"]
    assert failure["evidence_path"].endswith("chains/R/candidates/r1/abstract-p1.json")


def test_exemplar_overlap_ignores_case_and_punctuation_and_needs_six_words():
    exemplar = "Prices move with news, sentiment and volume; yet models rarely agree on which matters."
    assert human_refs.exemplar_overlap("Prices move with news and sentiment.", exemplar) == []  # five words
    assert human_refs.exemplar_overlap("PRICES MOVE - with news: sentiment and volume!", exemplar) == [
        "prices move with news sentiment and volume"
    ]
    assert human_refs.exemplar_overlap("Volume and sentiment move prices with news.", exemplar) == []
    marked = "Prices move with news, sentiment [@S01] and volume."
    assert human_refs.exemplar_overlap(marked, exemplar) != []  # a citation marker does not hide a copy


def test_candidates_that_change_a_number_or_drop_a_citation_are_rejected_by_the_guard(refs):
    store = revisable_store()
    reversed_intro = " ".join(reversed(split_sentences(INTRO)))
    fake = answers(
        write=writer(
            {
                "introduction-p1": [
                    reversed_intro.replace("54.3%", "55.3%"),
                    reversed_intro.replace(" [@S01]", ""),
                    INTRO,  # the current text again
                ]
            }
        )
    )
    result = run_r(store, fake, refs)
    record = candidates_file(store, "introduction-p1")
    codes = [c["reason_codes"] for c in record["candidates"]]
    assert "guard:numbers" in codes[0] and "guard:citations" in codes[1] and codes[2] == ["unchanged"]
    assert record["accepted_candidate"] is None
    round_record = result.report.rounds[0]
    assert round_record.accepted == 7 and round_record.rejection_reasons["guard:numbers"] == 1
    version = store.read_version("R-v1", folder="chains/R/versions")
    assert version.section("introduction").blocks[0].text == INTRO  # the paragraph is kept
    rejected = store.read_json("chains/R/rejected/r1-introduction-p1.json")
    assert rejected["original"] == INTRO and rejected["candidate"] and rejected["target"] == "introduction-p1"
    assert len([f for f in failures() if "introduction-p1" in f["summary"]]) == 3  # one line per candidate


# =========================================================================== ranking and audit
def test_the_candidate_with_the_lowest_section_density_is_audited_first_and_a_worse_one_is_dropped(refs):
    store = revisable_store()
    reversed_intro = " ".join(reversed(split_sentences(INTRO)))
    worse = reversed_intro.replace("An LSTM on", "It is important to note that an LSTM on")
    fake = answers(write=writer({"introduction-p1": [worse, reversed_intro, INTRO_FIXED]}))
    run_r(store, fake, refs)
    record = candidates_file(store, "introduction-p1")
    first, second, third = record["candidates"]
    assert first["reason_codes"] == ["no_gain"] and first["rank"] is None
    assert first["section_density_after"] > first["section_density_before"]
    assert third["rank"] == 1 and second["rank"] == 2  # the lowest density first
    assert third["section_density_after"] < second["section_density_after"]
    assert record["accepted_candidate"] == 3 and third["audited"] and not second["audited"]


def test_a_failed_audit_moves_on_to_the_next_ranked_candidate_and_stops_after_two(refs):
    store = revisable_store()
    intro = " ".join(reversed(split_sentences(INTRO)))
    method = " ".join(reversed(split_sentences(V0_TEXTS["methodology"])))
    fake = answers(
        write=writer(
            {
                "introduction-p1": [INTRO_FIXED, intro, intro],  # rank 1 fails the audit, rank 2 passes
                "methodology-p1": [method, method, method],  # every audited candidate fails
            }
        ),
        # "researchers. An LSTM" only occurs in INTRO_FIXED (the reversed text ends on "researchers.")
        audit=auditor(
            {"researchers. An LSTM": "certainty_preserved", "window only. We will train": "claims_present"}
        ),
    )
    result = run_r(store, fake, refs)
    record = result.report.rounds[0]
    intro_record = candidates_file(store, "introduction-p1")
    first, second, _third = intro_record["candidates"]
    assert first["rank"] == 1 and first["reason_codes"] == ["audit:certainty"] and first["audited"]
    assert second["rank"] == 2 and second["status"] == "accepted" and intro_record["accepted_candidate"] == 2
    method_record = candidates_file(store, "methodology-p1")
    statuses = [(c["status"], c["audited"]) for c in method_record["candidates"]]
    assert statuses == [("rejected", True), ("rejected", True), ("not_audited", False)]  # at most two audits
    assert method_record["accepted_candidate"] is None
    assert record.rejection_reasons == {"audit:claims": 1} and record.accepted == 7
    audit = store.read_json("chains/R/audit/reauthor_r1.json")
    assert [entry["pass"] for entry in audit["sections"]["introduction"]] == [1, 2]
    assert [entry["pass"] for entry in audit["sections"]["abstract"]] == [1]
    audit_failures = [f for f in failures() if f["type"] == "revision_rejected_audit"]
    assert len(audit_failures) == 3 and all(f["detected_by"] == "audit" for f in audit_failures)


def test_an_item_the_audit_does_not_answer_is_re_asked_once_and_then_rejected(refs):
    store = revisable_store()
    conclusion = " ".join(reversed(split_sentences(V0_TEXTS["conclusion"])))
    second = conclusion.replace("show whether", "show if")  # another text: its audit is another request
    fake = answers(
        write=writer({"conclusion-p1": [conclusion, second]}), audit=auditor(skip=("conclusion-p1",))
    )
    result = run_r(store, fake, refs)
    record = candidates_file(store, "conclusion-p1")
    assert [c["reason_codes"] for c in record["candidates"][:2]] == [["audit:missing"], ["audit:missing"]]
    assert result.report.rounds[0].rejection_reasons == {"audit:missing": 1}
    asked = [r for r in by_prompt(fake, "reauthor_audit") if "Item conclusion-p1" in prompt_text(r)]
    assert len(asked) == 4  # two passes, each asked and re-asked once


def test_ids_that_come_back_with_the_label_around_them_are_still_matched(refs):
    """The revision audit of strategies O and G lost every verdict when the judge answered 'Pair 1
    (Introduction, paragraph 2)' for pair 1 (dev runs of 2026-12-08). R reads the block id out of whatever
    surrounds it, for the cards and for the audit."""
    assert reauthor.block_id_in("[introduction-p1]") == "introduction-p1"
    assert reauthor.block_id_in("Item related_work-p12 (Related Work)") == "related_work-p12"
    assert reauthor.block_id_in(" no id here ") == "no id here"
    store = revisable_store()

    def labelled_cards(request: llm.BackendRequest) -> dict[str, Any]:
        answer = cards_answer(request)
        for paragraph in answer["paragraphs"]:
            paragraph["paragraph_id"] = f"[{paragraph['paragraph_id']}]"
        return answer

    def labelled_audit(request: llm.BackendRequest) -> dict[str, Any]:
        answer = auditor()(request)
        for item in answer["items"]:
            item["item_id"] = f"Item {item['item_id']} (rewrite)"
        return answer

    fake = answers(cards=labelled_cards, audit=labelled_audit)
    result = run_r(store, fake, refs)
    record = result.report.rounds[0]
    assert record.accepted == 8 and record.rejection_reasons == {}
    assert (
        len(by_prompt(fake, "reauthor_cards")) == 6 and len(by_prompt(fake, "reauthor_audit")) == 6
    )  # no re-ask


# =========================================================================== version rule and stopping
def test_a_round_without_gain_keeps_its_version_and_stops_the_chain_with_plateau(refs):
    """Step 09C, part C, steps 7 and 8: the version did not raise D, so it is accepted; the gain is below 3%,
    so the chain stops with 'plateau' and that version is the final one."""
    store = revisable_store()
    fake = answers()  # reversed sentences: the same style score
    result = run_r(store, fake, refs, rounds=3)
    report = result.report
    assert report.stop_reason == "plateau" and len(report.rounds) == 1
    (record,) = report.rounds
    assert record.outcome == "accepted" and record.version_accepted is True
    assert record.score_after.density == record.score_before.density
    assert report.final_version_id == "R-v1" and result.final_version.accepted
    assert report.min_gain == config.REVISION_MIN_GAIN
    # the archived chain is reported again without any call, also when more rounds are asked for
    calls = fake.calls
    again = run_r(store, fake, refs, rounds=5)
    assert again.reused and fake.calls == calls


def test_a_version_with_more_weighted_issues_is_archived_as_not_accepted_and_logged(refs, monkeypatch):
    store = revisable_store()

    def rank_without_the_density_rule(works, blocks, cfg):
        for work in works:
            for rank, attempt in enumerate([a for a in work.attempts if a.passed], start=1):
                attempt.rank, attempt.density_before, attempt.density_after = rank, 0.0, 0.0

    monkeypatch.setattr(reauthor, "rank_section", rank_without_the_density_rule)
    reversed_intro = " ".join(reversed(split_sentences(INTRO)))
    worse = reversed_intro.replace("An LSTM on", "It is important to note that an LSTM on")
    result = run_r(store, answers(write=writer({"introduction-p1": [worse]})), refs, rounds=2)
    report = result.report
    (record,) = report.rounds
    assert record.outcome == "plateau" and record.version_accepted is False
    assert record.score_after.weighted_total > record.score_before.weighted_total
    assert report.stop_reason == "plateau" and report.final_version_id == "v0"
    assert not store.read_version("R-v1", folder="chains/R/versions").accepted
    (failure,) = [f for f in failures() if f["type"] == "score_regression"]
    assert "Strategy R round 1: the weighted issues of the full text rose" in failure["summary"]


def test_a_tighter_version_with_no_more_issues_is_kept_although_its_density_rises(refs):
    """Dev runs of 2026-12-08 (S-005, D-108): on DEV-01 twelve of sixteen paragraphs were accepted, the
    weighted issues fell from 21.5 to 21.0, the text got 107 words shorter, D rose from 10.59 to 10.91 and
    the whole version was thrown away. The version rule now compares the weighted issue count."""
    store = revisable_store()
    shorter = (
        "Each model will use the same walk-forward protocol, with hyperparameters tuned inside each "
        "training window. We will train one model per feature set on daily data."
    )
    result = run_r(store, answers(write=writer({"methodology-p1": [shorter]})), refs, rounds=2)
    report = result.report
    (record,) = report.rounds
    assert record.score_after.weighted_total == record.score_before.weighted_total
    assert record.score_after.words < record.score_before.words
    assert record.score_after.density > record.score_before.density  # fewer words, the same issues
    assert record.outcome == "accepted" and record.version_accepted is True
    # the chain still stops (D did not gain 3%), and this version is the final one
    assert report.stop_reason == "plateau" and report.final_version_id == "R-v1"
    assert store.read_version("R-v1", folder="chains/R/versions").accepted


def test_round_two_takes_only_flagged_or_unaccepted_paragraphs_and_tells_the_writer_what_to_avoid(refs):
    store = revisable_store()
    intro = " ".join(reversed(split_sentences(INTRO)))
    broken = intro.replace("54.3%", "55.3%")
    fake = answers(write=writer({"introduction-p1": [broken, broken, broken]}))
    options = options_for(refs, min_gain=0.0)  # let the second round run although nothing was gained
    result = run_revision_chain(store, make_gateway(fake), "R", 2, options=options)
    first, second = result.report.rounds
    assert first.accepted == 7 and second.parent_id == "R-v1"
    v1 = store.read_version("R-v1", folder="chains/R/versions")
    _, reports = reauthor.score_sections("R-v1", v1.sections, config_values())
    flagged = {
        block.id
        for section in v1.sections
        for index, block in enumerate(section.blocks)
        if any(f.weight > 0 and f.paragraph in (index, -1) for f in reports[section.name].findings)
    }
    targets = [item["target"] for item in second.work_items]
    assert "introduction-p1" in targets  # no candidate was accepted in round 1
    assert set(targets) == flagged | {"introduction-p1"} and len(targets) < len(BLOCKS)
    (item,) = [i for i in second.work_items if i["target"] == "introduction-p1"]
    assert "no candidate was accepted in round 1" in item["why"]
    round_two = [r for r in by_prompt(fake, "reauthor_write")[8:] if block_of(r) == "introduction-p1"]
    text = prompt_text(round_two[0])
    assert reauthor.AVOID_HEADER in text and "- rejected, guard:numbers: numbers changed" in text
    assert re.search(r'^- \w+/\w+: "', text, re.M)  # the linter's finding on the current text
    # cards are anchored on v0: round 2 asks for the same cards and the gateway serves them from its cache
    assert len(by_prompt(fake, "reauthor_cards")) == 6
    assert candidates_file(store, "introduction-p1", 2)["original_v0"] == INTRO


def config_values() -> dict[str, Any]:
    from papertrail.tools.style_lint import resolve_config

    return resolve_config(None)


# =========================================================================== the exemplar pool
def test_strategy_r_refuses_to_run_without_enough_examples_and_says_what_is_missing(tmp_path):
    store = revisable_store()
    short = make_refs(
        tmp_path / "short",
        calib={
            "H001": ("introduction", "paper-a"),
            "H002": ("introduction", "paper-b"),
            "H003": ("related_work", "paper-b"),
            "H005": ("methodology", "paper-a"),
            "H006": ("methodology", "paper-b"),
        },
    )
    fake = answers()
    with pytest.raises(ReviseArgumentError) as error:
        run_r(store, fake, short)
    message = str(error.value)
    assert "section type related_work: 1 usable paragraph(s), 1 more needed" in message
    assert "2 paper(s) among the usable paragraphs, 1 more needed" in message
    assert "eval/human_refs/README.md" in message
    assert fake.calls == 0 and not store.exists("chains/R")  # nothing ran, nothing was written
    out, err = io.StringIO(), io.StringIO()
    code = run_revise_command(
        store.run_id, strategy="R", out=out, err=err, gateway=make_gateway(fake), options=options_for(short)
    )
    assert code == 2 and "1 more needed" in err.getvalue()


def test_paragraphs_without_a_recorded_licence_and_study_paragraphs_are_never_examples(tmp_path):
    unlicensed = make_refs(tmp_path / "unlicensed", licence="")
    pool, report = human_refs.exemplar_pool(unlicensed)
    assert all(not paragraphs for paragraphs in pool.values())
    assert any("license is empty" in note for note in report.notes) and report.ok
    with pytest.raises(human_refs.HumanRefsError, match="without a filled-in licence: H001"):
        human_refs.require_exemplar_pool(unlicensed)
    licensed = make_refs(tmp_path / "licensed", study={"H101": ("related_work", "paper-d")})
    pool, _ = human_refs.exemplar_pool(licensed)
    assert [p.id for p in pool["related_work"]] == ["H003", "H004"]  # H101 is study material


def test_exemplars_are_chosen_deterministically_from_the_section_type(refs):
    pool = human_refs.require_exemplar_pool(refs)
    make_refs(refs, calib={**{f"H00{i}": ("introduction", f"paper-{i}") for i in range(1, 7)}})
    bigger, _ = human_refs.exemplar_pool(refs)
    kwargs = {"run_id": "20261207-000000-x-0000", "section": "conclusion", "paragraph": 2, "round_number": 1}
    first = human_refs.pick_exemplars(bigger, **kwargs)
    assert first == human_refs.pick_exemplars(bigger, **kwargs) and first[0].id != first[1].id
    assert {p.section_type for p in first} == {"introduction"}  # the conclusion is shown introductions
    picks = {
        tuple(p.id for p in human_refs.pick_exemplars(bigger, **{**kwargs, "paragraph": n}))
        for n in range(1, 30)
    }
    assert len(picks) > 3  # other paragraphs get other pairs
    assert {
        p.section_type for p in human_refs.pick_exemplars(pool, **{**kwargs, "section": "experiments"})
    } == {"methodology"}


# =========================================================================== refs check
def test_refs_check_reports_every_problem_without_changing_a_file(tmp_path):
    root = make_refs(
        tmp_path / "refs",
        study={"H101": ("introduction", "paper-a"), "H102": ("methodology", "paper-b")},
        texts={
            "H002": filler("short", 40),  # too short: a collection rule
            "H003": filler("tab", 85)
            + " See Table 2 for details.",  # a numbered reference: a collection rule
            "H101": ref_text("H001"),  # the same text as calib H001: calib and study overlap
        },
    )
    (root / "calib" / "H006.txt").write_bytes(b"\xff\xfe not utf-8")
    (root / "calib" / "H099.txt").write_text(filler("stray"), encoding="utf-8")
    manifest = root / human_refs.MANIFEST_FILE
    manifest.write_text(
        manifest.read_text(encoding="utf-8").replace("study/H102.txt", "study/H777.txt"), encoding="utf-8"
    )
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    report = human_refs.validate(root)
    assert "40 words" in report.problems["H002"][0] and "H002" not in report.unusable
    assert "'Table 2'" in report.problems["H003"][0] and "H003" not in report.unusable
    assert "not UTF-8" in report.problems["H006"][0] and "H006" in report.unusable
    assert "calib and study overlap" in report.problems["H101"][0] and "H101" in report.unusable
    assert "does not exist" in report.problems["H102"][0]
    assert report.problems["calib/H099.txt"] == ["this file is not listed in the manifest"]
    assert {p.id for p in report.usable()} == {"H001", "H002", "H003", "H004", "H005"}
    out, err = io.StringIO(), io.StringIO()
    assert run_refs_check(str(root), out=out, err=err) == 2  # methodology has one usable paragraph left
    assert "collection rule; still usable as an example" in out.getvalue()
    assert "section type methodology: 1 usable paragraph(s)" in err.getvalue()
    assert {p: p.read_bytes() for p in root.rglob("*") if p.is_file()} == before


def test_refs_check_needs_every_manifest_column_and_a_date_before_november_2022(tmp_path):
    root = make_refs(tmp_path / "refs")
    manifest = root / human_refs.MANIFEST_FILE
    text = manifest.read_text(encoding="utf-8")
    manifest.write_text(text.replace("2019-06-14", "2023-01-05", 1), encoding="utf-8")
    report = human_refs.validate(root)
    assert "is not before 2022-11-01" in report.problems["H001"][0] and "H001" in report.unusable
    manifest.write_text(text.replace(",license,", ",licence,"), encoding="utf-8")
    report = human_refs.validate(root)
    assert report.problems["MANIFEST"] == ["column(s) missing: license", "unknown column(s): licence"]
    out, err = io.StringIO(), io.StringIO()
    assert run_refs_check(str(root), out=out, err=err) == 2


def test_the_attribution_file_names_every_paper_with_its_licence(refs):
    out = io.StringIO()
    assert run_refs_attribution(str(refs), out=out, err=io.StringIO()) == 0
    text = (refs / human_refs.ATTRIBUTION_FILE).read_text(encoding="utf-8")
    assert text.count("## Title of paper-") == 3
    assert (
        "- Authors: A. Author; B. Author" in text and "- DOI or URL: https://doi.org/10.0000/paper-a" in text
    )
    assert "- Licence: CC BY 4.0 (checked on 2026-12-07)" in text
    assert "H001 (calib/H001.txt)" in text and "H101 (study/H101.txt)" in text
    assert "7 paragraph(s) with a recorded licence, 0 not cleared" in out.getvalue()


def test_the_repository_reference_paragraphs_pass_the_checks_that_strategy_r_depends_on():
    """The paragraphs shipped in eval/human_refs (when they are there): readable, licensed, not overlapping.
    Skipped on a checkout without them."""
    if not (config.HUMAN_REFS_DIR / human_refs.MANIFEST_FILE).is_file():
        pytest.skip("eval/human_refs/MANIFEST.csv is not in this checkout")
    report = human_refs.validate()
    assert not report.unusable, report.problems
    pool, _ = human_refs.exemplar_pool()
    assert human_refs.pool_shortfalls(pool) == []


# =========================================================================== --keep-going
def toggling(request: llm.BackendRequest) -> str:
    """A generic rewrite that changes every section every round and never changes the style score."""
    text = generic_text_of(request)
    if "drawn lasting interest" in text:
        return text.replace("drawn lasting interest", "drawn sustained interest")
    if "drawn sustained interest" in text:
        return text.replace("drawn sustained interest", "drawn lasting interest")
    return text


def g_fake() -> FakeLLM:
    from tests.test_revise import answers as revise_answers

    return revise_answers(generic=toggling)


def test_keep_going_runs_through_plateaus_from_the_latest_version():
    store = revisable_store()
    result = run_revision_chain(store, make_gateway(g_fake()), "G", 3, keep_going=True)
    report = result.report
    assert report.keep_going is True and report.stop_reason == "max_rounds" and len(report.rounds) == 3
    assert [r.outcome for r in report.rounds] == ["plateau", "plateau", "plateau"]
    assert [r.parent_id for r in report.rounds] == ["v0", "G-v1", "G-v2"]  # each round reads the latest
    assert [r.version_accepted for r in report.rounds] == [False, False, False]  # the rule is still recorded
    assert report.final_version_id == "v0" and result.final_version.version_id == "v0"
    v2 = store.read_version("G-v2", folder="chains/G/versions")
    assert v2.parent_id == "G-v1" and not v2.accepted
    stored = json.loads(store.path("chains/G/loop_report.json").read_text(encoding="utf-8"))
    assert stored["keep_going"] is True
    assert any("went on from it (--keep-going" in f["summary"] for f in failures())


def test_without_keep_going_the_same_chain_stops_at_the_first_plateau_and_is_stored_as_before():
    store = revisable_store()
    result = run_revision_chain(store, make_gateway(g_fake()), "G", 3)
    assert result.report.stop_reason == "plateau" and len(result.report.rounds) == 1
    stored = json.loads(store.path("chains/G/loop_report.json").read_text(encoding="utf-8"))
    # the fields of a loop report and of a round as they were before step 09C: nothing added, nothing renamed
    assert set(stored) == {
        "run_id", "chain", "strategy", "stage", "stage_version", "input_hash", "status", "error",
        "max_rounds", "min_gain", "target_density", "settings", "start_version_id", "start", "rounds",
        "stop_reason",
        "final_version_id", "final", "totals", "updated_at",
    }  # fmt: skip
    assert set(stored["rounds"][0]) == {
        "round", "parent_id", "outcome", "score_before", "score_after", "relative_drop", "work_items",
        "candidates", "accepted", "rejected", "rejection_reasons", "decisions", "version_id",
        "version_accepted", "audit_file", "rejected_files", "cost_usd", "model_calls", "cache_hits",
        "elapsed_s",
    }  # fmt: skip
    assert any(f["summary"].endswith("the chain stopped.") for f in failures())
    assert LoopReport.model_validate(stored).keep_going is False


def test_the_input_hash_of_a_chain_without_keep_going_did_not_change():
    """A chain archived before step 09C must stay reusable: with the switch off, the hash has no new part."""
    from papertrail.nodes.style_loop import chain_input_hash
    from papertrail.tools.style_lint import resolve_config

    store = revisable_store()
    gateway = make_gateway(FakeLLM({}))
    kwargs = {"strategy": "G", "chain": "G", "options": RevisionOptions(), "cfg": resolve_config(None)}
    plain = chain_input_hash(store, gateway, **kwargs)
    assert plain == chain_input_hash(store, gateway, **kwargs, keep_going=False)
    assert plain != chain_input_hash(store, gateway, **kwargs, keep_going=True)


def test_keep_going_still_stops_when_no_candidate_is_accepted_and_refuses_strategy_h():
    from tests.test_revise import answers as revise_answers

    store = revisable_store()
    fake = revise_answers(generic=generic_text_of)  # every section comes back unchanged
    result = run_revision_chain(store, make_gateway(fake), "G", 4, keep_going=True)
    assert result.report.stop_reason == "no_accepted_changes" and len(result.report.rounds) == 1
    with pytest.raises(ReviseArgumentError, match="--keep-going works with strategies O, G, R"):
        run_revision_chain(store, make_gateway(fake), "H", 1, keep_going=True)


def test_a_chain_cannot_switch_keep_going_on_or_off_later():
    store = revisable_store()
    run_revision_chain(store, make_gateway(g_fake()), "G", 2)
    with pytest.raises(ChainConflict, match="was made without --keep-going"):
        run_revision_chain(store, make_gateway(g_fake()), "G", 3, keep_going=True)
    run_revision_chain(store, make_gateway(g_fake()), "G", 2, chain="G5", keep_going=True)
    with pytest.raises(ChainConflict, match="was made with --keep-going"):
        run_revision_chain(store, make_gateway(g_fake()), "G", 3, chain="G5")


def test_a_keep_going_chain_is_extended_from_its_latest_version():
    store = revisable_store()
    fake = g_fake()
    run_revision_chain(store, make_gateway(fake), "G", 2, chain="G5", keep_going=True)
    more = run_revision_chain(store, make_gateway(fake), "G", 4, chain="G5", keep_going=True)
    assert more.new_rounds == [3, 4]
    assert [r.parent_id for r in more.report.rounds] == ["v0", "G5-v1", "G5-v2", "G5-v3"]


def test_keep_going_lets_strategy_r_run_past_a_round_without_gain(refs):
    store = revisable_store()
    result = run_r(store, answers(), refs, rounds=2, keep_going=True)
    report = result.report
    assert report.keep_going and report.stop_reason in ("max_rounds", "no_accepted_changes", "no_work_items")
    assert len(report.rounds) == 2 and report.rounds[1].parent_id == "R-v1"


@pytest.mark.parametrize(
    ("strategy", "outcome", "after", "keep_going", "expected"),
    [
        ("O", "accepted", 9.0, False, None),
        ("O", "plateau", 9.9, False, "plateau"),
        ("O", "plateau", 9.9, True, None),
        ("G", "no_accepted_changes", None, True, "no_accepted_changes"),
        ("R", "accepted", 9.0, False, None),  # gained 10%
        ("R", "accepted", 9.9, False, "plateau"),  # accepted, but below 3%
        ("R", "accepted", 9.9, True, None),
        ("R", "plateau", 10.5, False, "plateau"),  # D rose
        ("R", "no_work_items", None, True, "no_work_items"),
    ],
)
def test_when_a_chain_stops_after_a_round(strategy, outcome, after, keep_going, expected):
    wrote = after is not None
    record = make_round(
        outcome=outcome,
        score_before=make_style_score(density=10.0),
        score_after=make_style_score("X-v1", density=after) if wrote else None,
        version_id="X-v1" if wrote else None,
        version_accepted=(outcome == "accepted") if wrote else None,
    )
    assert _stop_after(record, strategy, 0.03, keep_going) == expected


def test_the_loop_report_contract_allows_the_new_shapes_and_nothing_else():
    plateau = make_round(outcome="plateau", version_accepted=False)
    after = make_round(round=2, parent_id="O-v1", version_id="O-v2", score_after=make_style_score("O-v2"))
    two = {"rounds": [plateau, after], "max_rounds": 2, "final_version_id": "O-v2"}
    with pytest.raises(ValueError, match="yet a later round follows"):
        make_loop_report(**two, final=make_style_score("O-v2"))
    kept = make_loop_report(**two, final=make_style_score("O-v2"), keep_going=True)
    assert kept.model_dump()["keep_going"] is True and "keep_going" not in make_loop_report().model_dump()
    with pytest.raises(ValueError, match="does not stop at a plateau"):
        make_loop_report(
            rounds=[plateau],
            stop_reason="plateau",
            final_version_id="v0",
            final=make_style_score(),
            keep_going=True,
        )
    accepted = make_round(version_id="R-v1", score_after=make_style_score("R-v1"))
    low_gain = {"rounds": [accepted], "stop_reason": "plateau", "max_rounds": 2, "final_version_id": "R-v1"}
    report = make_loop_report(**low_gain, strategy="R", chain="R", final=make_style_score("R-v1"))
    assert report.stop_reason == "plateau"
    with pytest.raises(ValueError, match="must be the outcome of the last round"):
        make_loop_report(**low_gain, strategy="O", final=make_style_score("R-v1"))
    r_round = make_round(candidates_generated=6, candidates_passed_checks=4, rewrite_ratio=0.75)
    assert r_round.model_dump()["rewrite_ratio"] == 0.75 and "rewrite_ratio" not in make_round().model_dump()


# =========================================================================== command line
def test_revise_command_prints_an_r_chain_paragraph_by_paragraph(refs):
    store = revisable_store()
    fake = answers(write=writer({"introduction-p1": [INTRO_FIXED]}))
    out, err = io.StringIO(), io.StringIO()
    code = run_revise_command(
        store.run_id, strategy="R", out=out, err=err, gateway=make_gateway(fake), options=options_for(refs)
    )
    text = out.getvalue()
    assert code == 0, err.getvalue()
    assert "strategy R (full rewrite of every paragraph from its claim cards" in text
    assert "at most 2 round(s)" in text  # the default of strategy R, whatever the run's mode
    assert "Round acceptance (strategy R)" in text and "weighted issue count" in text
    assert (
        "introduction-p1    accepted candidate 1 | candidates: 1 accepted; 2 not_audited; 3 not_audited"
        in text
    )
    assert "Paragraphs 8: accepted 8, kept as they were 0" in text
    assert "Candidates written 24; passed the deterministic checks 24" in text
    assert "Rewrite ratio:" in text and "R-v1: D" in text
    assert "cards/, candidates/" in text and "Final version: R-v" in text


def test_cli_registers_strategy_r_keep_going_and_refs():
    parser = cli.build_parser()
    args = parser.parse_args(["revise", "--run-id", "x", "--strategy", "R", "--rounds", "5", "--keep-going"])
    assert args.strategy == "R" and args.keep_going is True and args.rounds == 5
    assert parser.parse_args(["revise", "--run-id", "x", "--strategy", "G"]).keep_going is False
    assert (
        parser.parse_args(["run", "--brief", "b.yaml", "--mode", "full", "--strategy", "R"]).strategy == "R"
    )
    assert parser.parse_args(["refs", "check"]).action == "check"
    assert parser.parse_args(["refs", "attribution", "--dir", "d"]).dir == "d"
    assert "R" in config.STYLE_STRATEGIES and config.pipeline_revision_rounds("full", "R") == 2
    assert config.pipeline_revision_rounds("quick", "R") == 1


# =========================================================================== the UI reads an R chain as it is
def r_chain_with_a_rejected_paragraph(refs: Path) -> RunStore:
    store = revisable_store()
    broken = " ".join(reversed(split_sentences(INTRO))).replace("54.3%", "55.3%")
    fake = answers(write=writer({"introduction-p1": [broken, broken, broken], "abstract-p1": []}))
    run_r(store, fake, refs)
    return store


def test_the_ui_data_layer_needs_no_special_case_for_an_r_chain(refs):
    """Step 09C, part E: the records of an R chain have the format of an O chain, so the version picker, the
    before/after comparison and the round table read them as they are."""
    from papertrail.ui import data

    store = r_chain_with_a_rejected_paragraph(refs)
    catalog = data.version_catalog(store)
    assert catalog.problems == () and catalog.ids() == ["v0", "R-v1"]
    info = catalog.get("R-v1")
    assert info.strategy == "R" and info.chain == "R" and info.chain_final and info.accepted
    assert info.label == "Full rewrite, round 1 (final)"  # named by what it is (papertrail.ui.wording)
    report = catalog.reports["R"]
    versions = {vid: data.read_version(store, vid) for vid in catalog.ids()}
    edits = data.edits_between(store, catalog, versions, "v0", "R-v1")
    assert [e.target for e in edits] == BLOCKS and sum(e.accepted for e in edits) == 7
    (rejected,) = [e for e in edits if not e.accepted]
    assert rejected.target == "introduction-p1" and rejected.section == "introduction"
    assert "guard:numbers" in rejected.codes and rejected.original == INTRO and "55.3%" in rejected.candidate
    assert rejected.rejected_file == "chains/R/rejected/r1-introduction-p1.json"
    (row,) = data.round_rows(report)
    assert row["Work items"] == 8 and row["Accepted"] == 7 and row["Version"] == "R-v1"
    assert [p["Version"] for p in data.chain_series(report)] == ["v0", "R-v1"]
    assert data.final_version_id(store, catalog)[0] == "R-v1"  # the only finished main chain
    assert data.chain_sort_key("R") < data.chain_sort_key("G") < data.chain_sort_key("R5")
    assert "--strategy R --chain R5" in data.next_step_for("style_loop/R5", store.run_id)
    diff = data.sentence_diff(
        versions["v0"].section("abstract").text, versions["R-v1"].section("abstract").text
    )
    assert diff  # the reordered abstract shows up in the comparison


def test_the_draft_page_shows_an_r_version_with_its_accepted_and_rejected_paragraphs(refs, monkeypatch):
    from papertrail.ui import state, wording
    from tests.test_ui import app, assert_clean, page, texts

    monkeypatch.delenv(config.STYLE_STRATEGY_VAR, raising=False)
    monkeypatch.delenv(state.PASSCODE_VAR, raising=False)
    store = r_chain_with_a_rejected_paragraph(refs)
    at = page(app(store), "draft")
    at.selectbox(key="version_pick").set_value("R-v1").run()
    assert_clean(at)
    assert at.selectbox(key="compare_before").value == "v0"
    shown = texts(at)
    assert at.selectbox(key="version_pick").format_func("R-v1") == "Full rewrite, round 1 (final)"
    assert f"✓ **Kept** · {wording.target_label('abstract-p1')} · round 1" in shown
    why = wording.REASON_TEXT["guard:numbers"]
    assert f"✕ **Rejected** · {wording.target_label('introduction-p1')} · round 1: {why}" in shown
    rejected = next(
        e for e in at.expander if e.label == wording.rejected_expander_label("introduction-p1", 1)
    )
    reasons = "\n".join(m.value for m in rejected.markdown).replace("\\", "")
    assert why in reasons and "numbers changed" in reasons  # the sentence, and what the guard found
    # step 12B: the claim cards of the full rewrite stand next to the box of a hand edit
    from papertrail.ui import data

    cards = data.claim_cards(store, "abstract-p1")
    assert cards and {"n", "claim", "cite", "numbers"} <= set(cards[0])
    at.selectbox(key="edit_block").set_value("abstract-p1").run()
    assert_clean(at)
    shown = texts(at).replace("\\", "")
    assert "**What this paragraph claims**" in shown and str(cards[0]["claim"]) in shown
