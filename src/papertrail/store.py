"""Run archive (SPEC §5): one human-readable folder per run, ``runs/<run_id>/``.

``RunStore`` is the only code that writes into a run folder. It provides:

- run ids ``YYYYMMDD-HHMMSS-<slug>-<4 hex>`` (UTC time) and the run folder;
- atomic writes: a temporary file in the same folder, flushed to disk, then ``os.replace``. When Windows
  reports the target as locked (antivirus, an editor or file preview) the replace is retried 3 times
  after short pauses and then raises :class:`ArchiveError`; there is no non-atomic fallback;
- read-back with schema validation (``read_json(path, Model)``);
- thread-safe JSONL appends (``events.jsonl``, ``calls.jsonl`` and the global ``ledger/calls.jsonl``),
  all under one process-wide lock (:data:`ARCHIVE_LOCK`);
- ``manifest.json``: git commit, package versions, a snapshot of the non-secret configuration, the run
  status and per-stage status (input hash and output fingerprints);
- the reuse check behind cross-process resume (:meth:`RunStore.check_reuse`).

Files under any ``versions/`` folder are write-once: a version is never replaced (SPEC §4 rule 4). Paths
are relative to the run folder; ``path(*parts)`` lets later steps keep separate revision chains in
sub-folders (for example ``chains/O/versions/O-v1.json``, D-061). JSON is written as UTF-8 with
``ensure_ascii=False`` and LF line endings; reading also accepts a UTF-8 byte-order mark.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import platform
import re
import secrets
import subprocess
import tempfile
import threading
import time
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import cache
from importlib import metadata
from pathlib import Path, PurePath, PurePosixPath
from typing import Any

from pydantic import BaseModel, TypeAdapter, ValidationError

from papertrail import config
from papertrail.schemas import (
    GIT_COMMIT_RE,
    RUN_ID_RE,
    Brief,
    ContractContext,
    DraftVersion,
    Event,
    EventType,
    RunManifest,
    RunMode,
    StageRecord,
    utc_now,
)

#: The one lock behind every JSONL append and every manifest update in this process.
ARCHIVE_LOCK = threading.RLock()
#: Pauses before the 1st, 2nd and 3rd retry of a replace that Windows refused with PermissionError.
REPLACE_RETRY_DELAYS_S: tuple[float, ...] = (0.05, 0.2, 0.5)

MANIFEST_FILE = "manifest.json"
BRIEF_FILE = "brief.json"
EVENTS_FILE = "events.jsonl"
CALLS_FILE = "calls.jsonl"
VERSIONS_DIR = "versions"


class ArchiveError(RuntimeError):
    """A run archive could not be read or written as required."""


class ArtifactExistsError(ArchiveError):
    """Refused to replace a write-once file (a version) or a file written with ``overwrite=False``."""


# --------------------------------------------------------------------------- JSON helpers
def to_plain(value: Any) -> Any:
    """JSON-ready copy of ``value``: models dumped in JSON mode, datetimes as ISO strings in UTC, paths as
    POSIX strings, sets as sorted lists. Anything else that JSON cannot hold raises ``TypeError``."""
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise TypeError("naive datetime: use timezone-aware UTC times (papertrail.schemas.utc_now)")
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, PurePath):
        return value.as_posix()
    if isinstance(value, dict):
        plain: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError(f"JSON object keys must be strings, got {key!r}")
            plain[key] = to_plain(item)
        return plain
    if isinstance(value, list | tuple):
        return [to_plain(item) for item in value]
    if isinstance(value, set | frozenset):
        return sorted(to_plain(item) for item in value)
    raise TypeError(f"cannot store a {type(value).__name__} in the archive")


def canonical_json(value: Any) -> str:
    """Deterministic JSON (sorted keys, no spaces): the same data always gives the same string."""
    return json.dumps(
        to_plain(value), sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )


def input_hash(**components: Any) -> str:
    """Fingerprint of everything a stage depends on (the "input hash" of SPEC §5).

    Pass named parts, e.g. ``input_hash(brief=brief, prompt="plan@v1", evidence=evidence_sha)``. The same
    parts give the same hash in any order and in any process; any changed value changes it.
    """
    if not components:
        raise ValueError("input_hash needs at least one named component")
    return hashlib.sha256(canonical_json(components).encode("utf-8")).hexdigest()


def file_sha256(path: Path) -> str:
    """SHA-256 of a file's bytes."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


