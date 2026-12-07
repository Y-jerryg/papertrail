"""Tests for papertrail.store: run folders, atomic writes, read-back validation, JSONL, manifest, reuse."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from papertrail import config
from papertrail import schemas as s
from papertrail import store as st
from papertrail.text import text_sha256
from tests import samples


@pytest.fixture
def run(monkeypatch) -> st.RunStore:
    monkeypatch.setattr(st, "REPLACE_RETRY_DELAYS_S", (0.0, 0.0, 0.0))
    return st.RunStore.create(samples.make_brief())


def _temp_files(root: Path) -> list[Path]:
    return [p for p in root.rglob("*.tmp")]


# =========================================================================== run ids and creation
def test_run_id_format_and_slug():
    run_id = st.new_run_id("DEV-01", now=samples.T0)
    assert s.RUN_ID_RE.fullmatch(run_id) and run_id.startswith("20261204-010203-dev-01-")
    assert (
        st.slugify("Short-horizon Bitcoin return and price-direction forecasting") == "short-horizon-bitcoin"
    )
    assert st.slugify("Évaluation des prévisions") == "evaluation-des"
    assert st.slugify("比特币价格预测") == "run"
    assert len(st.slugify("x" * 80)) == 24
    with pytest.raises(ValueError, match="timezone-aware"):
        st.new_run_id("x", now=datetime(2026, 12, 4))


def test_create_writes_manifest_and_brief(run):
    assert run.root.parent == config.runs_dir().resolve()  # inside the test's temporary PAPERTRAIL_HOME
    manifest = run.read_manifest()
    assert manifest.run_id == run.run_id and manifest.status == "created" and manifest.mode == "quick"
    assert manifest.brief == samples.make_brief() == run.read_json(st.BRIEF_FILE, s.Brief)
    assert manifest.models == config.configured_models()
    assert manifest.package_versions["pydantic"] == "2.13.5" and manifest.package_versions[
        "python"
    ].startswith("3.12")
    assert manifest.config_snapshot["run_budget_usd"] == config.run_budget_usd()
    assert "openai:gpt-5.4-nano" in manifest.config_snapshot["prices_usd_per_million_tokens"]
    assert manifest.git_commit is None or s.GIT_COMMIT_RE.fullmatch(manifest.git_commit)
    assert manifest.stage_status == {} and manifest.cost_usd == 0.0 and manifest.duration_s is None


def test_manifest_never_contains_key_values(monkeypatch):
    secrets = {
        "OPENAI_API_KEY": "sk-test-not-a-real-key-123",
        "S2_API_KEY": "s2-test-not-a-real-key-456",
        "GPTZERO_API_KEY": "gz-test-not-a-real-key-789",
    }
    for name, value in secrets.items():
        monkeypatch.setenv(name, value)
    run = st.RunStore.create(samples.make_brief())
    archived = "".join(path.read_text(encoding="utf-8") for path in run.root.rglob("*") if path.is_file())
    for value in secrets.values():
        assert value not in archived


def test_open_reads_back_an_existing_run_and_rejects_bad_ids(run):
    again = st.RunStore.open(run.run_id)
    assert again.root == run.root and again.read_manifest() == run.read_manifest()
    for bad in ("../outside", "20261204-010203-dev-01-zzzz", "x"):
        with pytest.raises(st.ArchiveError, match="not a run id"):
            st.RunStore.open(bad)
    with pytest.raises(st.ArchiveError, match="not found"):
        st.RunStore.open("20261204-010203-missing-abcd")


def test_paths_cannot_escape_the_run_folder(run):
    assert run.path("versions", "v0.json") == run.root / "versions" / "v0.json"
    assert run.relative(run.path("audit", "support_v0.json")) == "audit/support_v0.json"
    for bad in (("..", "other.json"), ("../../escape.json",), (str(Path(run.root.anchor) / "abs.json"),)):
        with pytest.raises(st.ArchiveError, match="outside"):
            run.path(*bad)


# =========================================================================== writing and reading
@pytest.mark.parametrize(
    "model", samples.archive_samples() + samples.draft_samples(), ids=lambda m: type(m).__name__
)
def test_every_model_round_trips_through_the_archive(run, model):
    name = f"roundtrip/{type(model).__name__}.json"
    run.write_json(name, model)
    assert run.read_json(name, type(model)) == model


def test_lists_of_models_round_trip_with_a_schema(run):
    sources = [samples.make_source(1), samples.make_source(2)]
    run.write_json("sources.json", sources, schema=list[s.Source])
    assert run.read_json("sources.json", list[s.Source]) == sources
    assert [item["key"] for item in run.read_json("sources.json")] == ["S01", "S02"]


def test_chinese_and_special_characters_survive_write_and_read(run):
    tricky = "比特币价格预测：“弯引号” ‘single’ ＂全角＂ café naïve 𝛼≥β — 10–20 % 🚀\ttab"
    brief = samples.make_brief(area=tricky, notes="备注：使用公开数据 [@S01]")
    run.write_json("brief_zh.json", brief)
    raw = run.path("brief_zh.json").read_bytes()
    assert "比特币价格预测".encode() in raw  # stored as UTF-8, not as \\uXXXX escapes
    assert b"\\u" not in raw
    assert run.read_json("brief_zh.json", s.Brief) == brief
    run.write_text("notes.md", f"# 标题\n\n{tricky}\n")
    assert run.read_text("notes.md") == f"# 标题\n\n{tricky}\n"
    run.log_event("intake", "progress", f"Brief received: {tricky}", {"area": tricky})
    (event,) = run.read_events()
    assert event.data == {"area": tricky} and tricky in event.message


def test_json_is_written_with_lf_and_without_leftover_temp_files(run):
    run.write_json("ideas.json", {"ideas": [], "note": "line one\nline two"})
    raw = run.path("ideas.json").read_bytes()
    assert b"\r\n" not in raw and raw.endswith(b"}\n")
    assert _temp_files(run.root) == []


def test_reading_accepts_a_utf8_byte_order_mark(run):
    data = json.dumps(samples.make_brief().model_dump(mode="json"), ensure_ascii=False)
    run.path("bom.json").write_bytes(b"\xef\xbb\xbf" + data.encode("utf-8"))  # e.g. saved by PowerShell 5.1
    assert run.read_json("bom.json", s.Brief) == samples.make_brief()


def test_invalid_data_is_refused_before_writing(run):
    with pytest.raises(st.ArchiveError, match="refusing to write sources.json"):
        run.write_json("sources.json", [{"key": "bad"}], schema=list[s.Source])
    assert not run.exists("sources.json")


def test_read_back_is_validated(run):
    run.write_json("evidence.json", [{"id": "E01-1", "source_key": "S02"}])  # no schema: written as is
    with pytest.raises(st.ArchiveError, match="does not match list"):
        run.read_json("evidence.json", list[s.Evidence])


def test_overwrite_false_refuses_to_replace_a_file(run):
    run.write_json("idea.json", {"id": "I1"}, overwrite=False)
    with pytest.raises(st.ArtifactExistsError):
        run.write_json("idea.json", {"id": "I2"}, overwrite=False)
    assert run.read_json("idea.json") == {"id": "I1"}
    run.write_json("idea.json", {"id": "I2"})  # ordinary files may be replaced
    assert run.read_json("idea.json") == {"id": "I2"}


def test_unsupported_values_are_refused():
    with pytest.raises(TypeError):
        st.to_plain({"when": datetime(2026, 12, 4)})  # naive datetime
    with pytest.raises(TypeError):
        st.to_plain({1: "non-string key"})
    with pytest.raises(TypeError):
        st.to_plain(object())
    with pytest.raises(ValueError):
        st.canonical_json({"x": float("nan")})


# =========================================================================== versions are immutable
def test_versions_are_write_once(run):
    v0 = samples.make_version()
    json_path, markdown_path = run.write_version(v0)
    assert run.relative(json_path) == "versions/v0.json" and run.relative(markdown_path) == "versions/v0.md"
    assert run.read_version("v0") == v0
    assert text_sha256(run.read_text("versions/v0.md")) == v0.text_sha256
    with pytest.raises(st.ArtifactExistsError, match="immutable"):
        run.write_version(v0)
    with pytest.raises(st.ArtifactExistsError, match="immutable"):
        run.write_json("versions/v0.json", v0)  # even with the default overwrite=True
    with pytest.raises(st.ArtifactExistsError):
        run.write_text("versions/v0.md", "changed")
    assert run.read_version("v0") == v0


def test_revision_chains_can_live_in_separate_folders(run):
    v0 = samples.make_version()
    run.write_version(v0)
    v1_o = samples.make_version(version_id="v1", parent_id="v0", round=1, strategy="O", accepted=True)
    v1_g = samples.make_version(version_id="v1", parent_id="v0", round=1, strategy="G", accepted=False)
    run.write_version(v1_o, folder="revisions/O/versions")
    run.write_version(v1_g, folder="revisions/G/versions")
    assert run.read_version("v1", folder="revisions/O/versions").strategy == "O"
    assert run.read_version("v1", folder="revisions/G/versions").strategy == "G"
    with pytest.raises(st.ArtifactExistsError):
        run.write_version(v1_o, folder="revisions/O/versions")
    with pytest.raises(ValueError, match="must end in 'versions'"):
        run.write_version(v1_o, folder="revisions/O")


# =========================================================================== atomic replace on Windows
def _flaky_replace(monkeypatch, failures: int) -> list[str]:
    real_replace = os.replace
    calls: list[str] = []

    def replace(source, target):
        calls.append(str(target))
        if len(calls) <= failures:
            raise PermissionError(13, "The process cannot access the file", str(target))
        real_replace(source, target)

    monkeypatch.setattr(os, "replace", replace)
    return calls


def test_replace_is_retried_when_windows_reports_the_file_as_locked(run, monkeypatch):
    run.write_json("plan.json", {"title": "old"})
    calls = _flaky_replace(monkeypatch, failures=2)
    run.write_json("plan.json", {"title": "new"})
    assert len(calls) == 3
    assert run.read_json("plan.json") == {"title": "new"}
    assert _temp_files(run.root) == []


def test_replace_gives_up_after_three_retries_and_never_writes_non_atomically(run, monkeypatch):
    run.write_json("plan.json", {"title": "old"})
    calls = _flaky_replace(monkeypatch, failures=99)
    with pytest.raises(st.ArchiveError, match="after 3 retries"):
        run.write_json("plan.json", {"title": "new"})
    assert len(calls) == 4  # first attempt + 3 retries
    monkeypatch.undo()
    assert run.read_json("plan.json") == {"title": "old"}  # the old file is intact
    assert _temp_files(run.root) == []


# =========================================================================== JSONL and concurrency
def test_concurrent_event_appends_do_not_interleave(run):
    threads, per_thread = 8, 100

    def worker(n: int) -> None:
        for i in range(per_thread):
            run.log_event(
                f"worker-{n}", "progress", f"Item {i} of worker {n}: 比特币", {"i": i, "pad": "x" * 200}
            )

    pool = [threading.Thread(target=worker, args=(n,)) for n in range(threads)]
    for thread in pool:
        thread.start()
    for thread in pool:
        thread.join()
    events = run.read_events()
    assert len(events) == threads * per_thread
    for n in range(threads):
        assert sorted(e.data["i"] for e in events if e.node == f"worker-{n}") == list(range(per_thread))


def test_global_ledger_appends_are_thread_safe():
    path = st.ledger_path()
    assert path == config.ledger_dir() / "calls.jsonl"
    call = next(m for m in samples.archive_samples() if isinstance(m, s.CallRecord))

    def worker() -> None:
        for _ in range(50):
            st.append_jsonl(path, call)

    pool = [threading.Thread(target=worker) for _ in range(6)]
    for thread in pool:
        thread.start()
    for thread in pool:
        thread.join()
    assert st.read_jsonl(path, s.CallRecord) == [call] * 300


def test_malformed_jsonl_lines_are_reported_not_skipped(run):
    run.log_event("intake", "start", "Intake started")
    with run.path(st.EVENTS_FILE).open("a", encoding="utf-8") as fh:
        fh.write('{"ts": "broken"\n')
    with pytest.raises(st.ArchiveError, match="line 2"):
        run.read_events()
    with pytest.raises(FileNotFoundError):
        run.read_jsonl("missing.jsonl")
    assert run.read_jsonl("missing.jsonl", missing_ok=True) == []


def test_concurrent_manifest_updates_keep_every_stage(run):
    def worker(n: int) -> None:
        name = f"stage{n}.json"
        run.write_json(name, {"n": n})
        run.stage_started(f"stage{n}", input_hash=st.input_hash(n=n))
        run.stage_done(f"stage{n}", input_hash=st.input_hash(n=n), outputs=[name])

    pool = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
    for thread in pool:
        thread.start()
    for thread in pool:
        thread.join()
    stages = run.read_manifest().stage_status
    assert sorted(stages) == [f"stage{n}" for n in range(8)]
    assert all(record.status == "done" for record in stages.values())


def test_manifest_updates_are_validated(run):
    before = run.read_manifest()
    updated = run.update_manifest(status="running", cost_usd=0.0042)
    assert updated.status == "running" and run.read_manifest().cost_usd == 0.0042
    with pytest.raises(ValidationError):
        run.update_manifest(status="finished-ish")
    with pytest.raises(ValidationError):
        run.update_manifest(unknown_field=1)
    with pytest.raises(ValueError, match="cannot change"):
        run.update_manifest(run_id="20261204-010203-other-abcd")
    assert run.read_manifest() == before.model_copy(update={"status": "running", "cost_usd": 0.0042})


# =========================================================================== input hashes and reuse
def test_input_hash_is_stable_and_sensitive_to_every_value():
    brief = samples.make_brief()
    first = st.input_hash(brief=brief, prompt="plan@v1", options={"a": 1, "b": [1, 2]})
    assert first == st.input_hash(options={"b": [1, 2], "a": 1}, prompt="plan@v1", brief=brief)
    assert first == st.input_hash(
        brief=brief.model_dump(mode="json"), prompt="plan@v1", options={"a": 1, "b": [1, 2]}
    )
    assert first != st.input_hash(brief=brief, prompt="plan@v2", options={"a": 1, "b": [1, 2]})
    assert first != st.input_hash(brief=brief, prompt="plan@v1", options={"a": 1, "b": [2, 1]})
    changed = samples.make_brief(area="Bitcoin volatility forecasting")
    assert first != st.input_hash(brief=changed, prompt="plan@v1", options={"a": 1, "b": [1, 2]})
    assert st.input_hash(keys={"S02", "S01"}) == st.input_hash(keys=["S01", "S02"])
    assert st.input_hash(when=datetime(2026, 12, 4, 1, 2, 3, tzinfo=UTC)) == st.input_hash(
        when="2026-12-04T01:02:03Z"
    )
    with pytest.raises(ValueError):
        st.input_hash()


def _finish_stage(run: st.RunStore, stage: str, digest: str, *files: str) -> None:
    run.stage_started(stage, input_hash=digest)
    for name in files:
        run.write_json(name, {"stage": stage, "file": name, "text": "证据"})
    run.stage_done(stage, input_hash=digest, outputs=list(files))


def test_same_stage_and_same_input_hash_is_reusable(run):
    digest = st.input_hash(brief=samples.make_brief(), prompt="scout_queries@v1")
    assert run.check_reuse("scout", input_hash=digest).reusable is False  # never ran
    _finish_stage(run, "scout", digest, "sources.json", "search_log.json")
    first = run.check_reuse("scout", input_hash=digest)
    second = run.check_reuse("scout", input_hash=digest)
    assert first.reusable and second.reusable
    # Cross-process resume: a fresh store object reads everything from disk.
    reopened = st.RunStore.open(run.run_id)
    assert reopened.check_reuse("scout", input_hash=digest).reusable
    record = reopened.read_manifest().stage_status["scout"]
    assert record.status == "done" and record.input_hash == digest
    assert set(record.outputs) == {"sources.json", "search_log.json"}
    assert record.started_at is not None and record.finished_at is not None


_CHILD_REUSE_CHECK = """
import sys
from papertrail.store import RunStore

