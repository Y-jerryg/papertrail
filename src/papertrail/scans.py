"""GPTZero scan units of a run (SPEC §10; build step 10): plan, export, manual import, API scans, the
invalidation rule and the before/after report. The detector itself (the plain-text rule, manual values, the
API) is :mod:`papertrail.tools.detector`.

**Units.** Every version has 7 scan units: ``full`` and the six sections. A unit's id is
``<run_id>/<version_id>/<scope>`` (``ScoreRecord.unit_id``; version ids are chain-prefixed, so they are unique
in a run, D-061). Its files are named ``<version_id>__<scope>`` (one path component, safe on Windows; the run
is the folder): ``runs/<id>/scans/units/v0__full.txt``, ``scores/gptzero/O-v2__abstract.json``,
``eval/gptzero/<run_id>/v0__full.png``. Commands accept a unit as ``<run_id>/<version>/<scope>``,
``<version>/<scope>`` or ``<version>__<scope>``.

**Versions.** ``v0`` is the frozen first draft; ``<chain>-v<k>`` is round k of a revision chain
(``chains/<chain>/versions/``). ``final`` is resolved, and the resolution is always printed:

1. ``--chain <name>`` given: the final version of that chain (its loop report's ``final_version_id``);
2. otherwise ``report.json`` (written by finalize, build step 11) when it exists: its ``final_version_id``
   (a file that does not name one is an error, not a reason to guess);
3. otherwise the chain of the configured strategy (``PAPERTRAIL_STYLE_STRATEGY``, default O);
4. otherwise the only chain of the run, when there is exactly one;
5. otherwise an error that asks for ``--chain <name>`` or an explicit version id.

When two requested names are the same version (``final`` is ``v0`` after a chain that accepted nothing), the
version is scanned once.

**Identical texts.** Units whose text is identical (same hash) to an earlier unit of the selection need no
separate scan: a revision that left a section untouched gives the same text in v0 and in the final version. A
score belongs to a text, so such a unit shows the score of the identical text and says so ("same text as
v0/abstract"); the plan counts the words that really need scanning.

**Invalidation.** A score counts only while its ``text_sha256`` equals the hash of the unit's current text
(recomputed from the archived version with the current rule). Otherwise the unit shows "rescan needed" and the
old record is ignored (kept on disk). The import also refuses a unit whose text file no longer matches the
hash recorded when it was exported ("text changed, export again").

**Mock scores** (``detector="mock"``) are made only by the tests; every read of the scores goes through
``schemas.reportable_scores`` and raises on them.

Files (run-relative unless noted): ``scans/plan.json`` (the last plan: versions and how they were resolved,
units, totals); ``scans/units/<file>.txt`` (the text to paste); ``scans/exported.json`` (every exported unit
with the hash of its text at export time); ``scans/todo.md`` and ``scans/todo.csv`` (to-do list of every
exported unit; the CSV can be filled in and imported, values typed into it survive a new export);
``scores/gptzero/<file>.json`` (``ScoreRecord``); ``scores/gptzero/raw/<file>-<UTC time>.json`` (raw API
answers, never overwritten); ``scores/gptzero/replaced/`` (records replaced by a later import, kept);
``scans/report.md`` (the last report); and, in the project folder, ``eval/gptzero/<run_id>/<file>.png``
(screenshots of manual scans, the evidence for Evaluation.pdf).
"""

from __future__ import annotations

import csv
import hashlib
import io
import math
import os
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import Field, field_validator, model_validator

from papertrail import config
from papertrail import text as textutils
from papertrail.nodes import run_data
from papertrail.nodes.style_loop import (
    ReviseError,
    chain_final_version,
    chain_versions_folder,
    list_chains,
    read_chain_version,
    read_loop_report,
)
from papertrail.schemas import (
    SAFE_ID_RE,
    ArchiveModel,
    DraftVersion,
    NonNegativeInt,
    OptionalText,
    RunId,
    SafeId,
    ScoreRecord,
    Sha256,
    Text,
    UtcDatetime,
    reportable_scores,
    utc_now,
)
from papertrail.store import ArchiveError, RunStore, atomic_write_bytes
from papertrail.tools import detector
from papertrail.tools.detector import SCAN_TEXT_RULE, SCOPES

FINAL = "final"
DEFAULT_VERSIONS = ("v0", FINAL)
TIERS = ("full", "lite")  # lite: only the full unit of each version (SPEC §10, eval/PROTOCOL.md §5)
Tier = Literal["full", "lite"]
UnitState = Literal["scanned", "pending", "rescan_needed"]

FINALIZE_REPORT_FILE = "report.json"  # written by finalize (build step 11)
SCANS_DIR = "scans"
PLAN_FILE = f"{SCANS_DIR}/plan.json"
UNITS_DIR = f"{SCANS_DIR}/units"
EXPORT_INDEX_FILE = f"{SCANS_DIR}/exported.json"
TODO_MD_FILE = f"{SCANS_DIR}/todo.md"
TODO_CSV_FILE = f"{SCANS_DIR}/todo.csv"
REPORT_MD_FILE = f"{SCANS_DIR}/report.md"
SCORES_DIR = "scores/gptzero"
RAW_DIR = f"{SCORES_DIR}/raw"
REPLACED_DIR = f"{SCORES_DIR}/replaced"
STEM_SEPARATOR = "__"
SCREENSHOT_SUFFIXES = (".png", ".jpg", ".jpeg")
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_JPEG_SIGNATURE = b"\xff\xd8\xff"
_CHAIN_VERSION_RE = re.compile(r"(?P<chain>.+)-v(?P<round>[1-9]\d*)")

# Columns of scans/todo.csv: the first ones are written by the export, the last ones are filled in by hand.
CSV_FIXED_FIELDS = ("unit", "words", "text_sha256", "text_file", "screenshot", "same_text_as", "status")
CSV_ENTRY_FIELDS = ("ai", "human", "mixed", "predicted_class", "scanned_on")
CSV_OPTIONAL_FIELDS = ("detector_version",)
CSV_FIELDS = (*CSV_FIXED_FIELDS, *CSV_ENTRY_FIELDS, *CSV_OPTIONAL_FIELDS)


class ScanError(RuntimeError):
    """A scan command cannot do what was asked (the message says why and what to do)."""


class ScanInputError(ScanError):
    """Unusable input: an unknown version or unit, invalid values, a missing screenshot, an existing score."""


class TextChangedError(ScanInputError):
    """The text to score is not the text that was exported: export again and scan the new text."""


# =========================================================================== names and paths
def unit_id_for(run_id: str, version_id: str, scope: str) -> str:
    """``<run_id>/<version_id>/<scope>`` (``ScoreRecord.unit_id``)."""
    return f"{run_id}/{version_id}/{scope}"


def unit_stem(version_id: str, scope: str) -> str:
    """File name of a unit without extension: ``<version_id>__<scope>``."""
    return f"{version_id}{STEM_SEPARATOR}{scope}"


def text_file_for(version_id: str, scope: str) -> str:
    return f"{UNITS_DIR}/{unit_stem(version_id, scope)}.txt"


def score_file_for(version_id: str, scope: str) -> str:
    return f"{SCORES_DIR}/{unit_stem(version_id, scope)}.json"


def screenshot_folder(run_id: str) -> Path:
    """``eval/gptzero/<run_id>/`` in the project folder (tracked by Git: the evidence of manual scans)."""
    return config.gptzero_evidence_dir() / run_id


