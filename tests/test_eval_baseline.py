"""Step 13: the baseline B0: its sections, its reference list, the citation screen, the stored run."""

from __future__ import annotations

import csv
import io

import pytest

from papertrail import config
from papertrail.evalkit import baseline
from papertrail.nodes import run_data
from papertrail.schemas import SECTION_NAMES, Brief, utc_now
from papertrail.tools.literature import PaperRecord, SourceUnavailable
from tests.fake_llm import FakeLLM
from tests.test_draft import make_gateway

BRIEF = Brief(task_id="DEV-01", area="Short-horizon Bitcoin direction forecasting", target_venue="ICAIF")
REPLY = """\
# Forecasting Bitcoin Direction with Sentiment Features

**Abstract**

We propose a study of sentiment features for Bitcoin direction forecasting [1]. Prior results are mixed
(Smith et al., 2020).

## 1. Introduction

Bitcoin is volatile and hard to forecast [2, 3]. Lee and Wu (2021) reported gains from sentiment data.

### 1.1 Motivation

Many studies evaluate on a single split.

## 2. Literature Review

Recurrent models were applied to daily prices [1], and tree ensembles to technical indicators [2-3].

## 3. Proposed Method

We will combine sentiment and price features in one gradient boosting model.

## 4. Experimental Setup

We plan a walk-forward evaluation against a random walk.

## 5. Discussion

Limits of the design are discussed here.

## 6. Conclusion and Future Work

The planned study would clarify whether sentiment adds signal.

## References

[1] J. Smith and A. Doe, "Deep learning for bitcoin price prediction," in Proc. ICAIF, 2020.
[2] Lee, K., & Wu, B. (2021). Forecasting cryptocurrency returns with transformers. Journal of Finance,
    3(2), 1-10.
[3] McNally S, Roche J, Caton S. Predicting the price of Bitcoin using machine learning. PDP 2018.
"""
INCOMPLETE = """\
Abstract: A short abstract about forecasting.

1. Introduction

Some introduction text [1].

2. Methods

What we plan to do.

3. Conclusion

A closing remark.
"""


def paper(title: str, *, year: int | None = 2020, authors: tuple[str, ...] = ("Jane Smith",)) -> PaperRecord:
    return PaperRecord(
        paper_id="ARXIV:2001.00001",
        source_db="arxiv",
        external_id="2001.00001",
        title=title,
        authors=authors,
        year=year,
        url="https://arxiv.org/abs/2001.00001",
        access_mode="live",
        retrieved_at=utc_now(),
    )


# =========================================================================== sections
def test_headings_are_matched_leniently_and_all_six_sections_are_found():
    structure = baseline.split_baseline(REPLY)
    assert structure.complete and structure.missing == []
    assert structure.title == "Forecasting Bitcoin Direction with Sentiment Features"
    assert list(structure.sections) == list(SECTION_NAMES)
    # "### 1.1 Motivation" is a subsection: its text stays in the introduction.
    assert structure.sections["introduction"][-1] == "Many studies evaluate on a single split."
    # "## 5. Discussion" has the form of the section headings but is none of the six: a part of its own.
    assert [(item["title"], item["paragraphs"]) for item in structure.other] == [
        ("Discussion", ["Limits of the design are discussed here."])
    ]
    assert structure.sections["experiments"] == ["We plan a walk-forward evaluation against a random walk."]
    assert len(structure.reference_lines) >= 3


@pytest.mark.parametrize(
    ("title", "section"),
    [
        ("Abstract", "abstract"),
        ("1. Introduction", "introduction"),
        ("II. RELATED WORK", "related_work"),
        ("Background and Related Work", "related_work"),
        ("3 Methodology", "methodology"),
        ("Proposed Approach", "methodology"),
        ("Experiments and Results", "experiments"),
        ("Planned Evaluation", "experiments"),
        ("Conclusions", "conclusion"),
        ("References", "references"),
        ("Discussion", None),
        ("Limitations", None),
    ],
)
def test_section_titles_map_to_the_six_sections(title, section):
    assert baseline.section_for(title) == section