store = RunStore.open(sys.argv[1])
same = store.check_reuse("scout", input_hash=sys.argv[2])
other = store.check_reuse("scout", input_hash="0" * 64)
print(same.reusable, other.reusable)
"""


def test_reuse_check_works_in_a_separate_process(run):
    digest = st.input_hash(brief=samples.make_brief(), prompt="scout_queries@v1")
    _finish_stage(run, "scout", digest, "sources.json")
    # A real second interpreter (same PAPERTRAIL_HOME, inherited from the test environment) opens the run.
    child = subprocess.run(
        [sys.executable, "-c", _CHILD_REUSE_CHECK, run.run_id, digest],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert child.returncode == 0, child.stderr
    assert child.stdout.split() == ["True", "False"]


def test_changed_inputs_or_outputs_are_not_reusable(run):
    digest = st.input_hash(stage="read", evidence=1)
    _finish_stage(run, "read", digest, "evidence.json")
    other = st.input_hash(stage="read", evidence=2)
    assert "inputs" in run.check_reuse("read", input_hash=other).reason
    run.write_json("evidence.json", {"edited": True})
    check = run.check_reuse("read", input_hash=digest)
    assert not check.reusable and "changed" in check.reason
    run.path("evidence.json").unlink()
    check = run.check_reuse("read", input_hash=digest)
    assert not check.reusable and "missing" in check.reason


def test_running_or_failed_stages_are_not_reusable(run):
    digest = st.input_hash(stage="draft")
    run.stage_started("draft", input_hash=digest)
    assert run.check_reuse("draft", input_hash=digest).reason == "stage draft is running, not done"
    record = run.stage_failed("draft", error="RateLimitError after 3 retries")
    assert (
        record.status == "failed"
        and record.input_hash == digest
        and record.error.startswith("RateLimitError")
    )
    assert not run.check_reuse("draft", input_hash=digest).reusable


def _failure_log() -> list[dict]:
    return st.read_jsonl(config.failures_file(), missing_ok=True)


def test_a_failed_stage_is_recorded_in_the_failure_log_with_an_evidence_file(run):
    """Step 09C, A2: run ...-b542 failed in plan and left nothing in eval/failures.jsonl."""
    digest = st.input_hash(stage="plan")
    run.stage_started("plan", input_hash=digest)
    for node, key in (("plan", "a" * 64), ("draft", "b" * 64)):
        run.append_jsonl(
            st.CALLS_FILE,
            {"ts": s.utc_now(), "node": node, "role": "writer", "model": "m", "prompt_id": "plan@v1",
             "cache_key": key, "cache_hit": False, "status": "ok"},
        )  # fmt: skip
    run.log_event("plan", "progress", "Asked for the plan.")
    error = "PlanError: the plan is unusable even after one re-ask: section related_work appears 2 times"
    run.stage_failed("plan", error=error, input_hash=digest)

    (case,) = _failure_log()
    assert case["stage"] == "plan" and case["type"] == "other" and case["severity"] == 3
    assert case["run_id"] == run.run_id and case["task_id"] == run.read_manifest().brief.task_id
    assert case["detected_by"] == "runtime" and case["status"] == "open"
    assert error in case["summary"]
    prefix = f"runs/{run.run_id}/"
    assert case["evidence_path"].startswith(prefix + "failures/plan_")
    evidence = run.read_json(case["evidence_path"][len(prefix) :])
    assert evidence["stage"] == "plan" and evidence["error"] == error and evidence["input_hash"] == digest
    assert [call["cache_key"] for call in evidence["model_calls"]] == ["a" * 64]  # only this stage's calls
    assert [event["message"] for event in evidence["last_events"]] == ["Asked for the plan."]


def test_the_same_stage_failure_of_a_task_is_one_case_and_a_chain_stage_gets_a_safe_file_name(run):
    for _ in range(2):  # a resumed run that fails the same way: one line, two evidence files
        run.stage_failed("style_loop/O", error="BudgetExceeded: the run cap of $0.60 is reached")
    (case,) = _failure_log()
    assert case["type"] == "infra" and case["stage"] == "style_loop/O"
    assert len(list(run.path("failures").glob("style_loop_O_*.json"))) == 2


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        ("BudgetExceeded: cap reached", "infra"),
        ("LLMCallError: provider error 500", "infra"),
        ("SourceUnavailable: Semantic Scholar HTTP 429", "infra"),
        ("ReadTimeout: timed out", "infra"),
        ("RateLimitError after 3 retries", "infra"),
        ("PlanError: section related_work appears 2 times", "other"),
        ("LLMSchemaError: the reply does not match the schema", "other"),
        ("ValueError: a block must be exactly one paragraph", "other"),
    ],
)
def test_stage_failure_type_tells_infrastructure_from_content(error, expected):
    assert st.stage_failure_type(error) == expected


def test_a_failure_log_that_cannot_be_written_does_not_replace_the_stage_error(run, monkeypatch):
    def broken(**fields):
        raise OSError("disk full")

    monkeypatch.setattr(st, "append_failure_once", broken)
    record = run.stage_failed("verify", error="VerifyError: x")
    assert record.status == "failed"  # the caller goes on to re-raise the stage's own error
    (event,) = [e for e in run.read_events() if e.type == "error"]
    assert "could not be recorded" in event.message and "disk full" in event.message


def test_a_finished_stage_must_name_existing_outputs(run):
    digest = st.input_hash(stage="plan")
    with pytest.raises(st.ArchiveError, match="does not exist"):
        run.stage_done("plan", input_hash=digest, outputs=["plan.json"])
    with pytest.raises(st.ArchiveError, match="must name the files"):
        run.stage_done("plan", input_hash=digest, outputs=[])


def test_a_resolved_path_with_the_windows_extended_prefix_is_still_inside_the_run(run, monkeypatch):
    """Step 09C, chain R5 of run ...-8e63: three threads wrote claim cards into a folder none of them had
    created yet, one resolve() came back with the extended-length prefix and the archive refused it as
    outside the run."""
    assert st._without_extended_prefix(Path("\\\\?\\D:\\runs\\x\\a.json")) == Path("D:\\runs\\x\\a.json")
    assert st._without_extended_prefix(Path("\\\\?\\UNC\\server\\share\\a.json")) == Path(
        "\\\\server\\share\\a.json"
    )
    plain = Path("D:\\runs\\x\\a.json")
    assert st._without_extended_prefix(plain) == plain
    real_resolve = Path.resolve

    def prefixed(self, *args, **kwargs):
        resolved = real_resolve(self, *args, **kwargs)
        return Path("\\\\?\\" + str(resolved)) if os.name == "nt" and self.name == "cards.json" else resolved

    monkeypatch.setattr(Path, "resolve", prefixed)
    assert run.path("chains/R/cards/r1/cards.json").is_relative_to(run.root)
    with pytest.raises(st.ArchiveError, match="points outside"):
        run.path("..", "elsewhere.json")  # a real escape is still refused
