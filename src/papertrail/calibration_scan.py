"""GPTZero calibration scans of the human reference paragraphs (eval/PROTOCOL.md section 5, item 4).

``papertrail scan calibration`` sends ``study`` paragraphs of ``eval/human_refs/`` to the official GPTZero
API, one request each, to see what the detector says about human-written text on the same subject. It reads
the ``study`` half only (``calib`` is strategy R's exemplar pool), only rows that
:func:`papertrail.human_refs.validate` finds usable and whose licence is recorded.

Text rule ``human_ref_text@v1``: the paragraph with its numeric bracket references removed together with the
space before them ("... proposed [5–11]." -> "... proposed."), whitespace squashed. System drafts are scanned
without their citation markers (``scan_text@v1``), so the human paragraphs are scanned without theirs.

Records go to ``eval/gptzero/calibration/``: ``raw/<id>-<UTC time>.json`` (the unmodified answer),
``<id>.json`` (the parsed score with the hash of the text that was sent) and ``summary.md`` / ``summary.csv``
(rebuilt from the records). A paragraph whose current text already has a score is not sent again: scans are
never repeated until a number looks right. The scores belong to no run and enter no before/after table.
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from papertrail import config
from papertrail import human_refs as refs
from papertrail.schemas import utc_now
from papertrail.store import atomic_write_bytes, to_plain
from papertrail.text import text_sha256, word_count
from papertrail.tools import detector

TEXT_RULE = "human_ref_text@v1"
CALIBRATION_DIR = "calibration"
#: A numeric reference in brackets with the space before it: [3], [3,4], [5–11], [2; 7].
BRACKET_REFERENCE_RE = re.compile(r"\s*\[\s*\d+(?:\s*[-–—,;]\s*\d+)*\s*\]")
DEFAULT_MAX_WORDS = 1500


class CalibrationError(RuntimeError):
    """The calibration scan cannot run as asked (the message says why)."""


@dataclass(frozen=True)
class CalibrationItem:
    paragraph: refs.RefParagraph
    text: str  # what is sent
    words: int
    sha256: str


def calibration_dir() -> Path:
    return config.gptzero_evidence_dir() / CALIBRATION_DIR


def scan_text(paragraph_text: str) -> str:
    """``human_ref_text@v1`` (module docstring)."""
    return " ".join(BRACKET_REFERENCE_RE.sub("", paragraph_text).split())


def select_items(root: Path | None = None, ids: Sequence[str] | None = None) -> list[CalibrationItem]:
    """The study paragraphs to scan, in id order; unknown or unusable ids raise."""
    report = refs.validate(root)
    usable = {p.id: p for p in report.usable() if p.split == "study" and p.licensed}
    if ids:
        missing = [i for i in ids if i not in usable]
        if missing:
            raise CalibrationError(
                f"not usable study paragraphs with a recorded licence: {', '.join(missing)} (see `papertrail "
                "refs check`; calib paragraphs are never scanned here)"
            )
        chosen = [usable[i] for i in ids]
    else:
        chosen = [usable[i] for i in sorted(usable)]
    if not chosen:
        raise CalibrationError(f"no usable study paragraph with a recorded licence in {report.root}")
    items = []
    for paragraph in chosen:
        text = scan_text(paragraph.text)
        items.append(CalibrationItem(paragraph, text, word_count(text), text_sha256(text)))
    return items


def read_records(folder: Path | None = None) -> list[dict[str, Any]]:
    folder = folder or calibration_dir()
    if not folder.is_dir():
        return []
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("H*.json"))]


def _write_json(path: Path, data: Any) -> None:
    payload = json.dumps(to_plain(data), ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    atomic_write_bytes(path, payload.encode("utf-8"))


def run_calibration(
    client: detector.GPTZeroClient,
    items: Sequence[CalibrationItem],
    *,
    max_words: int = DEFAULT_MAX_WORDS,
    folder: Path | None = None,
    progress: Callable[[str], None] = lambda _line: None,
) -> list[dict[str, Any]]:
    """Scan the items that have no score for their current text; returns every item's record. The raw answer
    is stored before it is parsed, so an answer that cannot be parsed is still on disk."""
    folder = folder or calibration_dir()
    existing = {record["id"]: record for record in read_records(folder)}
    todo = [item for item in items if existing.get(item.paragraph.id, {}).get("text_sha256") != item.sha256]
    total = sum(item.words for item in todo)
    if total > max_words:
        raise CalibrationError(
            f"{total:,} words to send, more than the limit of {max_words:,} (--max-words); nothing was sent"
        )
    progress(f"Sending {len(todo)} request(s), {total:,} words; {len(items) - len(todo)} already scored.")
    records = []
    for item in items:
        paragraph = item.paragraph
        if item not in todo:
            records.append(existing[paragraph.id])
            progress(f"  {paragraph.id}: already scored for this text, not sent again")
            continue
        scanned_at = utc_now()
        body = client.predict(item.text)
        raw_path = folder / "raw" / f"{paragraph.id}-{scanned_at:%Y%m%dT%H%M%S%fZ}.json"
        atomic_write_bytes(raw_path, body)
        try:
            data = json.loads(body.decode("utf-8"))
        except ValueError as exc:
            raise detector.DetectorResponseError(f"{paragraph.id}: the answer is not JSON ({exc})") from exc
        result = detector.parse_gptzero_response(data)
        record = {
            "id": paragraph.id,
            "split": paragraph.split,
            "section_type": paragraph.section_type,
            "source_title": paragraph.source_title,
            "year": paragraph.year,
            "text_rule": TEXT_RULE,
            "text_sha256": item.sha256,
            "words": item.words,
            "ai": result.probabilities.ai,
            "human": result.probabilities.human,
            "mixed": result.probabilities.mixed,
            "predicted_class": result.predicted_class,
            "confidence_category": result.confidence_category,
            "document_classification": result.document_classification,
            "detector_version": result.version,
            "source_mode": "api",
            "scanned_at": scanned_at,
            "raw_path": raw_path.relative_to(folder).as_posix(),
        }
        _write_json(folder / f"{paragraph.id}.json", record)
        records.append(json.loads((folder / f"{paragraph.id}.json").read_text(encoding="utf-8")))
        progress(
            f"  {paragraph.id} ({paragraph.section_type}, {item.words} words): "
            f"ai {result.probabilities.ai:.3f}, human {result.probabilities.human:.3f}, "
            f"mixed {result.probabilities.mixed:.3f}, predicted class {result.predicted_class}; "
            f"model version {result.version}"
        )
    write_summary(folder)
    return records


def write_summary(folder: Path | None = None) -> Path:
    """``summary.csv`` and ``summary.md`` from every record in the folder."""
    folder = folder or calibration_dir()
    records = read_records(folder)
    columns = [
        "id",
        "section_type",
        "words",
        "ai",
        "human",
        "mixed",
        "predicted_class",
        "detector_version",
        "scanned_at",
        "source_title",
    ]
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for record in records:
        writer.writerow([record.get(name, "") for name in columns])
    atomic_write_bytes(folder / "summary.csv", buffer.getvalue().encode("utf-8"))
    lines = [
        "# GPTZero calibration scans of human reference paragraphs",
        "",
        "Human-written paragraphs of the `study` half of `eval/human_refs/`, scanned through the official",
        f"GPTZero API. Text rule `{TEXT_RULE}`: numeric bracket references removed, whitespace squashed.",
        "One scan per paragraph; the raw answers are in `raw/`. Short texts give unstable scores.",
        "",
        "| id | section type | words | AI % | mixed % | human % | predicted class | detector version "
        "| scanned (UTC) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for record in records:
        lines.append(
            f"| {record['id']} | {record['section_type']} | {record['words']} | {100 * record['ai']:.1f} | "
            f"{100 * record['mixed']:.1f} | {100 * record['human']:.1f} | {record['predicted_class']} | "
            f"{record['detector_version']} | {str(record['scanned_at'])[:16]} |"
        )
    judged_ai = sum(1 for record in records if record["predicted_class"] != "human")
    lines += [
        "",
        f"{len(records)} paragraph(s) scanned; {judged_ai} not classed as human.",
        "",
    ]
    path = folder / "summary.md"
    atomic_write_bytes(path, "\n".join(lines).encode("utf-8"))
    return path


__all__ = [
    "BRACKET_REFERENCE_RE",
    "TEXT_RULE",
    "CalibrationError",
    "CalibrationItem",
    "calibration_dir",
    "read_records",
    "run_calibration",
    "scan_text",
    "select_items",
    "write_summary",
]
