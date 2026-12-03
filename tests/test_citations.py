"""Step 07: the deterministic ``verify_citations`` tool (papertrail.tools.citations). Offline."""

from __future__ import annotations

import pytest

from papertrail import schemas as s
from papertrail.tools import quality
from papertrail.tools.citations import (
    ERROR_CODES,
    check_sentence,
    citation_context,
    marker_problems,
    section_sentences,
    verify_citations,
)
from tests.samples import make_evidence, make_source


def context(**kwargs):
    """S01 has the sample quote (54.3% on 1,000 test days), S02 a quote with 6654%, S03 no evidence."""
    sources = [make_source(1), make_source(2), make_source(3)]
    evidence = [
        make_evidence("S01", 1),
        make_evidence(
            "S02",
            1,
            quote="the strategy earned an annual return of 6654%",
            paraphrase="A 6654% annual return.",
        ),
        make_evidence("S02", 2, quote="never cite this 12.5", verbatim_ok=False),
    ]
    return citation_context(sources, evidence, **kwargs)


def codes(sentence: str, section: str = "related_work", **kwargs) -> tuple[list[str], list[str]]:
    check = check_sentence(sentence, section=section, context=context(**kwargs))
    return [i.code for i in check.errors], [i.code for i in check.warnings]


def make_section(name: str, *paragraphs: str) -> s.Section:
    blocks = [s.Block(id=s.make_block_id(name, n), text=text) for n, text in enumerate(paragraphs, start=1)]
    return s.Section(name=name, blocks=blocks)


# =========================================================================== keys
def test_a_well_formed_cited_sentence_passes():
    check = check_sentence(
        "An LSTM reached an accuracy of 54.3% on 1,000 test days [@S01].",
        section="related_work",
        context=context(),
    )
    assert check.ok and check.cited and check.keys == ["S01"] and not check.warnings


def test_an_unknown_citation_key_is_detected():
    errors, _ = codes("Gradient boosting beat the baseline [@S09].")
    assert "unknown_key" in errors


def test_a_key_without_evidence_is_an_error():
    errors, _ = codes("A survey covered the area [@S03].")
    assert errors == ["key_without_evidence"]


def test_two_sources_in_one_marker_are_fine():
    errors, _ = codes("Accuracy reached 54.3% while returns reached 6654% [@S01; @S02].")
    assert errors == []


# =========================================================================== numbers
def test_a_number_not_in_the_cited_evidence_is_detected():
    check = check_sentence(
        "An LSTM reached 55.1% accuracy [@S01].", section="related_work", context=context()
    )
    assert [i.code for i in check.errors] == ["number_not_in_evidence"]
    assert "55.1" in check.errors[0].message and "S01" in check.errors[0].message


def test_a_number_must_come_from_the_cited_source_not_any_source():
    errors, _ = codes("The strategy earned 6654% a year [@S01].")  # 6654 is a quote of S02, not of S01
    assert errors == ["number_not_in_evidence"]


def test_numbers_are_normalised_like_the_guard():
    # 1,000 vs 1000 and 54.3% vs 54.3 match; a percent sign is ignored for the comparison.
    assert codes("It was right on 54.3 percent of 1000 test days [@S01].")[0] == []
    assert quality.plain_numbers("1,000 days and 54.3% [@S01]") == {"1000", "54.3"}
    assert quality.plain_numbers("1,000 days and 54.3%") == quality._plain_numbers("1,000 days and 54.3%")


def test_evidence_that_failed_the_verbatim_check_supports_no_number():
    errors, _ = codes("Returns of 12.5% were reported [@S02].")
    assert errors == ["number_not_in_evidence"]


def test_numbers_in_uncited_sentences_are_not_checked():
    assert codes("We will use 5 folds and 3 baselines.", section="methodology") == ([], [])


# =========================================================================== markers
@pytest.mark.parametrize(
    ("sentence", "code"),
    [
        ("An LSTM [@S01] reached 54.3% accuracy.", "marker_placement"),
        ("An LSTM reached 54.3% accuracy [@S01]", "marker_placement"),
        ("An LSTM reached 54.3% accuracy [@S01] .", "marker_placement"),
        ("An LSTM [@S01] beat a strategy [@S02].", "multiple_markers"),
        ("An LSTM reached 54.3% accuracy [@S01, @S02].", "malformed_marker"),
        ("An LSTM reached 54.3% accuracy [S01].", "malformed_marker"),
        ("An LSTM reached 54.3% accuracy [@S1].", "malformed_marker"),
        ("As S01 shows, the LSTM reached 54.3% accuracy [@S01].", "bare_key"),
    ],
)
def test_marker_format_and_placement(sentence, code):
    errors, _ = codes(sentence)
    assert code in errors


