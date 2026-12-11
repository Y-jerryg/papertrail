"""What the UI shows, read from the run archives (SPEC §5, §12; build step 12).

Nothing here imports Streamlit: the pages call these functions (through the caches of
:mod:`papertrail.ui.state`) and the tests call them directly. Everything is read from disk; nothing here
writes, calls a model or opens a network connection.

Runs live in ``runs/`` (made on this machine) and ``examples/runs/`` (curated runs committed to the
repository, read-only in the UI). A run id found in both is taken from ``runs/``.
"""

from __future__ import annotations

import difflib
import json
import os
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError

from papertrail import config
from papertrail.export import citation_order, numbered_text
from papertrail.nodes import run_data
from papertrail.nodes.human_edit import CHAIN as HUMAN_CHAIN
from papertrail.nodes.human_edit import chain_of
from papertrail.nodes.plan import PLAN_FILE
from papertrail.nodes.style_loop import (
    CHAINS_DIR,
    LOOP_REPORT_FILE,
    chain_versions_folder,
    loop_report_path,
)
from papertrail.nodes.verify import SUPPORT_AUDIT_FILE
from papertrail.schemas import (
    RUN_ID_RE,
    BlockDecision,
    Brief,
    CallRecord,
    DraftVersion,
    Event,
    Evidence,
    Idea,
    IdeaChoice,
    LoopReport,
    RunManifest,
    Source,
    TaskMeta,
    load_task,
)
from papertrail.store import CALLS_FILE, MANIFEST_FILE, ArchiveError, RunStore
from papertrail.text import cite_keys, split_paragraphs, split_sentences, strip_citations, word_count
from papertrail.tools.quality import NUMBER_RE
from papertrail.ui import wording

ORIGIN_RUNS = "runs"
ORIGIN_EXAMPLES = "examples"
FINAL_MD_FILE = "final.md"  # written by finalize (build step 11)
#: The files finalize writes for readers, and what distinguishes them.
FINALIZE_FILES: tuple[tuple[str, str], ...] = (
    (FINAL_MD_FILE, "citation keys [@Sxx]"),
    ("final_numbered.md", "numbered citations [1]"),
)
FINALIZE_REPORT_FILE = "report.json"
SEARCH_LOG_FILE = "search_log.json"
NOVELTY_FILE = "novelty.json"
#: The example briefs of the Start page: (button label, task file).
EXAMPLE_TASKS: tuple[tuple[str, str], ...] = (
    ("Bitcoin forecasting", "dev/DEV-01.yaml"),
    ("Hard case: an idea that already exists", "dev/DEV-02.yaml"),
    ("Not Bitcoin: RAG citations", "dev/DEV-04.yaml"),
)
STYLE_LABEL = "style diagnostics (density per 1,000 words)"


def norm(text: str) -> str:
    """Whitespace-insensitive form of a sentence or paragraph (for matching texts across versions)."""
    return " ".join(text.split())


# =========================================================================== runs
@dataclass(frozen=True)
class RunRef:
    """Where a run lives: ``runs/<id>`` (``origin`` runs) or ``examples/runs/<id>`` (read-only)."""

    run_id: str
    root: Path
    origin: str

    @property
    def read_only(self) -> bool:
        return self.origin == ORIGIN_EXAMPLES

    def store(self) -> RunStore:
        return RunStore.open(self.run_id, runs_dir=self.root.parent)


def run_bases() -> tuple[tuple[str, Path], ...]:
    return ((ORIGIN_RUNS, config.runs_dir()), (ORIGIN_EXAMPLES, config.examples_runs_dir()))


def run_folders() -> list[RunRef]:
    """Every run folder with a ``manifest.json`` under ``runs/`` and ``examples/runs/``, newest first (run ids
    start with the UTC time)."""
    found: dict[str, RunRef] = {}
    for origin, base in run_bases():
        if not base.is_dir():
            continue
        for child in base.iterdir():
            if child.is_dir() and RUN_ID_RE.fullmatch(child.name) and (child / MANIFEST_FILE).is_file():
                found.setdefault(child.name, RunRef(child.name, child, origin))
    return sorted(found.values(), key=lambda ref: ref.run_id, reverse=True)


def find_run(run_id: str | None) -> RunRef | None:
    if not run_id or not RUN_ID_RE.fullmatch(run_id):
        return None
    for origin, base in run_bases():
        folder = base / run_id
        if (folder / MANIFEST_FILE).is_file():
            return RunRef(run_id, folder, origin)
    return None


def folder_stamp(root: Path) -> tuple[int, int, int]:
    """(number of files, newest modification time in ns, total bytes) of a folder: changes whenever a file
    is written, replaced or removed. The UI's caches use it as part of their keys. ``os.scandir`` gives the
    file attributes with the listing, so a run of about 200 files takes a few milliseconds."""
    count = newest = size = 0
    pending = [str(root)]
    while pending:
        try:
            entries = os.scandir(pending.pop())
        except OSError:
            continue
        with entries:
            for entry in entries:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(entry.path)
                    elif entry.is_file(follow_symlinks=False):
                        stat = entry.stat(follow_symlinks=False)
                        count += 1
                        newest = max(newest, stat.st_mtime_ns)
                        size += stat.st_size
                except OSError:
                    continue
    return count, newest, size


def runs_stamp() -> tuple[tuple[str, int, int, int], ...]:
    """Modification stamps of every run's manifest and of its ``chains/`` folder: a new run, a changed status
    or a new chain (the first hand edit, too) changes it."""
    stamps = []
    for ref in run_folders():
        try:
            stat = (ref.root / MANIFEST_FILE).stat()
        except OSError:
            continue
        chains = ref.root / CHAINS_DIR
        chains_mtime = chains.stat().st_mtime_ns if chains.is_dir() else 0
        stamps.append((str(ref.root), stat.st_mtime_ns, stat.st_size, chains_mtime))
    return tuple(stamps)


# =========================================================================== run summary and history
@dataclass(frozen=True)
class StageRow:
    stage: str
    status: str
    started_at: datetime | None
    finished_at: datetime | None
    seconds: float | None
    error: str | None


@dataclass(frozen=True)
class RunSummary:
    run_id: str
    origin: str
    created_at: datetime | None
    task_id: str | None
    area: str | None
    given_idea: str | None
    mode: str | None
    status: str | None
    cost_usd: float | None
    duration_s: float | None
    stage_seconds: float | None
    has_v0: bool
    chains: tuple[str, ...]
    human_versions: int
    has_final_md: bool
    stages: tuple[StageRow, ...] = ()
    problem: str | None = None  # the manifest could not be read
    brief: Brief | None = None
    title: str | None = None  # the paper's title, once it is planned
    strategy: str | None = None  # the revision of the paper's pipeline (report.json, else pipeline.json)
    #: Every model call of the command that finished the paper was answered from the cache (report.json):
    #: the paper was made again from saved answers, so its cost and time say nothing about a new paper.
    from_cache: bool = False
    #: For such a paper, when its folder says so (``rebuild.json``): what its model answers cost and how
    #: much model time they took when they were first written.
    first_cost_usd: float | None = None
    first_seconds: float | None = None

    @property
    def topic(self) -> str:
        return self.area or "(unknown topic)"

    @property
    def name(self) -> str:
        """What the paper is called in lists: its title, or its research area before it has one."""
        return self.title or self.topic

    @property
    def failed_stages(self) -> list[StageRow]:
        return [row for row in self.stages if row.status == "failed"]


def stage_rows(manifest: RunManifest) -> list[StageRow]:
    rows = []
    for name, record in manifest.stage_status.items():
        seconds = None
        if record.started_at and record.finished_at:
            seconds = max(0.0, (record.finished_at - record.started_at).total_seconds())
        rows.append(
            StageRow(name, record.status, record.started_at, record.finished_at, seconds, record.error)
        )
    return rows


def chain_names(root: Path) -> list[str]:
    """Every chain folder of a run that holds a loop report or versions (the human chain included)."""
    folder = root / CHAINS_DIR
    if not folder.is_dir():
        return []
    names = [
        p.name
        for p in folder.iterdir()
        if p.is_dir() and ((p / LOOP_REPORT_FILE).is_file() or (p / "versions").is_dir())
    ]
    return sorted(names, key=chain_sort_key)