def screenshot_path(run_id: str, version_id: str, scope: str, suffix: str = ".png") -> Path:
    """Where the screenshot of a manual scan must be saved (eval/PROTOCOL.md §5.5: named after the unit)."""
    return screenshot_folder(run_id) / f"{unit_stem(version_id, scope)}{suffix}"


def project_relative(path: Path) -> str:
    """``path`` relative to the project folder with forward slashes (absolute when it lies outside)."""
    resolved = Path(path).resolve()
    root = config.project_root().resolve()
    return resolved.relative_to(root).as_posix() if resolved.is_relative_to(root) else str(resolved)


def _check_scope(scope: str) -> str:
    if scope not in SCOPES:
        raise ScanInputError(f"unknown unit scope {scope!r}; expected one of {', '.join(SCOPES)}")
    return scope


def parse_unit_ref(run_id: str, ref: str) -> tuple[str, str]:
    """``(version_id, scope)`` of a unit given as ``<run_id>/<version>/<scope>``, ``<version>/<scope>`` or
    the file name ``<version>__<scope>`` (an extension such as .txt is ignored)."""
    cleaned = (ref or "").strip()
    forms = "<run_id>/<version>/<scope>, <version>/<scope> or <version>__<scope>, e.g. v0/full"
    parts = cleaned.split("/")
    if len(parts) == 3:
        if parts[0] != run_id:
            raise ScanInputError(f"unit {ref!r} belongs to run {parts[0]}, not to run {run_id}")
        version_id, scope = parts[1], parts[2]
    elif len(parts) == 2:
        version_id, scope = parts
    elif len(parts) == 1 and STEM_SEPARATOR in cleaned:
        stem = cleaned
        for suffix in (".txt", ".json", *SCREENSHOT_SUFFIXES):
            if stem.lower().endswith(suffix):
                stem = stem[: -len(suffix)]
                break
        version_id, _, scope = stem.rpartition(STEM_SEPARATOR)
    else:
        raise ScanInputError(f"unit {ref!r} is not a unit; give it as {forms}")
    if not SAFE_ID_RE.fullmatch(version_id):
        raise ScanInputError(f"unit {ref!r}: {version_id!r} is not a version id; give the unit as {forms}")
    return version_id, _check_scope(scope)


# =========================================================================== archive models of this step
class PlannedVersion(ArchiveModel):
    """One requested version of a scan plan and how it was found."""

    requested: Text  # as asked: "v0", "final", "O-v1"
    version_id: SafeId
    chain: SafeId | None = None  # None for v0
    accepted: bool
    resolution: Text  # one sentence: how the name was resolved
    same_as: OptionalText = None  # an earlier requested name that is the same version (scanned once)


class PlannedUnit(ArchiveModel):
    unit_id: Text
    version_id: SafeId
    scope: Text
    words: NonNegativeInt
    text_sha256: Sha256
    text_file: Text  # relative to the run folder
    screenshot: Text  # relative to the project folder
    same_text_as: OptionalText = None  # an earlier unit of the plan with the identical text

    @field_validator("scope")
    @classmethod
    def _known_scope(cls, value: str) -> str:
        if value not in SCOPES:
            raise ValueError(f"unknown scope {value!r}")
        return value


class ScanPlan(ArchiveModel):
    """``scans/plan.json``: the last ``scan plan`` / ``scan export``."""

    run_id: RunId
    created_at: UtcDatetime
    tier: Tier
    requested: list[Text]
    chain: SafeId | None = None
    text_rule: Text
    versions: list[PlannedVersion]
    units: list[PlannedUnit]
    units_total: NonNegativeInt
    words_total: NonNegativeInt
    units_to_scan: NonNegativeInt
    words_to_scan: NonNegativeInt


class ExportedUnit(ArchiveModel):
    """One exported unit; ``text_sha256`` is the hash of its text file when it was written."""

    unit_id: Text
    version_id: SafeId
    scope: Text
    words: NonNegativeInt
    text_sha256: Sha256
    text_file: Text
    screenshot: Text
    text_rule: Text
    exported_at: UtcDatetime  # first export of exactly this text


class ExportIndex(ArchiveModel):
    """``scans/exported.json``: every unit ever exported in this run, by unit id."""

    run_id: RunId
    units: dict[str, ExportedUnit] = Field(default_factory=dict)
    updated_at: UtcDatetime

    @model_validator(mode="after")
    def _keys_are_unit_ids(self) -> Self:
        wrong = [key for key, unit in self.units.items() if key != unit.unit_id]
        if wrong:
            raise ValueError(f"index keys must be the unit ids: {wrong}")
        return self


# =========================================================================== versions
def chain_of(version_id: str) -> str | None:
    """The chain a version id belongs to (``<chain>-v<k>``, D-061); None for v0 or another name."""
    if version_id == run_data.V0_ID:
        return None
    match = _CHAIN_VERSION_RE.fullmatch(version_id)
    return match["chain"] if match else None


def _round_of(version_id: str) -> int:
    match = _CHAIN_VERSION_RE.fullmatch(version_id)
    return int(match["round"]) if match else 0


def available_versions(store: RunStore) -> list[str]:
    """v0 and every archived version of every chain of the run."""
    names = [run_data.V0_ID] if run_data.v0_exists(store) else []
    for chain in list_chains(store):
        folder = store.path(chain_versions_folder(chain))
        if folder.is_dir():
            names.extend(sorted((path.stem for path in folder.glob("*.json")), key=_round_of))
    return names


def read_version(store: RunStore, version_id: str) -> tuple[DraftVersion, str | None]:
    """An archived version and its chain (None for v0); the text hash is checked on reading."""
    if version_id == run_data.V0_ID:
        if not run_data.v0_exists(store):
            raise ScanInputError(
                f"run {store.run_id} has no frozen v0 yet: run "
                f"`papertrail draft --run-id {store.run_id}` first"
            )
        return run_data.read_v0(store), None
    chain = chain_of(version_id) if SAFE_ID_RE.fullmatch(version_id) else None
    if chain is None or not store.exists(chain_versions_folder(chain), f"{version_id}.json"):
        known = ", ".join(available_versions(store)) or "none"
        raise ScanInputError(
            f"run {store.run_id} has no version {version_id!r} (versions: {known}; or 'final')"
        )
    return read_chain_version(store, chain, version_id), chain


@dataclass(frozen=True)
class ResolvedVersion:
    """A requested version name and the archived version it stands for."""

    requested: str
    version: DraftVersion
    chain: str | None
    resolution: str
    same_as: str | None = None  # an earlier requested name that is the same version

    @property
    def version_id(self) -> str:
        return self.version.version_id


def _chain_final(store: RunStore, chain: str) -> tuple[DraftVersion, str]:
    if not SAFE_ID_RE.fullmatch(chain):
        raise ScanInputError(f"--chain {chain!r} is not a chain name")
    try:
        version = chain_final_version(store, chain)
        report = read_loop_report(store, chain)
    except FileNotFoundError as exc:
        chains = ", ".join(list_chains(store)) or "none"
        raise ScanInputError(f"{exc} (chains of this run: {chains})") from None
    except (ReviseError, ArchiveError) as exc:
        raise ScanInputError(f"cannot take the final version of chain {chain}: {exc}") from None
    detail = (
        f"its loop report names {report.final_version_id} as the final version (strategy {report.strategy}, "
        f"stop reason {report.stop_reason})"
    )
    return version, detail


