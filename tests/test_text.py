"""Tests for papertrail.text (ported from reference/text_utils.py).

The first four tests are the reference golden cases, moved here unchanged from
reference/test_reference.py. The tests after them were added in step 02.
"""

from __future__ import annotations

from papertrail.text import (
    cite_keys,
    fk_grade,
    is_verbatim_quote,
    normalize_text,
    split_paragraphs,
    split_sentences,
    strip_citations,
    text_sha256,
    word_count,
    words,
)


# ---------------------------------------------------------------- golden cases from the reference
def test_sentence_splitter_handles_abbreviations_and_citations():
    paragraph = (
        "Prior work, e.g. Smith et al. (2019), used daily data [@S01]. "
        "The mean return was 0.5 percent. J. Doe reported the opposite [@S02; @S03]."
    )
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


# ---------------------------------------------------------------- step 02 additions
def test_sentence_starting_with_a_digit():
    paragraph = (
        "The sample ends in 2019. 2020 was excluded because of the halving [@S01]. 3 models are compared."
    )
    assert split_sentences(paragraph) == [
        "The sample ends in 2019.",
        "2020 was excluded because of the halving [@S01].",
        "3 models are compared.",
    ]


def test_sentence_ending_with_a_citation_marker():
    paragraph = "Prior work used daily data [@S01]. Later studies used hourly data [@S02; @S03]. We use both."
    sentences = split_sentences(paragraph)
    assert sentences == [
        "Prior work used daily data [@S01].",
        "Later studies used hourly data [@S02; @S03].",
        "We use both.",
    ]
    assert [cite_keys(s) for s in sentences] == [["S01"], ["S02", "S03"], []]
    assert strip_citations(sentences[1]) == "Later studies used hourly data."


def test_et_al_followed_by_a_parenthesised_year_does_not_end_the_sentence():
    paragraph = (
        "Smith et al. (2019) used daily data. Jones et al. [@S04] did not. We follow Smith et al. Done."
    )
    assert split_sentences(paragraph) == [
        "Smith et al. (2019) used daily data.",
        "Jones et al. [@S04] did not.",
        "We follow Smith et al.",
        "Done.",
    ]
    # Same with a full-width parenthesis, as typed with a Chinese input method.
    assert split_sentences("Smith et al. （2019） used daily data. The data are daily.") == [
        "Smith et al. （2019） used daily data.",
        "The data are daily.",
    ]


def test_curly_quotes_around_sentence_boundaries():
    paragraph = (
        "The authors call this “look-ahead bias.” Later work confirms it [@S02]. "
        "‘Momentum’ is defined differently. It is not ‘reversal.’ That matters."
    )
    assert split_sentences(paragraph) == [
        "The authors call this “look-ahead bias.”",
        "Later work confirms it [@S02].",
        "‘Momentum’ is defined differently.",
        "It is not ‘reversal.’",
        "That matters.",
    ]
    assert words("“Momentum” isn’t ‘reversal’.") == ["Momentum", "isn’t", "reversal"]


def test_full_width_quotes_are_treated_like_ascii_quotes():
    # Regression (step 02, D-025): the reference kept this paragraph as one sentence.
    paragraph = "He wrote ＂prices drift.＂ Then he stopped. ＂Momentum＂ is a factor."
    assert split_sentences(paragraph) == [
        "He wrote ＂prices drift.＂",
        "Then he stopped.",
        "＂Momentum＂ is a factor.",
    ]
    ascii_version = 'He wrote "prices drift." Then he stopped. "Momentum" is a factor.'
    assert len(split_sentences(ascii_version)) == 3


def test_empty_and_blank_strings():
    for blank in ("", "   ", "\n\n", "\t"):
        assert normalize_text(blank) == ""
        assert split_paragraphs(blank) == []
        assert split_sentences(blank) == []
        assert words(blank) == []
        assert word_count(blank) == 0
        assert cite_keys(blank) == []
        assert fk_grade(blank) == 0.0
        assert text_sha256(blank) == text_sha256("")
    assert text_sha256("") == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


def test_hash_is_insensitive_to_whitespace_but_sensitive_to_content():
    base = "First paragraph [@S01].\n\nSecond paragraph."
    same = [
        "  First   paragraph [@S01].  \n\n\n\nSecond\tparagraph.  ",
        "First paragraph [@S01].\r\n\r\nSecond paragraph.",  # Windows line endings (D-025)
        "First\u00a0paragraph [@S01].\n \nSecond paragraph.",  # non-breaking space, blank line with a space
    ]
    for variant in same:
        assert text_sha256(variant) == text_sha256(base), repr(variant)
    different = [
        "First paragraph [@S02].\n\nSecond paragraph.",  # citation key changed
        "First paragraph [@S01].\nSecond paragraph.",  # paragraph break removed
        "First paragraph [@S01].\n\nSecond paragraph!",  # punctuation changed
        "first paragraph [@S01].\n\nSecond paragraph.",  # case changed
    ]
    for variant in different:
        assert text_sha256(variant) != text_sha256(base), repr(variant)


def test_crlf_paragraphs_split_like_lf_paragraphs():
    assert split_paragraphs("## Intro\r\n\r\nOne.\r\n\r\nTwo.") == ["One.", "Two."]


def test_is_verbatim_quote_ignores_only_whitespace_differences():
    abstract = "We train an LSTM on daily Bitcoin prices\nfrom 2015 to 2019 and reach an accuracy of 54.3%."
    assert is_verbatim_quote("daily Bitcoin prices from 2015 to 2019", abstract)
    assert is_verbatim_quote("  daily  Bitcoin\u00a0prices\tfrom 2015 ", abstract)
    assert not is_verbatim_quote("daily bitcoin prices", abstract)  # case differs
    assert not is_verbatim_quote("an accuracy of 54%", abstract)  # number changed
    assert not is_verbatim_quote("We train an LSTM ... and reach", abstract)  # joined distant parts
    assert not is_verbatim_quote("", abstract)
    assert not is_verbatim_quote("   ", abstract)