def chain_sort_key(chain: str) -> tuple[int, str]:
    """Main chains first (O, H, R, G), then experiments (trial chains), then the human edits."""
    order = {"O": 0, "H": 1, "R": 2, "G": 3}
    if chain in order:
        return order[chain], chain
    if chain == HUMAN_CHAIN:
        return 9, chain
    return 5, chain


def _json_field(path: Path, *names: str) -> str | None:
    """A string field of a JSON file (``names``: the path of keys), or None when the file or the field is
    missing or unreadable. For optional facts of a list row: nothing is guessed."""
    if not path.is_file():
        return None
    try:
        value: Any = json.loads(path.read_bytes().decode("utf-8-sig"))
    except (OSError, ValueError):
        return None
    for name in names:
        value = value.get(name) if isinstance(value, dict) else None
    return value if isinstance(value, str) and value else None


def run_strategy(root: Path) -> str | None:
    """The revision of the paper's pipeline: what finalize recorded (``report.json``), else the setting the
    paper was started with (``pipeline.json``); None for a paper made step by step."""
    return _json_field(root / FINALIZE_REPORT_FILE, "strategy") or _json_field(
        root / "pipeline.json", "settings", "strategy"
    )


def _answered_from_the_cache(root: Path) -> bool:
    """True when ``report.json`` counts at least one model call and every one of them as a cache hit."""
    path = root / FINALIZE_REPORT_FILE
    if not path.is_file():
        return False
    try:
        report: Any = json.loads(path.read_bytes().decode("utf-8-sig"))
    except (OSError, ValueError):
        return False
    totals = report.get("totals") if isinstance(report, dict) else None
    if not isinstance(totals, dict):
        return False
    calls, hits = totals.get("model_calls"), totals.get("cache_hits")
    return isinstance(calls, int) and isinstance(hits, int) and calls > 0 and hits == calls


REBUILD_FILE = "rebuild.json"


def _first_written(root: Path, name: str) -> float | None:
    """A figure of ``rebuild.json`` (what a paper made again from the cache cost when first written)."""
    path = root / REBUILD_FILE
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_bytes().decode("utf-8-sig")).get(name)
    except (OSError, ValueError, AttributeError):
        return None
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def run_summary(ref: RunRef) -> RunSummary:
    """One row of the run history (manifest, chains, final.md); a manifest that cannot be read gives a row
    that says so instead of failing the whole table."""
    root = ref.root
    chains = tuple(chain_names(root))
    human = root / CHAINS_DIR / HUMAN_CHAIN / "versions"
    human_count = len(list(human.glob("*.json"))) if human.is_dir() else 0
    has_v0 = (root / run_data.V0_FILE).is_file()
    has_final = (root / FINAL_MD_FILE).is_file()
    try:
        manifest = ref.store().read_manifest()
    except (OSError, ValueError, ArchiveError) as exc:
        return RunSummary(
            run_id=ref.run_id,
            origin=ref.origin,
            created_at=None,
            task_id=None,
            area=None,
            given_idea=None,
            mode=None,
            status=None,
            cost_usd=None,
            duration_s=None,
            stage_seconds=None,
            has_v0=has_v0,
            chains=chains,
            human_versions=human_count,
            has_final_md=has_final,
            problem=f"{MANIFEST_FILE} cannot be read: {exc}",
        )
    rows = stage_rows(manifest)
    timed = [row.seconds for row in rows if row.seconds is not None]
    return RunSummary(
        run_id=ref.run_id,
        origin=ref.origin,
        created_at=manifest.created_at,
        task_id=manifest.brief.task_id,
        area=manifest.brief.area,
        given_idea=manifest.brief.given_idea,
        mode=manifest.mode,
        status=manifest.status,
        cost_usd=manifest.cost_usd,
        duration_s=manifest.duration_s,
        stage_seconds=round(sum(timed), 1) if timed else None,
        has_v0=has_v0,
        chains=chains,
        human_versions=human_count,
        has_final_md=has_final,
        stages=tuple(rows),
        brief=manifest.brief,
        title=_json_field(root / PLAN_FILE, "title"),
        strategy=run_strategy(root),
        from_cache=_answered_from_the_cache(root),
        first_cost_usd=_first_written(root, "first_cost_usd"),
        first_seconds=_first_written(root, "first_model_seconds"),
    )


def history_rows(summaries: Iterable[RunSummary]) -> list[dict[str, Any]]:
    """The run history table (time, task, topic, mode, status, cost, duration)."""
    rows = []
    for item in summaries:
        rows.append(
            {
                "Run": item.run_id,
                "Started (UTC)": item.created_at.strftime("%Y-%m-%d %H:%M") if item.created_at else "",
                "Task": item.task_id or "",
                "Topic": item.topic,
                "Mode": item.mode or "",
                "Status": item.status or (item.problem or ""),
                "Cost (USD)": round(item.cost_usd, 4) if item.cost_usd is not None else None,
                "Duration (s)": round(item.duration_s, 1) if item.duration_s is not None else None,
                "Stage time (s)": item.stage_seconds,
                "Draft v0": "yes" if item.has_v0 else "no",
                "Chains": ", ".join(item.chains),
                "Stored in": "examples/runs" if item.origin == ORIGIN_EXAMPLES else "runs",
            }
        )
    return rows


def next_step_for(stage: str, run_id: str) -> str:
    """What to do after a stage failed (shown under every failure, with the step and the reason)."""
    if stage.startswith("style_loop/"):
        chain = stage.split("/", 1)[1]
        if chain == HUMAN_CHAIN:
            return "Fix the edited paragraph and submit it again; the version you edited is unchanged."
        strategy = chain[0] if chain[:1] in ("O", "G", "H", "R") else "O"
        extra = "" if chain == strategy else f" --chain {chain}"
        return (
            f"Run `uv run papertrail revise --run-id {run_id} --strategy {strategy}{extra}` again: it "
            "resumes after the last finished round and takes earlier model answers from the cache."
        )
    if stage in ("ideate", "pick_idea"):
        return (
            f"Run `uv run papertrail ideate --run-id {run_id}` again (add --auto or --choice N to pick an "
            "idea); finished steps are reused."
        )
    if stage in ("plan", "draft", "verify"):
        return f"Run `uv run papertrail draft --run-id {run_id}` again; finished steps are reused."
    if stage in ("intake", "scout", "read"):
        return (
            "Check the network and the keys (`uv run papertrail doctor --online`), then start a new run "
            "with the same brief (`uv run papertrail scout --brief <file>`); cached searches cost nothing."
        )
    return "Look at the run's events below for details, then run the step's command again."


# =========================================================================== events
@dataclass(frozen=True)
class EventGroup:
    """Consecutive events of one node (one stage or one chain), as shown in the progress list."""

    node: str
    events: tuple[Event, ...]

    @property
    def state(self) -> Literal["complete", "error", "interrupted", "running"]:
        types = {event.type for event in self.events}
        if "error" in types:
            return "error"
        if self.events[-1].type == "interrupt" or "interrupt" in types:
            return "interrupted"
        if "end" in types:
            return "complete"
        return "running"

    @property
    def seconds(self) -> float:
        return max(0.0, (self.events[-1].ts - self.events[0].ts).total_seconds())

    @property
    def headline(self) -> str:
        """The message of the last end, error or interrupt event (else the first event)."""
        for event in reversed(self.events):
            if event.type in ("end", "error", "interrupt"):
                return event.message
        return self.events[0].message


def read_events(store: RunStore) -> list[Event]:
    return store.read_events()


def group_events(events: Sequence[Event]) -> list[EventGroup]:
    groups: list[EventGroup] = []
    current: list[Event] = []
    for event in events:
        if current and event.node != current[0].node:
            groups.append(EventGroup(current[0].node, tuple(current)))
            current = []
        current.append(event)
    if current:
        groups.append(EventGroup(current[0].node, tuple(current)))
    return groups


def replay_delays(events: Sequence[Event], *, speed: float, max_gap_s: float) -> list[float]:
    """Seconds to wait before showing each event when replaying at ``speed`` (1 = the original pace; 0 =
    instant): the real gap to the previous event, capped at ``max_gap_s`` (an archive holds hours between
    commands), divided by ``speed``."""
    if speed <= 0:
        return [0.0] * len(events)
    delays = []
    previous = None
    for event in events:
        gap = 0.0 if previous is None else max(0.0, (event.ts - previous).total_seconds())
        delays.append(min(gap, max_gap_s) / speed)
        previous = event.ts
    return delays