def test_a_reply_without_all_sections_is_reported_incomplete_and_not_repaired():
    analysis = baseline.analyse(INCOMPLETE)
    assert analysis["structure"] == "incomplete"
    assert analysis["sections_missing"] == ["related_work", "experiments"]
    assert analysis["sections_found"] == ["abstract", "introduction", "methodology", "conclusion"]
    assert analysis["words_by_section"]["related_work"] == 0 and analysis["references"] == []
    assert analysis["reference_list_found"] is False
    with pytest.raises(baseline.BaselineError, match="no text left|related_work"):
        baseline.baseline_sections(analysis)


def test_own_citation_markers_are_found_and_removed_for_the_draft_version():
    text = "Models help [1], [2, 5-7]. It works (Smith et al., 2020; Wu and Li, 2021). Lee (2019) agrees."
    assert [kind for kind, _ in baseline.own_markers(text)] == [
        "numeric",
        "numeric",
        "author_year",
        "year_only",
    ]
    assert baseline.strip_own_markers(text) == "Models help,. It works. Lee agrees."
    assert baseline.marker_numbers("[2, 5-7]") == [2, 5, 6, 7]
    assert (
        baseline.strip_own_markers("In 2020 (a hard year) prices fell.")
        == "In 2020 (a hard year) prices fell."
    )
    sections = baseline.baseline_sections(baseline.analyse(REPLY))
    intro = next(s for s in sections if s.name == "introduction")
    assert (
        intro.blocks[0].text
        == "Bitcoin is volatile and hard to forecast. Lee and Wu reported gains from sentiment data."
    )
    assert baseline.analyse(REPLY)["own_citation_markers"]["counts"] == {
        "numeric": 4,
        "author_year": 1,
        "year_only": 1,
    }


# =========================================================================== references
def test_references_are_parsed_in_three_common_styles():
    refs = baseline.analyse(REPLY)["references"]
    assert [(r["number"], r["title"], r["year"], r["first_author"]) for r in refs] == [
        (1, "Deep learning for bitcoin price prediction", 2020, "smith"),
        (2, "Forecasting cryptocurrency returns with transformers", 2021, "lee"),
        (3, "Predicting the price of Bitcoin using machine learning", 2018, "mcnally"),
    ]
    assert "3(2), 1-10." in refs[1]["raw"]  # the wrapped line belongs to entry 2


def test_unnumbered_reference_lists_split_on_blank_lines_and_odd_entries_stay_unparsed():
    lines = ["Smith, J. (2020). A study of markets and models. Journal.", "", "???", "", "Doe 2019."]
    refs = baseline.extract_references(lines)
    assert [r.title for r in refs] == ["A study of markets and models", None, None]
    assert baseline.judge_reference(refs[1], [paper("Anything")]).verdict == "unparsed"


def test_the_screen_says_found_suspected_or_not_found():
    ref = baseline.Reference(
        index=1, raw="x", title="Deep learning for Bitcoin price prediction", year=2020, first_author="smith"
    )
    assert (
        baseline.judge_reference(ref, [paper("Deep Learning for Bitcoin Price Prediction")]).verdict
        == "found"
    )
    wrong_year = baseline.judge_reference(
        ref, [paper("Deep learning for bitcoin price prediction", year=2015)]
    )
    assert wrong_year.verdict == "suspected" and "year differs" in wrong_year.notes[0]
    wrong_author = baseline.judge_reference(
        ref, [paper("Deep learning for bitcoin price prediction", authors=("Bo Chen",))]
    )
    assert wrong_author.verdict == "suspected" and "first author differs" in wrong_author.notes[0]
    similar = baseline.judge_reference(ref, [paper("Deep learning for bitcoin price forecasting")])
    assert similar.verdict == "suspected" and config.BASELINE_TITLE_SUSPECTED <= similar.similarity < 0.9
    other = baseline.judge_reference(ref, [paper("A survey of reinforcement learning for robotics")])
    assert other.verdict == "not_found" and other.best is not None
    assert baseline.judge_reference(ref, []).verdict == "not_found"
    unknown_year = baseline.judge_reference(
        ref, [paper("Deep learning for bitcoin price prediction", year=None)]
    )
    assert unknown_year.verdict == "found"  # a missing year is no contradiction


