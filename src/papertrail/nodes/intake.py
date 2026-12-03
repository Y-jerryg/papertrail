"""``intake`` (SPEC §8): check the brief and create the run folder with its manifest.

The brief was already validated when it was loaded (``schemas.load_task`` / ``Brief``); an invalid brief
never gets this far. :func:`start_run` creates the run (``RunStore.create`` writes ``manifest.json`` and
``brief.json``) and :func:`run_intake` re-reads ``brief.json``, checks it against the manifest, logs the
start and marks the stage done, so that the run's stage table starts with ``intake``.
"""

from __future__ import annotations

from pathlib import Path

from papertrail.schemas import Brief, RunMode
from papertrail.store import BRIEF_FILE, ArchiveError, RunStore, input_hash

STAGE = "intake"
STAGE_VERSION = 1


def run_intake(store: RunStore) -> Brief:
    """Mark the intake stage of an existing run; returns the archived brief."""
    brief = store.read_json(BRIEF_FILE, Brief)
    manifest = store.read_manifest()
    if manifest.brief != brief:
        raise ArchiveError(f"{BRIEF_FILE} of run {store.run_id} differs from the brief in its manifest")
    h = input_hash(stage=STAGE, stage_version=STAGE_VERSION, brief=brief, mode=manifest.mode)
    if store.check_reuse(STAGE, input_hash=h).reusable:
        return brief
    store.stage_started(STAGE, input_hash=h)
    task = f"task {brief.task_id}" if brief.task_id else "a brief without task id"
    venue = f"; target venue {brief.target_venue}" if brief.target_venue else ""
    since = f"; papers from {brief.year_from} on" if brief.year_from else ""
    store.log_event(
        STAGE,
        "start",
        f"Run created for {task}: {brief.area} (mode {manifest.mode}{venue}{since})",
        {"task_id": brief.task_id, "mode": manifest.mode},
    )
    store.stage_done(STAGE, input_hash=h, outputs=[BRIEF_FILE])
    store.update_manifest(status="running")
    return brief


def start_run(brief: Brief, *, mode: RunMode, runs_dir: Path | None = None) -> RunStore:
    """Create a run for ``brief`` and run intake on it."""
    store = RunStore.create(brief, mode=mode, runs_dir=runs_dir)
    run_intake(store)
    return store
