"""The run's literature, ideas and chosen idea, read the way every stage after ``ideate`` needs them.

The scout and read stages own ``sources.json`` and ``evidence.json``. Their recorded output fingerprints are
what lets them be reused and resumed (SPEC §5), so no later stage rewrites those files. The novelty check of
the ideate stage (step 06) adds the closest prior work it found, as new sources with new keys, in files of
its own: ``novelty_sources.json`` and ``novelty_evidence.json`` (D-050).

Every stage after ideate (step 07's ``plan``, ``draft`` and ``verify``, the export) therefore reads the
literature through :func:`run_sources` and :func:`run_evidence`, never through the two scout files alone.
They return the union and check it: source keys and evidence ids are unique, every evidence item belongs
to a listed source, and the novelty files are exactly the ones the finished ideate stage wrote.

v0, the verified first draft (step 07), is read with :func:`read_v0`. It is frozen: once
``versions/v0.json`` exists, the plan, draft and verify stages refuse to run again with other inputs
(:class:`V0FrozenError`), so that ``plan.json`` and ``draft.json`` stay the files v0 was made from.
"""

from __future__ import annotations

from papertrail.schemas import DraftVersion, Evidence, Idea, IdeaChoice, Source, contract_context
from papertrail.store import VERSIONS_DIR, ArchiveError, RunStore, file_sha256

SOURCES_FILE = "sources.json"
EVIDENCE_FILE = "evidence.json"
NOVELTY_SOURCES_FILE = "novelty_sources.json"
NOVELTY_EVIDENCE_FILE = "novelty_evidence.json"
IDEAS_FILE = "ideas.json"
IDEA_FILE = "idea.json"
IDEATE_STAGE = "ideate"
LITERATURE_FILES = (SOURCES_FILE, EVIDENCE_FILE, NOVELTY_SOURCES_FILE, NOVELTY_EVIDENCE_FILE)
V0_ID = "v0"
V0_FILE = f"{VERSIONS_DIR}/{V0_ID}.json"
V0_MARKDOWN_FILE = f"{VERSIONS_DIR}/{V0_ID}.md"


class V0FrozenError(ArchiveError):
    """v0 exists already: the stages that made it do not run again with other inputs."""


def v0_exists(store: RunStore) -> bool:
    return store.exists(V0_FILE)


def read_v0(store: RunStore) -> DraftVersion:
    """The frozen v0 of the run (``versions/v0.json``; its text hash is checked on reading). Raises
    ``FileNotFoundError`` when the run has no v0 yet."""
    if not v0_exists(store):
        raise FileNotFoundError(
            f"run {store.run_id} has no {V0_FILE}: write it first "
            f"(`papertrail draft --run-id {store.run_id}`)"
        )
    return store.read_version(V0_ID)


def refuse_after_v0(store: RunStore, stage: str) -> None:
    """Raise :class:`V0FrozenError` when v0 exists (called by a stage of step 07 that cannot reuse its
    archived outputs, i.e. would produce new ones)."""
    if v0_exists(store):
        raise V0FrozenError(
            f"v0 of run {store.run_id} is frozen ({V0_FILE} exists) and the {stage} stage cannot reuse its "
            "archived outputs (its inputs changed since v0 was made). v0 and the files it was made from stay "
            "as they are; start a new run to make a different v0"
        )


def literature_sha256(store: RunStore) -> dict[str, str | None]:
    """SHA-256 of each file the run's sources and evidence come from (None for a file that does not exist):
    part of the input hash of every stage that reads :func:`run_sources` / :func:`run_evidence`."""
    return {name: file_sha256(store.path(name)) if store.exists(name) else None for name in LITERATURE_FILES}


def _check_novelty_file(store: RunStore, relpath: str) -> bool:
    """True when the novelty file exists and is what the finished ideate stage wrote; False when it does
    not exist. Raises when it exists but the stage did not finish or the file changed afterwards."""
    if not store.exists(relpath):
        return False
    record = store.read_manifest().stage_status.get(IDEATE_STAGE)
    if record is None or record.status != "done":
        state = "has not run" if record is None else f"is {record.status}"
        raise ArchiveError(
            f"{relpath} exists in run {store.run_id} but the ideate stage {state}: run "
            f"`papertrail ideate --run-id {store.run_id}` again"
        )
    expected = record.outputs.get(relpath)
    if expected is None or expected != file_sha256(store.path(relpath)):
        raise ArchiveError(
            f"{relpath} in run {store.run_id} is not the file the ideate stage wrote (missing from its "
            "outputs or changed afterwards)"
        )
    return True


def run_sources(store: RunStore) -> list[Source]:
    """The scout's sources followed by the novelty check's new sources (keys continue after the scout's)."""
    sources = list(store.read_json(SOURCES_FILE, list[Source]))
    if _check_novelty_file(store, NOVELTY_SOURCES_FILE):
        sources.extend(store.read_json(NOVELTY_SOURCES_FILE, list[Source]))
    seen: set[str] = set()
    for source in sources:
        if source.key in seen:
            raise ArchiveError(f"source key {source.key} appears twice in run {store.run_id}")
        seen.add(source.key)
    return sources


def run_evidence(store: RunStore) -> list[Evidence]:
    """The read stage's evidence followed by the evidence of the novelty check's new sources."""
    evidence = list(store.read_json(EVIDENCE_FILE, list[Evidence]))
    if _check_novelty_file(store, NOVELTY_EVIDENCE_FILE):
        evidence.extend(store.read_json(NOVELTY_EVIDENCE_FILE, list[Evidence]))
    keys = {source.key for source in run_sources(store)}
    seen: set[str] = set()
    for item in evidence:
        if item.id in seen:
            raise ArchiveError(f"evidence id {item.id} appears twice in run {store.run_id}")
        if item.source_key not in keys:
            raise ArchiveError(
                f"evidence {item.id} belongs to {item.source_key}, which is not a source of the run"
            )
        seen.add(item.id)
    return evidence


def run_ideas(store: RunStore) -> list[Idea]:
    """The candidate ideas (``ideas.json``), checked against the run's evidence."""
    return store.read_json(IDEAS_FILE, list[Idea], context=contract_context(evidence=run_evidence(store)))


def run_choice(store: RunStore) -> IdeaChoice:
    """The chosen idea (``idea.json``), checked against the run's evidence. Raises ``FileNotFoundError``
    when no idea has been picked yet."""
    if not store.exists(IDEA_FILE):
        raise FileNotFoundError(
            f"run {store.run_id} has no {IDEA_FILE}: pick an idea first (`papertrail ideate --run-id "
            f"{store.run_id}` with --auto or --choice N)"
        )
    return store.read_json(IDEA_FILE, IdeaChoice, context=contract_context(evidence=run_evidence(store)))