def _final_from_report(store: RunStore) -> ResolvedVersion:
    try:
        data = store.read_json(FINALIZE_REPORT_FILE)
    except (ValueError, OSError) as exc:
        raise ScanInputError(f"{FINALIZE_REPORT_FILE} of run {store.run_id} cannot be read ({exc})") from None
    final_id = data.get("final_version_id") if isinstance(data, dict) else None
    if not isinstance(final_id, str) or not SAFE_ID_RE.fullmatch(final_id):
        raise ScanInputError(
            f"{FINALIZE_REPORT_FILE} of run {store.run_id} exists but does not name the final version (no "
            "field 'final_version_id' with a version id such as O-v2); pass an explicit version id or "
            "--chain <name>"
        )
    version, chain = read_version(store, final_id)
    named_chain = data.get("chain")
    if isinstance(named_chain, str) and chain is not None and named_chain != chain:
        raise ScanInputError(
            f"{FINALIZE_REPORT_FILE} names version {final_id} of chain {named_chain!r}, but {final_id} "
            f"belongs to chain {chain}"
        )
    if not version.accepted:
        raise ScanInputError(f"{FINALIZE_REPORT_FILE} names {final_id}, which is not an accepted version")
    return ResolvedVersion(
        FINAL,
        version,
        chain,
        f"{FINALIZE_REPORT_FILE} (written by finalize) names {final_id} as the final version",
    )


def resolve_final(store: RunStore, *, chain: str | None = None) -> ResolvedVersion:
    """What ``final`` stands for (see the module docstring for the order of the rules)."""
    if chain is not None:
        version, detail = _chain_final(store, chain)
        return ResolvedVersion(FINAL, version, chain, f"--chain {chain}: {detail}")
    if store.exists(FINALIZE_REPORT_FILE):
        return _final_from_report(store)
    try:
        strategy = config.style_strategy()
    except ValueError as exc:
        raise ScanInputError(str(exc)) from None
    setting = (
        f"{config.STYLE_STRATEGY_VAR}={strategy}"
        if os.environ.get(config.STYLE_STRATEGY_VAR, "").strip()
        else f"{config.STYLE_STRATEGY_VAR} not set, default {strategy}"
    )
    chains = list_chains(store)
    if strategy in chains:
        version, detail = _chain_final(store, strategy)
        why = f"no {FINALIZE_REPORT_FILE} yet (finalize has not run); {setting} -> chain {strategy}; {detail}"
        return ResolvedVersion(FINAL, version, strategy, why)
    if len(chains) == 1:
        only = chains[0]
        version, detail = _chain_final(store, only)
        why = (
            f"no {FINALIZE_REPORT_FILE} yet; no chain {strategy} ({setting}); the only chain is "
            f"{only}; {detail}"
        )
        return ResolvedVersion(FINAL, version, only, why)
    if not chains:
        raise ScanInputError(
            f"run {store.run_id} has no revision chain yet, so there is no final version: run "
            f"`papertrail revise --run-id {store.run_id} --strategy O` first, or scan v0 alone with "
            "--versions v0"
        )
    raise ScanInputError(
        f"cannot tell which version is final: run {store.run_id} has no {FINALIZE_REPORT_FILE}, no chain "
        f"{strategy} ({setting}) and several chains ({', '.join(chains)}). Pass --chain <name> or an "
        "explicit version id (--versions v0,<chain>-v<k>)"
    )


def parse_versions(value: str | Sequence[str]) -> list[str]:
    """Requested version names from ``--versions`` (comma-separated); duplicates are dropped."""
    items = value.split(",") if isinstance(value, str) else list(value)
    names = list(dict.fromkeys(item.strip() for item in items if item and item.strip()))
    if not names:
        raise ScanInputError("no version given; e.g. --versions v0,final")
    bad = [name for name in names if name != FINAL and not SAFE_ID_RE.fullmatch(name)]
    if bad:
        raise ScanInputError(f"{', '.join(bad)} is not a version id (v0, O-v2, ... or final)")
    return names


def resolve_versions(
    store: RunStore, requested: str | Sequence[str] = DEFAULT_VERSIONS, *, chain: str | None = None
) -> list[ResolvedVersion]:
    """Resolve every requested name; a name that is the same version as an earlier one is marked
    ``same_as`` (and is not scanned twice)."""
    resolved: list[ResolvedVersion] = []
    first: dict[str, str] = {}
    for name in parse_versions(requested):
        if name == FINAL:
            item = resolve_final(store, chain=chain)
        else:
            version, version_chain = read_version(store, name)
            if version_chain is None:
                how = "the frozen first draft (versions/v0.json)"
            else:
                state = "accepted" if version.accepted else "NOT accepted (archived for the record)"
                how = f"round {version.round} of chain {version_chain}, {state}"
            item = ResolvedVersion(name, version, version_chain, how)
        if item.version_id in first:
            item = ResolvedVersion(
                item.requested, item.version, item.chain, item.resolution, first[item.version_id]
            )
        else:
            first[item.version_id] = name
        resolved.append(item)
    return resolved


# =========================================================================== units
@dataclass(frozen=True)
class ScanUnit:
    """One scan unit with its current text (rule ``scan_text@v1``), word count and hash."""

    run_id: str
    version_id: str
    scope: str
    text: str
    words: int
    text_sha256: str

    @property
    def unit_id(self) -> str:
        return unit_id_for(self.run_id, self.version_id, self.scope)

    @property
    def label(self) -> str:
        """``<version>/<scope>``, the short form used in tables and accepted by the commands."""
        return f"{self.version_id}/{self.scope}"

    @property
    def stem(self) -> str:
        return unit_stem(self.version_id, self.scope)

    @property
    def text_file(self) -> str:
        return text_file_for(self.version_id, self.scope)

    @property
    def score_file(self) -> str:
        return score_file_for(self.version_id, self.scope)

    @property
    def screenshot(self) -> Path:
        return screenshot_path(self.run_id, self.version_id, self.scope)


def _check_tier(tier: str) -> Tier:
    if tier not in TIERS:
        raise ScanInputError(f"unknown tier {tier!r}; expected one of {', '.join(TIERS)}")
    return tier  # type: ignore[return-value]


def units_of(store: RunStore, version: DraftVersion, *, tier: str = "full") -> list[ScanUnit]:
    """The units of a version (all 7, or with tier lite only ``full``)."""
    scopes = ("full",) if _check_tier(tier) == "lite" else SCOPES
    try:
        texts = detector.version_scan_texts(version)
    except detector.ScanTextError as exc:
        raise ScanInputError(f"version {version.version_id} cannot be scanned: {exc}") from None
    return [
        ScanUnit(
            run_id=store.run_id,
            version_id=version.version_id,
            scope=scope,
            text=texts[scope],
            words=textutils.word_count(texts[scope]),
            text_sha256=textutils.text_sha256(texts[scope]),
        )
        for scope in scopes
    ]


def current_unit(store: RunStore, version_id: str, scope: str) -> ScanUnit:
    """The unit as it is now: its text recomputed from the archived version."""
    version, _ = read_version(store, version_id)
    return next(unit for unit in units_of(store, version) if unit.scope == _check_scope(scope))


def same_text_map(units: Sequence[ScanUnit]) -> dict[str, str]:
    """unit id -> the id of the first earlier unit in ``units`` with exactly the same text."""
    first: dict[str, str] = {}
    same: dict[str, str] = {}
    for unit in units:
        if unit.text_sha256 in first:
            same[unit.unit_id] = first[unit.text_sha256]
        else:
            first[unit.text_sha256] = unit.unit_id
    return same