def test_a_service_outage_gives_unchecked_never_not_found():
    refs = [
        baseline.Reference(index=1, raw="a", title="Deep learning for bitcoin price prediction", year=2020),
        baseline.Reference(index=2, raw="b", title="Another paper about bitcoin forecasting", year=2021),
    ]
    calls: list[str] = []

    def down(title: str):
        calls.append(title)
        raise SourceUnavailable("HTTP 429 after 5 attempts", service="semantic_scholar", status=429)

    checks = baseline.check_references(refs, {"semantic_scholar": down})
    assert [c.verdict for c in checks] == ["unchecked", "unchecked"]
    assert len(calls) == 1  # a service that failed is not asked again
    assert "semantic_scholar unavailable" in checks[1].notes[-1]
    # With a second service that answers, the verdict comes from it and the row says which one answered.
    checks = baseline.check_references(
        refs,
        {
            "semantic_scholar": down,
            "arxiv": lambda title: [paper("Deep learning for bitcoin price prediction")],
        },
    )
    # A match from the service that answered counts. Nothing similar there is NOT "not found" while another
    # service was down (first real baseline, run 20261207-161734-dev-01-5c79: Semantic Scholar answered 429
    # and five journal papers and books that arXiv does not hold were screened as not_found).
    assert [c.verdict for c in checks] == ["found", "unchecked"]
    assert checks[0].services == ["arxiv"] and any("semantic_scholar" in note for note in checks[0].notes)
    assert any("semantic_scholar did not answer" in note for note in checks[1].notes)
    # With every service answering, nothing similar is "not found".
    both = baseline.check_references(refs, {"semantic_scholar": lambda title: [], "arxiv": lambda title: []})
    assert [c.verdict for c in both] == ["not_found", "not_found"]


NESTED_REPLY = """# A Title

## Abstract

One paragraph of abstract text here.

## Introduction

Intro text.

## Related Work

Related text.

## Methodology

### Problem formulation

Formulation text.

### Evaluation protocol

Protocol text that belongs to the methodology.

## Experiments

### Baselines

Baseline text.

## Conclusion

Closing text.

## References

[1] A. Author. "A paper title that is long enough." Journal, 2020.
"""


def test_markdown_subsections_belong_to_the_section_above_them():
    """Run 20261207-161734-dev-01-5c79: '## Methodology' held only '###' subsections and was counted as 0
    words (structure incomplete), and '### Evaluation protocol' was taken for the experiments section."""
    structure = baseline.split_baseline(NESTED_REPLY)
    assert structure.complete and structure.other == []
    assert structure.sections["methodology"] == [
        "Formulation text.",
        "Protocol text that belongs to the methodology.",
    ]
    assert structure.sections["experiments"] == ["Baseline text."]
    nested = [h for h in structure.headings if str(h["section"]).startswith("subsection of")]
    assert [h["title"] for h in nested] == ["Problem formulation", "Evaluation protocol", "Baselines"]
    assert len(structure.reference_lines) >= 1


def test_a_section_that_only_exists_as_a_nested_heading_is_still_found():
    reply = NESTED_REPLY.replace("## Related Work\n\nRelated text.\n\n", "").replace(
        "## Introduction\n\nIntro text.\n",
        "## Introduction\n\nIntro text.\n\n### Related work\n\nNested related text.\n",
    )
    structure = baseline.split_baseline(reply)
    assert structure.complete
    assert structure.sections["related_work"] == ["Nested related text."]
    assert structure.sections["introduction"] == ["Intro text."]


# =========================================================================== the stored run
def searchers():
    return {"arxiv": lambda title: [paper("Deep learning for bitcoin price prediction")]}