# =========================================================================== literature and ideas
@dataclass(frozen=True)
class SourceRow:
    key: str
    title: str
    url: str
    year: int | None
    venue: str | None
    authors: str
    kind: str
    reason: str | None
    read_level: str
    evidence: int
    added_by: str  # "scout" or "novelty check"


def _selection_kinds(store: RunStore) -> dict[str, str]:
    if not store.exists(SEARCH_LOG_FILE):
        return {}
    try:
        papers = store.read_json(SEARCH_LOG_FILE).get("selection", {}).get("papers", [])
    except (OSError, ValueError, AttributeError):
        return {}
    return {p["key"]: p.get("kind") or "" for p in papers if isinstance(p, dict) and p.get("key")}


def sources_and_evidence(store: RunStore) -> tuple[list[Source], list[Evidence]]:
    """The run's sources and evidence as every later stage reads them (scout + novelty check, checked). A run
    stopped before the read step has sources but no ``evidence.json`` yet: its evidence list is empty."""
    sources = run_data.run_sources(store)
    if not store.exists(run_data.EVIDENCE_FILE):
        return sources, []
    return sources, run_data.run_evidence(store)


def source_rows(store: RunStore) -> list[SourceRow]:
    sources, evidence = sources_and_evidence(store)
    counts = Counter(item.source_key for item in evidence if item.verbatim_ok)
    kinds = _selection_kinds(store)
    scout_keys = {s.key for s in store.read_json(run_data.SOURCES_FILE, list[Source])}
    rows = []
    for source in sources:
        authors = ", ".join(source.authors[:3]) + (" et al." if len(source.authors) > 3 else "")
        rows.append(
            SourceRow(
                key=source.key,
                title=source.title,
                url=source.url,
                year=source.year,
                venue=source.venue,
                authors=authors,
                kind=kinds.get(source.key) or ("closest prior work" if source.key not in scout_keys else ""),
                reason=source.selected_reason,
                read_level=source.read_level,
                evidence=counts.get(source.key, 0),
                added_by="scout" if source.key in scout_keys else "novelty check",
            )
        )
    return rows


def verified_evidence_by_source(evidence: Iterable[Evidence]) -> dict[str, list[Evidence]]:
    grouped: dict[str, list[Evidence]] = {}
    for item in evidence:
        if item.verbatim_ok:
            grouped.setdefault(item.source_key, []).append(item)
    return grouped


@dataclass(frozen=True)
class IdeasView:
    ideas: tuple[Idea, ...]
    choice: IdeaChoice | None
    titles: Mapping[str, str]  # source key -> "Title (year)"
    evidence: Mapping[str, Evidence]
    urls: Mapping[str, str] = field(default_factory=dict)  # source key -> link, for the run's sources


def ideas_view(store: RunStore) -> IdeasView | None:
    """The candidate ideas with their novelty checks, the chosen idea, the titles of every source a check
    names (also papers the judge saw that did not join the sources) and the evidence their gaps cite."""
    if not store.exists(run_data.IDEAS_FILE):
        return None
    sources, evidence = sources_and_evidence(store)
    ideas = run_data.run_ideas(store)
    choice = run_data.run_choice(store) if store.exists(run_data.IDEA_FILE) else None
    titles = {s.key: f"{s.title} ({s.year})" if s.year else s.title for s in sources}
    if store.exists(NOVELTY_FILE):
        try:
            shown = store.read_json(NOVELTY_FILE).get("shown_papers", {})
        except (OSError, ValueError, AttributeError):
            shown = {}
        for key, paper in shown.items() if isinstance(shown, dict) else ():
            if key not in titles and isinstance(paper, dict) and paper.get("title"):
                year = paper.get("year")
                titles[key] = f"{paper['title']} ({year})" if year else str(paper["title"])
    urls = {s.key: s.url for s in sources if s.url}
    return IdeasView(tuple(ideas), choice, titles, {item.id: item for item in evidence}, urls)


_TRAILING_EVIDENCE_IDS_RE = re.compile(r"(?:[\s,;(]*E\d{2,3}-\d+[)\s,;.]*)+$")


def without_evidence_ids(text: str) -> str:
    """A gap statement without the run of evidence ids the model put at its end ("... underexplored. E01-2,
    E01-3" -> "... underexplored."); the ids themselves are the idea's ``gap_evidence_ids``."""
    cleaned = _TRAILING_EVIDENCE_IDS_RE.sub("", text).rstrip()
    if not cleaned:
        return text
    return cleaned if cleaned.endswith((".", "!", "?")) else cleaned + "."


# =========================================================================== versions
@dataclass(frozen=True)
class VersionInfo:
    version_id: str
    chain: str | None
    strategy: str
    round: int
    accepted: bool
    parent_id: str | None
    created_at: datetime
    chain_final: bool = False
    chain_status: str | None = None

    @property
    def label(self) -> str:
        """What the version is called on the pages (:func:`papertrail.ui.wording.version_label`)."""
        return wording.version_label(
            self.version_id, strategy=self.strategy, accepted=self.accepted, final=self.chain_final
        )

    @property
    def short_label(self) -> str:
        return wording.short_version_label(self.version_id, strategy=self.strategy)


@dataclass(frozen=True)
class VersionCatalog:
    versions: tuple[VersionInfo, ...]
    reports: Mapping[str, LoopReport]
    problems: tuple[str, ...] = ()

    def ids(self) -> list[str]:
        return [v.version_id for v in self.versions]

    def get(self, version_id: str) -> VersionInfo | None:
        return next((v for v in self.versions if v.version_id == version_id), None)

    def label(self, version_id: str | None) -> str:
        """The page's name of a version; an id that is not archived is named from the id alone."""
        if not version_id:
            return "no version"
        info = self.get(version_id)
        return info.label if info is not None else wording.version_label(version_id)

    def short_label(self, version_id: str) -> str:
        info = self.get(version_id)
        return info.short_label if info is not None else wording.short_version_label(version_id)


def loop_reports(store: RunStore) -> tuple[dict[str, LoopReport], list[str]]:
    reports: dict[str, LoopReport] = {}
    problems: list[str] = []
    folder = store.path(CHAINS_DIR)
    if not folder.is_dir():
        return reports, problems
    for chain_folder in sorted(folder.iterdir(), key=lambda p: chain_sort_key(p.name)):
        if not (chain_folder / LOOP_REPORT_FILE).is_file():
            continue
        try:
            reports[chain_folder.name] = store.read_json(loop_report_path(chain_folder.name), LoopReport)
        except (OSError, ValueError, ArchiveError) as exc:
            problems.append(f"chains/{chain_folder.name}/{LOOP_REPORT_FILE} cannot be read: {exc}")
    return reports, problems


def read_version(store: RunStore, version_id: str) -> DraftVersion:
    """Any archived version: v0, a chain version or a human edit (the text hash is checked on reading)."""
    if version_id == run_data.V0_ID:
        return run_data.read_v0(store)
    chain = chain_of(version_id)
    if chain is None:
        raise FileNotFoundError(f"{version_id!r} is not a version id of run {store.run_id}")
    return store.read_version(version_id, folder=chain_versions_folder(chain))


def version_catalog(store: RunStore) -> VersionCatalog:
    """v0 and every archived version of every chain (trial chains and human edits included), in the order the
    version picker shows them."""
    reports, problems = loop_reports(store)
    versions: list[VersionInfo] = []
    if run_data.v0_exists(store):
        v0 = run_data.read_v0(store)
        versions.append(
            VersionInfo("v0", None, v0.strategy, v0.round, v0.accepted, v0.parent_id, v0.created_at)
        )
    for chain in chain_names(store.root):
        folder = store.path(chain_versions_folder(chain))
        if not folder.is_dir():
            continue
        report = reports.get(chain)
        found = []
        for path in folder.glob("*.json"):
            try:
                version = store.read_version(path.stem, folder=chain_versions_folder(chain))
            except (OSError, ValueError, ArchiveError) as exc:
                problems.append(f"{store.relative(path)} cannot be read: {exc}")
                continue
            found.append(
                VersionInfo(
                    version.version_id,
                    chain,
                    version.strategy,
                    version.round,
                    version.accepted,
                    version.parent_id,
                    version.created_at,
                    chain_final=report is not None
                    and report.status == "done"
                    and report.final_version_id == version.version_id,
                    chain_status=report.status if report is not None else None,
                )
            )
        versions.extend(sorted(found, key=lambda v: (v.round, v.version_id)))
    return VersionCatalog(tuple(versions), reports, tuple(problems))


