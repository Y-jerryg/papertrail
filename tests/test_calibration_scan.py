"""Tests for the GPTZero calibration scan of human reference paragraphs (``papertrail scan calibration``).
The API is a ``httpx.MockTransport``; the paragraphs are made up."""

from __future__ import annotations

import io
import json

import httpx

from papertrail import calibration_scan as calibration
from papertrail.scan_command import run_scan_calibration
from papertrail.tools import detector
from tests.test_reauthor import filler, make_refs
from tests.test_scans import synthetic_gptzero_body


def client_for(sent: list[str]) -> detector.GPTZeroClient:
    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content)["document"])
        return httpx.Response(200, json=synthetic_gptzero_body())

    return detector.GPTZeroClient("gz-test-key-not-real", transport=httpx.MockTransport(handler))


def test_bracket_references_are_removed_from_the_text_that_is_sent():
    text = "Models were proposed [5–11]. Prices   react to news [3,4], see the works of [12] and [2; 7]."
    assert calibration.scan_text(text) == "Models were proposed. Prices react to news, see the works of and."
    assert calibration.scan_text("A fee of 0.5 [percent] in 2019.") == "A fee of 0.5 [percent] in 2019."


def test_only_study_paragraphs_are_scanned_each_once_and_the_raw_answer_is_kept(tmp_path):
    cited = filler("cited", 88) + " See earlier work [3,4]."
    root = make_refs(
        tmp_path / "refs",
        study={"H101": ("introduction", "paper-a"), "H102": ("methodology", "paper-b")},
        texts={"H102": cited},
    )
    folder = tmp_path / "calibration"
    sent: list[str] = []
    out, err = io.StringIO(), io.StringIO()
    code = run_scan_calibration(out=out, err=err, client=client_for(sent), refs_dir=root, folder=folder)
    assert code == 0, err.getvalue()
    assert len(sent) == 2 and "[3,4]" not in sent[1] and sent[1].endswith("See earlier work.")
    record = json.loads((folder / "H102.json").read_text(encoding="utf-8"))
    assert record["text_rule"] == "human_ref_text@v1" and record["source_mode"] == "api"
    assert record["detector_version"] == "synthetic-test-version" and record["split"] == "study"
    raw = folder / record["raw_path"]
    assert json.loads(raw.read_text(encoding="utf-8")) == synthetic_gptzero_body()
    summary = (folder / "summary.md").read_text(encoding="utf-8")
    assert "| H101 | introduction |" in summary and "2 paragraph(s) scanned" in summary
    # a second command sends nothing: a paragraph is never scanned twice for the same text
    again = io.StringIO()
    assert (
        run_scan_calibration(out=again, err=err, client=client_for(sent), refs_dir=root, folder=folder) == 0
    )
    assert len(sent) == 2 and "already scored for this text" in again.getvalue()


def test_calib_paragraphs_unknown_ids_the_word_limit_and_a_missing_key_are_refused(tmp_path):
    root = make_refs(tmp_path / "refs")
    sent: list[str] = []
    err = io.StringIO()
    code = run_scan_calibration(
        ids="H001", out=io.StringIO(), err=err, client=client_for(sent), refs_dir=root, folder=tmp_path / "c"
    )
    assert code == 2 and "calib paragraphs are never scanned here" in err.getvalue()
    err = io.StringIO()
    code = run_scan_calibration(
        max_words=10,
        out=io.StringIO(),
        err=err,
        client=client_for(sent),
        refs_dir=root,
        folder=tmp_path / "c",
    )
    assert code == 2 and "more than the limit of 10" in err.getvalue() and sent == []
    err = io.StringIO()
    assert run_scan_calibration(out=io.StringIO(), err=err, refs_dir=root, folder=tmp_path / "c") == 2
    assert "GPTZERO_API_KEY is not set" in err.getvalue()