@dataclass(frozen=True)
class Selection:
    """Requested versions, their units and which units repeat an earlier unit's text."""

    requested: tuple[str, ...]
    chain: str | None
    tier: Tier
    versions: tuple[ResolvedVersion, ...]
    units: tuple[ScanUnit, ...]
    same_text: Mapping[str, str]

    @property
    def words_total(self) -> int:
        return sum(unit.words for unit in self.units)

    @property
    def units_to_scan(self) -> list[ScanUnit]:
        return [unit for unit in self.units if unit.unit_id not in self.same_text]

    @property
    def words_to_scan(self) -> int:
        return sum(unit.words for unit in self.units_to_scan)


def select_units(
    store: RunStore,
    requested: str | Sequence[str] = DEFAULT_VERSIONS,
    *,
    tier: str = "full",
    chain: str | None = None,
) -> Selection:
    """Resolve the requested versions and build their units (a version requested twice is built once)."""
    checked_tier = _check_tier(tier)
    versions = resolve_versions(store, requested, chain=chain)
    units: list[ScanUnit] = []
    for item in versions:
        if item.same_as is None:
            units.extend(units_of(store, item.version, tier=checked_tier))
    return Selection(
        requested=tuple(parse_versions(requested)),
        chain=chain,
        tier=checked_tier,
        versions=tuple(versions),
        units=tuple(units),
        same_text=same_text_map(units),
    )


def plan_of(store: RunStore, selection: Selection, *, now: datetime | None = None) -> ScanPlan:
    """The ``scans/plan.json`` record of a selection."""
    label = {unit.unit_id: unit.label for unit in selection.units}
    return ScanPlan(
        run_id=store.run_id,
        created_at=now or utc_now(),
        tier=selection.tier,
        requested=list(selection.requested),
        chain=selection.chain,
        text_rule=SCAN_TEXT_RULE,
        versions=[
            PlannedVersion(
                requested=item.requested,
                version_id=item.version_id,
                chain=item.chain,
                accepted=item.version.accepted,
                resolution=item.resolution,
                same_as=item.same_as,
            )
            for item in selection.versions
        ],
        units=[
            PlannedUnit(
                unit_id=unit.unit_id,
                version_id=unit.version_id,
                scope=unit.scope,
                words=unit.words,
                text_sha256=unit.text_sha256,
                text_file=unit.text_file,
                screenshot=project_relative(unit.screenshot),
                same_text_as=label.get(selection.same_text.get(unit.unit_id, ""), None),
            )
            for unit in selection.units
        ],
        units_total=len(selection.units),
        words_total=selection.words_total,
        units_to_scan=len(selection.units_to_scan),
        words_to_scan=selection.words_to_scan,
    )


def write_plan(store: RunStore, selection: Selection, *, now: datetime | None = None) -> Path:
    return store.write_json(PLAN_FILE, plan_of(store, selection, now=now))


# =========================================================================== scores and their state
def _record_stem(store: RunStore, record: ScoreRecord) -> str:
    version_id, scope = parse_unit_ref(store.run_id, record.unit_id)
    return unit_stem(version_id, scope)


def read_score_file(store: RunStore, relpath: str) -> ScoreRecord:
    """One score file, checked: it is a GPTZero score of this run, filed under its own unit, not a mock."""
    record = store.read_json(relpath, ScoreRecord)
    reportable_scores([record])  # raises on a mock score: they never reach a report, table or chart
    if record.detector != detector.DETECTOR:
        raise ArchiveError(
            f"{relpath} in run {store.run_id} holds a {record.detector} score, not a GPTZero score"
        )
    try:
        stem = _record_stem(store, record)
    except ScanInputError as exc:
        raise ArchiveError(f"{relpath} in run {store.run_id}: {exc}") from None
    if Path(relpath).stem != stem:
        raise ArchiveError(f"{relpath} in run {store.run_id} holds the score of {record.unit_id}")
    return record


def load_scores(store: RunStore) -> dict[str, ScoreRecord]:
    """Every GPTZero score of the run (``scores/gptzero/*.json``) by unit id, whatever its text; mock scores
    raise ``ContractViolation``."""
    folder = store.path(SCORES_DIR)
    if not folder.is_dir():
        return {}
    records: dict[str, ScoreRecord] = {}
    for path in sorted(folder.glob("*.json")):
        record = read_score_file(store, store.relative(path))
        records[record.unit_id] = record
    return records


@dataclass(frozen=True)
class UnitStatus:
    """What is known about one unit's GPTZero score.

    ``scanned``: ``record`` is a valid score of the unit's current text, either its own or (``via``) the
    score of another unit with exactly the same text. ``rescan_needed``: the unit's own record (``stale``)
    belongs to an older text and counts as missing. ``pending``: never scanned.
    """

    unit: ScanUnit
    state: UnitState
    record: ScoreRecord | None = None
    via: str | None = None
    stale: ScoreRecord | None = None


def unit_statuses(store: RunStore, units: Iterable[ScanUnit]) -> list[UnitStatus]:
    """The state of each unit (the invalidation rule: a score counts only for the text it was made for)."""
    records = load_scores(store)
    by_text: dict[str, ScoreRecord] = {}
    for record in sorted(records.values(), key=lambda item: (item.scanned_at, item.unit_id)):
        by_text.setdefault(record.text_sha256, record)
    statuses: list[UnitStatus] = []
    for unit in units:
        own = records.get(unit.unit_id)
        if own is not None and own.text_sha256 == unit.text_sha256:
            statuses.append(UnitStatus(unit, "scanned", record=own))
            continue
        stale = own  # a record of this unit for another text, or None
        shared = by_text.get(unit.text_sha256)
        if shared is not None:
            statuses.append(UnitStatus(unit, "scanned", record=shared, via=shared.unit_id, stale=stale))
        elif stale is not None:
            statuses.append(UnitStatus(unit, "rescan_needed", stale=stale))
        else:
            statuses.append(UnitStatus(unit, "pending"))
    return statuses


def pending_units(
    store: RunStore,
    requested: str | Sequence[str] = DEFAULT_VERSIONS,
    *,
    tier: str = "full",
    chain: str | None = None,
) -> list[UnitStatus]:
    """Units of the requested versions that still need a scan (pending or rescan needed), skipping units whose
    identical text is listed earlier (for the UI's to-do list, step 12)."""
    selection = select_units(store, requested, tier=tier, chain=chain)
    return [status for status in unit_statuses(store, selection.units_to_scan) if status.state != "scanned"]


# =========================================================================== export
def read_export_index(store: RunStore) -> ExportIndex | None:
    return store.read_json(EXPORT_INDEX_FILE, ExportIndex) if store.exists(EXPORT_INDEX_FILE) else None


@dataclass(frozen=True)
class ExportResult:
    units: tuple[ScanUnit, ...]
    files: tuple[Path, ...]
    index: Path
    todo_md: Path
    todo_csv: Path
    screenshot_folder: Path