def final_choice(store: RunStore, catalog: VersionCatalog) -> tuple[str | None, str | None, str]:
    """(final version id, the chain it belongs to, how that was decided): ``report.json`` (finalize, step
    11) first, then the finished chain of the configured strategy, then the only finished main chain;
    otherwise v0. Human edits are never "final" by themselves. The chain is None when no revision is behind
    the choice."""
    if store.exists(FINALIZE_REPORT_FILE):
        try:
            data = store.read_json(FINALIZE_REPORT_FILE)
        except (OSError, ValueError, ArchiveError) as exc:
            return None, None, f"{FINALIZE_REPORT_FILE} cannot be read ({exc})"
        final = data.get("final_version_id") if isinstance(data, dict) else None
        if isinstance(final, str) and catalog.get(final) is not None:
            chain = data.get("chain")
            known = chain if isinstance(chain, str) and chain in catalog.reports else None
            return final, known, f"{FINALIZE_REPORT_FILE} (written by finalize) names {final}"
    try:
        strategy = config.style_strategy()
    except ValueError:
        strategy = config.DEFAULT_STYLE_STRATEGY
    done = {c: r for c, r in catalog.reports.items() if r.status == "done" and c in ("O", "H", "R", "G")}
    if strategy in done:
        report = done[strategy]
        how = f"final version of chain {strategy} (the configured strategy)"
        return report.final_version_id, strategy, how
    main = [c for c in done if c in config.STYLE_STRATEGIES]
    if len(main) == 1:
        report = done[main[0]]
        how = f"final version of chain {main[0]} (the only finished main chain)"
        return report.final_version_id, main[0], how
    if catalog.get("v0") is not None:
        return "v0", None, "no finished revision chain yet: v0"
    return None, None, "the run has no draft yet"


def final_version_id(store: RunStore, catalog: VersionCatalog) -> tuple[str | None, str]:
    """The version the pipeline counts as final, and how that was decided (:func:`final_choice`)."""
    final, _chain, how = final_choice(store, catalog)
    return final, how


def latest_hand_edit_id(catalog: VersionCatalog) -> str | None:
    """The most recent hand edit (``human-v<k>``), or None when nobody edited the run by hand."""
    edits = [v for v in catalog.versions if v.chain == HUMAN_CHAIN and v.accepted]
    return max(edits, key=lambda v: v.created_at).version_id if edits else None


def ancestry(catalog: VersionCatalog, version_id: str) -> list[str]:
    """``version_id`` and its parents up to v0 (or the first parent that is not archived)."""
    chain: list[str] = []
    current: str | None = version_id
    while current and current not in chain:
        chain.append(current)
        info = catalog.get(current)
        current = info.parent_id if info is not None else None
    return chain


# =========================================================================== sentences and citations
@dataclass(frozen=True)
class SentenceView:
    sid: str  # "<block id>-s<n>"
    section: str
    block_id: str
    text: str
    keys: tuple[str, ...]
    number: int  # 1, 2, ... for the cited sentences of the version; 0 for an uncited one


@dataclass(frozen=True)
class ParagraphView:
    block_id: str
    text: str
    sentences: tuple[SentenceView, ...]


def version_paragraphs(version: DraftVersion) -> dict[str, list[ParagraphView]]:
    """Every paragraph of the version as sentences, cited sentences numbered in reading order."""
    result: dict[str, list[ParagraphView]] = {}
    number = 0
    for section in version.sections:
        paragraphs = []
        for block in section.blocks:
            sentences = []
            for position, sentence in enumerate(split_sentences(block.text), start=1):
                keys = tuple(dict.fromkeys(cite_keys(sentence)))
                if keys:
                    number += 1
                sentences.append(
                    SentenceView(
                        sid=f"{block.id}-s{position}",
                        section=section.name,
                        block_id=block.id,
                        text=sentence,
                        keys=keys,
                        number=number if keys else 0,
                    )
                )
            paragraphs.append(ParagraphView(block.id, block.text, tuple(sentences)))
        result[section.name] = paragraphs
    return result


@dataclass(frozen=True)
class SupportInfo:
    """A support-audit verdict on one exact wording of a cited sentence."""

    verdict: str
    reason: str | None
    where: str
    spot_check: bool = False
    chain: str | None = None  # the revision whose check judged this wording; None: the first draft's check
    round: int | None = None
    repaired: bool = False  # the sentence was repaired during the first draft's source check


def support_index(store: RunStore) -> dict[str, SupportInfo]:
    """Normalised sentence -> its support-audit verdict: v0's audit (``audit/support_v0.json``) and the audits
    of new and reworded sentences in strategy-H chains (``chains/<chain>/audit/revision_r<k>.json``)."""
    index: dict[str, SupportInfo] = {}
    if store.exists(SUPPORT_AUDIT_FILE):
        data = store.read_json(SUPPORT_AUDIT_FILE)
        for entry in data.get("v0_sentences", []) if isinstance(data, dict) else []:
            origin = entry.get("origin") or "draft"
            label = "support audit of v0" + (
                " (sentence repaired during fact-checking)" if origin == "repair" else ""
            )
            index.setdefault(
                norm(entry.get("text", "")),
                SupportInfo(
                    entry.get("verdict", "?"),
                    entry.get("reason"),
                    label,
                    bool(entry.get("spot_check")),
                    repaired=origin == "repair",
                ),
            )
    folder = store.path(CHAINS_DIR)
    if folder.is_dir():
        for chain_folder in sorted(folder.iterdir()):
            audit_folder = chain_folder / "audit"
            if not audit_folder.is_dir():
                continue
            for path in sorted(audit_folder.glob("revision_r*.json")):
                try:
                    data = json.loads(path.read_bytes().decode("utf-8-sig"))
                except (OSError, ValueError):
                    continue
                sections = data.get("sections") if isinstance(data, dict) else None
                if not isinstance(sections, dict):
                    continue  # O, G and human audits have pairs, not per-sentence support verdicts
                round_number = data.get("round")
                for section in sections.values():
                    for entry in section.get("support_audit", []) if isinstance(section, dict) else []:
                        record = entry.get("record") or {}
                        index.setdefault(
                            norm(entry.get("sentence", "")),
                            SupportInfo(
                                record.get("verdict", "?"),
                                record.get("reason"),
                                f"support audit of chain {chain_folder.name}, round {round_number} "
                                "(strategy H)",
                                record.get("verdict") == "partial",
                                chain=chain_folder.name,
                                round=round_number if isinstance(round_number, int) else None,
                            ),
                        )
    return index


@dataclass(frozen=True)
class NewSentence:
    """A sentence that a strategy-H round added or reworded (``chains/<chain>/new_sentences/r<k>.json``)."""

    text: str
    kind: str  # "added" or "reworded"
    keys: tuple[str, ...]
    verdict: str | None
    reason: str | None
    evidence: tuple[str, ...]
    chain: str
    round: int


def new_sentences(store: RunStore, chain: str, up_to_round: int) -> dict[str, NewSentence]:
    """Normalised text -> record of every sentence added or reworded by rounds 1..``up_to_round`` of a
    chain."""
    found: dict[str, NewSentence] = {}
    for number in range(1, up_to_round + 1):
        relpath = f"{CHAINS_DIR}/{chain}/new_sentences/r{number}.json"
        if not store.exists(relpath):
            continue
        data = store.read_json(relpath)
        for entries in (data.get("sections") or {}).values():
            for entry in entries:
                found[norm(entry.get("text", ""))] = NewSentence(
                    text=entry.get("text", ""),
                    kind=entry.get("kind", "reworded"),
                    keys=tuple(entry.get("keys", [])),
                    verdict=entry.get("verdict"),
                    reason=entry.get("reason"),
                    evidence=tuple(entry.get("evidence", [])),
                    chain=chain,
                    round=number,
                )
    return found


@dataclass(frozen=True)
class Origin:
    """Which version introduced a wording, and the decision that let it in (None for v0's own text)."""

    version_id: str
    strategy: str
    decision: BlockDecision | None


def contains_sentence(version: DraftVersion, sentence: str) -> bool:
    target = norm(sentence)
    return any(
        norm(s) == target
        for section in version.sections
        for p in split_paragraphs(section.text)
        for s in split_sentences(p)
    )


