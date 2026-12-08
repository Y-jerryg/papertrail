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