def export_units(store: RunStore, units: Sequence[ScanUnit], *, now: datetime | None = None) -> ExportResult:
    """Write each unit's text to ``scans/units/<file>.txt``, record its hash in ``scans/exported.json`` and
    rewrite the to-do list (``scans/todo.md`` / ``.csv``) of every exported unit."""
    moment = now or utc_now()
    index = read_export_index(store)
    entries = dict(index.units) if index else {}
    files: list[Path] = []
    for unit in units:
        files.append(store.write_text(unit.text_file, detector.scan_file_text(unit.text)))
        previous = entries.get(unit.unit_id)
        same_text = previous is not None and previous.text_sha256 == unit.text_sha256
        entries[unit.unit_id] = ExportedUnit(
            unit_id=unit.unit_id,
            version_id=unit.version_id,
            scope=unit.scope,
            words=unit.words,
            text_sha256=unit.text_sha256,
            text_file=unit.text_file,
            screenshot=project_relative(unit.screenshot),
            text_rule=SCAN_TEXT_RULE,
            exported_at=previous.exported_at if same_text and previous is not None else moment,
        )
    index_path = store.write_json(
        EXPORT_INDEX_FILE, ExportIndex(run_id=store.run_id, units=entries, updated_at=moment)
    )
    folder = screenshot_folder(store.run_id)
    folder.mkdir(parents=True, exist_ok=True)
    todo_md, todo_csv = write_todo(store, now=moment)
    return ExportResult(tuple(units), tuple(files), index_path, todo_md, todo_csv, folder)


def exported_units(store: RunStore) -> list[tuple[ExportedUnit, ScanUnit | None]]:
    """Every exported unit with its current unit (None when its version can no longer be read)."""
    index = read_export_index(store)
    if index is None:
        return []
    by_version: dict[str, dict[str, ScanUnit]] = {}
    result: list[tuple[ExportedUnit, ScanUnit | None]] = []
    for entry in index.units.values():
        if entry.version_id not in by_version:
            try:
                version = read_version(store, entry.version_id)[0]
            except ScanInputError:
                by_version[entry.version_id] = {}
            else:
                by_version[entry.version_id] = {unit.scope: unit for unit in units_of(store, version)}
        result.append((entry, by_version[entry.version_id].get(entry.scope)))
    return result


def _todo_status(
    status: UnitStatus | None, entry: ExportedUnit, unit: ScanUnit | None, labels: Mapping[str, str]
) -> str:
    if unit is None:
        return "version missing: cannot be scanned"
    if unit.text_sha256 != entry.text_sha256:
        return "text changed since the export: export again"
    if status is None:  # pragma: no cover - every current unit has a status
        return "pending"
    if status.state == "scanned" and status.record is not None:
        day = scan_day(status.record)
        if status.via:
            return (
                f"same text as {labels.get(status.via, status.via)}, scanned {day}: no separate scan needed"
            )
        return f"scanned {day} ({status.record.source_mode})"
    if status.state == "rescan_needed":
        return "rescan needed (the recorded score is for an older text)"
    return "pending"


def write_todo(store: RunStore, *, now: datetime | None = None) -> tuple[Path, Path]:
    """``scans/todo.md`` and ``scans/todo.csv`` for every exported unit, with its current state. Values typed
    into ``todo.csv`` are kept when it is rewritten, as long as the unit's text did not change."""
    moment = now or utc_now()
    pairs = exported_units(store)
    current = [unit for _entry, unit in pairs if unit is not None]
    statuses = {status.unit.unit_id: status for status in unit_statuses(store, current)}
    same = same_text_map(current)
    labels = {unit.unit_id: unit.label for unit in current}
    rows: list[dict[str, str]] = []
    for entry, unit in pairs:
        status = statuses.get(entry.unit_id)
        same_as = same.get(entry.unit_id)
        text = _todo_status(status, entry, unit, labels)
        if same_as and (status is None or status.state != "scanned"):
            text = f"same text as {labels.get(same_as, same_as)}: scan that unit only"
        version_id, scope = entry.version_id, entry.scope
        rows.append(
            {
                "unit": f"{version_id}/{scope}",
                "words": str(entry.words),
                "text_sha256": entry.text_sha256,
                "text_file": project_relative(store.path(entry.text_file)),
                "screenshot": entry.screenshot,
                "same_text_as": labels.get(same_as, "") if same_as else "",
                "status": text,
            }
        )
    md_path = store.write_text(TODO_MD_FILE, _todo_markdown(store.run_id, rows, moment))
    csv_path = _write_todo_csv(store, rows)
    return md_path, csv_path


def _todo_markdown(run_id: str, rows: Sequence[Mapping[str, str]], moment: datetime) -> str:
    lines = [
        f"# GPTZero scans to do: run {run_id}",
        "",
        f"Updated {moment:%Y-%m-%d %H:%M} UTC. Text rule {SCAN_TEXT_RULE}: prose only (no headings, title or "
        "reference list), citation markers and Markdown removed; the full unit is the six sections joined.",
        "",
        "Manual route (DECISIONS D-002). GPTZero's terms forbid scripts and bots on the website: every "
        "scan is done by a person, by hand, signed in with their own real account.",
        "",
        "1. Open the text file, select all, copy, and paste it unchanged into GPTZero.",
        "2. Save a screenshot that shows the result (the AI / human / mixed probabilities) under the name "
        "in the Screenshot column, inside the project folder.",
        f"3. Record it: `uv run papertrail scan import --run-id {run_id} --unit <unit> --ai <AI %> --human "
        "<human %> --mixed <mixed %> --predicted-class <ai, human or mixed> --scanned-on <YYYY-MM-DD>`, or "
        f"fill in `runs/{run_id}/scans/todo.csv` and run `uv run papertrail scan import --run-id {run_id} "
        f"--from-csv runs/{run_id}/scans/todo.csv`.",
        "",
        "Scan the versions of one paper in the same session. Never scan a unit again to get a better score "
        "(eval/PROTOCOL.md §5.7).",
        "",
        "| # | Unit | Words | Text file | Screenshot | Status |",
        "|---|---|---|---|---|---|",
    ]
    for number, row in enumerate(rows, start=1):
        lines.append(
            f"| {number} | {row['unit']} | {row['words']} | {row['text_file']} | {row['screenshot']} | "
            f"{row['status']} |"
        )
    lines.append("")
    lines.append(f"Unit ids in full: {run_id}/<version>/<scope>.")
    return "\n".join(lines) + "\n"


def _read_csv_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    text = path.read_bytes().decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    rows = [{key: (value or "") for key, value in row.items() if key is not None} for row in reader]
    return list(reader.fieldnames or []), rows


def _write_todo_csv(store: RunStore, rows: Sequence[Mapping[str, str]]) -> Path:
    path = store.path(TODO_CSV_FILE)
    typed: dict[str, dict[str, str]] = {}
    if path.is_file():
        _fields, previous = _read_csv_rows(path)
        for row in previous:
            typed[row.get("unit", "").strip()] = row
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(CSV_FIELDS), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        old = typed.get(row["unit"], {})
        keep = old.get("text_sha256", "").strip() == row["text_sha256"]
        values = {
            name: (old.get(name, "").strip() if keep else "")
            for name in (*CSV_ENTRY_FIELDS, *CSV_OPTIONAL_FIELDS)
        }
        writer.writerow({**row, **values})
    atomic_write_bytes(path, buffer.getvalue().encode("utf-8"))
    return path


# =========================================================================== import
@dataclass(frozen=True)
class ImportResult:
    """One stored score. ``unchanged``: the same values were imported before and nothing was written;
    ``replaced``: where the previous record of the unit was moved."""

    record: ScoreRecord
    path: Path
    replaced: Path | None
    warnings: tuple[str, ...]
    unchanged: bool = False


@dataclass(frozen=True)
class _Prepared:
    record: ScoreRecord
    version_id: str
    scope: str
    existing: ScoreRecord | None
    unchanged: bool
    warnings: tuple[str, ...]


def _exported_entry(store: RunStore, unit_id: str, label: str) -> ExportedUnit:
    index = read_export_index(store)
    entry = index.units.get(unit_id) if index else None
    if entry is None:
        raise ScanInputError(
            f"unit {label} was never exported: run `papertrail scan export --run-id {store.run_id}` first, "
            "scan the exported text, then import"
        )
    return entry