def sentence_origin(
    versions: Mapping[str, DraftVersion], catalog: VersionCatalog, version_id: str, sentence: SentenceView
) -> Origin | None:
    """Walk up from ``version_id`` to the first version whose parent does not hold the sentence: that version
    introduced the wording. ``versions`` maps ids to loaded versions (missing parents end the walk)."""
    path = ancestry(catalog, version_id)
    introducer = None
    for current, parent in zip(path, [*path[1:], None], strict=True):
        version = versions.get(current)
        if version is None or not contains_sentence(version, sentence.text):
            break
        introducer = current
        if parent is None or parent not in versions or not contains_sentence(versions[parent], sentence.text):
            break
    if introducer is None:
        return None
    version = versions[introducer]
    decision = next(
        (
            d
            for d in version.block_decisions
            if d.accepted
            and (d.target == f"section:{sentence.section}" or d.target.startswith(f"{sentence.section}-p"))
        ),
        None,
    )
    return Origin(introducer, version.strategy, decision)


@dataclass(frozen=True)
class CitedSource:
    key: str
    title: str | None
    url: str | None
    year: int | None
    venue: str | None
    evidence: tuple[Evidence, ...]


def cited_sources(
    keys: Sequence[str], sources: Sequence[Source], evidence: Sequence[Evidence]
) -> list[CitedSource]:
    by_key = {s.key: s for s in sources}
    grouped = verified_evidence_by_source(evidence)
    result = []
    for key in keys:
        source = by_key.get(key)
        result.append(
            CitedSource(
                key=key,
                title=source.title if source else None,
                url=source.url if source else None,
                year=source.year if source else None,
                venue=source.venue if source else None,
                evidence=tuple(grouped.get(key, [])),
            )
        )
    return result


# =========================================================================== comparing versions
DiffKind = Literal["same", "changed", "removed", "added"]


@dataclass(frozen=True)
class DiffRow:
    kind: DiffKind
    before: str | None
    after: str | None


def sentences_of(text: str) -> list[str]:
    return [s for p in split_paragraphs(text) for s in split_sentences(p)]


def sentence_diff(before: str, after: str) -> list[DiffRow]:
    """Sentence-by-sentence comparison of two texts (whitespace aside): unchanged, changed (paired in order),
    removed and added sentences, in reading order."""
    old, new = sentences_of(before), sentences_of(after)
    matcher = difflib.SequenceMatcher(a=[norm(s) for s in old], b=[norm(s) for s in new], autojunk=False)
    rows: list[DiffRow] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            rows.extend(
                DiffRow("same", old[i], new[j]) for i, j in zip(range(i1, i2), range(j1, j2), strict=True)
            )
            continue
        left, right = old[i1:i2], new[j1:j2]
        paired = min(len(left), len(right))
        rows.extend(DiffRow("changed", left[k], right[k]) for k in range(paired))
        rows.extend(DiffRow("removed", s, None) for s in left[paired:])
        rows.extend(DiffRow("added", None, s) for s in right[paired:])
    return rows


@dataclass(frozen=True)
class DecisionView:
    """One work item of a revision round (or one human edit): accepted or rejected, why, and for a rejected
    candidate its text from ``chains/<chain>/rejected/``."""

    version_id: str | None
    chain: str
    round: int
    target: str
    section: str
    accepted: bool
    reasons: tuple[str, ...]
    codes: tuple[str, ...]
    candidate: str | None = None
    original: str | None = None
    rejected_file: str | None = None
    meaning_check: str | None = None  # verdict of the meaning check on record ("pass", "fail"), if any


def meaning_verdict(guard: Mapping[str, Any] | None) -> str | None:
    """The verdict of the meaning check recorded with a decision: ``audit`` (targeted edits, generic and full
    rewrites, hand edits) or ``revision_audit`` (the humanizer agent); None when none was recorded."""
    for name in ("audit", "revision_audit"):
        record = (guard or {}).get(name)
        if isinstance(record, Mapping) and isinstance(record.get("verdict"), str):
            return str(record["verdict"])
    return None


def section_of_target(target: str) -> str:
    if target.startswith("section:"):
        return target.split(":", 1)[1]
    return target.rsplit("-p", 1)[0]


def _rejected_text(
    store: RunStore, chain: str, number: int, target: str
) -> tuple[str | None, str | None, str | None]:
    relpath = f"{CHAINS_DIR}/{chain}/rejected/r{number}-{target.replace(':', '-')}.json"
    if not store.exists(relpath):
        return None, None, None
    data = store.read_json(relpath)
    candidate = data.get("candidate", data.get("submitted"))
    return candidate, data.get("original"), relpath


def chain_decisions(
    store: RunStore, report: LoopReport, up_to_round: int | None = None
) -> list[DecisionView]:
    """Every work item of every round of a chain (up to ``up_to_round``), with the rejected candidates'
    texts."""
    result = []
    for record in report.rounds:
        if up_to_round is not None and record.round > up_to_round:
            continue
        for decision in record.decisions:
            codes = tuple((decision.guard or {}).get("reason_codes", []))
            candidate = original = relpath = None
            if not decision.accepted:
                candidate, original, relpath = _rejected_text(
                    store, report.chain, record.round, decision.target
                )
            result.append(
                DecisionView(
                    version_id=record.version_id,
                    chain=report.chain,
                    round=record.round,
                    target=decision.target,
                    section=section_of_target(decision.target),
                    accepted=decision.accepted,
                    reasons=tuple(decision.reasons),
                    codes=codes,
                    candidate=candidate,
                    original=original,
                    rejected_file=relpath,
                    meaning_check=meaning_verdict(decision.guard),
                )
            )
    return result


def edits_between(
    store: RunStore,
    catalog: VersionCatalog,
    versions: Mapping[str, DraftVersion],
    before_id: str,
    after_id: str,
) -> list[DecisionView]:
    """The work items behind the change from ``before_id`` to ``after_id``: for every version on the path from
    ``after_id`` up to (not including) ``before_id``, the decisions of its round (a chain version: every work
    item of that round of its chain, rejected ones with their candidate text; a human edit: its own
    decision)."""
    path = ancestry(catalog, after_id)
    if before_id in path:
        path = path[: path.index(before_id)]
    result: list[DecisionView] = []
    for version_id in reversed(path):
        info = catalog.get(version_id)
        version = versions.get(version_id)
        if info is None or version is None or info.chain is None:
            continue
        report = catalog.reports.get(info.chain)
        if report is not None:
            result.extend(d for d in chain_decisions(store, report) if d.round == info.round)
            continue
        for decision in version.block_decisions:
            result.append(
                DecisionView(
                    version_id=version_id,
                    chain=info.chain,
                    round=info.round,
                    target=decision.target,
                    section=section_of_target(decision.target),
                    accepted=decision.accepted,
                    reasons=tuple(decision.reasons),
                    codes=tuple((decision.guard or {}).get("reason_codes", [])),
                    meaning_check=meaning_verdict(decision.guard),
                )
            )
    return result


# =========================================================================== style diagnostics
def chain_series(report: LoopReport) -> list[dict[str, Any]]:
    """One point per version of a chain for the density line: v0 (round 0) and every round's version, with
    whether the round was accepted. Rounds that wrote no version have no point."""
    points = [{"Round": 0, "Version": report.start_version_id, "D": report.start.density, "Accepted": True}]
    for record in report.rounds:
        if record.score_after is not None and record.version_id:
            points.append(
                {
                    "Round": record.round,
                    "Version": record.version_id,
                    "D": record.score_after.density,
                    "Accepted": bool(record.version_accepted),
                }
            )
    return points


def category_table(report: LoopReport) -> dict[str, list[Any]]:
    """Weighted findings per category for v0 and every scored version of a chain (columns: Category, then one
    column per version)."""
    scores = [report.start] + [r.score_after for r in report.rounds if r.score_after is not None]
    categories = list(dict.fromkeys(name for score in scores for name in score.by_category))
    table: dict[str, list[Any]] = {"Category": categories}
    for score in scores:
        table[score.version_id] = [score.by_category.get(name, 0.0) for name in categories]
    return table