def test_every_error_code_is_documented():
    assert set(ERROR_CODES) >= {
        "malformed_marker",
        "bare_key",
        "multiple_markers",
        "marker_placement",
        "unknown_key",
        "key_without_evidence",
        "number_not_in_evidence",
        "result_claim",
        "novelty_claim",
    }


# =========================================================================== result claims
@pytest.mark.parametrize("section", ["abstract", "methodology", "experiments", "conclusion"])
def test_a_result_claim_in_a_planned_section_is_detected(section):
    errors, _ = codes("Our results show that sentiment adds no signal.", section=section)
    assert errors == ["result_claim"]


def test_a_result_claim_about_prior_work_in_related_work_is_allowed():
    errors, _ = codes("Their experiments show that an LSTM reached 54.3% accuracy [@S01].")
    assert errors == []


def test_planned_wording_in_experiments_passes():
    assert codes(
        "We plan to compare five feature sets and expect no gain from sentiment.", "experiments"
    ) == (
        [],
        [],
    )


# =========================================================================== warnings
def test_an_uncited_sentence_about_prior_work_is_a_warning_not_an_error():
    errors, warnings = codes("Previous studies have shown that LSTMs predict prices well.")
    assert errors == [] and warnings == ["uncited_prior_work"]


def test_novelty_claims_are_warnings_unless_forbidden():
    sentence = "We propose a novel leakage audit."
    assert codes(sentence, "introduction") == ([], ["novelty_claim"])
    assert codes(sentence, "introduction", novelty_claims_forbidden=True) == (["novelty_claim"], [])


# =========================================================================== whole sections
def test_sentence_ids_and_counts():
    sections = [
        make_section(
            "related_work",
            "An LSTM reached an accuracy of 54.3% on 1,000 test days [@S01]. "
            "It was compared with others [@S09].",
            "Previous studies used other data.",
        ),
        make_section("experiments", "We found that sentiment helps."),
    ]
    report = verify_citations(sections, context=context())
    assert [c.sentence_id for c in report.sentences] == [
        "related_work-p1-s1",
        "related_work-p1-s2",
        "related_work-p2-s1",
        "experiments-p1-s1",
    ]
    assert [c.sentence_id for c in report.cited()] == ["related_work-p1-s1", "related_work-p1-s2"]
    assert [c.sentence_id for c in report.failing()] == ["related_work-p1-s2", "experiments-p1-s1"]
    counts = report.counts()
    assert counts["errors"] == {"result_claim": 1, "unknown_key": 1}
    assert counts["warnings"] == {"uncited_prior_work": 1}
    assert [f["sentence_id"] for f in report.to_dict()["findings"]] == [
        "related_work-p1-s2",
        "related_work-p2-s1",
        "experiments-p1-s1",
    ]
    refs = section_sentences(sections[0])
    assert (refs[1].block_id, refs[1].position, refs[2].block_index) == ("related_work-p1", 2, 1)


# =========================================================================== regressions (first real run)
def test_digits_of_our_own_ids_are_not_numbers():
    """DEV-01 attempt 1: 'S01 predicts ...' gave a spurious number_not_in_evidence for the 1 of S01."""
    errors, _ = codes("S01 reached an accuracy of 54.3% on 1,000 test days [@S01].")
    assert errors == ["bare_key"]
    errors, _ = codes("As E01-1 shows, the LSTM reached 54.3% accuracy [@S01].")
    assert errors == ["bare_key"]


def test_evidence_ids_in_a_marker_point_to_their_source():
    """DEV-01 attempt 1: Experiments cited [@E06-2]; the repair was shown no evidence and deleted it."""
    check = check_sentence(
        "We will use a chronological split [@E01-1; @E02-1].", section="experiments", context=context()
    )
    assert [i.code for i in check.errors] == ["malformed_marker"]
    assert "[@S01; @S02]" in check.errors[0].message and check.mentioned_keys == ["S01", "S02"]
    assert check.keys == []  # not a well-formed marker: the sentence counts as uncited until repaired


def test_marker_problems_list_every_sentence_with_a_marker_error():
    text = (
        "One study [@S01] reached 54.3% accuracy.\n\nWe will cite evidence [@E02-1]. A clean sentence [@S01]."
    )
    problems = marker_problems(text)
    assert len(problems) == 2
    assert problems[0].startswith(
        "'One study [@S01] reached 54.3% accuracy.': the citation marker [@S01] must"
    )
    assert "names evidence id(s) E02-1" in problems[1]
    assert marker_problems("Fine [@S01]. Also fine.") == []


def test_the_abstract_gets_no_uncited_prior_work_warning():
    """The abstract has no citation markers by design (abstract_write), so the warning would only be noise."""
    assert codes("Prior work has shown that LSTMs predict prices.", "abstract") == ([], [])
    assert codes("Prior work has shown that LSTMs predict prices.", "introduction") == (
        [],
        ["uncited_prior_work"],
    )
