"""Step 13: the reader study (M9): paragraph treatment, assignment, sheets, scoring."""

from __future__ import annotations

import csv
import json

import pytest

from papertrail import config
from papertrail.evalkit import study
from tests.eval_fixtures import run_offline

HUMAN = (
    "Price formation in cryptocurrency markets has been studied with a wide range of statistical tools "
    "[{n}]. "
    "Early work relied on autoregressive models fitted to daily closing prices, while later studies "
    "turned to "
    "recurrent networks and tree ensembles (Smith et al., 2019). Paragraph number {n} adds that "
    "results differ "
    "across exchanges and sampling frequencies, which makes direct comparison between studies difficult for "
    "anyone who wants to build on them. A further complication is that most data sets end before the largest "
    "price swings, so that the reported accuracy may not carry over to later and more turbulent periods."
)


def write_human_refs(folder, *, study_rows=9, licence="CC BY 4.0"):
    """A manifest with ``study_rows`` usable study paragraphs, one too short, one with a table reference, and
    two calib rows whose files do not exist (the study tools must never open them)."""
    (folder / "study").mkdir(parents=True, exist_ok=True)
    rows = []
    kinds = ("introduction", "related_work", "methodology")
    for n in range(1, study_rows + 1):
        ident = f"H{100 + n}"
        (folder / "study" / f"{ident}.txt").write_text(HUMAN.format(n=n), encoding="utf-8")
        rows.append((ident, "study", kinds[n % 3], f"study/{ident}.txt", licence))
    (folder / "study" / "H190.txt").write_text("Too short to be an item [3].", encoding="utf-8")
    rows.append(("H190", "study", "introduction", "study/H190.txt", licence))
    (folder / "study" / "H191.txt").write_text(
        HUMAN.format(n=5) + " See Table 2 for details.", encoding="utf-8"
    )
    rows.append(("H191", "study", "methodology", "study/H191.txt", licence))
    rows.append(("H001", "calib", "introduction", "calib/H001.txt", licence))
    rows.append(("H002", "calib", "methodology", "calib/H002.txt", licence))
    with (folder / "MANIFEST.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(study.MANIFEST_FIELDS), lineterminator="\n")
        writer.writeheader()
        for ident, split, kind, file, row_licence in rows:
            writer.writerow(
                {
                    "id": ident,
                    "split": split,
                    "source_title": "A paper about cryptocurrency markets",
                    "authors": "A. Author",
                    "year": "2019",
                    "venue": "Journal",
                    "doi_or_url": "https://doi.org/10.0000/x",
                    "published_date": "2019-06-14",
                    "license": row_licence,
                    "license_checked_on": "2026-12-07" if row_licence else "",
                    "section_type": kind,
                    "paragraph_locator": "Section 1",
                    "words": "70",
                    "file": file,
                }
            )


# =========================================================================== paragraph treatment
def test_citations_become_ref_in_generated_and_human_text():
    generated = "An LSTM reached 54.3% accuracy [@S01]. Others disagree [@S02; @S03], as **noted** before."
    assert study.with_ref_markers(generated, human=False) == (
        "An LSTM reached 54.3% accuracy [REF]. Others disagree [REF], as noted before."
    )
    human = "Models help [1], [2, 5-7]. It works (Smith et al., 2020; Wu and Li, 2021) in 2020 (a hard year)."
    assert (
        study.with_ref_markers(human, human=True)
        == "Models help [REF]. It works [REF] in 2020 (a hard year)."
    )


def test_paragraphs_outside_the_word_range_or_with_numbered_references_are_left_out():
    text = study.with_ref_markers(HUMAN.format(n=1), human=True)
    assert study.exclusion_reason(text) is None
    assert "words (outside 80-200)" in study.exclusion_reason("Short paragraph.")
    assert "figure, table" in study.exclusion_reason(text + " As Figure 3 shows, it holds.")
    assert "figure, table" in study.exclusion_reason(text + " See Section 4.")
    assert "formula" in study.exclusion_reason(text + " We set x = 3 here.")
    assert study.mentions_recent_year("Data from 2023 are used.") and not study.mentions_recent_year(
        "In 2019."
    )


def test_the_assignment_never_gives_a_reader_both_versions_and_balances_them():
    for reader in range(3):
        versions = [study.assigned_version(unit, reader) for unit in range(16)]
        assert versions.count("A0") == versions.count("A1") == 8
    for unit in range(16):
        seen = {study.assigned_version(unit, reader) for reader in range(3)}
        assert seen == {"A0", "A1"}  # every unit is read in both versions across the three readers
    assert study.assigned_version(0, 0) == "A0" and study.assigned_version(0, 1) == "A1"


def test_only_study_paragraphs_with_a_recorded_licence_are_used(tmp_path):
    write_human_refs(tmp_path, study_rows=4)
    usable, left_out = study.human_paragraphs(tmp_path)
    assert [item["source"] for item in usable] == ["H101", "H102", "H103", "H104"]
    assert all("[REF]" in item["text"] and "[1]" not in item["text"] for item in usable)
    assert any("H190" in line and "outside 80-200" in line for line in left_out)
    assert any("H191" in line and "figure, table" in line for line in left_out)
    write_human_refs(tmp_path, study_rows=2, licence="")
    usable, left_out = study.human_paragraphs(tmp_path)
    assert usable == [] and all("licence not recorded" in line for line in left_out)
    with pytest.raises(study.StudyError, match="MANIFEST.csv does not exist|does not exist"):
        study.human_paragraphs(tmp_path / "nowhere")


# =========================================================================== build and score
@pytest.fixture
def built(tmp_path, monkeypatch):
    """A trial build on an offline run. The test drafts are short, so the word range is widened here."""
    monkeypatch.setattr(config, "STUDY_WORD_RANGE", (10, 200))
    result, _, _, _ = run_offline(tmp_path, arms="v0,O,H")
    write_human_refs(config.human_refs_dir())
    return result, study.build_study(result.state, split="dev", arm="H", dry_run=True)


def test_a_trial_build_writes_sheets_a_printable_page_and_a_private_key(built):
    _, build = built
    assert (
        build.dry_run
        and build.folder == config.study_dir() / "dry_run"
        and build.readers == ["R1", "R2", "R3"]
    )
    assert build.human == config.STUDY_HUMAN_PARAGRAPHS and 1 <= build.units <= config.STUDY_UNITS
    assert any(
        "changed content unit" in warning for warning in build.warnings
    )  # fewer than 16: said, not hidden
    key = json.loads(build.key_file.read_text(encoding="utf-8"))
    assert key["trial"] is True and key["arm"] == "H" and build.key_file.parent.name == "private"
    assert {item["section"] for item in key["units"]} <= set(config.STUDY_SECTIONS)
    orders = []
    for index, reader in enumerate(build.readers):
        items = key["readers"][reader]
        assert len(items) == build.units + build.human
        units = [item["unit"] for item in items if item["unit"] is not None]
        assert len(units) == len(set(units)) == build.units  # no reader sees both versions of a unit
        for item in items:
            if item["unit"] is not None:
                assert item["class"] == study.assigned_version(item["unit"], index)
        assert sum(1 for item in items if item["class"] == "human") == build.human
        orders.append([item["source"] for item in items])
        with (build.folder / f"reader_{reader}.csv").open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        assert rows[0]["item"] == study.LLM_USE_ITEM and [row["item"] for row in rows[1:]] == [
            i["item"] for i in items
        ]
        text = " ".join(row["paragraph"] for row in rows[1:])
        assert "[@S" not in text and "[1]" not in text and "H1" not in text  # no source or class shows
        page = (build.folder / f"reader_{reader}.html").read_text(encoding="utf-8")
        assert "TRIAL" in page and page.count('class="item"') == len(items) and "answer_key" not in page
    assert orders[0] != orders[1]  # each reader has an order of their own
    assert sorted(orders[0]) == sorted(orders[1]) == sorted(orders[2])


def test_a_real_build_refuses_without_the_selected_arm_or_with_too_few_human_paragraphs(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(config, "STUDY_WORD_RANGE", (10, 200))
    result, _, _, _ = run_offline(tmp_path, arms="v0,O")
    write_human_refs(config.human_refs_dir(), study_rows=5)
    with pytest.raises(study.StudyError, match="selected at the freeze"):
        study.build_study(result.state, split="dev")
    with pytest.raises(study.StudyError, match="5 usable human paragraph"):
        study.build_study(result.state, split="dev", arm="O")
    trial = study.build_study(result.state, split="dev", dry_run=True)  # a dry run goes on and says so
    assert trial.arm == "O" and trial.human == 5 and any("human paragraph" in w for w in trial.warnings)
    with pytest.raises(study.StudyError, match="--arm 'G'"):
        study.build_study(result.state, split="dev", arm="G", dry_run=True)
    with pytest.raises(study.StudyError, match="no recorded Bitcoin task"):
        study.build_study({"tasks": {}}, split="dev", arm="O")


def fill(build, reader, guess, *, llm_use="daily", skip=()):
    """Write a returned sheet into responses/: ``guess`` maps the true class to the reader's answer."""
    key = json.loads(build.key_file.read_text(encoding="utf-8"))
    target = build.folder / study.RESPONSES_DIR
    target.mkdir(parents=True, exist_ok=True)
    with (target / f"reader_{reader}.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(study.SHEET_FIELDS), lineterminator="\n")
        writer.writeheader()
        writer.writerow({"item": study.LLM_USE_ITEM, "paragraph": "", "guess": llm_use})
        for item in key["readers"][reader]:
            answer = "" if item["item"] in skip else guess[item["class"]]
            writer.writerow(
                {
                    "item": item["item"],
                    "paragraph": "",
                    "guess": answer,
                    "confidence": "2",
                    "reason": "too smooth",
                }
            )
    return key


def test_scoring_gives_accuracy_shares_and_exact_intervals(built):
    _, build = built
    units, human = build.units, build.human
    key = fill(build, "R1", {"human": "A", "A0": "A", "A1": "A"})  # always AI
    fill(build, "R2", {"human": "H", "A0": "A", "A1": "A"}, llm_use="rarely")  # everything right
    skipped = key["readers"]["R3"][0]
    fill(build, "R3", {"human": "H", "A0": "H", "A1": "A"}, skip=(skipped["item"],))
    result = study.score_study(
        key_file=build.key_file, responses=build.folder / study.RESPONSES_DIR, out_dir=build.folder
    )
    total = units + human
    assert result["readers_scored"] == 3 and result["meets_minimum_readers"] and result["trial"] is True
    r1, r2, r3 = (result["per_reader"][name] for name in ("R1", "R2", "R3"))
    assert r1["accuracy"] == pytest.approx(units / total) == r1["always_ai_baseline"]
    assert r2["accuracy"] == 1.0 and r2["llm_use"] == "rarely" and r1["llm_use"] == "daily"
    assert r3["not_answered"] == 1 and r3["judgements"] == total - 1
    pooled = result["pooled"]
    assert pooled["judgements"] == 3 * total - 1 and pooled["not_answered"] == 1
    judged = pooled["judged_human"]
    # human paragraphs: R1 says AI for all, R2 and R3 say human (minus the one R3 skipped, if it was human)
    skipped_human = 1 if skipped["class"] == "human" else 0
    assert (judged["human"]["k"], judged["human"]["n"]) == (
        2 * human - skipped_human,
        3 * human - skipped_human,
    )
    assert judged["A1"]["k"] == 0  # nobody called an A1 paragraph human
    a0_r3 = sum(
        1 for item in key["readers"]["R3"] if item["class"] == "A0" and item["item"] != skipped["item"]
    )
    assert judged["A0"]["k"] == a0_r3
    assert judged["human"]["text"].startswith(f"{judged['human']['k']}/{judged['human']['n']} = ")
    assert "95% CI" in judged["human"]["text"]
    assert pooled["a1_minus_a0"] == pytest.approx(0 - judged["A0"]["share"])
    assert result["reason_words"][0] == ("smooth", 3 * total)  # every row of the sheets carries the reason
    assert result["without_recent_years"]["judgements"] == pooled["judgements"] - result["recent_year_items"]
    text = (build.folder / "score.md").read_text(encoding="utf-8")
    assert "TRIAL" in text and "| pooled |" in text and "descriptive only" in text
    assert study.read_score(build.folder)["readers_scored"] == 3


def test_scoring_refuses_unreadable_answers_and_reports_missing_readers(built):
    _, build = built
    fill(build, "R1", {"human": "H", "A0": "A", "A1": "A"})
    result = study.score_study(
        key_file=build.key_file, responses=build.folder / study.RESPONSES_DIR, out_dir=build.folder
    )
    assert result["readers_scored"] == 1 and result["meets_minimum_readers"] is False
    assert "protocol asks for at least 3" in study.score_markdown(result)
    fill(build, "R2", {"human": "maybe", "A0": "A", "A1": "A"})
    with pytest.raises(study.StudyError, match="guess 'maybe' is not H or A"):
        study.score_study(
            key_file=build.key_file, responses=build.folder / study.RESPONSES_DIR, out_dir=build.folder
        )
    fill(build, "R2", {"human": "H", "A0": "A", "A1": "A"}, llm_use="sometimes")
    with pytest.raises(study.StudyError, match="LLM use 'sometimes'"):
        study.score_study(
            key_file=build.key_file, responses=build.folder / study.RESPONSES_DIR, out_dir=build.folder
        )
    with pytest.raises(study.StudyError, match="build the study first"):
        study.score_study(key_file=build.folder / "nope.json")