def _exported_text(store: RunStore, entry: ExportedUnit, label: str) -> str:
    if not store.exists(entry.text_file):
        raise TextChangedError(
            f"the text file of unit {label} ({entry.text_file}) is missing: text changed, export again "
            f"(`papertrail scan export --run-id {store.run_id}`) and scan the exported text"
        )
    text = store.read_text(entry.text_file)
    if textutils.text_sha256(text) != entry.text_sha256:
        raise TextChangedError(
            f"the text file of unit {label} ({entry.text_file}) is not the text that was exported (its hash "
            "differs from the one recorded at export): text changed, export again and scan the exported text"
        )
    return text


def _checked_screenshot(
    run_id: str, version_id: str, scope: str, given: str | Path | None
) -> tuple[str, str]:
    """(project-relative path, SHA-256) of the unit's screenshot, which must be saved under the unit's name in
    ``eval/gptzero/<run_id>/`` (eval/PROTOCOL.md §5.5) and be a PNG or JPEG image."""
    expected = [
        screenshot_path(run_id, version_id, scope, suffix).resolve() for suffix in SCREENSHOT_SUFFIXES
    ]
    wanted = project_relative(expected[0])
    label = f"{version_id}/{scope}"
    if given is None or not str(given).strip():
        found = [path for path in expected if path.is_file()]
        if not found:
            raise ScanInputError(
                f"no screenshot for unit {label}: save the screenshot of the scan as {wanted} (PNG or "
                "JPEG) and import again"
            )
        if len(found) > 1:
            names = ", ".join(project_relative(path) for path in found)
            raise ScanInputError(f"unit {label} has several screenshots ({names}); keep one")
        path = found[0]
    else:
        path = Path(given).expanduser()
        path = (path if path.is_absolute() else Path.cwd() / path).resolve()
        if path not in expected:
            raise ScanInputError(
                f"the screenshot of unit {label} must be saved as {wanted} (or .jpg): one file per unit, "
                f"named after it (eval/PROTOCOL.md §5.5); got {given}"
            )
        if not path.is_file():
            raise ScanInputError(f"screenshot {given} does not exist")
    data = path.read_bytes()
    if not (data.startswith(_PNG_SIGNATURE) or data.startswith(_JPEG_SIGNATURE)):
        raise ScanInputError(f"{project_relative(path)} is not a PNG or JPEG image")
    return project_relative(path), hashlib.sha256(data).hexdigest()


def _same_scan(a: ScoreRecord, b: ScoreRecord) -> bool:
    keys = ("source_mode", "text_sha256", "values", "screenshot_path", "detector_version")
    return all(getattr(a, key) == getattr(b, key) for key in keys)


def _existing_record(store: RunStore, version_id: str, scope: str) -> ScoreRecord | None:
    relpath = score_file_for(version_id, scope)
    return read_score_file(store, relpath) if store.exists(relpath) else None


def _replace_check(existing: ScoreRecord | None, record: ScoreRecord, label: str, replace: bool) -> bool:
    """True when ``record`` repeats the existing record exactly; raises when a valid, different score exists
    and ``replace`` is false."""
    if existing is None or existing.text_sha256 != record.text_sha256:
        return False  # nothing there, or a score of an older text (moved aside when the new one is written)
    if _same_scan(existing, record):
        return True
    if not replace:
        raise ScanInputError(
            f"unit {label} already has a GPTZero score of this text ({scan_day(existing)}, "
            f"{existing.source_mode}, ai {existing.values.get('ai')}). Pass --replace to record a new scan "
            "instead (the old record is kept under scores/gptzero/replaced/); never rescan to get a better "
            "score (eval/PROTOCOL.md §5.7)"
        )
    return False


def prepare_manual_score(
    store: RunStore,
    unit_ref: str,
    *,
    ai: str,
    human: str,
    mixed: str,
    predicted_class: str,
    scanned_on: str,
    screenshot: str | Path | None = None,
    detector_version: str | None = None,
    replace: bool = False,
    today: date | None = None,
) -> _Prepared:
    """Every check of a manual import, without writing anything (see :func:`import_manual_score`)."""
    version_id, scope = parse_unit_ref(store.run_id, unit_ref)
    label = f"{version_id}/{scope}"
    unit_id = unit_id_for(store.run_id, version_id, scope)
    entry = _exported_entry(store, unit_id, label)
    text = _exported_text(store, entry, label)
    current = current_unit(store, version_id, scope)
    if current.text_sha256 != entry.text_sha256:
        raise TextChangedError(
            f"unit {label} now has another text than the one exported on {entry.exported_at:%Y-%m-%d} (the "
            f"version or the plain-text rule changed): text changed, export again "
            f"(`papertrail scan export --run-id {store.run_id}`) and scan the new text"
        )
    try:
        probabilities = detector.parse_entered_probabilities(ai, human, mixed)
        klass = detector.parse_predicted_class(predicted_class)
        day = detector.parse_scan_date(scanned_on, today=today)
    except detector.ScoreInputError as exc:
        raise ScanInputError(f"unit {label}: {exc}") from None
    exported_day = entry.exported_at.astimezone().date()
    if day < exported_day:
        raise ScanInputError(
            f"unit {label}: scan date {day} is before the text was exported ({exported_day}); a scan of "
            "this text cannot be older than its export"
        )
    shot, shot_sha = _checked_screenshot(store.run_id, version_id, scope, screenshot)
    warnings = tuple(detector.entry_warnings(probabilities, klass))
    manual = detector.ManualEntry(
        probabilities=probabilities,
        predicted_class=klass,
        scanned_on=day,
        screenshot_path=shot,
        screenshot_sha256=shot_sha,
        detector_version=(detector_version or "").strip() or None,
        warnings=warnings,
    )
    record = detector.score_ai_likelihood(text, unit_id, "manual", manual=manual)
    existing = _existing_record(store, version_id, scope)
    unchanged = _replace_check(existing, record, label, replace)
    return _Prepared(record, version_id, scope, existing, unchanged, warnings)


def _move_aside(store: RunStore, relpath: str, record: ScoreRecord) -> Path:
    """Move a replaced record to ``scores/gptzero/replaced/<file>-<scan time>[-n].json`` (never deleted)."""
    stem = Path(relpath).stem
    base = f"{REPLACED_DIR}/{stem}-{record.scanned_at:%Y%m%dT%H%M%SZ}"
    target = store.path(f"{base}.json")
    number = 2
    while target.exists():
        target = store.path(f"{base}-{number}.json")
        number += 1
    target.parent.mkdir(parents=True, exist_ok=True)
    os.replace(store.path(relpath), target)
    return target


def _commit(store: RunStore, prepared: _Prepared) -> ImportResult:
    relpath = score_file_for(prepared.version_id, prepared.scope)
    if prepared.unchanged:
        return ImportResult(prepared.record, store.path(relpath), None, prepared.warnings, unchanged=True)
    replaced = None
    if prepared.existing is not None and store.exists(relpath):
        replaced = _move_aside(store, relpath, prepared.existing)
    path = store.write_json(relpath, prepared.record)
    return ImportResult(prepared.record, path, replaced, prepared.warnings)


