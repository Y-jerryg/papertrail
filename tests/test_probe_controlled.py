"""Step 09D: the probe levels that have to keep the content (``papertrail.probe_controlled``, B2 and B3).

Offline: FakeLLM answers the notes, the audit and the fallback sentence; ``httpx.MockTransport`` plays the
base model."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from papertrail import config, probe, probe_controlled, probe_generate
from papertrail import human_refs as refs
from papertrail.llm import BackendRequest
from papertrail.nodes import reauthor
from papertrail.store import RunStore
from papertrail.text import split_sentences
from papertrail.tools import base_model
from tests.fake_llm import FakeLLM
from tests.test_draft import make_gateway
from tests.test_probe import BLOCK, KEPT, SOURCE_TEXT
from tests.test_reauthor import auditor, card_for, make_refs
from tests.test_revise import revisable_store

SENTENCES = split_sentences(SOURCE_TEXT)
NOTES = [
    "tweets 2,500 -> sentiment features: directional accuracy +3.2 points",
    "gains vs technical indicators alone",
]
BASE_ONE = "Sentiment features taken from 2,500 tweets lifted directional accuracy by 3.2 points."
BASE_TWO = "Those gains were measured against technical indicators on their own."


def prompt_of(request: BackendRequest) -> str:
    return request.messages[0][1]


def notes_answer(request: BackendRequest) -> dict[str, Any]:
    """Notes for the probe paragraph; for an example paragraph, the first four words of each sentence."""
    if "2,500" in prompt_of(request):
        return {"notes": [{"n": i, "note": note} for i, note in enumerate(NOTES, start=1)]}
    lines = [line for line in prompt_of(request).splitlines() if line[:1].isdigit() and "(at most" in line]
    return {
        "notes": [
            {"n": i, "note": " ".join(line.split(") ", 1)[1].split()[:4])} for i, line in enumerate(lines, 1)
        ]
    }


@pytest.fixture
def env(tmp_path, monkeypatch) -> RunStore:
    monkeypatch.setattr(config, "PROBE_PARAGRAPH_WORDS", (10, 200))
    monkeypatch.setattr(config, "HUMAN_REFS_DIR", make_refs(tmp_path / "human_refs"))
    store = revisable_store()
    cards = [card_for(i, sentence) for i, sentence in enumerate(SENTENCES, start=1)]
    store.write_json("chains/R-w/cards/r1/related_work.json", {"paragraphs": {BLOCK: {"cards": cards}}})
    probe.set_paragraphs({"P-A": (store.run_id, BLOCK)})
    return store


def fake(**outputs: Any) -> FakeLLM:
    return FakeLLM({"probe_notes": notes_answer, "reauthor_audit": auditor(), **outputs})


class Base:
    """Plays the base model: ``answers`` maps how many target sentences the frame already holds (B3) or
    ``"b2"`` to the continuations returned in turn."""

    def __init__(self, answers: dict[Any, list[str]]) -> None:
        self.answers = answers
        self.calls: dict[Any, int] = {}
        self.prompts: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.prompts.append(body["prompt"])
        if body["options"]["num_predict"] == 1:
            text = " x"
        else:
            if body["options"]["stop"] == ["\n"]:
                key: Any = (
                    body["prompt"].split("2 Related Work", 1)[1].count(f"{probe_controlled.TEXT_LABEL} ")
                )
            else:
                key = "b2"
            turn = self.calls.get(key, 0)
            self.calls[key] = turn + 1
            options = self.answers[key]
            text = options[min(turn, len(options) - 1)]
        return httpx.Response(
            200, json={"model": body["model"], "response": text, "done": True, "done_reason": "stop"}
        )

    def client(self) -> base_model.OllamaClient:
        return base_model.OllamaClient(transport=httpx.MockTransport(self))


# =========================================================================== notes
def note(n: int, text: str) -> probe_controlled.NoteDraft:
    return probe_controlled.NoteDraft(n=n, note=text)


def test_notes_must_keep_numbers_and_terms_stay_short_and_not_repeat_the_sentence():
    protected = ["directional accuracy"]
    good = [note(i, text) for i, text in enumerate(NOTES, start=1)]
    assert probe_controlled.note_problems(SENTENCES, good, protected) == []
    assert (
        "exactly one note per sentence" in probe_controlled.note_problems(SENTENCES, good[:1], protected)[0]
    )
    bad = [
        note(
            1,
            "tweets -> sentiment features lift accuracy by 3.2 points and also by 7 in a second test [@S02]",
        ),
        note(2, SENTENCES[1].replace("[@S02]", "").strip()),
    ]
    problems = "\n".join(probe_controlled.note_problems(SENTENCES, bad, protected))
    assert "note 1: the number(s) 2500 of the sentence are missing" in problems
    assert "note 1: the number(s) 7 are not in the sentence" in problems
    assert "note 1: the term(s) directional accuracy must appear exactly as written" in problems
    assert "note 1: no citation marker and no reference in a note" in problems
    assert "note 2: reuses the sentence's wording" in problems
    long = [note(1, NOTES[0] + " and " + " ".join(["more"] * 12)), note(2, NOTES[1])]
    assert "words, the limit is 12" in probe_controlled.note_problems(SENTENCES, long, protected)[0]
    named = [note(1, NOTES[0] + "; Shah et al."), note(2, NOTES[1])]
    assert probe_controlled.note_problems(SENTENCES, named, protected) != []
    assert probe_controlled.note_problems(SENTENCES, named, protected, references_allowed=True) == []


def test_the_notes_of_a_paragraph_are_made_once_and_carry_status_and_markers(env):
    llm = fake()
    gateway = make_gateway(llm)
    entries = probe_controlled.paragraph_notes(gateway, probe.paragraph("P-A"))
    assert [e["note"] for e in entries] == NOTES and [e["cite"] for e in entries] == ["[@S02]", "[@S02]"]
    assert [e["sentence"] for e in entries] == SENTENCES and entries[0]["status"] in (
        "prior_work",
        "background",
    )
    sent = prompt_of(llm.requests[0])
    assert "[@S02]" not in sent and "1. (at most 12 words) Sentiment features from 2,500 tweets" in sent
    assert (
        probe_controlled.paragraph_notes(gateway, probe.paragraph("P-A")) == entries
        and len(llm.requests) == 1
    )
    assert (probe.results_dir() / "notes" / "P-A.json").is_file()


def test_notes_that_keep_their_problems_after_one_re_ask_stop_the_level(env):
    llm = FakeLLM(
        {"probe_notes": {"notes": [{"n": 1, "note": "no number here"}, {"n": 2, "note": NOTES[1]}]}}
    )
    with pytest.raises(probe.ProbeError, match="still have problems after one re-ask"):
        probe_controlled.paragraph_notes(make_gateway(llm), probe.paragraph("P-A"))
    assert len(llm.requests) == 2 and not (probe.results_dir() / "notes" / "P-A.json").exists()


# =========================================================================== sentence checks
def test_a_candidate_sentence_must_carry_exactly_the_content_of_its_source_sentence():
    entry = {"n": 1, "sentence": SENTENCES[0], "status": "prior_work"}
    check = lambda text, **kw: probe_controlled.sentence_problems(  # noqa: E731
        entry | kw, text, protected=["directional accuracy"]
    )
    assert check(BASE_ONE) == []
    assert "numbers differ" in check(BASE_ONE.replace("3.2", "4.1"))[0]
    assert "numbers differ" in check(BASE_ONE.replace("by 3.2 points", "by 3.2 points in 2019"))[0]
    assert check(BASE_ONE.replace("directional accuracy", "accuracy")) == [
        "term(s) missing: directional accuracy"
    ]
    assert "more than one sentence" in check(BASE_ONE + " It did.")
    assert "not a finished sentence" in check(BASE_ONE.rstrip("."))
    assert any(
        "a reference of its own" in p for p in check(BASE_ONE.replace("points.", "points (Lee 2019)."))
    )
    assert any(
        "a reference of its own" in p
        for p in check(BASE_ONE.replace("points.", "points, as Lee et al. found."))
    )
    assert check(SENTENCES[0].replace(" [@S02]", "")) == ["the source sentence itself"]
    assert check(BASE_ONE, status="our_plan") == ["planned work is not written as planned"]
    assert check(BASE_ONE.replace("lifted", "will lift"), status="our_plan") == []


def test_markers_are_attached_before_the_final_punctuation_and_the_models_own_are_dropped():
    assert (
        probe_controlled.attach_markers("It rose by 3.2 points.", "[@S02]") == "It rose by 3.2 points [@S02]."
    )
    assert probe_controlled.attach_markers("It rose [@S09] .", "[@S02]") == "It rose [@S02]."
    assert probe_controlled.attach_markers("It rose.", "") == "It rose."
    assert probe_controlled.first_sentence(" It rose. Then it fell.\nNote: next") == "It rose."
    assert probe_controlled.first_sentence("\n\n") == ""
    assert probe_controlled.invented_references("As shown [12], and (Smith 2020), per Lee et al.") == [
        "[12]",
        "(Smith 2020)",
        "et al",
    ]
    assert probe_controlled.invented_references("Our run's own marker [@S02] is not one.") == []


# =========================================================================== frames
def test_the_frames_show_notes_next_to_text_and_end_where_the_model_writes(env):
    gateway = make_gateway(fake())
    source = probe.paragraph("P-A")
    pool = refs.require_exemplar_pool()
    exemplars = probe_generate.frame_exemplars(source, pool)
    examples = [probe_controlled.exemplar_notes(gateway, e) for e in exemplars]
    target = probe_controlled.paragraph_notes(gateway, source)
    b2 = probe_controlled.b2_frame(source, examples, target, lead="Sentiment features from")
    first = examples[0]
    assert b2.startswith(source.title + "\n\nAnonymous Author(s)\n")
    assert f"{probe_controlled.B2_NOTES_HEADER}\n- {first[0]['note']}\n\n{first[0]['sentence']}" in b2
    assert b2.endswith(
        f"2 Related Work\n\n{probe_controlled.B2_NOTES_HEADER}\n- {NOTES[0]} [@S02]\n- {NOTES[1]} [@S02]\n\n"
        "Sentiment features from"
    )
    assert (
        SENTENCES[0] not in b2 and "measured against technical indicators used" not in b2
    )  # never the source
    b3 = probe_controlled.b3_frame(source, examples, target, [])
    opening = f"{probe_controlled.B3_INTRO}\n\n1 Introduction\n\n"
    assert f"{opening}Note: {first[0]['note']}\nText: {first[0]['sentence']}\n" in b3
    assert b3.endswith(f"2 Related Work\n\nNote: {NOTES[0]}\nText:") and "[@S02]" not in b3
    b3_next = probe_controlled.b3_frame(
        source, examples, target, [BASE_ONE.replace("points.", "points [@S02].")]
    )
    assert b3_next.endswith(f"Note: {NOTES[0]}\nText: {BASE_ONE}\nNote: {NOTES[1]}\nText:")


# =========================================================================== the audit
def test_the_audit_is_strategy_rs_and_a_missing_or_failed_verdict_fails(env):
    source = probe.paragraph("P-A")
    llm = fake()
    passed = probe_controlled.audit_text(make_gateway(llm), source, KEPT)
    assert passed["status"] == probe.AUDIT_PASSED and passed["failed"] == [] and passed["cost_usd"] > 0
    assert passed["record"]["prompt_id"] == "reauthor_audit@v2" and all(passed["record"]["checks"].values())
    sent = prompt_of(llm.requests[-1])
    assert f"Item {BLOCK}" in sent and KEPT in sent and SOURCE_TEXT in sent and "Claim cards:" in sent
    # another text each time: the gateway's disk cache would answer the same request again
    failing = fake(reauthor_audit=auditor({"lifted": "no_new_content"}))
    failed = probe_controlled.audit_text(make_gateway(failing), source, KEPT.replace("raised", "lifted"))
    assert failed["status"] == probe.AUDIT_FAILED and failed["failed"] == [
        reauthor.AUDIT_CHECK_CODES["no_new_content"]
    ]
    silent = fake(reauthor_audit=auditor(skip=(BLOCK,)))
    missing = probe_controlled.audit_text(make_gateway(silent), source, KEPT.replace("raised", "improved"))
    assert missing["status"] == probe.AUDIT_FAILED and missing["failed"] == [reauthor.AUDIT_MISSING]
    assert len(silent.requests) == 2  # asked again once


# =========================================================================== B2
# continuations of the frame's last words:
# "Sentiment features from 2,500 tweets improved directional accuracy"
B2_GOOD = " by 3.2 points [@S02]. Those gains were measured against technical indicators taken alone [@S02]."
B2_INVENTED = (
    " by 3.2 points [@S02]. Those gains, as Lee et al. note, were measured against technical indicators "
    "taken alone [@S02]."
)
B2_NO_MARKERS = " by 3.2 points. Those gains were measured against technical indicators taken alone."


def run_b2(base: Base, llm: FakeLLM, monkeypatch) -> dict[str, Any]:
    monkeypatch.setattr(config, "PROBE_B2_SAMPLES", 3)
    monkeypatch.setattr(config, "PROBE_B2_MAX_ATTEMPTS", 6)
    monkeypatch.setattr(config, "PROBE_B2_SCANS", 1)
    with base.client() as client:
        return probe_controlled.generate_b2(make_gateway(llm), client, probe.paragraph("P-A"))


def test_b2_registers_a_sample_that_passed_the_checks_and_the_audit(env, monkeypatch):
    base = Base({"b2": [B2_INVENTED, " too short.", B2_NO_MARKERS, B2_GOOD]})
    record = run_b2(base, fake(), monkeypatch)
    outcomes = [(s["usable"], s.get("checks", {}).get("failed")) for s in record["samples"]]
    assert outcomes[1] == (False, None)  # too short: dropped, another seed was tried
    assert (
        outcomes[0][1] == ["invented_reference"]
        and "guard:citations" in outcomes[2][1]
        and outcomes[3][1] == []
    )
    assert (record["usable"], record["passed_checks"], record["passed_audit"]) == (3, 1, 1)
    (stored,) = probe.read_probes()
    assert stored["id"] == record["registered"][0] == "B2-PA-01" and stored["method"] == "base_notes"
    assert (
        stored["checks"]["passed"]
        and stored["audit"]["status"] == probe.AUDIT_PASSED
        and stored["cost_usd"] > 0
    )
    assert "passed the checks and the audit" in stored["note"]
    assert stored["generation"]["notes_prompt"] == "probe_notes@v1"
    assert all(p == record["frame"] for p in base.prompts)
    saved = json.loads((probe.results_dir() / "generation" / "B2" / "P-A.json").read_text(encoding="utf-8"))
    assert saved["registered"] == ["B2-PA-01"] and len(saved["samples"]) == 4


def test_b2_without_a_passing_sample_registers_the_nearest_one_for_reference_only(env, monkeypatch):
    base = Base({"b2": [B2_INVENTED, B2_NO_MARKERS, B2_NO_MARKERS.replace("Those", "Such")]})
    record = run_b2(base, fake(), monkeypatch)
    assert (record["passed_checks"], record["passed_audit"]) == (0, 0)
    (stored,) = probe.read_probes()
    assert "for reference only" in stored["note"] and not stored["checks"]["passed"]
    assert (
        stored["checks"]["failed"] == ["invented_reference"]
        and stored["audit"]["status"] == probe.AUDIT_NOT_RUN
    )
    assert probe.moved(stored | {"gptzero": {"ai": 0.0, "predicted_class": "human"}})[0] is False


def test_b2_with_a_failed_audit_registers_that_sample_and_it_cannot_count(env, monkeypatch):
    base = Base({"b2": [B2_GOOD, B2_GOOD.replace("Those", "Such"), B2_GOOD.replace("Those", "The")]})
    record = run_b2(base, fake(reauthor_audit=auditor({"2,500": "claims_present"})), monkeypatch)
    assert (record["passed_checks"], record["passed_audit"]) == (3, 0)
    (stored,) = probe.read_probes()
    assert stored["audit"]["status"] == probe.AUDIT_FAILED and "failed the audit" in stored["note"]
    assert probe.moved(stored | {"gptzero": {"ai": 0.0, "predicted_class": "human"}})[0] is False


# =========================================================================== B3
def run_b3(base: Base, llm: FakeLLM, **kwargs: Any) -> dict[str, Any]:
    with base.client() as client:
        return probe_controlled.generate_b3(
            make_gateway(llm), client, probe.paragraph("P-A"), candidates=3, **kwargs
        )


def test_b3_takes_the_first_candidate_that_passes_and_attaches_the_markers_by_code(env):
    base = Base(
        {
            0: [" Sentiment helps a lot.\nNote: x", f" {BASE_ONE} More text.", f" {BASE_ONE}"],
            1: [f" {BASE_TWO} [@S07]", " Unrelated sentence about markets.", f" {BASE_TWO}"],
        }
    )
    record = run_b3(base, fake())
    first, second = record["steps"]
    assert [c["problems"] == [] for c in first["candidates"]] == [False, True, True]
    assert first["written_by"] == second["written_by"] == "base"
    assert first["sentence"] == BASE_ONE.replace("points.", "points [@S02].")
    assert second["sentence"] == BASE_TWO.replace("own.", "own [@S02].")  # the model's own marker is dropped
    assert base.prompts[-1].endswith(f"Text: {BASE_ONE}\nNote: {NOTES[1]}\nText:")
    assert record["text"] == f"{first['sentence']} {second['sentence']}" and record["base_sentences"] == 2
    (stored,) = probe.read_probes()
    assert stored["method"] == "base_stitch" and stored["id"] == "B3-PA-01" == record["registered"][0]
    assert stored["checks"]["passed"] and stored["audit"]["status"] == probe.AUDIT_PASSED
    assert "B3-3: 2 of 2 sentences by the base model" in stored["note"]
    assert (probe.results_dir() / "generation" / "B3-3" / "P-A.json").is_file()


def test_b3_falls_back_to_the_writer_for_a_sentence_and_says_so(env):
    base = Base({0: [f" {BASE_ONE}"], 1: [" Nothing useful here."]})
    llm = fake(probe_sentence=BASE_TWO)
    record = run_b3(base, llm)
    assert [s["written_by"] for s in record["steps"]] == ["base", "writer_fallback"]
    assert record["base_sentences"] == 1 and record["steps"][1]["fallback"]["cost_usd"] > 0
    asked = prompt_of(next(r for r in llm.requests if r.prompt_id == "probe_sentence"))
    assert NOTES[1] in asked and BASE_ONE in asked and SENTENCES[1] not in asked  # the note, never the source
    (stored,) = probe.read_probes()
    assert "fallback" in stored["generator"] and "1 of 2 sentences by the base model" in stored["note"]
    assert stored["generation"]["written_by"] == ["base", "writer_fallback"]


def test_b3_registers_nothing_when_a_sentence_cannot_be_written_at_all(env):
    base = Base({0: [" Nothing useful here."]})
    record = run_b3(base, fake(probe_sentence="Still nothing with the right numbers."))
    assert record["failed"] == "sentence 1 could not be written by the base model or the fallback"
    assert record["registered"] == [] and probe.read_probes() == []


def test_b3_can_take_the_passing_candidate_that_covers_most_of_its_note(env):
    assert probe_controlled.content_words("Evaluated the evaluation of gains with them") == {
        "evalua",
        "gains",
    }
    assert probe_controlled.note_coverage("gains vs technical indicators alone", BASE_TWO) == 0.75
    assert probe_controlled.note_coverage("", BASE_TWO) == 0.0
    weak = "Sentiment built on 2,500 tweets moved directional accuracy by 3.2 points."  # passes, covers less
    base = Base({0: [f" {weak}", f" {BASE_ONE}", " Nothing useful."], 1: [f" {BASE_TWO}"]})
    with base.client() as client:
        record = probe_controlled.generate_b3(
            make_gateway(fake()), client, probe.paragraph("P-A"), candidates=3, select="coverage"
        )
    first = record["steps"][0]
    assert [c["problems"] == [] for c in first["candidates"]] == [True, True, False]
    assert first["candidates"][0]["note_coverage"] < first["candidates"][1]["note_coverage"]
    assert first["sentence"] == BASE_ONE.replace("points.", "points [@S02].")  # not the first one that passed
    assert record["level"] == "B3-3-coverage" and record["select"] == "coverage"
    (stored,) = probe.read_probes()
    assert "candidate chosen: coverage" in stored["note"]
    with pytest.raises(probe.ProbeError, match="unknown selection"):
        probe_controlled.generate_b3(make_gateway(fake()), None, probe.paragraph("P-A"), select="best")  # type: ignore[arg-type]


# =========================================================================== B4 (probe_judged)
def test_the_opening_of_a_sentence_ends_with_its_first_verb_group_and_has_three_to_six_words():
    from papertrail import probe_judged

    cases = {
        "That paper reported that LSTM achieved a cumulative return [@S08].": "That paper reported",
        "The study is informative because it benchmarks machine learning.": "The study is",
        "In that sense, we are not asking only which model predicts better.": "In that sense, we are not",
        "In practice, a model may generate a useful ranking of moves.": "In practice, a model may generate",
        "At the same time, these studies leave open a distinction.": "At the same time, these studies",
        "We assume that the same content can be transformed into counts.": "We assume that",
        "Our public sentiment feature set will be built from posts.": "Our public sentiment feature set will",
        SENTENCES[0]: "Sentiment features from 2,500 tweets improved",
        SENTENCES[1]: "These gains were",
        "It works well here.": "It",  # three words are always left for the model
    }
    for sentence, opening in cases.items():
        assert probe_judged.sentence_opening(sentence) == opening
        assert sentence.startswith(opening)  # the words are the sentence's own, unchanged
    assert (
        probe_judged.is_verb("reported,")
        and probe_judged.is_verb("Will")
        and not probe_judged.is_verb("studies")
    )
    kind = probe_judged.statement_kind({"status": "our_plan", "certainty": "planned"})
    assert "plan to do" in kind and kind.endswith("It is planned (will, plan to).")
    assert "earlier study by other authors" in probe_judged.statement_kind(
        {"status": "prior_work", "certainty": "states"}
    )


def judge(request: BackendRequest) -> dict[str, Any]:
    """Passes a sentence unless it contains the word "wrongly"."""
    sentence = prompt_of(request).split("Sentence: ", 1)[1].splitlines()[0]
    ok = "wrongly" not in sentence
    return {
        "says_the_note": True,
        "attribution_ok": ok,
        "plan_or_done_ok": True,
        "nothing_added": True,
        "reasons": [] if ok else ["attributed to the authors"],
    }


B4_ONE = "Sentiment features from 2,500 tweets improved directional accuracy by a full 3.2 points."
B4_TWO = "These gains were compared with technical indicators alone."


def test_b4_gives_the_opening_asks_the_judge_and_takes_the_first_sentence_it_passes(env):
    from papertrail import probe_judged

    base = Base(
        {
            1: [
                " accuracy a lot.",
                " directional accuracy, wrongly, by 3.2 points.",
                B4_ONE.split("improved")[1],
            ],
            2: [B4_TWO.split("were")[1]],
        }
    )
    llm = fake(probe_sentence_check=judge)
    with base.client() as client:
        record = probe_judged.generate_b4(make_gateway(llm), client, probe.paragraph("P-A"))
    first, second = record["steps"]
    assert (
        first["opening"] == "Sentiment features from 2,500 tweets improved"
        and second["opening"] == "These gains were"
    )
    assert base.prompts[1].endswith(
        f"Note: {NOTES[0]}\nText: {first['opening']}"
    )  # after the warm-up request
    assert [bool(c["problems"]) for c in first["candidates"]] == [True, False, False]
    assert "judge" not in first["candidates"][0]  # failed the sentence checks: the judge was not asked
    assert first["candidates"][1]["judge"]["passed"] is False
    assert first["candidates"][1]["judge"]["reasons"] == ["attributed to the authors"]
    assert first["candidates"][2]["judge"]["passed"] is True
    assert (first["candidates_sampled"], second["candidates_sampled"]) == (3, 1)  # sampling stops at a pass
    assert first["sentence"] == B4_ONE.replace("points.", "points [@S02].") and first["written_by"] == "base"
    assert second["sentence"] == B4_TWO.replace("alone.", "alone [@S02].")
    asked = [prompt_of(r) for r in llm.requests if r.prompt_id == "probe_sentence_check"]
    assert len(asked) == 3 and f"Note: {NOTES[0]}" in asked[0] and SENTENCES[0] not in asked[0]
    (stored,) = probe.read_probes()
    assert stored["id"] == "B4-PA-01" and stored["method"] == "base_stitch_judged" and stored["level"] == "B4"
    assert stored["checks"]["passed"] and stored["audit"]["status"] == probe.AUDIT_PASSED
    assert stored["generation"]["openings"] == [first["opening"], second["opening"]]
    assert "B4: 2 of 2 sentences by the base model" in stored["note"]
    assert (probe.results_dir() / "generation" / "B4" / "P-A.json").is_file()


def test_b4_falls_back_to_the_writer_and_the_claim_card_when_no_candidate_is_passed(env, monkeypatch):
    from papertrail import probe_judged

    monkeypatch.setattr(config, "PROBE_B4_CANDIDATES", 3)
    base = Base({1: [B4_ONE.split("improved")[1]], 2: [" wrongly compared with technical indicators alone."]})
    written = "Those gains were set against technical indicators taken on their own."
    llm = fake(probe_sentence_check=judge, probe_card_sentence=written)
    with base.client() as client:
        record = probe_judged.generate_b4(make_gateway(llm), client, probe.paragraph("P-A"))
    second = record["steps"][1]
    assert second["candidates_sampled"] == 3 and second["written_by"] == "writer_fallback"
    assert second["sentence"] == written.replace("own.", "own [@S02].") and record["base_sentences"] == 1
    asked = prompt_of(next(r for r in llm.requests if r.prompt_id == "probe_card_sentence"))
    assert (
        "status: " in asked and "These gains were measured against technical indicators" in asked
    )  # the card
    (stored,) = probe.read_probes()
    assert (
        stored["generation"]["written_by"] == ["base", "writer_fallback"]
        and "fallback" in stored["generator"]
    )
    assert "B4: 1 of 2 sentences by the base model" in stored["note"]


# =========================================================================== R3 and the audit command
def test_r3_asks_the_named_model_at_the_high_temperature_and_registers_what_passes(env, monkeypatch):
    from papertrail import probe_instruct

    with pytest.raises(probe.ProbeError, match="PAPERTRAIL_SAMPLER_MODEL is not set"):
        probe_instruct.generate_r3(make_gateway(fake()), probe.paragraph("P-A"))
    monkeypatch.setenv(config.SAMPLER_MODEL_VAR, "openai:gpt-4o-mini")
    answer = {"candidate_1": KEPT.replace("3.2", "4.1"), "candidate_2": KEPT, "candidate_3": KEPT + " More."}
    llm = fake(reauthor_write=answer)
    record = probe_instruct.generate_r3(make_gateway(llm), probe.paragraph("P-A"))
    writes = [r for r in llm.requests if r.prompt_id == "reauthor_write"]
    assert len(writes) == 2 and record["calls"] == 2  # three candidates per call, four are kept
    assert {r.model for r in writes} == {"openai:gpt-4o-mini"} and {r.params.temperature for r in writes} == {
        1.3
    }
    assert all(r.params.reasoning_effort is None for r in writes)
    assert "Claim cards" in prompt_of(writes[0]) or "cards" in prompt_of(writes[0])
    assert [s["candidate"] for s in record["samples"]] == [1, 2, 3, 4]
    assert (
        "guard:numbers" in record["samples"][0]["checks"]["failed"]
        and record["samples"][1]["checks"]["passed"]
    )
    (stored,) = probe.read_probes()
    assert stored["id"] == "R3-PA-01" and stored["method"] == "temp_instruct" and stored["cost_usd"] > 0
    assert stored["generator"] == "openai:gpt-4o-mini at temperature 1.3"
    assert stored["audit"]["status"] == probe.AUDIT_PASSED and "R3 candidate 2 of 4" in stored["note"]


def test_the_audit_command_audits_a_registered_text_once(env, monkeypatch, capsys):
    from papertrail import llm as llm_module
    from papertrail import probe_command

    backend = fake()
    monkeypatch.setattr(llm_module, "LLMGateway", lambda **_kwargs: make_gateway(backend))
    probe.add_probe(method="human_edit", source=probe.paragraph("P-A"), text=KEPT, generator="person")
    assert probe_command.run_probe_audit(probes="R5-PA-01") == 0
    assert "R5-PA-01: audit passed" in capsys.readouterr().out
    stored = probe.read_probes()[0]
    assert stored["audit"]["status"] == probe.AUDIT_PASSED and stored["cost_usd"] > 0
    assert probe.moved(stored | {"gptzero": {"ai": 0.1, "predicted_class": "mixed"}})[0]
    assert (
        probe_command.run_probe_audit(probes="R5-PA-01") == 0 and "already audited" in capsys.readouterr().out
    )
    assert len([r for r in backend.requests if r.prompt_id == "reauthor_audit"]) == 1
    with pytest.raises(probe.ProbeError, match="unknown probe"):
        probe_command.run_probe_audit(probes="R9-PA-01")


# =========================================================================== R7 and the readability rule
SOL = "openai:gpt-6-sol"
BIG = "openai:gpt-5.4"
REWRITE = "Sentiment features drawn from 2,500 tweets pushed directional accuracy up by 3.2 points [@S02]."
REWRITE_TWO = " The gains were measured against technical indicators taken by themselves [@S02]."


def r7(llm: FakeLLM, models: str, prompts: list[str], **kwargs: Any) -> dict[str, Any]:
    from papertrail import probe_api

    kwargs.setdefault("budget_usd", 5.0)
    return probe_api.generate_r7(
        make_gateway(llm),
        [probe.paragraph("P-A")],
        models=probe_api.parse_models(models),
        prompts=prompts,
        **kwargs,
    )


def test_models_and_prompts_are_given_on_the_command_line_not_in_the_code():
    from papertrail import probe_api

    text = f"{SOL}@high, {BIG} ,openai:gpt-5.4-mini@low"
    specs = probe_api.parse_models(text)
    assert [(s.model, s.effort) for s in specs] == [
        (SOL, "high"),
        (BIG, None),
        ("openai:gpt-5.4-mini", "low"),
    ]
    assert specs[0].label == f"{SOL}, reasoning effort high" and "provider default" in specs[1].label
    assert specs[0].slug == "openai-gpt-6-sol-high"
    assert probe_api.parse_models(",".join(s.argument for s in specs)) == specs  # what `probe best` prints
    for bad in (f"{SOL}@extreme", "gpt-6-sol", " , "):  # an unknown effort, no provider, nothing
        with pytest.raises(probe.ProbeError):
            probe_api.parse_models(bad)
    assert probe_api.parse_prompts("user, generic") == ["user", "generic"]
    with pytest.raises(probe.ProbeError, match="unknown prompt"):
        probe_api.parse_prompts("user,nice")


def test_the_users_request_is_reproduced_as_typed_and_the_keep_lines_name_terms_and_markers(env):
    from papertrail import probe_api
    from papertrail.llm import load_prompt

    source = probe.paragraph("P-A")
    prompt_id, variables = probe_api.prompt_and_variables("user", source, keep=False)
    rendered = load_prompt(prompt_id).render(variables)
    assert (
        rendered == f"{SOURCE_TEXT}\n把这段话改成人写的，并且降低ai率"
    )  # the paragraph, then the one sentence
    prompt_id, variables = probe_api.prompt_and_variables("user", source, keep=True)
    rendered = load_prompt(prompt_id).render(variables)
    terms = probe_api.kept_terms(source)
    assert probe_api.kept_markers(source) == {
        "[@S02]": 2
    }  # the guard counts occurrences, so the line does too
    assert terms and rendered.endswith(
        f"以下术语原样保留：{'、'.join(terms)}\n以下引用标记原样保留：[@S02]（出现 2 次）"
    )
    assert rendered.startswith(f"{SOURCE_TEXT}\n把这段话改成人写的，并且降低ai率\n")
    prompt_id, variables = probe_api.prompt_and_variables("generic", source, keep=False)
    assert prompt_id == "revise_generic" and variables == {
        "text": SOURCE_TEXT
    }  # strategy G's prompt, untouched
    prompt_id, variables = probe_api.prompt_and_variables("generic", source, keep=True)
    rendered = load_prompt(prompt_id).render(variables)
    assert f"Keep these terms exactly as they are written: {', '.join(terms)}." in rendered
    assert "Keep these citation markers exactly as they are written: [@S02] (2 times)." in rendered
    assert load_prompt("revise_generic").template.split(" Return only")[0] in rendered
    no_markers = probe.ProbeParagraph.from_dict(source.to_dict() | {"text": "Plain text without a marker."})
    assert probe_api.markers_text("user", no_markers).startswith("无") and "none" in probe_api.markers_text(
        "generic", no_markers
    )


def test_the_paragraph_is_taken_out_of_a_chat_style_reply_and_everything_done_is_flagged():
    from papertrail import probe_api

    take = probe_api.extract_paragraph
    assert take("  One  block\nof text. ") == ("One block of text.", [])
    text, flags = take("Here it is:\n\nThe rewritten paragraph has more words.\n\nDone.")
    assert text == "The rewritten paragraph has more words." and "3 blocks" in flags[-1]
    assert take("改写如下：\nThe rewritten paragraph.\n（说明：更口语化）") == (
        "The rewritten paragraph.",
        ["a line without Latin text was dropped"],
    )
    assert take("Here is the rewritten text:\nThe rewritten paragraph.") == (
        "The rewritten paragraph.",
        ["a lead-in line ending with a colon was dropped"],
    )
    assert take("```\nThe rewritten paragraph.\n```")[1] == ["a code-fence line was dropped"]
    assert take("> The rewritten paragraph.") == (
        "The rewritten paragraph.",
        ["blockquote marks were removed"],
    )
    assert take("“The rewritten paragraph.”") == (
        "The rewritten paragraph.",
        ["wrapping quotation marks were removed"],
    )
    assert take("The rewritten 段落 paragraph.")[1] == ["the text still contains CJK characters"]
    assert take("Short text.", source_words=100)[1] == [
        "the text has less than half the words of the source paragraph"
    ]
    assert take(" \n ") == ("", ["no text left"]) and take("只有中文。") == (
        "",
        ["a line without Latin text was dropped", "no text left"],
    )


def test_r7_writes_one_sample_per_cell_registers_it_with_checks_and_audit_and_can_be_resumed(env):

    def generic(request: BackendRequest) -> str:
        return REWRITE + REWRITE_TWO.replace("taken", "used" if request.model == SOL else "considered")

    llm = fake(probe_rewrite_user=f"改写如下：\n{KEPT}", revise_generic=generic)
    record = r7(llm, f"{SOL}@high,{BIG}", ["user", "generic"])
    writes = [r for r in llm.requests if r.prompt_id in ("probe_rewrite_user", "revise_generic")]
    assert [(r.prompt_id, r.model) for r in writes] == [
        ("probe_rewrite_user", SOL),
        ("probe_rewrite_user", BIG),
        ("revise_generic", SOL),
        ("revise_generic", BIG),
    ]
    assert [r.params.reasoning_effort for r in writes] == ["high", None, "high", None]
    assert [r.params.max_output_tokens for r in writes] == [4000, 1500, 4000, 1500]
    assert all(
        r.params.temperature is None and len(r.messages) == 1 for r in writes
    )  # one user message, no system
    assert prompt_of(writes[0]).endswith("把这段话改成人写的，并且降低ai率")
    first, second, third, fourth = record["samples"]
    assert first["text"] == KEPT and first["flags"] == ["a line without Latin text was dropped"]
    assert (
        first["probe"] == "R7-PA-01"
        and record["flagged"] == ["R7-PA-01"]
        and first["raw"].startswith("改写如下")
    )
    assert "already registered as probe R7-PA-01" in second["error"]  # the same text from another model
    assert (third["probe"], fourth["probe"]) == ("R7-PA-02", "R7-PA-03") and record["failed"] == [second]
    assert record["registered"] == ["R7-PA-01", "R7-PA-02", "R7-PA-03"]
    ledger = [r for r in read_ledger() if r.node == "probe/R7"]
    assert record["spent_usd"] == pytest.approx(sum(r.cost_usd for r in ledger)) == record["step_spent_usd"]
    assert first["cost_usd"] == pytest.approx(first["call_cost_usd"] + first["audit"]["cost_usd"])
    assert first["call_cost_usd"] > 0 and first["audit"]["cost_usd"] > 0
    stored = {r["id"]: r for r in probe.read_probes()}
    one = stored["R7-PA-01"]
    assert (
        one["method"] == "api_rewrite"
        and one["level"] == "R7"
        and one["generator"] == f"{SOL}, reasoning effort high"
    )
    assert (
        "FLAGGED: read before scanning" in one["note"]
        and "a line without Latin text was dropped" in one["note"]
    )
    assert one["generation"] | {"provider_model": None} == {
        "level": "R7",
        "step": "first",
        "prompt_key": "user",
        "prompt": "probe_rewrite_user@v1",
        "model": SOL,
        "provider_model": None,
        "reasoning_effort": "high",
        "api": "chat_completions",
        "max_output_tokens": 4000,
        "keep_lines": False,
        "flags": ["a line without Latin text was dropped"],
    }
    assert one["checks"]["passed"] and one["audit"]["status"] == probe.AUDIT_PASSED and one["cost_usd"] > 0
    assert one["readability_rule"] == config.READABILITY_NOT_HARDER
    assert stored["R7-PA-03"]["generator"].endswith("not sent (provider default)")
    folder = probe.results_dir() / "generation" / "R7"
    assert sorted(p.name for p in folder.iterdir()) == [
        "P-A__generic__openai-gpt-5.4-default.json",
        "P-A__generic__openai-gpt-6-sol-high.json",
        "P-A__user__openai-gpt-5.4-default.json",
        "P-A__user__openai-gpt-6-sol-high.json",
    ]
    assert json.loads((folder / "P-A__user__openai-gpt-5.4-default.json").read_text(encoding="utf-8"))[
        "error"
    ]
    # the same command again sends nothing: registered cells and the failed cell are skipped
    sent = len(llm.requests)
    again = r7(llm, f"{SOL}@high,{BIG}", ["user", "generic"])
    assert again["samples"] == [] and len(again["skipped"]) == 4 and len(llm.requests) == sent
    assert sum("already registered as R7-PA-0" in s for s in again["skipped"]) == 3
    assert "failed before" in again["skipped"][1] and again["spent_usd"] == 0
    kept = r7(
        fake(probe_rewrite_user_keep=KEPT.replace("raised", "lifted")), f"{SOL}@high", ["user"], keep=True
    )
    assert kept["step"] == "keep" and kept["samples"][0]["keep"]["markers"] == "[@S02]（出现 2 次）"
    assert probe.read_probes()[-1]["generation"]["keep_lines"] is True


def read_ledger() -> list[Any]:
    from papertrail.schemas import CallRecord
    from papertrail.store import ledger_path, read_jsonl

    return read_jsonl(ledger_path(), CallRecord)


def test_r7_counts_what_the_step_has_spent_from_the_ledger_and_stops_before_passing_the_budget(env):
    from papertrail import probe_api

    llm = fake(probe_rewrite_user=KEPT)
    with pytest.raises(probe.ProbeError, match="would pass the budget of \\$0.01. Nothing more was sent"):
        r7(llm, f"{SOL}@high", ["user"], budget_usd=0.01)
    assert llm.requests == [] and probe.read_probes() == []
    # an audit made by hand for the same step (node probe/audit) counts against the step's budget
    probe_controlled.audit_text(make_gateway(llm).bind(node="probe/audit"), probe.paragraph("P-A"), KEPT)
    spent = probe_api.step_spent_usd()
    assert spent > 0 and probe_api.audit_bound_usd() > 0
    with pytest.raises(probe.ProbeError, match=f"the step has spent \\${spent:.4f}"):
        r7(llm, f"{SOL}@high", ["user"], budget_usd=spent + 0.03)  # room for less than one sample
    assert [r.prompt_id for r in llm.requests] == ["reauthor_audit"]
    record = r7(llm, f"{SOL}@high", ["user"], budget_usd=spent + 1.0)
    assert record["registered"] == ["R7-PA-01"] and record["step_spent_usd"] > spent


def test_r7_records_a_cut_off_an_empty_and_an_unscannable_reply_as_failed_samples_and_goes_on(env):
    cut = FakeLLM({"probe_rewrite_user": KEPT}, finish_reason="length")
    record = r7(cut, f"{SOL}@high", ["user"])
    (sample,) = record["samples"]
    assert sample["error"].startswith("truncated") and sample["cost_usd"] > 0 and record["registered"] == []
    assert probe.read_probes() == [] and len(cut.requests) == 1
    again = r7(cut, f"{SOL}@high", ["user"])  # not sent again by itself
    assert again["samples"] == [] and "failed before" in again["skipped"][0] and len(cut.requests) == 1
    retried = r7(fake(probe_rewrite_user=KEPT), f"{SOL}@high", ["user"], retry_failed=True)
    assert retried["registered"] == ["R7-PA-01"]

    def by_model(request: BackendRequest) -> str:
        return {BIG: "", "openai:gpt-5.4-mini": KEPT.replace("[@S02].", "[@S02, p. 3].", 1)}[request.model]

    llm = fake(revise_generic=by_model)
    record = r7(llm, f"{BIG},openai:gpt-5.4-mini@low", ["generic"])
    empty, unscannable = record["samples"]
    assert empty["error"].startswith("empty_output") and "raw" not in empty
    assert "cannot be turned into scan text" in unscannable["error"] and unscannable["raw"]
    assert record["registered"] == [] and len(record["failed"]) == 2  # both recorded, the command went on
    files = {p.name for p in (probe.results_dir() / "generation" / "R7").iterdir()}
    assert {
        "P-A__generic__openai-gpt-5.4-default.json",
        "P-A__generic__openai-gpt-5.4-mini-low.json",
    } <= files


def api_record(
    probe_id: str, source: str, prompt_key: str, model: str, ai: float, **extra: Any
) -> dict[str, Any]:
    return {
        "id": probe_id,
        "method": "api_rewrite",
        "source": source,
        "fk_grade": 15.0,
        "source_fk_grade": 15.0,
        "readability_rule": "not_harder",
        "generation": {
            "prompt_key": prompt_key,
            "model": model,
            "reasoning_effort": None,
            "keep_lines": False,
        },
        "gptzero": {"ai": ai, "predicted_class": "ai" if ai > 0.5 else "mixed"},
        "checks": {"passed": True, "failed": []},
        "audit": {"status": probe.AUDIT_PASSED},
    } | extra


def test_the_best_combination_has_the_lowest_mean_score_and_the_verdict_is_per_combination():
    from papertrail import probe_api

    paragraphs = ("P-A", "P-B", "P-C")
    records = [{"id": f"R0-{p}", "method": "v0_original", "source": p} for p in paragraphs]
    scores = zip(paragraphs, (0.1, 1.0, 0.4), strict=True)
    records += [api_record(f"a{i}", p, "user", SOL, ai) for i, (p, ai) in enumerate(scores)]
    records += [api_record(f"b{i}", p, "generic", SOL, 1.0) for i, p in enumerate(paragraphs)]
    records += [api_record("c0", "P-B", "user", BIG, 0.0)]  # one paragraph only: not ranked
    keep_generation = {"prompt_key": "user", "model": SOL, "keep_lines": True}
    records += [api_record("k0", "P-A", "user", SOL, 0.0) | {"generation": keep_generation}]
    records += [
        api_record("x0", "P-A", "user", SOL, 0.0) | {"generation": None}
    ]  # registered by hand: left out
    rows = probe_api.combinations(records)
    assert [(r["prompt_key"], r["model"], r["mean"]) for r in rows] == [
        ("user", SOL, 0.5),
        ("generic", SOL, 1.0),
        ("user", BIG, None),
    ]
    assert rows[0]["not_ai"] == 2 and rows[0]["ai"] == {"P-A": 0.1, "P-B": 1.0, "P-C": 0.4}
    assert rows[0]["paragraphs_moved"] == ["P-A", "P-C"] and rows[0]["moved"] is True
    assert rows[1]["moved"] is False and rows[2]["paragraphs_moved"] == ["P-B"] and rows[2]["moved"] is False
    # pooled over the method, three paragraphs "moved", although no single other combination did
    assert probe.verdicts(records)["api_rewrite"]["paragraphs_moved"] == ["P-A", "P-B", "P-C"]
    best = probe_api.best_combination(records)
    assert (best["prompt_key"], best["argument"]) == ("user", SOL)
    assert [r["probes"] for r in probe_api.combinations(records, keep=True)] == [{"P-A": "k0"}]
    with pytest.raises(probe.ProbeError, match="no R7 combination"):
        probe_api.best_combination(records[:3])


def test_the_readability_condition_follows_the_rule_stored_in_the_probe(env):
    easier = record_of_probe(fk_grade=10.0, source_fk_grade=15.0)
    harder = record_of_probe(fk_grade=17.5, source_fk_grade=15.0)
    assert probe.readability_ok(easier) == (
        False,
        "Flesch-Kincaid grade 5.0 away from the source",
    )  # no rule stored
    assert probe.readability_ok(easier | {"readability_rule": config.READABILITY_NOT_HARDER})[0] is True
    assert probe.readability_ok(harder | {"readability_rule": config.READABILITY_NOT_HARDER}) == (
        False,
        "Flesch-Kincaid grade 2.5 above the source",
    )
    assert probe.readability_ok(harder | {"readability_rule": config.READABILITY_TWO_SIDED})[0] is False
    assert (
        probe.moved(easier)[0] is False
        and probe.moved(easier | {"readability_rule": "not_harder"})[0] is True
    )
    stored = probe.add_probe(
        method="chat_rewrite", source=probe.paragraph("P-A"), text=KEPT, generator="a model"
    )
    assert stored["readability_rule"] == config.READABILITY_NOT_HARDER == config.PROBE_READABILITY_RULE
    for field, value in (("readability_rule", "two_sided"), ("fk_grade", 1.0), ("source_fk_grade", 1.0)):
        with pytest.raises(
            probe.ProbeError, match="is fixed"
        ):  # an earlier verdict cannot be re-judged quietly
            probe.update_probe(stored["id"], **{field: value})
    probe.write_table()
    header, row = (probe.results_dir() / "probe.csv").read_text(encoding="utf-8").splitlines()
    assert row.split(",")[header.split(",").index("readability_rule")] == "not_harder"


def record_of_probe(**overrides: Any) -> dict[str, Any]:
    base = {
        "id": "RC-PA-01",
        "method": "chat_rewrite",
        "source": "P-A",
        "checks": {"applicable": True, "passed": True, "failed": []},
        "audit": {"status": probe.AUDIT_PASSED},
        "gptzero": {"ai": 0.2, "predicted_class": "mixed"},
    }
    return base | overrides


class ScoreByText:
    """A GPTZero stand-in whose answer depends on the text: ``low`` texts are classed mixed."""

    def __init__(self, low: tuple[str, ...] = ()) -> None:
        self.low = low

    def predict(self, document: str) -> bytes:
        ai = 0.01 if any(marker in document for marker in self.low) else 1.0
        document_class = "mixed" if ai < 0.5 else "ai"
        body = {
            "version": "test-version",
            "documents": [
                {
                    "class_probabilities": {"ai": ai, "human": 0.0, "mixed": round(1.0 - ai, 6)},
                    "predicted_class": document_class,
                    "confidence_category": "high",
                    "document_classification": "MIXED" if ai < 0.5 else "AI_ONLY",
                    "sentences": [{"generated_prob": ai}],
                }
            ],
        }
        return json.dumps(body).encode("utf-8")


def chat_texts() -> list[str]:
    return [KEPT.replace("raised", verb) for verb in ("lifted", "improved", "increased", "pushed up")]


def test_the_r7_command_waits_for_the_four_chat_samples_and_follows_the_users_branch_rule(
    env, monkeypatch, capsys
):
    from papertrail import llm as llm_module
    from papertrail import probe_command

    backend = fake(probe_rewrite_user=KEPT, revise_generic=REWRITE + REWRITE_TWO)
    monkeypatch.setattr(llm_module, "LLMGateway", lambda **_kwargs: make_gateway(backend))
    run = probe_command.run_probe_generate
    both = {"level": "R7", "models": f"{SOL}@high,{BIG}", "prompts": "user,generic"}
    with pytest.raises(probe.ProbeError, match="scan the 4 further chat-interface samples first; 0 scanned"):
        run(**both)
    for text in chat_texts():
        probe.add_probe(method="chat_rewrite", source=probe.paragraph("P-A"), text=text, generator="chat")
    with pytest.raises(probe.ProbeError, match="0 scanned"):  # registered, not yet scanned
        run(**both)
    probe.scan_gptzero(ScoreByText(), max_words=1000)  # all four are AI 1.000
    with pytest.raises(probe.ProbeError, match="runs only the user's prompt with the closest model"):
        run(**both)
    with pytest.raises(probe.ProbeError, match="runs only the user's prompt"):
        run(level="R7", models=f"{SOL}@high", prompts="user", keep=True)
    assert backend.requests == []
    assert run(level="R7", models=f"{SOL}@high", prompts="user") == 0
    out = capsys.readouterr().out
    assert "Registered R7-PA-01; 0 failed; 0 cell(s) skipped" in out and "step budget $0.50" in out
    assert probe_command.run_probe_best() == 0
    assert "No best combination yet" in capsys.readouterr().out  # no sample on P-B and P-C in this archive


def test_the_r7_command_runs_every_combination_when_a_chat_sample_is_not_classed_ai(env, monkeypatch, capsys):
    from papertrail import llm as llm_module
    from papertrail import probe_command

    def generic(request: BackendRequest) -> str:
        return REWRITE + REWRITE_TWO.replace("taken", "used" if request.model == SOL else "considered")

    backend = fake(probe_rewrite_user=KEPT, revise_generic=generic)
    monkeypatch.setattr(llm_module, "LLMGateway", lambda **_kwargs: make_gateway(backend))
    probe.add_probe(method="v0_original", source=probe.paragraph("P-A"), text=SOURCE_TEXT, generator="v0")
    for text in chat_texts():
        probe.add_probe(method="chat_rewrite", source=probe.paragraph("P-A"), text=text, generator="chat")
    probe.scan_gptzero(ScoreByText(low=("lifted",)), max_words=1000)  # one of the four is classed mixed
    code = probe_command.run_probe_generate(level="R7", models=f"{SOL}@high,{BIG}", prompts="user,generic")
    out = capsys.readouterr().out
    assert code == 0 and "Registered R7-PA-01, R7-PA-02, R7-PA-03; 1 failed" in out
    probe.scan_gptzero(ScoreByText(low=("pushed directional",)), max_words=1000)
    assert probe_command.run_probe_best() == 0
    out = capsys.readouterr().out
    assert "generic x openai:gpt-6-sol (effort high): mean ai 0.010" in out
    assert f"Lowest mean ai: --prompts generic --models {SOL}@high" in out
    assert "paragraphs that moved by section 4: P-A" in out and "combination moved: no" in out
    _csv, md_path = probe.write_table()
    assert "is not the verdict of that level" in md_path.read_text(encoding="utf-8")
