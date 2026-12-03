"""Tests of papertrail.tools.detector: the plain-text rule, manual values, the GPTZero API client and parser.

Never a real GPTZero call: the API is replaced by ``httpx.MockTransport`` and the bodies below are synthetic
test data made up from the field names SPEC §10 lists. They are not GPTZero output and say nothing about how
GPTZero scores any text.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime

import httpx
import pytest

from papertrail import config
from papertrail import text as textutils
from papertrail.schemas import SECTION_NAMES, Block, Section, new_draft_version
from papertrail.tools import detector

TEST_KEY = "gz-test-key-not-real-0001"


def synthetic_gptzero_body(**document_overrides) -> dict:
    """SYNTHETIC test body shaped like the fields SPEC §10 lists as confirmed; not a real GPTZero answer."""
    document = {
        "class_probabilities": {"ai": 0.25, "human": 0.5, "mixed": 0.25},
        "predicted_class": "human",
        "confidence_category": "synthetic-test-category",
        "document_classification": "SYNTHETIC_TEST_CLASSIFICATION",
        "version": "synthetic-test-version",
        "sentences": [{"sentence": "Synthetic.", "highlight_sentence_for_ai": False}],
    }
    document.update(document_overrides)
    return {"documents": [document]}


def mock_client(handler) -> detector.GPTZeroClient:
    return detector.GPTZeroClient(TEST_KEY, transport=httpx.MockTransport(handler))


def section(name: str, *paragraphs: str) -> Section:
    return Section(
        name=name, blocks=[Block(id=f"{name}-p{i}", text=text) for i, text in enumerate(paragraphs, 1)]
    )


def version_with(texts: dict[str, list[str]]):
    sections = [section(name, *texts[name]) for name in SECTION_NAMES if name in texts]
    return new_draft_version(
        version_id="v0", parent_id=None, round=0, strategy="draft", sections=sections, accepted=True
    )


ALL_SECTIONS = {
    "abstract": ["We ask whether public data adds signal to one-day Bitcoin direction forecasts."],
    "introduction": [
        "Earlier studies forecast the direction of Bitcoin returns with technical indicators [@S01].",
        "We will compare **three** feature sets under one *fixed* protocol [@S01; @S02].",
    ],
    "related_work": ["Search interest has served as a proxy for attention [@S02]."],
    "methodology": ["The same classifier is trained on each feature set with walk-forward splits."],
    "experiments": ["We will report accuracy and log loss on 1,000 test days."],
    "conclusion": ["The comparison will show which public source, if any, adds signal."],
}


# =========================================================================== the plain-text rule
def test_citation_markers_go_with_the_space_before_them():
    assert detector.plain_paragraph("Prices drift [@S01]. Volume rises [@S03; @S04].") == (
        "Prices drift. Volume rises."
    )
    assert detector.plain_paragraph("As shown [@S01], prices drift.") == "As shown, prices drift."


def test_inline_markdown_is_unwrapped_and_ordinary_symbols_are_kept():
    text = (
        "A **strong** claim, an *italic* one, an _underlined_ one, `code` and a [link](https://example.org)."
    )
    assert (
        detector.plain_paragraph(text) == "A strong claim, an italic one, an underlined one, code and a link."
    )
    assert detector.plain_paragraph("related_work and snake_case stay; 5 * 3 * 2 too.") == (
        "related_work and snake_case stay; 5 * 3 * 2 too."
    )
    assert detector.plain_paragraph("  two   spaces \t and a tab  ") == "two spaces and a tab"


def test_an_unrecognised_citation_marker_is_an_error_not_scanned_text():
    with pytest.raises(detector.ScanTextError, match="does not recognise"):
        detector.plain_paragraph("Prices drift [@S1].")
    with pytest.raises(detector.ScanTextError, match="does not recognise"):
        detector.plain_paragraph("Prices drift [@S01, @S02].")


def test_scan_texts_are_prose_only_and_full_is_the_six_sections_joined():
    texts = detector.version_scan_texts(version_with(ALL_SECTIONS))
    assert list(texts) == ["full", *SECTION_NAMES]
    assert texts["introduction"] == (
        "Earlier studies forecast the direction of Bitcoin returns with technical indicators.\n\n"
        "We will compare three feature sets under one fixed protocol."
    )
    assert texts["full"] == "\n\n".join(texts[name] for name in SECTION_NAMES)
    for text in texts.values():
        assert "#" not in text and "[@" not in text and "*" not in text
        assert "Introduction" not in text  # headings are not scanned
    assert textutils.word_count(texts["full"]) == sum(textutils.word_count(texts[n]) for n in SECTION_NAMES)
    assert detector.scan_file_text(texts["abstract"]).endswith(".\n")


def test_a_version_without_all_six_sections_cannot_be_scanned():
    partial = {name: ALL_SECTIONS[name] for name in ("abstract", "introduction")}
    with pytest.raises(detector.ScanTextError, match="has no related_work, methodology"):
        detector.version_scan_texts(version_with(partial))


# =========================================================================== manual values
def test_whole_percentages_from_the_website_become_decimals_with_their_precision():
    p = detector.parse_entered_probabilities("98", "1", "1")
    assert (p.ai, p.human, p.mixed) == (0.98, 0.01, 0.01)
    assert p.entered_as == "percent" and p.precision == 0.01
    assert p.entered == {"ai": "98", "human": "1", "mixed": "1"}
    assert detector.parse_entered_probabilities("98%", "1%", "1%").ai == 0.98
    p = detector.parse_entered_probabilities("0.98", "0.01", "0.01")
    assert p.entered_as == "fraction" and p.precision == 0.01 and p.ai == 0.98
    p = detector.parse_entered_probabilities("97.5", "1.5", "1")
    assert p.entered_as == "percent" and p.precision == pytest.approx(0.001) and p.ai == 0.975


def test_rounded_percentages_may_sum_to_99_or_101_but_not_further():
    assert detector.parse_entered_probabilities("98", "1", "2").mixed == 0.02  # 101: rounding
    assert detector.parse_entered_probabilities("33", "33", "33").ai == 0.33  # 99: rounding
    for values in (("90", "5", "2"), ("0.90", "0.05", "0.02"), ("1", "1", "0"), ("60", "30", "20")):
        with pytest.raises(detector.ScoreInputError, match="must sum to"):
            detector.parse_entered_probabilities(*values)


@pytest.mark.parametrize(
    ("values", "message"),
    [
        (("-1", "50", "51"), "not a number"),
        (("abc", "50", "50"), "not a number"),
        (("1e2", "0", "0"), "not a number"),
        (("101", "0", "0"), "above 100"),
        (("", "50", "50"), "not a number"),
    ],
)
def test_malformed_probabilities_are_refused(values, message):
    with pytest.raises(detector.ScoreInputError, match=message):
        detector.parse_entered_probabilities(*values)


def test_predicted_class_and_scan_date_are_checked():
    assert detector.parse_predicted_class(" AI ") == "ai"
    with pytest.raises(detector.ScoreInputError, match="must be one of"):
        detector.parse_predicted_class("likely ai")
    assert detector.parse_scan_date("2026-12-04", today=date(2026, 12, 4)) == date(2026, 12, 4)
    with pytest.raises(detector.ScoreInputError, match="in the future"):
        detector.parse_scan_date("2026-12-05", today=date(2026, 12, 4))
    for bad in ("04/12/2026", "2026-13-01", "20261204"):
        with pytest.raises(detector.ScoreInputError):
            detector.parse_scan_date(bad, today=date(2026, 12, 4))


def test_a_class_that_is_not_the_largest_probability_is_a_warning_not_an_error():
    p = detector.parse_entered_probabilities("10", "80", "10")
    assert detector.entry_warnings(p, "human") == []
    assert "not the class with the largest probability" in detector.entry_warnings(p, "ai")[0]


def test_a_manual_score_record_holds_decimals_the_date_and_the_screenshot():
    text = "Some scanned text with seven words."
    entry = detector.ManualEntry(
        probabilities=detector.parse_entered_probabilities("98", "1", "1"),
        predicted_class="ai",
        scanned_on=date(2026, 12, 5),
        screenshot_path="eval/gptzero/run/v0__full.png",
        screenshot_sha256="0" * 64,
    )
    record = detector.score_ai_likelihood(text, "run/v0/full", "manual", manual=entry)
    assert record.detector == "gptzero" and record.source_mode == "manual"
    assert record.values["ai"] == 0.98 and record.values["precision"] == 0.01
    assert record.values["scanned_on"] == "2026-12-05" and record.values["text_rule"] == "scan_text@v1"
    assert record.scanned_at == datetime(2026, 12, 5, tzinfo=UTC)
    assert record.text_sha256 == textutils.text_sha256(text) and record.words == 6
    assert record.detector_version is None and record.raw_path is None


def test_the_mock_mode_does_not_exist_outside_the_tests():
    with pytest.raises(ValueError, match="mock scores are made only by the tests"):
        detector.score_ai_likelihood("Some text.", "run/v0/full", "mock")  # type: ignore[arg-type]


# =========================================================================== the API (mocked transport only)
def test_the_client_posts_the_document_with_the_key_header_to_the_official_endpoint():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=synthetic_gptzero_body())

    with mock_client(handler) as client:
        body = client.predict("Plain text to score.")
    assert json.loads(body) == synthetic_gptzero_body()
    request = seen[0]
    assert request.method == "POST" and str(request.url) == config.GPTZERO_API_URL
    assert request.headers["x-api-key"] == TEST_KEY
    assert json.loads(request.content) == {"document": "Plain text to score."}
    assert "contact" not in request.headers["user-agent"].lower()


@pytest.mark.parametrize(
    ("status", "message"), [(401, "key was refused"), (429, "quota"), (500, "unexpected")]
)
def test_http_errors_say_what_to_do_and_never_show_the_key(status, message):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, text=f"synthetic error body echoing {TEST_KEY}")

    with mock_client(handler) as client, pytest.raises(detector.DetectorAPIError, match=message) as info:
        client.predict("text")
    assert info.value.status == status
    assert TEST_KEY not in str(info.value)


def test_an_unreachable_api_is_an_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("synthetic connection failure", request=request)

    with mock_client(handler) as client, pytest.raises(detector.DetectorAPIError, match="could not reach"):
        client.predict("text")


def test_a_client_needs_a_key():
    with pytest.raises(detector.DetectorAPIError, match="no GPTZero API key"):
        detector.GPTZeroClient("  ")


def test_the_parser_reads_only_the_confirmed_fields():
    result = detector.parse_gptzero_response(synthetic_gptzero_body())
    assert (result.probabilities.ai, result.probabilities.human, result.probabilities.mixed) == (
        0.25,
        0.5,
        0.25,
    )
    assert result.predicted_class == "human"
    assert result.confidence_category == "synthetic-test-category"
    assert result.document_classification == "SYNTHETIC_TEST_CLASSIFICATION"
    assert (result.version, result.version_field) == ("synthetic-test-version", "documents[0].version")
    body = synthetic_gptzero_body()
    del body["documents"][0]["version"]
    body["version"] = "synthetic-top-level-version"
    result = detector.parse_gptzero_response(body)
    assert (result.version, result.version_field) == ("synthetic-top-level-version", "version")


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ([], "not a JSON object"),
        ({"documents": []}, "exactly one entry"),
        ({"documents": [{}, {}]}, "exactly one entry"),
        (synthetic_gptzero_body(class_probabilities=None), "class_probabilities is missing"),
        (synthetic_gptzero_body(class_probabilities={"ai": 0.5, "human": 0.5}), "mixed is not a number"),
        (synthetic_gptzero_body(class_probabilities={"ai": 0.5, "human": 0.4, "mixed": 0.4}), "sum to"),
        (synthetic_gptzero_body(class_probabilities={"ai": True, "human": 0, "mixed": 0}), "not a number"),
        (synthetic_gptzero_body(predicted_class="AI"), "not one of the class_probabilities keys"),
        (synthetic_gptzero_body(predicted_class=None), "predicted_class is missing"),
        (synthetic_gptzero_body(confidence_category=""), "confidence_category is missing"),
        (synthetic_gptzero_body(document_classification=3), "document_classification is missing"),
        (synthetic_gptzero_body(version=None), "no model version"),
    ],
)
def test_missing_or_malformed_fields_are_errors_never_defaults(body, message):
    with pytest.raises(detector.DetectorResponseError, match=message):
        detector.parse_gptzero_response(body)


def test_an_api_score_keeps_the_raw_answer_and_the_model_version():
    saved: list[bytes] = []

    def save_raw(body: bytes) -> str:
        saved.append(body)
        return "scores/gptzero/raw/v0__full-test.json"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=synthetic_gptzero_body())

    with mock_client(handler) as client:
        record = detector.score_ai_likelihood(
            "Plain text to score.", "run/v0/full", "api", client=client, save_raw=save_raw
        )
    assert json.loads(saved[0]) == synthetic_gptzero_body()
    assert record.source_mode == "api" and record.raw_path == "scores/gptzero/raw/v0__full-test.json"
    assert record.detector_version == "synthetic-test-version"
    assert record.values["ai"] == 0.25 and record.values["precision"] is None
    assert record.values["document_classification"] == "SYNTHETIC_TEST_CLASSIFICATION"


def test_an_answer_that_cannot_be_parsed_is_saved_first_and_then_reported():
    saved: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"documents": [{"unexpected": "synthetic"}]})

    with (
        mock_client(handler) as client,
        pytest.raises(detector.DetectorResponseError, match="raw answer kept"),
    ):
        detector.score_ai_likelihood(
            "Plain text.",
            "run/v0/full",
            "api",
            client=client,
            save_raw=lambda b: saved.append(b) or "raw.json",
        )
    assert saved  # the raw answer was stored before parsing failed

    def not_json(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>synthetic</html>")

    with mock_client(not_json) as client, pytest.raises(detector.DetectorResponseError, match="not JSON"):
        detector.score_ai_likelihood(
            "Plain text.", "run/v0/full", "api", client=client, save_raw=lambda b: "r"
        )
