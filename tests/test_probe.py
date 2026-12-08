"""Step 09D: the detector probes (``papertrail.probe``, ``probe_generate``, ``probe_local``).

Offline: the run is the small archive of the revision tests, GPTZero is a stand-in object, the base model is
answered by ``httpx.MockTransport`` and the local detectors by a function. The paragraphs of the test archive
are short, so the 120-200 word rule for probe paragraphs is lowered for these tests only."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from papertrail import cli, config, probe, probe_generate, probe_local
from papertrail.llm import LLMGateway
from papertrail.store import RunStore
from papertrail.text import word_count
from papertrail.tools import base_model
from tests.test_reauthor import make_refs
from tests.test_revise import revisable_store

BLOCK = "related_work-p2"
SOURCE_TEXT = (
    "Sentiment features from 2,500 tweets improved directional accuracy by 3.2 points [@S02]. These "
    "gains were measured against technical indicators used on their own [@S02]."
)
KEPT = (
    "Sentiment features built from 2,500 tweets raised directional accuracy by 3.2 points [@S02]. These "
    "gains were measured against technical indicators that were used on their own [@S02]."
)
NUMBER_CHANGED = KEPT.replace("3.2 points", "4.1 points")
CITATION_LOST = KEPT.replace("that were used on their own [@S02].", "taken alone.")


@pytest.fixture
def env(tmp_path, monkeypatch) -> RunStore:
    monkeypatch.setattr(config, "PROBE_PARAGRAPH_WORDS", (10, 200))
    monkeypatch.setattr(config, "HUMAN_REFS_DIR", make_refs(tmp_path / "human_refs"))
    store = revisable_store()
    probe.set_paragraphs({"P-A": (store.run_id, BLOCK)})
    return store


def source() -> probe.ProbeParagraph:
    return probe.paragraph("P-A")


def add(text: str, method: str = "human_edit", **kwargs: Any) -> dict[str, Any]:
    return probe.add_probe(method=method, source=source(), text=text, generator="test", **kwargs)


class FakeGPTZero:
    """Stands in for ``GPTZeroClient``: answers by a rule on the text and counts the requests."""

    def __init__(self, ai: float = 1.0) -> None:
        self.ai = ai
        self.documents: list[str] = []

    def predict(self, document: str) -> bytes:
        self.documents.append(document)
        ai = self.ai
        human = round(1.0 - ai, 6)
        return json.dumps(
            {
                "version": "test-version",
                "documents": [
                    {
                        "class_probabilities": {"ai": ai, "human": human, "mixed": 0.0},
                        "predicted_class": "ai" if ai >= 0.5 else "human",
                        "confidence_category": "high",
                        "document_classification": "AI_ONLY" if ai >= 0.5 else "HUMAN_ONLY",
                        "sentences": [{"generated_prob": ai}, {"generated_prob": max(ai - 0.2, 0.0)}],
                    }
                ],
            }
        ).encode("utf-8")


# =========================================================================== the fixed paragraphs
def test_a_fixed_paragraph_carries_its_text_terms_and_numbers_and_is_not_exchanged_without_a_reason(env):
    paragraph = source()
    assert paragraph.text == SOURCE_TEXT and paragraph.block_id == BLOCK and paragraph.index == 1
    assert paragraph.words == word_count(probe.scan_text(SOURCE_TEXT)) and "[@" not in probe.scan_text(
        SOURCE_TEXT
    )
    assert paragraph.title and paragraph.run_id == env.run_id
    with pytest.raises(probe.ProbeError, match="not exchanged once chosen"):
        probe.set_paragraphs({"P-A": (env.run_id, "related_work-p1")})
    probe.set_paragraphs({"P-A": (env.run_id, "related_work-p1")}, reason="R0 below 0.9")
    data = json.loads((probe.results_dir() / probe.PARAGRAPHS_FILE).read_text(encoding="utf-8"))
    assert source().block_id == "related_work-p1"
    assert (
        data["history"][0]["replaced"]["block_id"] == BLOCK and data["history"][0]["reason"] == "R0 below 0.9"
    )


def test_a_paragraph_outside_the_word_range_or_unknown_is_refused(env, monkeypatch):
    with pytest.raises(probe.ProbeError, match="no v0 paragraph"):
        probe.set_paragraphs({"P-B": (env.run_id, "related_work-p9")})
    monkeypatch.setattr(config, "PROBE_PARAGRAPH_WORDS", (120, 200))
    with pytest.raises(probe.ProbeError, match="a probe paragraph has 120 to 200"):
        probe.set_paragraphs({"P-B": (env.run_id, "related_work-p1")})
    with pytest.raises(probe.ProbeError, match="is not one of"):
        probe.set_paragraphs({"P-X": (env.run_id, BLOCK)})


# =========================================================================== registering and checking
def test_a_rewrite_that_keeps_the_content_passes_and_changed_content_fails_with_the_loops_reasons(env):
    kept = add(KEPT)
    assert kept["checks"]["passed"] and kept["checks"]["failed"] == [] and kept["id"] == "R5-PA-01"
    assert kept["audit"]["status"] == probe.AUDIT_NOT_RUN and kept["gptzero"] is None
    assert (probe.results_dir() / kept["text_file"]).read_text(encoding="utf-8").strip() == KEPT
    changed = add(NUMBER_CHANGED)
    assert not changed["checks"]["passed"] and "guard:numbers" in changed["checks"]["failed"]
    lost = add(CITATION_LOST)
    assert "guard:citations" in lost["checks"]["failed"]
    assert [r["id"] for r in probe.read_probes()] == ["R5-PA-01", "R5-PA-02", "R5-PA-03"]


def test_a_text_that_copies_six_words_of_a_human_example_fails_the_copy_check(env):
    example = (config.HUMAN_REFS_DIR / "calib" / "H003.txt").read_text(encoding="utf-8")
    copied = " ".join(example.split()[:8])
    record = add(f"{KEPT} {copied}.")
    assert "guard:exemplar_overlap" in record["checks"]["failed"]
    assert "H003" in record["checks"]["exemplar_overlap"]


def test_the_same_text_is_registered_once_and_the_control_must_be_the_source_itself(env):
    control = add(SOURCE_TEXT, method="v0_original")
    assert control["checks"] == {
        "applicable": False,
        "passed": True,
        "failed": [],
        "messages": ["the source paragraph itself: nothing to compare"],
    }
    with pytest.raises(probe.ProbeError, match="already registered as probe R0-PA-01"):
        add(SOURCE_TEXT.replace("[@S02]", "[@S01]"), method="human_edit")  # the same scan text
    with pytest.raises(probe.ProbeError, match="must be the text of P-A itself"):
        add(KEPT, method="v0_original")
    with pytest.raises(probe.ProbeError, match="unknown method"):
        add(KEPT, method="magic")


# =========================================================================== GPTZero
def test_a_scan_keeps_the_raw_answer_the_score_and_the_sentence_figures_and_never_sends_a_text_twice(env):
    add(SOURCE_TEXT, method="v0_original")
    add(KEPT)
    client = FakeGPTZero(ai=0.9)
    lines: list[str] = []
    done = probe.scan_gptzero(client, max_words=1000, progress=lines.append)
    assert [r["id"] for r in done] == ["R0-PA-01", "R5-PA-01"] and len(client.documents) == 2
    assert client.documents[1] == probe.scan_text(KEPT) and "[@" not in client.documents[1]
    score = probe.read_probes()[1]["gptzero"]
    assert (score["ai"], score["predicted_class"], score["detector_version"]) == (0.9, "ai", "test-version")
    assert (score["sentences"], score["sentence_ai_min"], score["sentence_ai_median"]) == (2, 0.7, 0.8)
    raw = json.loads((probe.gptzero_dir() / score["raw_path"]).read_text(encoding="utf-8"))
    assert raw["documents"][0]["class_probabilities"]["ai"] == 0.9  # the unmodified answer
    assert json.loads((probe.gptzero_dir() / "R5-PA-01.json").read_text(encoding="utf-8"))["ai"] == 0.9
    assert probe.words_sent() == sum(r["words"] for r in probe.read_probes())
    assert probe.scan_gptzero(client, max_words=1000) == [] and len(client.documents) == 2  # nothing left


def test_a_scan_past_a_limit_sends_nothing(env, monkeypatch):
    add(SOURCE_TEXT, method="v0_original")
    add(KEPT)
    client = FakeGPTZero()
    with pytest.raises(probe.ProbeError, match="more than --max-words 10; nothing was sent"):
        probe.scan_gptzero(client, max_words=10)
    probe.scan_gptzero(client, ["R0-PA-01"], max_words=1000)
    monkeypatch.setattr(config, "PROBE_GPTZERO_WORD_LIMIT", probe.words_sent() + 5)
    with pytest.raises(probe.ProbeError, match="would pass the stop line"):
        probe.scan_gptzero(client, max_words=1000)
    assert len(client.documents) == 1
    with pytest.raises(probe.ProbeError, match="unknown probe"):
        probe.scan_gptzero(client, ["R9-PA-01"], max_words=1000)


# =========================================================================== the verdict
def record_of(**overrides: Any) -> dict[str, Any]:
    base = {
        "id": "B2-PA-01",
        "method": "base_notes",
        "source": "P-A",
        "fk_grade": 14.0,
        "source_fk_grade": 15.0,
        "checks": {"applicable": True, "passed": True, "failed": []},
        "audit": {"status": probe.AUDIT_PASSED},
        "gptzero": {"ai": 0.2, "predicted_class": "human"},
    }
    return base | overrides


def test_a_probe_moved_only_when_the_detector_the_checks_the_audit_and_the_grade_all_hold():
    assert probe.moved(record_of()) == (True, [])
    assert probe.moved(record_of(gptzero={"ai": 0.7, "predicted_class": "mixed"}))[0]  # another class counts
    assert not probe.moved(record_of(gptzero={"ai": 0.97, "predicted_class": "ai"}))[0]
    assert not probe.moved(record_of(gptzero=None))[0]
    failed_guard = record_of(checks={"applicable": True, "passed": False, "failed": ["guard:numbers"]})
    assert probe.moved(failed_guard) == (False, ["checks failed: guard:numbers"])  # whatever GPTZero says
    assert probe.detector_moved(failed_guard)
    assert not probe.moved(record_of(audit={"status": probe.AUDIT_NOT_RUN}))[0]
    assert not probe.moved(record_of(audit={"status": probe.AUDIT_FAILED}))[0]
    assert not probe.moved(record_of(fk_grade=12.5))[0]  # 2.5 grades away from the source
    assert probe.moved(record_of(method="v0_original")) == (False, ["the control"])


def test_a_method_moved_when_two_of_the_three_paragraphs_did():
    one = [
        record_of(source="P-A"),
        record_of(id="B2-PB-01", source="P-B", gptzero={"ai": 1.0, "predicted_class": "ai"}),
    ]
    assert probe.verdicts(one)["base_notes"]["moved"] is False
    two = [*one, record_of(id="B2-PC-01", source="P-C")]
    verdict = probe.verdicts(two)["base_notes"]
    assert verdict["moved"] is True and verdict["paragraphs_moved"] == ["P-A", "P-C"]
    uncontrolled = [
        record_of(
            id=f"B1-{p}-01",
            method="base_continue",
            source=p,
            checks={"passed": False, "failed": ["guard:numbers"]},
        )
        for p in ("P-A", "P-B")
    ]
    verdict = probe.verdicts(uncontrolled)["base_continue"]
    assert (
        verdict["detector_moved"] is True and verdict["moved"] is False and verdict["paragraphs_moved"] == []
    )


def test_the_table_lists_every_probe_with_its_scores_and_the_methods(env):
    add(SOURCE_TEXT, method="v0_original")
    add(NUMBER_CHANGED, note="changed a number on purpose")
    probe.scan_gptzero(FakeGPTZero(ai=0.3), max_words=1000)
    probe.update_probe("R5-PA-01", local={"desklib-academic": 0.42})
    csv_path, md_path = probe.write_table()
    rows = csv_path.read_text(encoding="utf-8").splitlines()
    assert rows[0].split(",") == list(probe.COLUMNS) and len(rows) == 3
    text = md_path.read_text(encoding="utf-8")
    assert "| R0-PA-01 | v0_original |" in text and "| control |" in text
    assert "| no (guard:numbers" in text and "desklib-academic 0.420" in text
    assert "| R5 | human_edit | 1 | 1 | P-A | none | no |" in text  # the detector moved, the content did not
    assert "- R5-PA-01: changed a number on purpose" in text
    with pytest.raises(probe.ProbeError, match="is fixed"):
        probe.update_probe("R5-PA-01", words=1)


# =========================================================================== the base model's frame and B1
def test_the_frame_is_a_document_opening_and_not_an_instruction(env):
    pool, _report = __import__("papertrail.human_refs", fromlist=["x"]).exemplar_pool()
    paragraph = source()
    exemplars = probe_generate.frame_exemplars(paragraph, pool)
    assert {e.split for e in exemplars} == {"calib"} and {e.section_type for e in exemplars} == {
        "related_work"
    }
    lead = probe_generate.lead_words(paragraph)
    assert (
        lead == "Sentiment features from 2,500 tweets improved directional accuracy"
    )  # 8 of the sentence's 11 words
    frame = probe_generate.build_frame(paragraph, exemplars, lead=lead)
    assert frame.startswith(paragraph.title + "\n\nAnonymous Author(s)\n")
    assert (
        f"1 Introduction\n\n{exemplars[0].text}\n\n{exemplars[1].text}\n\n2 Related Work\n\n{lead}" in frame
    )
    assert frame.endswith(lead)  # the model continues right after the first words
    for word in ("Rewrite", "rewrite", "You are", "Write ", "instruction"):
        assert word not in frame
    assert probe_generate.target_opening("introduction") == ""  # the target continues the same section
    assert probe_generate.seed_for("B1", "P-A", 0) == probe_generate.seed_for("B1", "P-A", 0)
    assert probe_generate.seed_for("B1", "P-A", 0) != probe_generate.seed_for("B1", "P-A", 1)


def test_a_sample_is_cut_at_a_sentence_end_and_a_short_one_is_not_usable():
    sentences = [
        "One two three four five.",
        "Six seven eight nine ten.",
        "Eleven twelve thirteen fourteen fifteen.",
    ]
    assert probe_generate.length_range(10) == (8, 13)
    text, how = probe_generate.fit_length(" ".join(sentences), 10)
    assert text == " ".join(sentences[:2]) and "cut at a sentence end (1 sentence(s) removed)" in how
    text, how = probe_generate.fit_length(" ".join(sentences[:2]) + " An unfinished", 10)
    assert text == " ".join(sentences[:2]) and how == "unfinished last sentence dropped"
    text, how = probe_generate.fit_length(sentences[0], 10)
    assert text is None and "fewer than the 8 needed" in how
    assert probe_generate.fit_length(" ".join(sentences[:2]), 10) == (" ".join(sentences[:2]), "as generated")


def test_the_samples_to_scan_are_the_two_lowest_scores_and_one_other_or_three_at_random():
    usable = [{"text": f"t{i}"} for i in range(8)]
    scores = [0.9, 0.2, 0.8, 0.1, 0.7, 0.6, 0.5, 0.4]
    picks = probe_generate.pick_for_scan("P-A", usable, scores)
    assert [p for p, _ in picks][:2] == [3, 1] and [why for _, why in picks][:2] == ["lowest local score"] * 2
    assert picks[2][1] == "drawn at random" and picks[2][0] not in (3, 1)
    assert picks == probe_generate.pick_for_scan("P-A", usable, scores)  # the draw is seeded
    blind = probe_generate.pick_for_scan("P-A", usable, None)
    assert len({p for p, _ in blind}) == 3 and {why for _, why in blind} == {
        "drawn at random (no local score)"
    }


class BaseServer:
    """An Ollama stand-in whose continuation depends on the seed: every third one is too short."""

    def __init__(self) -> None:
        self.bodies: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.bodies.append(body)
        number = len([b for b in self.bodies if b["options"]["num_predict"] > 1])
        if body["options"]["num_predict"] == 1:
            text = " x"
        elif number % 3 == 0:
            text = " in a way."
        else:
            text = (
                f", which sample {number} of the model explains at some length in plain words. "
                "It goes on a little."
            )
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "response": text,
                "done": True,
                "done_reason": "stop",
                "eval_count": 9,
            },
        )


def test_b1_keeps_sampling_until_enough_usable_samples_and_registers_the_picked_ones(env, monkeypatch):
    monkeypatch.setattr(config, "PROBE_B1_SAMPLES", 4)
    server = BaseServer()
    gateway = LLMGateway(
        node="test", capabilities={"models": {}}, sleep=lambda _s: None, warn=lambda _m: None
    )

    def scorer(texts):
        return {"fake": [0.9 - 0.1 * i for i in range(len(texts))], "other": [0.5] * len(texts)}

    with base_model.OllamaClient(transport=httpx.MockTransport(server)) as client:
        record = probe_generate.generate_b1(gateway, client, source(), scorer=scorer, rank_by="fake")
    assert server.bodies[0]["options"]["num_predict"] == 1  # the warm-up request
    assert all(b["raw"] is True and b["options"]["stop"] == ["\n\n"] for b in server.bodies[1:])
    assert all(b["prompt"] == record["frame"] for b in server.bodies)
    samples = record["samples"]
    assert [s["usable"] for s in samples] == [True, True, False, True, True]  # the short one was dropped
    assert "fewer than" in samples[2]["fit"] and samples[2]["text"] is None
    usable = [s for s in samples if s["usable"]]
    assert all(s["text"].startswith(record["lead"]) for s in usable)
    low, high = record["length_range_words"]
    assert all(low <= s["words"] <= high for s in usable)
    assert len({s["seed"] for s in samples}) == len(samples)
    picked = [s for s in usable if "probe" in s]
    assert len(picked) == 3 and record["registered"] == [
        s["probe"] for s in sorted(picked, key=lambda s: s["probe"])
    ]
    assert {usable[3]["probe"], usable[2]["probe"]} <= set(record["registered"])  # the two lowest scores
    stored = {r["id"]: r for r in probe.read_probes()}
    assert set(stored) == set(record["registered"])
    first = stored[usable[3]["probe"]]
    assert first["method"] == "base_continue" and first["generator"] == "ollama:llama3:text"
    assert first["local"] == {"fake": pytest.approx(0.6), "other": 0.5}
    assert not first["checks"]["passed"] and "guard:numbers" in first["checks"]["failed"]  # content not kept
    assert (
        first["generation"]["seed"] == usable[3]["seed"] and first["generation"]["prompt"] == "base_frame@v1"
    )
    saved = json.loads((probe.results_dir() / "generation" / "B1" / "P-A.json").read_text(encoding="utf-8"))
    assert saved["samples"] == json.loads(json.dumps(samples)) and saved["rank_by"] == "fake"


def test_b1_registers_nothing_when_too_few_samples_are_usable(env, monkeypatch):
    monkeypatch.setattr(config, "PROBE_B1_SAMPLES", 4)
    monkeypatch.setattr(config, "PROBE_B1_MAX_ATTEMPTS", 4)
    gateway = LLMGateway(
        node="test", capabilities={"models": {}}, sleep=lambda _s: None, warn=lambda _m: None
    )
    with base_model.OllamaClient(transport=httpx.MockTransport(BaseServer())) as client:
        with pytest.raises(probe.ProbeError, match="only 3 usable sample"):
            probe_generate.generate_b1(gateway, client, source(), warm_up=False)
    assert probe.read_probes() == []


# =========================================================================== R1 and the local scores
def test_the_auc_run_reports_both_groups_words_and_names_the_ranker(env):
    generated = [{"id": f"g{i}", "group": "v0", "text": "g " * (50 + i), "words": 50 + i} for i in range(6)]
    human = [{"id": f"h{i}", "group": "human", "text": "h " * (80 + i), "words": 80 + i} for i in range(4)]

    def scorer(texts):
        return {
            "desklib-academic": [0.9 if t.startswith("g") else 0.1 for t in texts],
            "desklib-general": [0.5] * len(texts),
        }

    result = probe_local.run_auc(scorer, generated=generated, human=human)
    assert (
        result["detectors"]["desklib-academic"]["auc"] == 1.0
        and result["detectors"]["desklib-general"]["auc"] == 0.5
    )
    assert result["qualified"] == ["desklib-academic"] and result["rank_by"] == "desklib-academic"
    assert result["words"]["v0"] == {
        "n": 6,
        "min": 50,
        "q1": 51.2,
        "median": 52.5,
        "q3": 53.8,
        "max": 55,
        "mean": 52.5,
    }
    assert result["words"]["human"]["n"] == 4 and result["words"]["human"]["min"] == 80
    assert (
        "text" not in result["paragraphs"][0] and result["paragraphs"][0]["scores"]["desklib-academic"] == 0.9
    )
    text = (probe.results_dir() / probe_local.AUC_MD).read_text(encoding="utf-8")
    assert (
        "| desklib-academic | 1.000 |" in text
        and "| yes |" in text
        and "Ranker of the generating levels: `desklib-academic`." in text
    )
    assert probe_local.read_auc()["rank_by"] == "desklib-academic"
    weak = probe_local.run_auc(
        lambda texts: {"desklib-general": [0.5] * len(texts)}, generated=generated, human=human
    )
    assert weak["qualified"] == [] and weak["rank_by"] is None


def test_the_v0_paragraphs_of_the_dev_runs_and_the_human_paragraphs_are_read_as_scan_text(env):
    state = config.eval_results_dir("dev") / "runs.json"
    state.parent.mkdir(parents=True, exist_ok=True)
    tasks = {
        "T-1": {"arms": {"v0": {"status": "done", "run_id": env.run_id}}},
        "T-2": {"arms": {"v0": {"status": "failed"}}},
    }
    state.write_text(json.dumps({"tasks": tasks}), encoding="utf-8")
    generated = probe_local.dev_v0_paragraphs()
    assert [g["id"] for g in generated][:3] == [
        "T-1/abstract-p1",
        "T-1/introduction-p1",
        "T-1/related_work-p1",
    ]
    assert all("[@" not in g["text"] and g["words"] == word_count(g["text"]) for g in generated)
    human = probe_local.human_paragraphs()
    assert [h["id"] for h in human] == ["H001", "H002", "H003", "H004", "H005", "H006", "H101"]
    assert {h["split"] for h in human} == {"calib", "study"}


def test_registered_probes_get_the_local_scores_they_lack(env):
    add(SOURCE_TEXT, method="v0_original")
    add(KEPT)
    probe.update_probe("R0-PA-01", local={"fake": 0.99})
    seen: list[list[str]] = []

    def scorer(texts):
        seen.append(list(texts))
        return {"fake": [0.25] * len(texts)}

    assert probe_local.score_probes(scorer) == ["R5-PA-01"] and seen == [[probe.scan_text(KEPT)]]
    assert probe.read_probes()[1]["local"] == {"fake": 0.25}
    assert probe_local.score_probes(scorer) == [] and len(seen) == 1


# =========================================================================== the command
def test_the_probe_command_adds_a_text_from_a_file_and_writes_the_table(env, tmp_path, capsys):
    path = Path(tmp_path / "edit.txt")
    path.write_text(NUMBER_CHANGED, encoding="utf-8")
    code = cli.main(
        [
            "probe",
            "add",
            "--method",
            "human_edit",
            "--source",
            "P-A",
            "--file",
            str(path),
            "--generator",
            "person",
        ]
    )
    out = capsys.readouterr().out
    assert (
        code == 0
        and "Registered R5-PA-01 (human_edit, P-A)" in out
        and "checks: FAILED (guard:numbers" in out
    )
    assert cli.main(["probe", "table"]) == 0
    assert "| R5-PA-01 | human_edit | person | P-A |" in capsys.readouterr().out
    assert cli.main(["probe", "scan"]) == 2  # no GPTZero key in the test environment: nothing is sent
    assert "GPTZERO_API_KEY is not set" in capsys.readouterr().err
    assert (
        cli.main(
            [
                "probe",
                "add",
                "--method",
                "human_edit",
                "--source",
                "P-B",
                "--file",
                str(path),
                "--generator",
                "p",
            ]
        )
        == 2
    )
    assert "P-B' is not fixed yet" in capsys.readouterr().err


# =========================================================================== correcting a label
def test_relabelling_a_probe_changes_its_labels_keeps_text_and_scores_and_records_the_correction(env):
    add(SOURCE_TEXT, method="v0_original")
    before = add(KEPT, note="rewritten by hand")
    probe.scan_gptzero(FakeGPTZero(ai=0.1), max_words=1000)
    audit = {"status": probe.AUDIT_PASSED, "record": {"verdict": "pass"}}
    probe.update_probe("R5-PA-01", audit=audit, local={"fake": 0.5}, cost_usd=0.01)
    scored = probe.read_probes()[1]
    after = probe.relabel_probe(
        "R5-PA-01",
        method="chat_rewrite",
        generator="a chat assistant",
        note="pasted from a chat interface",
        reason="the text was not written by a person",
    )
    assert (after["method"], after["level"], after["generator"]) == ("chat_rewrite", "RC", "a chat assistant")
    assert after["id"] == "R5-PA-01" and after["note"] == "pasted from a chat interface"  # the id is kept
    changed = {*probe.LABEL_FIELDS, "corrections"}
    assert set(after) - set(scored) == {"corrections"}
    for field in set(scored) - changed:  # the text, its hash, checks, audit, every score, the cost
        assert after[field] == scored[field], field
    assert after["audit"] == audit and after["local"] == {"fake": 0.5} and after["gptzero"]["ai"] == 0.1
    (correction,) = after["corrections"]
    assert correction["reason"] == "the text was not written by a person" and correction["at"]
    assert correction["before"] == {
        "method": "human_edit",
        "level": "R5",
        "generator": "test",
        "note": before["note"],
    }
    assert probe.probe_text(after) == KEPT
    summary = probe.verdicts(probe.read_probes())
    assert "human_edit" not in summary and summary["chat_rewrite"]["paragraphs_detector_moved"] == ["P-A"]
    _csv, md_path = probe.write_table()
    assert "| R5-PA-01 | chat_rewrite | a chat assistant |" in md_path.read_text(encoding="utf-8")
    assert "[labels corrected 1 time(s)]" in md_path.read_text(encoding="utf-8")
    header, _control, row = _csv.read_text(encoding="utf-8").splitlines()
    position = header.split(",").index("label_corrections")
    assert row.split(",")[0] == "R5-PA-01" and "chat_rewrite" in row and header.split(",")[position - 1]
    stored = probe.read_probes()[1]
    assert (
        probe._row(stored)["label_corrections"] == 1
        and probe._row(probe.read_probes()[0])["label_corrections"] == 0
    )
    assert probe.next_probe_id("chat_rewrite", "P-A") == "RC-PA-01"  # new chat rewrites get the new level
    with pytest.raises(probe.ProbeError, match="needs a reason"):
        probe.relabel_probe("R5-PA-01", method="human_edit", generator="g", note="n", reason=" ")
    with pytest.raises(probe.ProbeError, match="the control cannot be relabelled"):
        probe.relabel_probe("R0-PA-01", method="human_edit", generator="g", note="n", reason="r")
    with pytest.raises(probe.ProbeError, match="the control cannot be relabelled"):
        probe.relabel_probe("R5-PA-01", method="v0_original", generator="g", note="n", reason="r")
    for unknown in ("R9-PA-01", "../paragraphs"):
        with pytest.raises(probe.ProbeError, match="unknown probe"):
            probe.relabel_probe(unknown, method="human_edit", generator="g", note="n", reason="r")
    with pytest.raises(probe.ProbeError, match="nothing to correct"):  # the same labels again
        probe.relabel_probe(
            "R5-PA-01",
            method="chat_rewrite",
            generator="a chat assistant",
            note="pasted from a chat interface",
            reason="again",
        )
    with pytest.raises(probe.ProbeError, match="needs a generator and a note"):
        probe.relabel_probe("R5-PA-01", method="human_edit", generator="g", note=" ", reason="r")
    # labels and their history change through relabel_probe only
    for field, value in (("note", "x"), ("generator", "x"), ("level", "R5"), ("corrections", [])):
        with pytest.raises(probe.ProbeError, match="is fixed"):
            probe.update_probe("R5-PA-01", **{field: value})
    assert len(probe.read_probes()[1]["corrections"]) == 1
    code = cli.main(
        ["probe", "relabel", "--probe", "R5-PA-01", "--method", "human_edit", "--generator", "person"]
        + ["--note", "back", "--reason", "test of the command"]
    )
    assert code == 0 and len(probe.read_probes()[1]["corrections"]) == 2
