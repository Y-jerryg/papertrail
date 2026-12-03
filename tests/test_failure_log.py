"""Step 04: the shared writer of eval/failures.jsonl (fields of eval/PROTOCOL.md section 7)."""

from __future__ import annotations

import re
from datetime import UTC, datetime

import pytest

from papertrail import config
from papertrail.store import FAILURE_TYPES, append_failure, read_jsonl

FIELDS = [
    "id",
    "ts",
    "run_id",
    "task_id",
    "stage",
    "type",
    "severity",
    "summary",
    "evidence_path",
    "detected_by",
    "root_cause",
    "fix",
    "status",
]


def test_append_failure_writes_one_protocol_line():
    when = datetime(2026, 12, 4, 3, 4, 5, tzinfo=UTC)
    written = append_failure(
        stage="thin_slice",
        type="number_mismatch",
        summary="the paragraph states 0.82 but no cited abstract has it",
        detected_by="runtime",
        run_id="20261204-030405-dev-01-abcd",
        task_id="DEV-01",
        evidence_path="runs/20261204-030405-dev-01-abcd/thin_slice/summary.json",
        now=when,
    )
    (line,) = read_jsonl(config.failures_file())
    assert list(line) == FIELDS
    assert re.fullmatch(r"F-20261204-030405-[0-9a-f]{4}", line["id"]) and line["id"] == written["id"]
    assert line["ts"] == "2026-12-04T03:04:05Z" and line["severity"] == 2 and line["status"] == "open"
    assert line["root_cause"] is None and line["fix"] is None
    assert "number_mismatch" in FAILURE_TYPES


@pytest.mark.parametrize(
    "bad",
    [
        {"type": "invented_key"},
        {"detected_by": "scout_agent"},
        {"status": "closed"},
        {"severity": 4},
        {"summary": "  "},
    ],
)
def test_append_failure_refuses_values_outside_the_protocol(bad):
    args = {"stage": "x", "type": "other", "summary": "s", "detected_by": "runtime", **bad}
    with pytest.raises(ValueError):
        append_failure(**args)
    assert not config.failures_file().exists()