def import_manual_score(
    store: RunStore,
    unit_ref: str,
    *,
    ai: str,
    human: str,
    mixed: str,
    predicted_class: str,
    scanned_on: str,
    screenshot: str | Path | None = None,
    detector_version: str | None = None,
    replace: bool = False,
    today: date | None = None,
) -> ImportResult:
    """Store the GPTZero values a person read off a manual scan of an exported unit.

    Refused (``ScanInputError``; nothing is written) when: the unit was never exported; its text file no
    longer has the hash recorded at export, or the unit's current text differs from it ("text changed,
    export again", :class:`TextChangedError`); the probabilities do not sum to 1 (100 %); the class is not
    ai/human/mixed; the date is malformed, in the future or before the export; the screenshot is not a
    PNG/JPEG saved as ``eval/gptzero/<run_id>/<version>__<scope>.png`` (``screenshot`` None: look for it
    there); a different score of the same text exists and ``replace`` is false. Importing the same values
    again changes nothing.
    """
    prepared = prepare_manual_score(
        store,
        unit_ref,
        ai=ai,
        human=human,
        mixed=mixed,
        predicted_class=predicted_class,
        scanned_on=scanned_on,
        screenshot=screenshot,
        detector_version=detector_version,
        replace=replace,
        today=today,
    )
    return _commit(store, prepared)


def import_from_csv(
    store: RunStore, csv_path: str | Path, *, replace: bool = False, today: date | None = None
) -> list[ImportResult]:
    """Import every filled-in row of a to-do CSV (``scans/todo.csv``). Rows without values are skipped (not
    scanned yet). Every row is checked before anything is written; one bad row refuses the whole file."""
    path = Path(csv_path)
    if not path.is_file():
        raise ScanInputError(f"CSV file {csv_path} does not exist")
    fieldnames, rows = _read_csv_rows(path)
    missing = [name for name in ("unit", *CSV_ENTRY_FIELDS) if name not in fieldnames]
    if missing:
        raise ScanInputError(
            f"{csv_path} has no column {', '.join(missing)} (use the scans/todo.csv of the export)"
        )
    problems: list[str] = []
    prepared: list[_Prepared] = []
    for number, row in enumerate(rows, start=2):  # line 1 is the header
        unit = row.get("unit", "").strip()
        values = {name: row.get(name, "").strip() for name in (*CSV_ENTRY_FIELDS, *CSV_OPTIONAL_FIELDS)}
        if not any(values[name] for name in CSV_ENTRY_FIELDS):
            continue
        empty = [name for name in CSV_ENTRY_FIELDS if not values[name]]
        if empty:
            problems.append(f"line {number} ({unit}): {', '.join(empty)} missing")
            continue
        try:
            version_id, scope = parse_unit_ref(store.run_id, unit)
            typed_for = row.get("text_sha256", "").strip()
            entry = _exported_entry(store, unit_id_for(store.run_id, version_id, scope), unit)
            if typed_for and typed_for != entry.text_sha256:
                raise TextChangedError(
                    "the row was filled in for an older text of this unit: text changed, export again and "
                    "scan the new text"
                )
            prepared.append(
                prepare_manual_score(
                    store,
                    unit,
                    ai=values["ai"],
                    human=values["human"],
                    mixed=values["mixed"],
                    predicted_class=values["predicted_class"],
                    scanned_on=values["scanned_on"],
                    detector_version=values["detector_version"] or None,
                    replace=replace,
                    today=today,
                )
            )
        except ScanInputError as exc:
            problems.append(f"line {number} ({unit}): {exc}")
    if problems:
        raise ScanInputError(
            f"{csv_path}: nothing imported, fix these rows first:\n- " + "\n- ".join(problems)
        )
    if not prepared:
        raise ScanInputError(
            f"{csv_path} has no filled-in row: fill in ai, human, mixed, predicted_class and scanned_on of "
            "the units you scanned"
        )
    labels = [f"{item.version_id}/{item.scope}" for item in prepared]
    repeated = sorted({label for label in labels if labels.count(label) > 1})
    if repeated:
        raise ScanInputError(f"{csv_path}: nothing imported, units appear twice: {', '.join(repeated)}")
    return [_commit(store, item) for item in prepared]


# =========================================================================== API scans
@dataclass(frozen=True)
class ApiScan:
    """What ``scan_with_api`` did for one unit: a new record, or why no request was sent."""

    unit: ScanUnit
    result: ImportResult | None
    skipped: str | None = None


def units_from_refs(store: RunStore, refs: str | Sequence[str]) -> list[ScanUnit]:
    """Units named on the command line (``--units v0/full,O-v2/full``)."""
    items = refs.split(",") if isinstance(refs, str) else list(refs)
    names = list(dict.fromkeys(item.strip() for item in items if item and item.strip()))
    if not names:
        raise ScanInputError("no unit given; e.g. --units v0/full")
    return [current_unit(store, *parse_unit_ref(store.run_id, name)) for name in names]


def _raw_saver(store: RunStore, unit: ScanUnit) -> Callable[[bytes], str]:
    def save(body: bytes) -> str:
        base = f"{RAW_DIR}/{unit.stem}-{utc_now():%Y%m%dT%H%M%S%fZ}"
        relpath, number = f"{base}.json", 2
        while store.exists(relpath):
            relpath, number = f"{base}-{number}.json", number + 1
        atomic_write_bytes(store.path(relpath), body)
        return relpath

    return save


def api_work(
    store: RunStore, units: Sequence[ScanUnit], *, replace: bool = False
) -> tuple[list[ScanUnit], list[ApiScan]]:
    """Which units an API scan would send, and which it skips (already scored, or the same text as a unit
    that is sent or scored)."""
    statuses = unit_statuses(store, units)
    send: list[ScanUnit] = []
    skipped: list[ApiScan] = []
    sent_texts: dict[str, str] = {}
    for status in statuses:
        unit = status.unit
        if status.state == "scanned" and not replace:
            why = f"already scored ({status.record.source_mode if status.record else 'unknown'})"
            if status.via:
                why = f"same text as {status.via.split('/', 1)[1]}, already scored"
            skipped.append(ApiScan(unit, None, why))
        elif unit.text_sha256 in sent_texts:
            skipped.append(ApiScan(unit, None, f"same text as {sent_texts[unit.text_sha256]}, sent once"))
        else:
            sent_texts[unit.text_sha256] = unit.label
            send.append(unit)
    return send, skipped


def scan_with_api(
    store: RunStore,
    units: Sequence[ScanUnit],
    client: detector.GPTZeroClient,
    *,
    replace: bool = False,
    max_words: int = config.GPTZERO_API_MAX_WORDS,
    progress: Callable[[ApiScan], None] | None = None,
) -> list[ApiScan]:
    """Score units through the official API: export their texts (the same files as the manual route), send
    one request per unit, keep every raw answer, store the records. Stops at the first failure
    (``DetectorError``); units scored before it keep their records."""
    send, skipped = api_work(store, units, replace=replace)
    words = sum(unit.words for unit in send)
    if words > max_words:
        raise ScanInputError(
            f"this would send {words} words in {len(send)} request(s), more than --max-words {max_words}; "
            "API scans are billed per word. Choose fewer units (--units, --tier lite) or raise --max-words"
        )
    results = list(skipped)
    for item in skipped:
        if progress:
            progress(item)
    if not send:
        return results
    export_units(store, send)
    for unit in send:
        existing = _existing_record(store, unit.version_id, unit.scope)
        record = detector.score_ai_likelihood(
            unit.text, unit.unit_id, "api", client=client, save_raw=_raw_saver(store, unit)
        )
        prepared = _Prepared(record, unit.version_id, unit.scope, existing, False, ())
        item = ApiScan(unit, _commit(store, prepared))
        results.append(item)
        if progress:
            progress(item)
    write_todo(store)
    return results