def round_rows(report: LoopReport) -> list[dict[str, Any]]:
    rows = []
    for record in report.rounds:
        rows.append(
            {
                "Round": record.round,
                "From": record.parent_id,
                "Outcome": record.outcome,
                "D before": round(record.score_before.density, 2),
                "D after": round(record.score_after.density, 2) if record.score_after else None,
                "Change": f"{-record.relative_drop:+.1%}" if record.relative_drop is not None else "",
                "Work items": len(record.work_items),
                "Accepted": record.accepted,
                "Rejected": record.rejected,
                "Rejection reasons": ", ".join(f"{k} x{v}" for k, v in record.rejection_reasons.items()),
                "Version": record.version_id or "",
                "Cost (USD)": record.cost_usd,
                "Model calls": record.model_calls,
            }
        )
    return rows


# =========================================================================== strategy H traces
def agent_trace(store: RunStore, chain: str, section: str) -> list[dict[str, Any]]:
    relpath = f"{CHAINS_DIR}/{chain}/agent_traces/{section}.jsonl"
    return store.read_jsonl(relpath, missing_ok=True) if store.exists(relpath) else []


def trace_rows(lines: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The agent's model turns and tool calls as table rows (tool, arguments, result, score)."""
    rows = []
    for line in lines:
        if line.get("type") == "turn":
            rows.append(
                {
                    "Round": line.get("round"),
                    "Step": f"turn {line.get('turn')}",
                    "Tool": ", ".join(line.get("tool_calls") or []) or "(no tool)",
                    "Arguments": "",
                    "Result": ("cache hit" if line.get("cache_hit") else f"${line.get('cost_usd', 0):.4f}")
                    + (f"; {line.get('status')}" if line.get("status") not in (None, "ok") else ""),
                    "Score": None,
                }
            )
        elif line.get("type") == "tool":
            flags = [
                f
                for f, on in (
                    ("refused", line.get("refused")),
                    ("not counted", not line.get("counted", True)),
                )
                if on
            ]
            rows.append(
                {
                    "Round": line.get("round"),
                    "Step": f"call {line.get('call')}",
                    "Tool": str(line.get("tool")) + (f" ({', '.join(flags)})" if flags else ""),
                    "Arguments": json.dumps(line.get("args", {}), ensure_ascii=False)[:300],
                    "Result": json.dumps(line.get("result", {}), ensure_ascii=False)[:300],
                    "Score": line.get("score"),
                }
            )
    return rows


# =========================================================================== costs
def read_calls(store: RunStore) -> list[CallRecord]:
    return store.read_jsonl(CALLS_FILE, CallRecord, missing_ok=True)


def cost_rows(calls: Sequence[CallRecord]) -> list[dict[str, Any]]:
    """Model calls grouped by node and model: calls, cache hits, tokens and cost (from ``calls.jsonl``)."""
    groups: dict[tuple[str, str], dict[str, Any]] = {}
    for call in calls:
        row = groups.setdefault(
            (call.node, call.model),
            {
                "Node": call.node,
                "Model": call.model,
                "Calls": 0,
                "Cache hits": 0,
                "Failed": 0,
                "Input tokens": 0,
                "Output tokens": 0,
                "Cost (USD)": 0.0,
            },
        )
        row["Calls"] += 1
        row["Cache hits"] += int(call.cache_hit)
        row["Failed"] += int(call.status not in ("ok", "usage_missing"))
        row["Input tokens"] += call.input_tokens or 0
        row["Output tokens"] += call.output_tokens or 0
        row["Cost (USD)"] += call.cost_usd
    rows = sorted(groups.values(), key=lambda r: (-r["Cost (USD)"], r["Node"]))
    for row in rows:
        row["Cost (USD)"] = round(row["Cost (USD)"], 6)
    return rows


# =========================================================================== export
def source_key_list(version: DraftVersion, sources: Sequence[Source]) -> str:
    """The sources a version cites, as a Markdown list (``[@S01]: title, authors, year, venue, link``)."""
    used = list(dict.fromkeys(key for section in version.sections for key in cite_keys(section.text)))
    by_key = {s.key: s for s in sources}
    lines = []
    for key in used:
        source = by_key.get(key)
        if source is None:
            lines.append(f"- [@{key}]: (not a source of this run)")
            continue
        authors = ", ".join(source.authors[:3]) + (" et al." if len(source.authors) > 3 else "")
        details = ", ".join(str(part) for part in (authors, source.year, source.venue) if part)
        lines.append(
            f"- [@{key}]: {source.title}" + (f". {details}" if details else "") + f". <{source.url}>"
        )
    return "\n".join(lines)


def version_markdown_for_download(version: DraftVersion, sources: Sequence[Source], title: str | None) -> str:
    """A version as one Markdown file: the paper title, the six sections as archived (citation markers
    ``[@Sxx]``), and the list of the sources it cites. The numbered reference list of a finished run is
    ``final.md``, written by finalize."""
    head = f"# {title}\n\n" if title else ""
    keys = source_key_list(version, sources)
    tail = "\n## Sources cited (keys)\n\n" + keys + "\n" if keys else ""
    return (
        head + f"<!-- PaperTrail version {version.version_id} ({version.strategy}); citation markers as "
        "archived -->\n\n" + version.markdown + tail
    )


def plan_title(store: RunStore) -> str | None:
    if not store.exists(PLAN_FILE):
        return None
    try:
        data = store.read_json(PLAN_FILE)
    except (OSError, ValueError):
        return None
    title = data.get("title") if isinstance(data, dict) else None
    return title if isinstance(title, str) else None


# =========================================================================== briefs
@dataclass(frozen=True)
class ExampleBrief:
    label: str
    brief: Brief
    meta: TaskMeta


def example_briefs() -> list[ExampleBrief]:
    """The three example briefs of the Start page, from the task files in ``eval/tasks/dev/``."""
    examples = []
    for label, relpath in EXAMPLE_TASKS:
        brief, meta = load_task(config.TASKS_DIR / relpath)
        examples.append(ExampleBrief(label, brief, meta))
    return examples


@dataclass
class BriefCheck:
    brief: Brief | None
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.brief is not None and not self.problems


def check_brief(
    *,
    area: str,
    given_idea: str = "",
    target_venue: str = "",
    year_from: str = "",
    constraints: str = "",
    today: date | None = None,
) -> BriefCheck:
    """A brief from the form fields, or the problems in words a person understands."""
    problems: list[str] = []
    if not area.strip():
        problems.append(
            "Research area is empty. Describe the field in a few words, for example 'Short-horizon "
            "Bitcoin return forecasting with machine learning'."
        )
    elif len(area.split()) < 2:
        problems.append(
            f"Research area '{area.strip()}' is a single word. Add a few words about the task, the data "
            "or the method so the literature search has something to work with."
        )
    year: int | None = None
    if year_from.strip():
        try:
            year = int(year_from.strip())
        except ValueError:
            problems.append(f"'Papers from year' must be a year such as 2018, not '{year_from.strip()}'.")
        else:
            current = (today or date.today()).year
            if not 1900 <= year <= current:
                problems.append(f"'Papers from year' must be between 1900 and {current}, not {year}.")
    lines = [line.strip(" -*\t") for line in constraints.splitlines()]
    if problems:
        return BriefCheck(None, problems)
    try:
        brief = Brief(
            area=area,
            given_idea=given_idea or None,
            target_venue=target_venue or None,
            year_from=year,
            constraints=[line for line in lines if line],
        )
    except ValidationError as exc:
        names = {"area": "Research area", "given_idea": "Your idea", "target_venue": "Target venue"}
        for error in exc.errors():
            where = names.get(str(error["loc"][0]) if error["loc"] else "", "Brief")
            message = str(error.get("msg", "invalid value")).removeprefix("Value error, ")
            problems.append(f"{where}: {message}.")
        return BriefCheck(None, problems)
    return BriefCheck(brief, [])


# =========================================================================== step 12B: what changed, in words
#: A citation marker with what may be glued to it, or any other run of non-space characters.
_TOKEN_RE = re.compile(r"\S+")


def citation_numbers(*versions: DraftVersion | None) -> dict[str, int]:
    """Source key -> its number, in order of first appearance in the given versions (the later versions only
    add keys the earlier ones do not cite). With one version this is the numbering of the exported paper."""
    order: dict[str, None] = {}
    for version in versions:
        if version is not None:
            for key in citation_order(version.sections):
                order.setdefault(key, None)
    return {key: number for number, key in enumerate(order, start=1)}


def with_numbers(text: str, numbers: Mapping[str, int]) -> str:
    """``text`` with its citation markers as numbers (``[@S03; @S01]`` -> ``[1, 2]``). A key without a number
    keeps its marker (it is shown as it is, never dropped)."""
    known = {key: number for key, number in numbers.items()}
    missing = [key for key in cite_keys(text) if key not in known]
    if missing:
        return text
    return numbered_text(text, known)


@dataclass(frozen=True)
class ParagraphPair:
    """One paragraph before and after: unchanged, changed, only in the earlier or only in the later version.
    ``number`` is its place in the later version's section (in the earlier one's for a removed paragraph)."""

    section: str
    number: int
    kind: DiffKind
    before: str | None
    after: str | None

    @property
    def title(self) -> str:
        return f"{wording.section_title(self.section)}, paragraph {self.number}"


def _blocks(version: DraftVersion | None, name: str) -> list[str]:
    section = version.section(name) if version is not None else None
    return [block.text for block in section.blocks] if section is not None else []


def paragraph_pairs(
    before: DraftVersion | None, after: DraftVersion | None, name: str
) -> list[ParagraphPair]:
    """The paragraphs of one section paired between two versions (whitespace aside): equal paragraphs stay
    together; between them, changed paragraphs are paired in order and the rest is removed or added."""
    old, new = _blocks(before, name), _blocks(after, name)
    matcher = difflib.SequenceMatcher(a=[norm(p) for p in old], b=[norm(p) for p in new], autojunk=False)
    pairs: list[ParagraphPair] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            pairs.extend(
                ParagraphPair(name, j + 1, "same", old[i], new[j])
                for i, j in zip(range(i1, i2), range(j1, j2), strict=True)
            )
            continue
        paired = min(i2 - i1, j2 - j1)
        pairs.extend(
            ParagraphPair(name, j1 + k + 1, "changed", old[i1 + k], new[j1 + k]) for k in range(paired)
        )
        pairs.extend(ParagraphPair(name, i + 1, "removed", old[i], None) for i in range(i1 + paired, i2))
        pairs.extend(ParagraphPair(name, j + 1, "added", None, new[j]) for j in range(j1 + paired, j2))
    return pairs


WordOp = Literal["same", "removed", "added"]


def word_diff(before: str, after: str) -> list[tuple[WordOp, str]]:
    """Word-by-word comparison of two texts: runs of words that stayed, were removed or were added, in
    reading order (a replaced run is its removed words followed by the added ones)."""
    old, new = _TOKEN_RE.findall(before), _TOKEN_RE.findall(after)
    matcher = difflib.SequenceMatcher(a=old, b=new, autojunk=False)
    runs: list[tuple[WordOp, str]] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            runs.append(("same", " ".join(old[i1:i2])))
            continue
        if i2 > i1:
            runs.append(("removed", " ".join(old[i1:i2])))
        if j2 > j1:
            runs.append(("added", " ".join(new[j1:j2])))
    return runs


def _table_cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def pair_markdown(pair: ParagraphPair, before_label: str, after_label: str) -> str:
    """One paragraph before and after as a Markdown table with two columns, for a report."""
    return (
        f"**{pair.title}**\n\n"
        f"| Before: {_table_cell(before_label)} | After: {_table_cell(after_label)} |\n"
        "|---|---|\n"
        f"| {_table_cell(pair.before or '(no such paragraph)')} "
        f"| {_table_cell(pair.after or '(no such paragraph)')} |\n"
    )


def number_counts(text: str) -> Counter[str]:
    """The numbers of a text as the quality guard counts them (citation markers left out, thousands separators
    dropped)."""
    return Counter(n.replace(",", "") for n in NUMBER_RE.findall(strip_citations(text)))


def version_text(version: DraftVersion) -> str:
    return "\n\n".join(section.text for section in version.sections)


def version_words(version: DraftVersion) -> int:
    """Words of a version, counted like the style score counts them (citation markers left out)."""
    return sum(word_count(section.text) for section in version.sections)


@dataclass(frozen=True)
class PaperSummary:
    """The numbers of the summary card on Draft & Revise; every one is read or counted from the archive."""

    draft_words: int
    cited_sentences: int | None  # cited sentences of the first draft that were checked; None: no record
    verdicts: Mapping[str, int] | None
    final_id: str | None
    chain: str | None  # the revision behind the final version; None: none ran
    strategy: str | None
    rounds: int
    stop_reason: str | None
    min_gain: float | None
    sentences_total: int  # sentences of the final version
    sentences_rewritten: int  # of them, sentences that are not in the first draft
    score_before: float | None
    score_after: float | None
    numbers_dropped: int  # numbers of the first draft that the final version no longer has
    citations_dropped: int
    accepted_edits: int
    meaning_passed: int  # accepted edits whose meaning check is on record as passed
    rejected_edits: int


def support_summary(store: RunStore) -> tuple[int | None, dict[str, int] | None]:
    """(cited sentences of the first draft that were checked, verdict -> count) from the support audit's own
    summary; (None, None) when the audit has no record."""
    if not store.exists(SUPPORT_AUDIT_FILE):
        return None, None
    try:
        summary = store.read_json(SUPPORT_AUDIT_FILE).get("summary")
    except (OSError, ValueError, AttributeError):
        return None, None
    if isinstance(summary, dict) and isinstance(summary.get("v0_verdicts"), dict):
        verdicts = {str(k): int(v) for k, v in summary["v0_verdicts"].items()}
        count = summary.get("v0_cited_sentences")
        return (int(count) if isinstance(count, int) else sum(verdicts.values())), verdicts
    entries = store.read_json(SUPPORT_AUDIT_FILE).get("v0_sentences")
    if not isinstance(entries, list):
        return None, None
    counted = Counter(str(entry.get("verdict", "?")) for entry in entries if isinstance(entry, dict))
    return len(entries), dict(counted)


def paper_summary(
    store: RunStore, catalog: VersionCatalog, versions: Mapping[str, DraftVersion]
) -> PaperSummary | None:
    """The summary of the paper: its first draft, the revision behind its final version and the checks on
    the edits that were kept. ``versions`` holds v0 and the final version (:func:`final_choice`). None without
    a first draft."""
    v0 = versions.get("v0")
    if v0 is None:
        return None
    final_id, chain, _how = final_choice(store, catalog)
    final = versions.get(final_id) if final_id else None
    if final is None:
        final_id, final = "v0", v0
    report = catalog.reports.get(chain) if chain else None
    checked, verdicts = support_summary(store)
    rows = [
        row
        for name in dict.fromkeys(s.name for s in (*v0.sections, *final.sections))
        for row in sentence_diff(
            (v0.section(name).text if v0.section(name) else ""),
            (final.section(name).text if final.section(name) else ""),
        )
    ]
    # Edits of the rounds up to the final version count as kept; a rejected edit of any round is a rejection.
    decisions = chain_decisions(store, report) if report is not None else []
    info = catalog.get(final_id) if final_id else None
    kept_rounds = info.round if info is not None and info.chain == chain else 0
    accepted = [d for d in decisions if d.accepted and d.round <= kept_rounds]
    numbers_gone = number_counts(version_text(v0)) - number_counts(version_text(final))
    cites_gone = Counter(cite_keys(version_text(v0))) - Counter(cite_keys(version_text(final)))
    return PaperSummary(
        draft_words=version_words(v0),
        cited_sentences=checked,
        verdicts=verdicts,
        final_id=final_id,
        chain=chain,
        strategy=report.strategy if report is not None else None,
        rounds=len(report.rounds) if report is not None else 0,
        stop_reason=report.stop_reason if report is not None else None,
        min_gain=report.min_gain if report is not None else None,
        sentences_total=sum(1 for row in rows if row.after is not None),
        sentences_rewritten=sum(1 for row in rows if row.kind in ("changed", "added")),
        score_before=report.start.density if report is not None else None,
        score_after=report.final.density if report is not None else None,
        numbers_dropped=sum(numbers_gone.values()),
        citations_dropped=sum(cites_gone.values()),
        accepted_edits=len(accepted),
        meaning_passed=sum(1 for d in accepted if d.meaning_check == "pass"),
        rejected_edits=sum(1 for d in decisions if not d.accepted),
    )


def score_lines(catalog: VersionCatalog) -> tuple[dict[str, list[Any]], list[dict[str, Any]]]:
    """The AI-style score of every revision, round by round: (chart data: "Round" and one column per
    revision, padded with None; one summary per revision: its name, the values in order, whether each round's
    version was kept, the stop reason and the improvement rule)."""
    summaries: list[dict[str, Any]] = []
    for chain, report in catalog.reports.items():
        points = chain_series(report)
        name = wording.strategy_name(report.strategy)
        if chain != report.strategy:
            name += f" (experiment {chain})"
        summaries.append(
            {
                "chain": chain,
                "name": name,
                "points": points,
                "status": report.status,
                "stop_reason": report.stop_reason,
                "min_gain": report.min_gain,
            }
        )
    longest = max((len(item["points"]) for item in summaries), default=0)
    chart: dict[str, list[Any]] = {"Round": list(range(longest))}
    for item in summaries:
        by_round = {point["Round"]: round(point["D"], 2) for point in item["points"]}
        chart[item["name"]] = [by_round.get(number) for number in range(longest)]
    return chart, summaries


@dataclass(frozen=True)
class StyleExample:
    """One flagged pattern of a version: where it is, what was flagged and the linter's hint."""

    section: str
    category: str
    match: str
    hint: str
    weight: float
    paragraph: int = -1  # 0-based paragraph of the section; -1: the flag is about the section as a whole
    sentence: int = -1  # 0-based sentence of that paragraph; -1: none


def _index(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return -1


def style_score_file(chain: str, version_id: str) -> str:
    return f"{CHAINS_DIR}/{chain}/scores/style_{version_id}.json"


def style_examples(store: RunStore, chain: str, version_id: str) -> list[StyleExample]:
    """The flagged patterns of a version as its revision recorded them (``chains/<chain>/scores/``); an empty
    list when that file does not exist."""
    relpath = style_score_file(chain, version_id)
    if not store.exists(relpath):
        return []
    try:
        findings = store.read_json(relpath).get("findings")
    except (OSError, ValueError, AttributeError):
        return []
    examples: list[StyleExample] = []
    for section, items in (findings or {}).items() if isinstance(findings, dict) else ():
        for item in items if isinstance(items, list) else ():
            if isinstance(item, dict) and float(item.get("weight") or 0) > 0:
                examples.append(
                    StyleExample(
                        section=str(section),
                        category=str(item.get("category", "")),
                        match=str(item.get("match", "")),
                        hint=str(item.get("hint", "")),
                        weight=float(item.get("weight") or 0),
                        paragraph=_index(item.get("paragraph")),
                        sentence=_index(item.get("sentence")),
                    )
                )
    return examples


# =========================================================================== a person's edit and its scores
PERSON_EDIT_DIR = "person_edit"
PERSON_EDIT_RECORD = f"{PERSON_EDIT_DIR}/record.json"
PERSON_EDIT_TEXT = f"{PERSON_EDIT_DIR}/edited.md"
#: The three texts of the comparison, in order: (key in the record, what the pages call it).
PERSON_EDIT_STAGES = (
    ("first_draft", "First draft"),
    ("revised", "After the automatic revision"),
    ("edited", "After the person's edit"),
)


@dataclass(frozen=True)
class DetectorScore:
    """GPTZero's three probabilities for one text (0-1) and its word count."""

    ai: float
    mixed: float
    human: float
    words: int | None = None

    @property
    def label(self) -> str:
        """The class with the highest probability, as GPTZero names it."""
        return max((("AI", self.ai), ("Mixed", self.mixed), ("Human", self.human)), key=lambda x: x[1])[0]


@dataclass(frozen=True)
class PersonEdit:
    """A person's rewrite of the final draft, kept with the paper (``person_edit/``): how much was rewritten
    and what GPTZero said about the first draft, the automatic revision and the person's text."""

    base_version_id: str
    sentences_total: int
    sentences_changed: int
    whole: Mapping[str, DetectorScore]  # stage key -> score of the whole paper
    sections: Mapping[str, Mapping[str, DetectorScore]]  # section -> stage key -> score
    text: str | None  # the edited paper (markdown), when it is kept too


def _detector_score(value: Any) -> DetectorScore | None:
    if not isinstance(value, dict):
        return None
    try:
        words = value.get("words")
        return DetectorScore(
            ai=float(value["ai"]),
            mixed=float(value["mixed"]),
            human=float(value["human"]),
            words=int(words) if words is not None else None,
        )
    except (KeyError, TypeError, ValueError):
        return None


def person_edit(root: Path) -> PersonEdit | None:
    """The person's edit kept in the paper's folder, or None when there is none or it cannot be read."""
    path = root / PERSON_EDIT_RECORD
    if not path.is_file():
        return None
    try:
        record: Any = json.loads(path.read_bytes().decode("utf-8-sig"))
        detector = record["gptzero"]
        whole = {key: _detector_score(detector["whole"].get(key)) for key, _ in PERSON_EDIT_STAGES}
        sections = {
            str(section): {key: _detector_score(scores.get(key)) for key, _ in PERSON_EDIT_STAGES}
            for section, scores in detector["sections"].items()
        }
        if any(score is None for score in whole.values()):
            return None
        if any(score is None for scores in sections.values() for score in scores.values()):
            return None
        text_path = root / PERSON_EDIT_TEXT
        return PersonEdit(
            base_version_id=str(record["base_version_id"]),
            sentences_total=int(record["sentences_total"]),
            sentences_changed=int(record["sentences_changed"]),
            whole=whole,  # type: ignore[arg-type]
            sections=sections,  # type: ignore[arg-type]
            text=text_path.read_bytes().decode("utf-8-sig") if text_path.is_file() else None,
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def category_rates(score: Any) -> dict[str, float]:
    """Flagged patterns per 1,000 words by symptom class (they add up to the version's AI-style score)."""
    words = score.words or 0
    if not words:
        return {}
    return {name: 1000 * float(value) / words for name, value in score.by_category.items()}


def claim_cards(store: RunStore, block_id: str) -> list[dict[str, Any]]:
    """The claim cards of a paragraph of the first draft, when a full rewrite listed them
    (``chains/<chain>/candidates/r<k>/<paragraph>.json``, the latest round of the first such revision)."""
    folder = store.path(CHAINS_DIR)
    if not folder.is_dir():
        return []
    for chain_folder in sorted(folder.iterdir(), key=lambda p: chain_sort_key(p.name)):
        rounds = sorted((chain_folder / "candidates").glob(f"r*/{block_id}.json"), reverse=True)
        for path in rounds:
            try:
                cards = json.loads(path.read_bytes().decode("utf-8-sig")).get("cards")
            except (OSError, ValueError, AttributeError):
                continue
            if isinstance(cards, list) and cards:
                return [card for card in cards if isinstance(card, dict)]
    return []


__all__ = [
    "EXAMPLE_TASKS",
    "FINALIZE_FILES",
    "ORIGIN_EXAMPLES",
    "ORIGIN_RUNS",
    "STYLE_LABEL",
    "BriefCheck",
    "CitedSource",
    "DecisionView",
    "DiffRow",
    "EventGroup",
    "ExampleBrief",
    "IdeasView",
    "NewSentence",
    "Origin",
    "PaperSummary",
    "ParagraphPair",
    "ParagraphView",
    "RunRef",
    "RunSummary",
    "SentenceView",
    "SourceRow",
    "StageRow",
    "StyleExample",
    "SupportInfo",
    "VersionCatalog",
    "VersionInfo",
    "agent_trace",
    "ancestry",
    "category_rates",
    "category_table",
    "chain_decisions",
    "chain_names",
    "chain_series",
    "check_brief",
    "citation_numbers",
    "cited_sources",
    "claim_cards",
    "cost_rows",
    "edits_between",
    "example_briefs",
    "final_choice",
    "final_version_id",
    "find_run",
    "folder_stamp",
    "group_events",
    "history_rows",
    "ideas_view",
    "latest_hand_edit_id",
    "meaning_verdict",
    "new_sentences",
    "next_step_for",
    "number_counts",
    "pair_markdown",
    "paper_summary",
    "paragraph_pairs",
    "plan_title",
    "read_calls",
    "read_events",
    "read_version",
    "replay_delays",
    "round_rows",
    "run_folders",
    "run_summary",
    "runs_stamp",
    "score_lines",
    "sentence_diff",
    "sentence_origin",
    "source_rows",
    "sources_and_evidence",
    "style_examples",
    "support_index",
    "support_summary",
    "trace_rows",
    "version_catalog",
    "version_markdown_for_download",
    "version_paragraphs",
    "version_text",
    "version_words",
    "with_numbers",
    "without_evidence_ids",
    "word_diff",
]
