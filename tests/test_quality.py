"""Tests for papertrail.tools.quality (ported from reference/quality_guard.py).

The first fifteen tests are the reference golden cases, nine for strict mode and six for additive mode
(strategy H), moved here unchanged from reference/test_reference.py. The only edit: the invisible
character and the Cyrillic letter in ``test_detector_tricks_are_rejected`` are written as named escapes,
so the test shows what it inserts. The tests after them were added in step 09.
"""

from __future__ import annotations

import json

import pytest

from papertrail.tools.quality import ZERO_WIDTH, check_revision


def hard_checks(report) -> set[str]:
    return {h["check"] for h in report.hard}


def soft_checks(report) -> set[str]:
    return {s["check"] for s in report.soft}


# ------------------------------------------------------------- golden cases: strict mode
BEFORE = (
    "The LSTM model reached an accuracy of 54.3% on 1,000 test days [@S01]. "
    "It does not improve on the random-walk baseline for weekly horizons [@S02]."
)


def test_meaning_preserving_rewrite_passes():
    after = (
        "On 1000 test days, the LSTM model was correct 54.3% of the time [@S01]. "
        "For weekly horizons it does not beat the random-walk baseline [@S02]."
    )
    report = check_revision(BEFORE, after)
    assert report.passed, report.hard


def test_changed_number_and_dropped_citation_are_hard_failures():
    after = (
        "The LSTM model reached an accuracy of 55% on 1,000 test days [@S01]. "
        "It does not improve on the random-walk baseline for weekly horizons."
    )
    assert {"numbers", "citations"} <= hard_checks(check_revision(BEFORE, after))


def test_dropped_acronym_and_protected_term():
    after = (
        "The recurrent model reached an accuracy of 54.3% on 1,000 test days [@S01]. "
        "It does not improve on the naive baseline for weekly horizons [@S02]."
    )
    report = check_revision(BEFORE, after, protected_terms=["random-walk baseline"])
    assert "terms" in hard_checks(report)
    assert set(report.hard[0]["missing"]) == {"LSTM", "random-walk baseline"}


def test_negation_flip_is_a_soft_flag_for_the_auditor():
    after = (
        "The LSTM model reached an accuracy of 54.3% on 1,000 test days [@S01]. "
        "It improves on the random-walk baseline for weekly horizons [@S02]."
    )
    report = check_revision(BEFORE, after)
    assert report.passed and "negation" in soft_checks(report)


def test_direction_change_is_a_soft_flag():
    report = check_revision(
        "Volatility was higher after the halving [@S01].", "Volatility was lower after the halving [@S01]."
    )
    assert "direction" in soft_checks(report)


def test_planned_work_cannot_become_a_result():
    before = "We will evaluate the model with a walk-forward split and report accuracy against a random walk."
    after = "Our experiments show that the model beats a random walk under a walk-forward split in accuracy."
    assert "status_upgrade" in hard_checks(check_revision(before, after, section="experiments"))
    assert "status_upgrade" not in hard_checks(check_revision(before, after, section="related_work"))


def test_detector_tricks_are_rejected():
    zero_width = BEFORE.replace("model", "mo\N{ZERO WIDTH SPACE}del")
    assert "unicode" in hard_checks(check_revision(BEFORE, zero_width))
    homoglyph = BEFORE.replace("model", "m\N{CYRILLIC SMALL LETTER O}del")  # Cyrillic o inside a Latin word
    assert "unicode" in hard_checks(check_revision(BEFORE, homoglyph))
    assert "grammar" in hard_checks(check_revision(BEFORE, BEFORE.replace("The LSTM", "The the LSTM")))


def test_deleting_half_the_content_fails_the_length_check():
    after = "The LSTM model reached an accuracy of 54.3% on 1,000 test days [@S01] [@S02]."
    assert "length" in hard_checks(check_revision(BEFORE, after))


def test_readability_shift_is_bounded():
    before = "We test the model on daily data. We compare it with a random walk. We report accuracy."
    after = (
        "Notwithstanding considerable methodological heterogeneity characterising contemporaneous "
        "cryptocurrency predictability investigations, experimentation incorporating comprehensive "
        "benchmarking procedures necessitates systematically comparing representative methodologies."
    )
    assert "readability" in hard_checks(check_revision(before, after, length_ratio=(0.5, 3.0)))


# ------------------------------------------------------------- golden cases: additive mode (strategy H)
SOURCES = {
    "S01": (
        "We train an LSTM on daily Bitcoin prices from 2015 to 2019 and reach an accuracy of 54.3% "
        "on 1,000 test days."
    ),
    "S02": "For weekly horizons no model improves on a random-walk baseline.",
    "S03": "The data cover 1,681 cryptocurrencies between November 2015 and April 2018.",
}


