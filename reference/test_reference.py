"""Golden tests for the reference implementations.

Run with either:
    python reference/test_reference.py
    uv run pytest reference/test_reference.py -q
When the code is ported into src/papertrail/, move these cases to tests/ and keep them green.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from quality_guard import check_revision  # noqa: E402
from style_lint import lint  # noqa: E402
from text_utils import cite_keys, split_paragraphs, split_sentences, text_sha256, word_count  # noqa: E402


def cats(text: str) -> dict[str, float]:
    return {k: v for k, v in lint(text).by_category().items() if v > 0}


def hard_checks(report) -> set[str]:
    return {h["check"] for h in report.hard}


def soft_checks(report) -> set[str]:
    return {s["check"] for s in report.soft}


# ---------------------------------------------------------------- text utils
def test_sentence_splitter_handles_abbreviations_and_citations():
    paragraph = ("Prior work, e.g. Smith et al. (2019), used daily data [@S01]. "
                 "The mean return was 0.5 percent. J. Doe reported the opposite [@S02; @S03].")
    sentences = split_sentences(paragraph)
    assert len(sentences) == 3, sentences
    assert sentences[1] == "The mean return was 0.5 percent."


def test_sentence_splitter_abbreviation_at_sentence_end():
    assert len(split_sentences("We follow Smith et al. The data are daily.")) == 2


def test_paragraphs_drop_headings_and_cite_keys_are_extracted():
    text = "## Related Work\n\nFirst paragraph [@S01].\n\nSecond one [@S02; @S10]."
    assert len(split_paragraphs(text)) == 2
    assert cite_keys(text) == ["S01", "S02", "S10"]
    assert word_count("Bitcoin's price rose 3.5% [@S01].") == 4


def test_hash_ignores_whitespace_noise_only():
    assert text_sha256("a  b\n\n\n c") == text_sha256("a b\n\nc")
    assert text_sha256("a b") != text_sha256("a c")


# ---------------------------------------------------------------- style lint
def test_scaffolding_example_from_the_track():
    assert "scaffolding" in cats("In today's rapidly evolving landscape of artificial intelligence, forecasting matters.")


def test_hedge_stack_is_flagged_but_a_single_academic_hedge_is_not():
    assert "hedge_stack" in cats("This may potentially suggest that it could possibly be the case that returns are predictable.")
    assert "hedge_stack" not in cats("These results may suggest that returns are partly predictable.")


def test_triads():
    strong = lint("The framework is robust, scalable, and efficient.")
    assert [f.rule for f in strong.findings if f.category == "triad"] == ["triad_strong"]
    trailing_noun = lint("These models offer robust, scalable, and efficient solutions.")
    assert [f.rule for f in trailing_noun.findings if f.category == "triad"] == ["triad_strong"]
    factual = lint("Inputs are price volatility, trading volume, and market sentiment.")
    assert [f.rule for f in factual.findings if f.category == "triad"] == ["triad_weak"]
    assert "triad" not in cats("We use data from Bitcoin, Ethereum, and Litecoin.")
    assert "triad" not in cats("We compute returns, volume, volatility, and momentum.")
    weak = lint("The pipeline covers collection, cleaning, and labelling.")
    assert [f.rule for f in weak.findings if f.category == "triad"] == ["triad_weak"]


def test_promotional_adjectives_and_technical_exceptions():
    report = lint("We present a groundbreaking, transformative paradigm shift.")
    assert len([f for f in report.findings if f.category == "promo"]) == 3
    assert "promo" not in cats("The coefficient is statistically significant at the 5% level.")
    assert "promo" not in cats("It matches the state-of-the-art model [@S03].")
    assert "promo" not in cats("The estimator is robust to outliers.")


def test_contentless_transition_plus_scaffolding():
    found = cats("Furthermore, it is important to note that volume matters.")
    assert "transition" in found and "scaffolding" in found


def test_logical_connectors_are_not_flagged_individually():
    assert "transition" not in cats("Therefore, the test set starts after the last training day.")


def test_symmetry_detects_uniform_paragraphs():
    para = ("The model reads daily prices from one exchange. It builds lagged features for each day. "
            "It trains a gradient boosting classifier. It predicts the next day direction.")
    uniform = "\n\n".join([para, para.replace("model", "system"), para.replace("daily", "hourly")])
    rules = {f.rule for f in lint(uniform).findings if f.category == "symmetry"}
    assert "uniform_paragraph_shape" in rules and "sentence_length_uniform" in rules


def test_varied_prose_has_no_symmetry_finding():
    varied = (
        "Daily closing prices come from Bitstamp. We keep 2015 to 2019 because earlier volume is thin and the "
        "exchange changed its fee schedule twice before that, which makes returns hard to compare across years.\n\n"
        "Labels are next-day directions.\n\n"
        "Three models are compared. The first is logistic regression on five lagged returns; the second adds "
        "volume and realised volatility; the third is a gradient boosting classifier with the same inputs. "
        "All are refit every 30 days.")
    assert "symmetry" not in cats(varied)


def test_llm_vocabulary_and_clean_sentence():
    assert cats("We delve into the intricate tapestry of on-chain data.").get("lexical", 0) >= 1.0
    assert cats("Daily closing prices were taken from Bitstamp between 2015 and 2019 [@S02].") == {}


def test_density_drops_when_issues_are_removed():
    before = ("Furthermore, it is important to note that this groundbreaking approach is robust, scalable, and "
              "efficient. Moreover, it may potentially suggest that returns could possibly be predictable.")
    after = ("The approach retrains every 30 days and needs one CPU hour per refit. "
             "Next-day direction was predicted correctly on 54% of test days [@S01].")
    assert lint(after).density < lint(before).density
    assert lint(after).density == 0.0


# ------------------------------------------------------------- quality guard
BEFORE = ("The LSTM model reached an accuracy of 54.3% on 1,000 test days [@S01]. "
          "It does not improve on the random-walk baseline for weekly horizons [@S02].")


def test_meaning_preserving_rewrite_passes():
    after = ("On 1000 test days, the LSTM model was correct 54.3% of the time [@S01]. "
             "For weekly horizons it does not beat the random-walk baseline [@S02].")
    report = check_revision(BEFORE, after)
    assert report.passed, report.hard


def test_changed_number_and_dropped_citation_are_hard_failures():
    after = ("The LSTM model reached an accuracy of 55% on 1,000 test days [@S01]. "
             "It does not improve on the random-walk baseline for weekly horizons.")
    assert {"numbers", "citations"} <= hard_checks(check_revision(BEFORE, after))


def test_dropped_acronym_and_protected_term():
    after = ("The recurrent model reached an accuracy of 54.3% on 1,000 test days [@S01]. "
             "It does not improve on the naive baseline for weekly horizons [@S02].")
    report = check_revision(BEFORE, after, protected_terms=["random-walk baseline"])
    assert "terms" in hard_checks(report)
    assert set(report.hard[0]["missing"]) == {"LSTM", "random-walk baseline"}


def test_negation_flip_is_a_soft_flag_for_the_auditor():
    after = ("The LSTM model reached an accuracy of 54.3% on 1,000 test days [@S01]. "
             "It improves on the random-walk baseline for weekly horizons [@S02].")
    report = check_revision(BEFORE, after)
    assert report.passed and "negation" in soft_checks(report)


def test_direction_change_is_a_soft_flag():
    report = check_revision("Volatility was higher after the halving [@S01].",
                            "Volatility was lower after the halving [@S01].")
    assert "direction" in soft_checks(report)


def test_planned_work_cannot_become_a_result():
    before = "We will evaluate the model with a walk-forward split and report accuracy against a random walk."
    after = "Our experiments show that the model beats a random walk under a walk-forward split in accuracy."
    assert "status_upgrade" in hard_checks(check_revision(before, after, section="experiments"))
    assert "status_upgrade" not in hard_checks(check_revision(before, after, section="related_work"))


def test_detector_tricks_are_rejected():
    zero_width = BEFORE.replace("model", "mo​del")
    assert "unicode" in hard_checks(check_revision(BEFORE, zero_width))
    homoglyph = BEFORE.replace("model", "mоdel")  # Cyrillic o inside a Latin word
    assert "unicode" in hard_checks(check_revision(BEFORE, homoglyph))
    assert "grammar" in hard_checks(check_revision(BEFORE, BEFORE.replace("The LSTM", "The the LSTM")))


def test_deleting_half_the_content_fails_the_length_check():
    after = "The LSTM model reached an accuracy of 54.3% on 1,000 test days [@S01] [@S02]."
    assert "length" in hard_checks(check_revision(BEFORE, after))


def test_readability_shift_is_bounded():
    before = "We test the model on daily data. We compare it with a random walk. We report accuracy."
    after = ("Notwithstanding considerable methodological heterogeneity characterising contemporaneous "
             "cryptocurrency predictability investigations, experimentation incorporating comprehensive "
             "benchmarking procedures necessitates systematically comparing representative methodologies.")
    assert "readability" in hard_checks(check_revision(before, after, length_ratio=(0.5, 3.0)))


# ------------------------------------------- quality guard, additive mode (strategy H)
SOURCES = {
    "S01": "We train an LSTM on daily Bitcoin prices from 2015 to 2019 and reach an accuracy of 54.3% on 1,000 test days.",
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
    assert "ungrounded_number" in hard_checks(check_revision(BEFORE, after, source_texts=SOURCES, length_ratio=(0.75, 1.6)))


def test_additive_mode_rejects_unknown_keys_and_still_protects_what_was_there():
    unknown = BEFORE + " Others report similar results [@S09]."
    assert "unknown_citation" in hard_checks(check_revision(BEFORE, unknown, source_texts=SOURCES, length_ratio=(0.75, 1.6)))
    dropped = BEFORE.replace(" on 1,000 test days", "") + " The data are daily [@S03]."
    assert "numbers" in hard_checks(check_revision(BEFORE, dropped, source_texts=SOURCES, length_ratio=(0.75, 1.6)))


def test_additive_mode_lets_an_existing_number_be_repeated():
    after = BEFORE + " The 54.3% figure refers to daily data [@S01]."
    assert check_revision(BEFORE, after, source_texts=SOURCES, length_ratio=(0.75, 1.6)).passed


if __name__ == "__main__":
    tests = [(name, fn) for name, fn in sorted(globals().items()) if name.startswith("test_") and callable(fn)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
        except AssertionError as exc:
            failed += 1
            print(f"FAIL {name}: {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)