def test_the_baseline_is_one_writer_call_stored_as_a_run_of_its_own():
    fake = FakeLLM({"baseline_plain": REPLY})
    result = baseline.run_baseline(BRIEF, make_gateway(fake))
    store = result.store
    assert fake.calls == 1 and fake.requests[0].prompt_id == "baseline_plain"
    prompt = fake.requests[0].messages[0][1]
    assert "Topic: Short-horizon Bitcoin direction forecasting" in prompt and "Target venue: ICAIF" in prompt
    assert "about 1900 words" in prompt and "Idea:" not in prompt
    manifest = store.read_manifest()
    assert manifest.kind == "baseline" and manifest.status == "completed" and manifest.mode == "full"
    assert manifest.stage_status["baseline"].status == "done"
    assert store.read_text(baseline.BASELINE_MD).startswith("# Forecasting Bitcoin Direction")
    analysis = store.read_json(baseline.BASELINE_JSON)
    assert analysis["structure"] == "complete" and analysis["prompt"] == "baseline_plain@v1"
    v0 = run_data.read_v0(store)  # the scan and lint tools read B0 through it
    assert [s.name for s in v0.sections] == list(SECTION_NAMES) and "[1]" not in v0.markdown
    assert analysis["version"]["text_sha256"] == v0.text_sha256
    assert store.read_manifest().cost_usd > 0  # the call is in the ledger of the run
    # The same brief on the same run is reused: no second call.
    again = baseline.run_baseline(BRIEF, make_gateway(fake), store=store)
    assert again.reused and fake.calls == 1


def test_the_idea_line_appears_only_when_the_brief_brings_an_idea():
    brief = Brief(
        task_id="DEV-02", area="Evaluation of forecasting", given_idea="Audit  look-ahead\nleakage."
    )
    variables = baseline.baseline_variables(brief)
    assert (
        variables["idea_line"] == "Idea: Audit look-ahead leakage."
        and variables["target_venue"] == "not specified"
    )
    assert baseline.baseline_variables(BRIEF)["idea_line"] == ""


def test_an_incomplete_baseline_is_kept_as_it_is_without_a_draft_version():
    result = baseline.run_baseline(BRIEF, make_gateway(FakeLLM({"baseline_plain": INCOMPLETE})))
    assert result.analysis["structure"] == "incomplete" and result.analysis["version"] is None
    assert not run_data.v0_exists(result.store)
    assert result.store.read_text(baseline.BASELINE_MD).strip() == INCOMPLETE.strip()


def test_the_citation_screen_writes_a_table_with_empty_human_columns():
    result = baseline.run_baseline(BRIEF, make_gateway(FakeLLM({"baseline_plain": REPLY})))
    screen = baseline.run_citation_check(result.store, searchers=searchers())
    assert screen["counts"] == {"found": 1, "suspected": 0, "not_found": 2, "unparsed": 0, "unchecked": 0}
    rows = baseline.read_citation_rows(result.store.path(baseline.CITATIONS_CSV))
    assert [row["auto_verdict"] for row in rows] == ["found", "not_found", "not_found"]
    assert all(row["human_verdict"] == "" and row["human_notes"] == "" for row in rows)
    assert tuple(rows[0]) == baseline.CSV_FIELDS
    # Reused while the references are unchanged (no second search).
    assert baseline.run_citation_check(result.store, searchers={"arxiv": lambda title: 1 / 0}) == screen


def test_a_reviewed_table_with_an_unknown_verdict_is_an_error(tmp_path):
    path = tmp_path / "t.csv"
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=baseline.CSV_FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerow(dict.fromkeys(baseline.CSV_FIELDS, "") | {"ref": "1", "human_verdict": "Exists"})
    writer.writerow(dict.fromkeys(baseline.CSV_FIELDS, "") | {"ref": "2", "human_verdict": "maybe"})
    path.write_text(buffer.getvalue(), encoding="utf-8")
    with pytest.raises(Exception, match="human_verdict 'maybe'"):
        baseline.read_citation_rows(path)


def test_cited_sentences_point_to_their_reference_entries():
    sentences = baseline.cited_sentences(baseline.analyse(REPLY))
    by_id = {item["sentence_id"]: item for item in sentences}
    assert [r["number"] for r in by_id["abstract-p1-s1"]["references"]] == [1]
    assert [r["number"] for r in by_id["abstract-p1-s2"]["references"]] == [1]  # (Smith et al., 2020)
    assert [r["number"] for r in by_id["introduction-p1-s1"]["references"]] == [2, 3]
    assert [r["number"] for r in by_id["introduction-p1-s2"]["references"]] == [2]  # Lee and Wu (2021)
    assert [r["number"] for r in by_id["related_work-p1-s1"]["references"]] == [1, 2, 3]