# =========================================================================== report
def scan_day(record: ScoreRecord) -> str:
    """The scan date: as typed for manual scans, the UTC date of the request for API scans."""
    typed = record.values.get("scanned_on")
    return typed if isinstance(typed, str) and typed else record.scanned_at.date().isoformat()


def format_probability(value: Any, precision: Any) -> str:
    """A 0-1 probability with as many decimals as it was recorded with (manual whole percentages: 2)."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return "?"
    if isinstance(precision, int | float) and precision > 0:
        digits = max(2, round(-math.log10(precision)))
        return f"{value:.{digits}f}"
    return f"{value:.3f}"


@dataclass(frozen=True)
class ScanReport:
    """Before/after table of a run's GPTZero scores (full + six sections)."""

    run_id: str
    selection: Selection
    statuses: tuple[UnitStatus, ...]

    def status(self, version_id: str, scope: str) -> UnitStatus | None:
        return next(
            (s for s in self.statuses if s.unit.version_id == version_id and s.unit.scope == scope), None
        )

    @property
    def version_ids(self) -> list[str]:
        return list(dict.fromkeys(unit.version_id for unit in self.selection.units))

    def counts(self) -> dict[str, int]:
        result = {"scanned": 0, "pending": 0, "rescan_needed": 0}
        for status in self.statuses:
            result[status.state] += 1
        return result


def scan_report(
    store: RunStore, requested: str | Sequence[str] = DEFAULT_VERSIONS, *, chain: str | None = None
) -> ScanReport:
    """The before/after report of the requested versions (default v0 and final). Every score passes
    ``reportable_scores``: a mock score anywhere in the run's scores raises ``ContractViolation``."""
    selection = select_units(store, requested, tier="full", chain=chain)
    statuses = unit_statuses(store, selection.units)
    reportable_scores([s.record for s in statuses if s.record] + [s.stale for s in statuses if s.stale])
    return ScanReport(store.run_id, selection, tuple(statuses))


def _cells(status: UnitStatus, labels: Mapping[str, str], same_as: str | None = None) -> list[str]:
    unit = status.unit
    head = [unit.scope, unit.version_id, str(unit.words)]
    record = status.record
    if status.state == "rescan_needed" and status.stale is not None:
        source = f"{status.stale.source_mode} scan of {scan_day(status.stale)} was for an older text"
        return [*head, "rescan needed", "-", "-", "-", source, "-", "-"]
    if status.state != "scanned" or record is None:
        note = f"same text as {labels.get(same_as, same_as)}" if same_as else "-"
        return [*head, "pending", "-", "-", "-", note, "-", "-"]
    precision = record.values.get("precision")
    source = record.source_mode
    if status.via:
        source += f" (same text as {labels.get(status.via, status.via)})"
    probabilities = [format_probability(record.values.get(name), precision) for name in detector.CLASSES]
    return [
        *head,
        *probabilities,
        str(record.values.get("predicted_class", "?")),
        source,
        scan_day(record),
        record.detector_version or "unknown",
    ]


REPORT_HEADERS = (
    "Scope",
    "Version",
    "Words",
    "AI",
    "Human",
    "Mixed",
    "Class",
    "Source",
    "Scanned on",
    "Detector version",
)


def report_rows(report: ScanReport) -> list[list[str]]:
    """Table rows: per scope (full, then the six sections), one row per version in the requested order."""
    labels = {status.unit.unit_id: status.unit.label for status in report.statuses}
    same = report.selection.same_text
    rows: list[list[str]] = []
    for scope in SCOPES:
        for version_id in report.version_ids:
            status = report.status(version_id, scope)
            if status is not None:
                rows.append(_cells(status, labels, same.get(status.unit.unit_id)))
    return rows


def primary_metric(report: ScanReport) -> str:
    """The pre-registered primary metric (SPEC §10): class_probabilities.ai of the full unit, first version
    against last version."""
    ids = report.version_ids
    parts = []
    values: list[float | None] = []
    for version_id in ids:
        status = report.status(version_id, "full")
        record = status.record if status is not None and status.state == "scanned" else None
        value = record.values.get("ai") if record is not None else None
        number = float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None
        values.append(number)
        if record is not None and number is not None:
            shown = format_probability(number, record.values.get("precision"))
        elif status is not None and status.state == "rescan_needed":
            shown = "rescan needed"
        else:
            shown = "pending"
        parts.append(f"{version_id} {shown}")
    text = "Primary metric (full unit, class_probabilities.ai): " + " -> ".join(parts)
    if len(ids) >= 2 and values[0] is not None and values[-1] is not None:
        text += f" (change {values[-1] - values[0]:+.2f})"
    if len(ids) == 1:
        text += " (only one version: no before/after comparison)"
    return text


def _markdown_table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return lines


def resolution_lines(selection: Selection) -> list[str]:
    lines = []
    for item in selection.versions:
        head = (
            item.requested if item.requested == item.version_id else f"{item.requested} -> {item.version_id}"
        )
        chain = f" (chain {item.chain})" if item.chain else ""
        same = f"; the same version as {item.same_as}, scanned once" if item.same_as else ""
        lines.append(f"{head}{chain}: {item.resolution}{same}")
    return lines


def render_report_markdown(report: ScanReport) -> str:
    """The report as Markdown (printed by ``scan report`` and saved to ``scans/report.md``)."""
    counts = report.counts()
    lines = [f"# GPTZero scores: run {report.run_id}", ""]
    lines.extend(f"- {line}" for line in resolution_lines(report.selection))
    lines.append("")
    lines.extend(_markdown_table(REPORT_HEADERS, report_rows(report)))
    lines.append("")
    lines.append(primary_metric(report))
    lines.append("")
    lines.append(
        f"Units: {len(report.statuses)}; scanned {counts['scanned']}, pending {counts['pending']}, "
        f"rescan needed {counts['rescan_needed']}."
    )
    lines.append("")
    lines.append(
        f"Notes: scanned text = rule {SCAN_TEXT_RULE} (prose only; no headings, citation markers or "
        "Markdown). Manual values are whole percentages read off the website (precision 0.01) unless typed "
        "otherwise; API values are shown to 3 decimals. Words are counted by PaperTrail's tokenizer. Short "
        "sections give unstable scores (read the word count next to each score), and a detector's verdict "
        "is not a judgement of readability (eval/PROTOCOL.md §5.8)."
    )
    return "\n".join(lines) + "\n"


def write_report(store: RunStore, report: ScanReport) -> Path:
    return store.write_text(REPORT_MD_FILE, render_report_markdown(report))


__all__ = [
    "DEFAULT_VERSIONS",
    "FINAL",
    "TIERS",
    "ApiScan",
    "ExportIndex",
    "ExportResult",
    "ExportedUnit",
    "ImportResult",
    "PlannedUnit",
    "PlannedVersion",
    "ResolvedVersion",
    "ScanError",
    "ScanInputError",
    "ScanPlan",
    "ScanReport",
    "ScanUnit",
    "Selection",
    "TextChangedError",
    "UnitStatus",
    "available_versions",
    "current_unit",
    "export_units",
    "import_from_csv",
    "import_manual_score",
    "load_scores",
    "parse_unit_ref",
    "pending_units",
    "plan_of",
    "render_report_markdown",
    "resolve_final",
    "resolve_versions",
    "scan_report",
    "scan_with_api",
    "screenshot_path",
    "select_units",
    "unit_statuses",
    "units_from_refs",
    "write_plan",
    "write_report",
    "write_todo",
]