def test_additive_mode_accepts_a_sourced_detail_and_reports_it_for_audit():
    after = BEFORE + " A larger study covers 1,681 cryptocurrencies between 2015 and 2018 [@S03]."
    report = check_revision(BEFORE, after, source_texts=SOURCES, length_ratio=(0.75, 1.6))
    assert report.passed, report.hard
    assert len(report.metrics["new_cited_sentences"]) == 1
    assert "S03" in report.metrics["new_cited_sentences"][0]


def test_strict_mode_still_rejects_the_same_addition():
    after = BEFORE + " A larger study covers 1,681 cryptocurrencies between 2015 and 2018 [@S03]."
    report = check_revision(BEFORE, after, length_ratio=(0.75, 1.6))
    assert {"numbers", "citations"} <= hard_checks(report)


def test_additive_mode_rejects_a_number_the_cited_source_does_not_contain():
    after = BEFORE + " A larger study covers 2,500 cryptocurrencies [@S03]."
    report = check_revision(BEFORE, after, source_texts=SOURCES, length_ratio=(0.75, 1.6))
    assert "ungrounded_number" in hard_checks(report)
    assert report.hard[0]["items"][0]["numbers"] == ["2500"]


def test_additive_mode_rejects_a_new_number_without_a_citation():
    after = BEFORE + " Trading volume tripled to 30 billion dollars a day."
    assert "ungrounded_number" in hard_checks(
        check_revision(BEFORE, after, source_texts=SOURCES, length_ratio=(0.75, 1.6))
    )


def test_additive_mode_rejects_unknown_keys_and_still_protects_what_was_there():
    unknown = BEFORE + " Others report similar results [@S09]."
    assert "unknown_citation" in hard_checks(
        check_revision(BEFORE, unknown, source_texts=SOURCES, length_ratio=(0.75, 1.6))
    )
    dropped = BEFORE.replace(" on 1,000 test days", "") + " The data are daily [@S03]."
    assert "numbers" in hard_checks(
        check_revision(BEFORE, dropped, source_texts=SOURCES, length_ratio=(0.75, 1.6))
    )


def test_additive_mode_lets_an_existing_number_be_repeated():
    after = BEFORE + " The 54.3% figure refers to daily data [@S01]."
    assert check_revision(BEFORE, after, source_texts=SOURCES, length_ratio=(0.75, 1.6)).passed


# ------------------------------------------------------------- step 09 additions
@pytest.mark.parametrize("codepoint", [0x200B, 0x200C, 0x200D, 0x200E, 0x200F, 0x2060, 0xFEFF, 0x00AD])
def test_every_invisible_character_is_a_hard_failure(codepoint):
    # Guards against the escapes in ZERO_WIDTH being lost or altered when the file is edited.
    assert chr(codepoint) in ZERO_WIDTH
    after = BEFORE.replace("model", "mo" + chr(codepoint) + "del")
    report = check_revision(BEFORE, after)
    problems = [p for h in report.hard if h["check"] == "unicode" for p in h["problems"]]
    assert problems == [f"zero-width or soft-hyphen U+{codepoint:04X}"]


def test_guard_report_serialises_to_strict_json():
    # Step 09 stores the report in BlockDecision.guard; the archive writes JSON with allow_nan=False.
    after = BEFORE.replace("54.3%", "55%").replace("does not improve", "improves")
    data = json.loads(json.dumps(check_revision(BEFORE, after).to_dict(), allow_nan=False))
    assert data["passed"] is False
    assert data["hard"] == [{"check": "numbers", "missing": ["54.3%"], "added": ["55%"]}]
    assert data["soft"] == [{"check": "negation", "before": 1, "after": 0}]
    assert set(data["metrics"]) == {"words_before", "words_after", "length_ratio", "fk_before", "fk_after"}


# ------------------------------------------------------------- regression: step 09C, A1
def _doubled(after: str) -> list[str]:
    report = check_revision(after, after)
    return [w for f in report.hard if f["check"] == "grammar" for w in f.get("doubled_words", [])]


def test_a_repeated_word_before_a_hyphenated_compound_is_not_a_doubled_word():
    """Run 20261204-055302-short-horizon-bitcoin-3496: 'depends on on-chain metrics' was rejected as the
    doubled word 'on on', because a hyphen counted as the end of the second word."""
    assert _doubled("The forecast depends on on-chain metrics and on funding rates.") == []
    assert _doubled("Fees are paid in in-kind transfers.") == []


def test_real_doubled_words_are_still_rejected():
    """The fix is narrow: the guard is not relaxed for true repeats, hyphen nearby or not."""
    assert _doubled("The forecast depends on on the chain metrics.") == ["on on"]
    assert _doubled("We rely on on the on-chain data.") == ["on on"]
    assert _doubled("The the on-chain metrics matter.") == ["The the"]
    assert _doubled("It relies on on\non-chain data.") == ["on on"]
    assert _doubled("We note that that is known.") == []  # the reference's allowed repeats stay allowed