@cache
def _adapter(schema: Any) -> TypeAdapter[Any]:
    return TypeAdapter(schema)


def _schema_name(schema: Any) -> str:
    return getattr(schema, "__name__", None) or str(schema)


# --------------------------------------------------------------------------- atomic files
def _replace(source: Path, target: Path) -> None:
    for delay in (*REPLACE_RETRY_DELAYS_S, None):
        try:
            os.replace(source, target)
            return
        except PermissionError as exc:
            if delay is None:
                retries = len(REPLACE_RETRY_DELAYS_S)
                raise ArchiveError(
                    f"could not replace {target} after {retries} retries ({exc}); another program "
                    "(antivirus, editor, file preview) may hold it open. Close it and run again."
                ) from exc
            time.sleep(delay)


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write ``data`` to ``path`` so that readers see either the old file or the complete new one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temp = Path(temp_name)
    try:
        with os.fdopen(handle, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        _replace(temp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            temp.unlink(missing_ok=True)
        raise


def append_jsonl(path: Path, record: Any) -> None:
    """Append one record as one JSON line. Safe to call from several threads at once."""
    line = json.dumps(to_plain(record), ensure_ascii=False, allow_nan=False) + "\n"
    with ARCHIVE_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(line)
            fh.flush()


def read_jsonl(path: Path, schema: Any = None, *, missing_ok: bool = False) -> list[Any]:
    """Read a JSONL file, validating every line against ``schema`` when given.

    A missing file raises ``FileNotFoundError`` unless ``missing_ok``; a malformed line raises
    :class:`ArchiveError` naming the line, it is never skipped.
    """
    if not path.exists():
        if missing_ok:
            return []
        raise FileNotFoundError(path)
    adapter = _adapter(schema) if schema is not None else None
    records: list[Any] = []
    with path.open(encoding="utf-8-sig") as fh:
        for number, line in enumerate(fh, start=1):
            if not line.strip():
                continue
            try:
                records.append(adapter.validate_json(line) if adapter else json.loads(line))
            except ValueError as exc:  # pydantic.ValidationError and json.JSONDecodeError
                raise ArchiveError(f"{path}, line {number}: {exc}") from exc
    return records


def ledger_path() -> Path:
    """The global cost ledger, one line per model call across all runs (SPEC §6)."""
    return config.ledger_dir() / CALLS_FILE


# --------------------------------------------------------------------------- failure log
# eval/PROTOCOL.md section 7: the values allowed in eval/failures.jsonl.
FAILURE_TYPES: tuple[str, ...] = (
    "retrieval_irrelevant",
    "retrieval_empty",
    "evidence_not_verbatim",
    "idea_generic",
    "novelty_miss",
    "claim_unsupported",
    "number_mismatch",
    "status_upgrade",
    "revision_rejected_hard",
    "revision_rejected_audit",
    "no_gain",
    "score_regression",
    "detector_no_change",
    "readability_out_of_band",
    "guard_false_positive",
    "guard_false_negative",
    "agent_fallback",
    "infra",
    "ui",
    "other",
)
# "build_agent": found by the coding agent (Claude Code) while reviewing real outputs during an unattended
# build, not yet confirmed by a person (DECISIONS D-041). A person who confirms it may change it to "human".
FAILURE_DETECTORS: tuple[str, ...] = ("guard", "audit", "human", "test", "runtime", "build_agent")
FAILURE_STATUSES: tuple[str, ...] = ("open", "fixed", "accepted_limitation")


def append_failure(
    *,
    stage: str,
    type: str,
    summary: str,
    detected_by: str,
    severity: int = 2,
    run_id: str | None = None,
    task_id: str | None = None,
    evidence_path: str | None = None,
    root_cause: str | None = None,
    fix: str | None = None,
    status: str = "open",
    now: datetime | None = None,
) -> dict[str, Any]:
    """Append one failure case to ``eval/failures.jsonl`` (fields of eval/PROTOCOL.md section 7) and
    return it. ``id`` is ``F-YYYYMMDD-HHMMSS-xxxx`` (UTC). Unknown ``type`` / ``detected_by`` / ``status``
    values and a severity outside 1-3 raise ``ValueError``, so a typo never enters the log."""
    if type not in FAILURE_TYPES:
        raise ValueError(f"failure type {type!r} is not one of {FAILURE_TYPES}")
    if detected_by not in FAILURE_DETECTORS:
        raise ValueError(f"detected_by {detected_by!r} is not one of {FAILURE_DETECTORS}")
    if status not in FAILURE_STATUSES:
        raise ValueError(f"status {status!r} is not one of {FAILURE_STATUSES}")
    if isinstance(severity, bool) or severity not in (1, 2, 3):
        raise ValueError(f"severity must be 1, 2 or 3, got {severity!r}")
    if not summary.strip() or not stage.strip():
        raise ValueError("a failure needs a stage and a summary")
    stamp = (now or utc_now()).astimezone(UTC)
    record: dict[str, Any] = {
        "id": f"F-{stamp:%Y%m%d-%H%M%S}-{secrets.token_hex(2)}",
        "ts": stamp,
        "run_id": run_id,
        "task_id": task_id,
        "stage": stage,
        "type": type,
        "severity": severity,
        "summary": summary,
        "evidence_path": evidence_path,
        "detected_by": detected_by,
        "root_cause": root_cause,
        "fix": fix,
        "status": status,
    }
    append_jsonl(config.failures_file(), record)
    return record


def append_failure_once(**fields: Any) -> dict[str, Any] | None:
    """:func:`append_failure`, unless ``eval/failures.jsonl`` already holds the same case (same task, stage,
    type and summary). A run replayed from the caches reproduces the same texts and so the same failure:
    it is one case, not a new one (the thin slice of step 04 did the same, D-041). Returns the new record,
    or None when it was already logged."""
    key = (fields.get("task_id"), fields.get("stage"), fields.get("type"), fields.get("summary"))
    with ARCHIVE_LOCK:
        for item in read_jsonl(config.failures_file(), missing_ok=True):
            if (item.get("task_id"), item.get("stage"), item.get("type"), item.get("summary")) == key:
                return None
        return append_failure(**fields)


#: A stage that raised stopped the whole run: the highest severity of eval/PROTOCOL.md section 7.
STAGE_FAILURE_SEVERITY = 3
#: Folder in a run for the evidence files of failed stages (``RunStore.stage_failed``).
STAGE_FAILURES_DIR = "failures"
# Exception names (the ``<Class>:`` prefix of a stage's error text) that mean the environment failed, not
# the content: the budget cap, the provider, a literature or detector service, the network.
_INFRA_ERROR_NAMES = frozenset(
    {
        "BudgetExceeded",
        "LLMCallError",
        "LLMConfigError",
        "SourceUnavailable",
        "LiteratureRequestError",
        "DetectorAPIError",
        "TimeoutError",
        "ConnectionError",
    }
)
_INFRA_ERROR_MARKS = ("Timeout", "Connection", "RateLimit", "APIError")


def stage_failure_type(error: str) -> str:
    """The failure type of a failed stage, from the exception name that starts its error text: ``infra``
    for budget, provider, service and network errors, ``other`` for everything else (an unusable model
    reply, a broken contract, a bug)."""
    name = error.split(":", 1)[0].strip()
    if name in _INFRA_ERROR_NAMES or any(mark in name for mark in _INFRA_ERROR_MARKS):
        return "infra"
    return "other"


# --------------------------------------------------------------------------- run metadata
def git_commit() -> str | None:
    """Commit of the code that is running, or None when git or the repository is not available."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=config.REPO_ROOT,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    commit = result.stdout.strip()
    return commit if result.returncode == 0 and GIT_COMMIT_RE.fullmatch(commit) else None


def package_versions() -> dict[str, str | None]:
    """Python and key package versions (None for a package that is not installed)."""
    versions: dict[str, str | None] = {"python": platform.python_version()}
    for name in (*config.PINNED_PACKAGES, *config.REPORTED_PACKAGES):
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    return versions


def slugify(text: str, max_length: int = 24) -> str:
    """Short ASCII label for run ids: "Short-horizon Bitcoin return" -> "short-horizon-bitcoin"."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    words = re.findall(r"[a-z0-9]+", ascii_text)
    slug = ""
    for word in words:
        candidate = f"{slug}-{word}" if slug else word
        if len(candidate) > max_length:
            break
        slug = candidate
    if not slug and words:
        slug = words[0][:max_length]
    return slug or "run"


def new_run_id(label: str, *, now: datetime | None = None) -> str:
    """``YYYYMMDD-HHMMSS-<slug>-<4 hex>``; the time is UTC."""
    moment = now or utc_now()
    if moment.tzinfo is None:
        raise ValueError("run ids need a timezone-aware time")
    return f"{moment.astimezone(UTC):%Y%m%d-%H%M%S}-{slugify(label)}-{secrets.token_hex(2)}"


def _without_extended_prefix(path: Path) -> Path:
    r"""``path`` without the Windows extended-length prefix ``\\?\``. ``Path.resolve()`` of a file that does
    not exist yet can come back with that prefix when another thread creates the file's folder between the two
    probes ``os.path.realpath`` makes (the errors differ, so it keeps the prefixed form). It is the same
    path, but it does not compare as inside the run folder: the first strategy-R chain that wrote its claim
    cards from three threads failed with "points outside run" (run 20261207-162355-dev-01-8e63, chain R5)."""
    text = str(path)
    if text.startswith("\\\\?\\UNC\\"):
        return Path("\\\\" + text[8:])
    if text.startswith("\\\\?\\"):
        return Path(text[4:])
    return path


# --------------------------------------------------------------------------- the store
@dataclass(frozen=True)
class ReuseCheck:
    """Answer of :meth:`RunStore.check_reuse`: may the stage's archived outputs be reused, and why."""

    reusable: bool
    reason: str


class RunStore:
    """Reads and writes one run folder. Create with :meth:`create`, reopen with :meth:`open`."""

    def __init__(self, root: Path) -> None:
        root = Path(root).resolve()
        if not RUN_ID_RE.fullmatch(root.name):
            raise ArchiveError(f"{root.name!r} is not a run id (expected YYYYMMDD-HHMMSS-<slug>-<4 hex>)")
        self.root = root
        self.run_id = root.name

    def __repr__(self) -> str:
        return f"RunStore({str(self.root)!r})"

    # ------------------------------------------------------------- create / open
    @classmethod
    def create(
        cls,
        brief: Brief,
        *,
        mode: RunMode = "quick",
        runs_dir: Path | None = None,
        now: datetime | None = None,
    ) -> RunStore:
        """Make a new run folder with ``manifest.json`` (status ``created``) and ``brief.json``."""
        created_at = now or utc_now()
        metadata_now = {
            "git_commit": git_commit(),
            "package_versions": package_versions(),
            "config_snapshot": config.snapshot(),
            "models": config.configured_models(),
        }
        base = Path(runs_dir) if runs_dir is not None else config.runs_dir()
        base.mkdir(parents=True, exist_ok=True)
        label = brief.task_id or brief.area
        for _ in range(100):
            root = base / new_run_id(label, now=created_at)
            try:
                root.mkdir()
            except FileExistsError:
                continue
            break
        else:  # pragma: no cover - 100 collisions of a random 16-bit suffix in one second
            raise ArchiveError(f"could not allocate a new run folder in {base}")
        store = cls(root)
        manifest = RunManifest(
            run_id=store.run_id,
            created_at=created_at,
            brief=brief,
            mode=mode,
            status="created",
            **metadata_now,
        )
        store.write_json(BRIEF_FILE, brief)
        store.write_json(MANIFEST_FILE, manifest)
        return store

    @classmethod
    def open(cls, run_id: str, *, runs_dir: Path | None = None) -> RunStore:
        """Reopen an existing run (e.g. in another process, to resume it); the manifest is validated."""
        if not RUN_ID_RE.fullmatch(run_id):
            raise ArchiveError(f"{run_id!r} is not a run id (expected YYYYMMDD-HHMMSS-<slug>-<4 hex>)")
        base = Path(runs_dir) if runs_dir is not None else config.runs_dir()
        root = base / run_id
        if not (root / MANIFEST_FILE).is_file():
            raise ArchiveError(f"run {run_id} not found (no {MANIFEST_FILE} in {root})")
        store = cls(root)
        manifest = store.read_manifest()
        if manifest.run_id != run_id:
            raise ArchiveError(f"{root / MANIFEST_FILE} belongs to run {manifest.run_id}, not {run_id}")
        return store

    # ------------------------------------------------------------- paths
    def path(self, *parts: str | Path) -> Path:
        """Absolute path of a file in this run; refuses paths that would leave the run folder."""
        target = _without_extended_prefix(self.root.joinpath(*parts).resolve())
        if not target.is_relative_to(self.root):
            raise ArchiveError(f"{'/'.join(str(part) for part in parts)!r} points outside run {self.run_id}")
        return target

    def relative(self, path: str | Path) -> str:
        """Path of a file in this run relative to the run folder, with forward slashes."""
        return self.path(path).relative_to(self.root).as_posix()

    def exists(self, *parts: str | Path) -> bool:
        return self.path(*parts).exists()

    def _is_write_once(self, path: Path) -> bool:
        return VERSIONS_DIR in PurePosixPath(self.relative(path)).parts[:-1]

    # ------------------------------------------------------------- files
    def _write(self, path: Path, payload: bytes, *, overwrite: bool) -> None:
        write_once = self._is_write_once(path)
        if overwrite and not write_once:
            atomic_write_bytes(path, payload)
            return
        with ARCHIVE_LOCK:
            if path.exists():
                why = " (files under versions/ are immutable; write a new version)" if write_once else ""
                raise ArtifactExistsError(f"{self.relative(path)} already exists in run {self.run_id}{why}")
            atomic_write_bytes(path, payload)

    def write_json(
        self,
        relpath: str | Path,
        data: Any,
        *,
        schema: Any = None,
        context: ContractContext | None = None,
        overwrite: bool = True,
    ) -> Path:
        """Validate (against ``schema``, or the model's own class) and atomically write JSON.

        Data that would not validate on read-back is refused before anything is written.
        """
        path = self.path(relpath)
        plain = to_plain(data)
        if schema is None and isinstance(data, BaseModel):
            schema = type(data)
        if schema is not None:
            try:
                _adapter(schema).validate_python(plain, context=context)
            except ValidationError as exc:
                what = _schema_name(schema)
                raise ArchiveError(
                    f"refusing to write {self.relative(path)}: it does not match {what}:\n{exc}"
                ) from exc
        payload = (json.dumps(plain, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
        self._write(path, payload, overwrite=overwrite)
        return path

    def read_json(
        self, relpath: str | Path, schema: Any = None, *, context: ContractContext | None = None
    ) -> Any:
        """Read JSON; with ``schema`` the content is validated and returned as model objects."""
        path = self.path(relpath)
        text = path.read_bytes().decode("utf-8-sig")
        if schema is None:
            return json.loads(text)
        try:
            return _adapter(schema).validate_json(text, context=context)
        except ValidationError as exc:
            raise ArchiveError(
                f"{self.relative(path)} in run {self.run_id} does not match {_schema_name(schema)}:\n{exc}"
            ) from exc

    def write_text(self, relpath: str | Path, text: str, *, overwrite: bool = True) -> Path:
        """Atomically write UTF-8 text (e.g. Markdown) exactly as given."""
        path = self.path(relpath)
        self._write(path, text.encode("utf-8"), overwrite=overwrite)
        return path

    def read_text(self, relpath: str | Path) -> str:
        return self.path(relpath).read_bytes().decode("utf-8-sig")

    def append_jsonl(self, relpath: str | Path, record: Any) -> None:
        append_jsonl(self.path(relpath), record)

    def read_jsonl(self, relpath: str | Path, schema: Any = None, *, missing_ok: bool = False) -> list[Any]:
        return read_jsonl(self.path(relpath), schema, missing_ok=missing_ok)

    # ------------------------------------------------------------- events
    def log_event(
        self,
        node: str,
        event_type: EventType,
        message: str,
        data: dict[str, Any] | None = None,
    ) -> Event:
        """Append one event to ``events.jsonl`` and return it."""
        event = Event(
            ts=utc_now(), run_id=self.run_id, node=node, type=event_type, message=message, data=data or {}
        )
        self.append_jsonl(EVENTS_FILE, event)
        return event

    def read_events(self) -> list[Event]:
        return self.read_jsonl(EVENTS_FILE, Event, missing_ok=True)

    # ------------------------------------------------------------- versions
    def write_version(self, version: DraftVersion, *, folder: str = VERSIONS_DIR) -> tuple[Path, Path]:
        """Write ``<folder>/<version_id>.json`` and ``.md`` exactly once.

        ``folder`` must end in ``versions`` (``versions`` for v0; e.g. ``chains/O/versions``
        for a separate revision chain) so the write-once rule applies. Raises :class:`ArtifactExistsError`
        if the version was written before.
        """
        if PurePosixPath(folder).name != VERSIONS_DIR:
            raise ValueError(
                f"version folder {folder!r} must end in '{VERSIONS_DIR}' so that it is write-once"
            )
        json_path = self.path(folder, f"{version.version_id}.json")
        markdown_path = self.path(folder, f"{version.version_id}.md")
        with ARCHIVE_LOCK:
            for path in (json_path, markdown_path):
                if path.exists():
                    raise ArtifactExistsError(
                        f"{self.relative(path)} already exists in run {self.run_id}; versions are immutable"
                    )
            self.write_json(json_path, version, overwrite=False)
            self.write_text(markdown_path, version.markdown, overwrite=False)
        return json_path, markdown_path

    def read_version(self, version_id: str, *, folder: str = VERSIONS_DIR) -> DraftVersion:
        return self.read_json(self.path(folder, f"{version_id}.json"), DraftVersion)

    # ------------------------------------------------------------- manifest and stages
    def read_manifest(self) -> RunManifest:
        with ARCHIVE_LOCK:
            return self.read_json(MANIFEST_FILE, RunManifest)

    def update_manifest(self, **changes: Any) -> RunManifest:
        """Change manifest fields (read, validate, atomic write, all under the lock); returns the result."""
        if "run_id" in changes:
            raise ValueError("the run id of a manifest cannot change")
        with ARCHIVE_LOCK:
            current = self.read_manifest()
            updated = RunManifest.model_validate({**current.model_dump(), **changes})
            self.write_json(MANIFEST_FILE, updated)
            return updated

    def _set_stage(self, stage: str, record: StageRecord) -> None:
        with ARCHIVE_LOCK:
            stages = dict(self.read_manifest().stage_status)
            stages[stage] = record
            self.update_manifest(stage_status=stages)

    def stage_started(self, stage: str, *, input_hash: str) -> StageRecord:
        """Mark a stage as running with the hash of its inputs."""
        record = StageRecord(status="running", input_hash=input_hash, started_at=utc_now())
        self._set_stage(stage, record)
        return record

    def stage_done(self, stage: str, *, input_hash: str, outputs: Iterable[str | Path]) -> StageRecord:
        """Mark a stage as done and fingerprint the files it wrote (at least one is required)."""
        fingerprints: dict[str, str] = {}
        for output in outputs:
            path = self.path(output)
            if not path.is_file():
                raise ArchiveError(f"stage {stage}: output {self.relative(path)} does not exist")
            fingerprints[self.relative(path)] = file_sha256(path)
        if not fingerprints:
            raise ArchiveError(f"stage {stage}: a finished stage must name the files it wrote")
        with ARCHIVE_LOCK:
            previous = self.read_manifest().stage_status.get(stage)
            started_at = previous.started_at if previous and previous.input_hash == input_hash else None
            record = StageRecord(
                status="done",
                input_hash=input_hash,
                outputs=fingerprints,
                started_at=started_at,
                finished_at=utc_now(),
            )
            self._set_stage(stage, record)
        return record

    def stage_failed(self, stage: str, *, error: str, input_hash: str | None = None) -> StageRecord:
        """Mark a stage as failed with a short description of the error, and record the failure: an
        evidence file ``failures/<stage>_<UTC time>.json`` in the run folder and one severity-3 line in
        ``eval/failures.jsonl`` (step 09C, A2: until then a stage that raised left no trace in that log)."""
        with ARCHIVE_LOCK:
            previous = self.read_manifest().stage_status.get(stage)
            record = StageRecord(
                status="failed",
                input_hash=input_hash or (previous.input_hash if previous else None),
                started_at=previous.started_at if previous else None,
                finished_at=utc_now(),
                error=error,
            )
            self._set_stage(stage, record)
        try:
            self._record_stage_failure(stage, record)
        except Exception as exc:  # the stage's own error is about to be re-raised by the caller: do not
            # replace it with a bookkeeping error, but do not hide the bookkeeping error either.
            self.log_event(
                stage,
                "error",
                f"The failure of stage {stage} could not be recorded in the failure log: "
                f"{type(exc).__name__}: {exc}"[:2000],
            )
        return record

    def _record_stage_failure(self, stage: str, record: StageRecord) -> None:
        """Write the evidence file of a failed stage and append the case to ``eval/failures.jsonl``.

        The evidence holds what the run folder knows at that moment: the error, the stage's input hash and
        times, the stage's model calls since it started (their ``cache_key`` names the cached reply, which is
        the only place a rejected reply is kept) and its last events. The same failure of the same task (a
        resumed or replayed run failing the same way) is one case, not a new line (D-041)."""
        failed_at = record.finished_at or utc_now()
        manifest = self.read_manifest()

        def since_start(call: dict[str, Any]) -> bool:
            if record.started_at is None:
                return True
            try:
                return datetime.fromisoformat(str(call.get("ts"))) >= record.started_at
            except (TypeError, ValueError):
                return True  # a call without a readable time is kept: evidence errs on the side of more

        calls = [
            call
            for call in self.read_jsonl(CALLS_FILE, missing_ok=True)
            if call.get("node") == stage and since_start(call)
        ]
        events = [
            event for event in self.read_jsonl(EVENTS_FILE, missing_ok=True) if event.get("node") == stage
        ]
        evidence = self.path(
            STAGE_FAILURES_DIR, f"{stage.replace('/', '_')}_{failed_at.astimezone(UTC):%Y%m%dT%H%M%S%fZ}.json"
        )
        self.write_json(
            evidence,
            {
                "run_id": self.run_id,
                "task_id": manifest.brief.task_id,
                "mode": manifest.mode,
                "stage": stage,
                "error": record.error,
                "input_hash": record.input_hash,
                "started_at": record.started_at,
                "failed_at": failed_at,
                "model_calls": [
                    {
                        key: call.get(key)
                        for key in ("ts", "role", "model", "prompt_id", "cache_key", "cache_hit", "status")
                    }
                    for call in calls
                ],
                "last_events": [
                    {key: event.get(key) for key in ("ts", "type", "message")} for event in events[-20:]
                ],
                "note": (
                    "Replies of the model calls are in the model cache under their cache_key (cache/llm/); a "
                    "failed stage writes no output files of its own."
                ),
            },
            overwrite=False,
        )
        append_failure_once(
            stage=stage,
            type=stage_failure_type(record.error or ""),
            severity=STAGE_FAILURE_SEVERITY,
            run_id=self.run_id,
            task_id=manifest.brief.task_id,
            detected_by="runtime",
            evidence_path=f"runs/{self.run_id}/{self.relative(evidence)}",
            summary=f"Stage {stage} failed and the run stopped there: {record.error}"[:1500],
        )

    def check_reuse(self, stage: str, *, input_hash: str) -> ReuseCheck:
        """May the archived outputs of ``stage`` be reused instead of running it again?

        Yes only if the stage is ``done`` with the same input hash and every output file is still there
        with the same content. Works across processes: everything is read from disk.
        """
        record = self.read_manifest().stage_status.get(stage)
        if record is None:
            return ReuseCheck(False, f"stage {stage} has not run yet")
        if record.status != "done":
            return ReuseCheck(False, f"stage {stage} is {record.status}, not done")
        if record.input_hash != input_hash:
            return ReuseCheck(False, f"the inputs of stage {stage} changed since it ran")
        for relpath, expected in record.outputs.items():
            path = self.path(relpath)
            if not path.is_file():
                return ReuseCheck(False, f"output {relpath} of stage {stage} is missing")
            if file_sha256(path) != expected:
                return ReuseCheck(
                    False, f"output {relpath} of stage {stage} changed after the stage finished"
                )
        return ReuseCheck(
            True, f"stage {stage} already ran with the same inputs and its outputs are unchanged"
        )
