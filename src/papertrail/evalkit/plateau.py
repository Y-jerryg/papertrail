"""The plateau experiment's table and figures (eval/EXPERIMENTS.md, E1).

``papertrail eval plateau --split dev --tasks DEV-01,DEV-04 --chains G5,O5,R5`` reads the named revision
chains of the tasks' system runs (the run ids come from ``eval/results/<split>/runs.json``, so every chain
starts from the v0 of experiment E3) and writes into ``eval/results/plateau/``:

* ``plateau.csv``: one row per task, chain and round (round 0 is v0): the version, whether it met the
  chain's rule, the style density D with its categories, words, the Flesch-Kincaid grade, the accepted and
  rejected work items, the cost of the round and the GPTZero AI probability of the version's full text when
  that unit has a valid score;
* ``D_<task>.svg`` and ``gptzero_<task>.svg``: one line per chain over the rounds, the chain's stop reason
  in the legend;
* ``plateau.md``: which chains were read, how each stopped, and what is missing.

Every number comes from the archives (``loop_report.json``, the versions, ``scores/gptzero/``). A value
that does not exist stays empty and the note says why; a chain that was not run is listed as missing, never
filled in.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from papertrail import config
from papertrail import text as textutils
from papertrail.evalkit import charts, metrics
from papertrail.nodes import run_data
from papertrail.nodes.style_loop import loop_report_path, read_chain_version, read_loop_report
from papertrail.schemas import DraftVersion, LoopReport
from papertrail.store import RunStore, atomic_write_bytes

PLATEAU_DIR = "plateau"
CSV_FILE = "plateau.csv"
SUMMARY_FILE = "plateau.md"
#: Columns of plateau.csv before the linter's categories (which follow in the linter's own order).
HEAD_COLUMNS = ("task", "arm", "strategy", "round", "version_id", "met_rule", "D")
TAIL_COLUMNS = (
    "words",
    "fk_grade",
    "accepted",
    "rejected",
    "cost_usd",
    "gptzero_ai",
    "rewrite_ratio",
    "outcome",
    "note",
)


class PlateauError(RuntimeError):
    """The plateau table cannot be built as asked (the message says why)."""


@dataclass
class PlateauResult:
    folder: Path
    rows: list[dict[str, Any]]
    files: list[Path]
    missing: list[str] = field(default_factory=list)
    chains: list[dict[str, Any]] = field(default_factory=list)


def plateau_dir() -> Path:
    return config.eval_results_dir() / PLATEAU_DIR


def _fk(version: DraftVersion) -> float:
    return round(textutils.fk_grade("\n\n".join(section.text for section in version.sections)), 2)


def _gptzero_full(store: RunStore, version: DraftVersion) -> tuple[float | None, str]:
    """The AI probability (0-1) of the version's full-text unit and a note when there is none."""
    unit = metrics.gptzero_units(store, version).get("full", {})
    if unit.get("ai") is None:
        return None, str(unit.get("reason") or "no GPTZero score")
    return float(unit["ai"]), ""


def chain_rows(store: RunStore, task_id: str, report: LoopReport) -> list[dict[str, Any]]:
    """The rows of one chain: v0 as round 0, then every round (a round that wrote no version has a row
    without D)."""
    arm = report.chain
    v0 = run_data.read_v0(store)
    ai, note = _gptzero_full(store, v0)
    rows: list[dict[str, Any]] = [
        {
            "task": task_id,
            "arm": arm,
            "strategy": report.strategy,
            "round": 0,
            "version_id": report.start_version_id,
            "met_rule": "",
            "D": report.start.density,
            "categories": dict(report.start.by_category),
            "words": report.start.words,
            "fk_grade": _fk(v0),
            "accepted": "",
            "rejected": "",
            "cost_usd": "",
            "gptzero_ai": ai,
            "rewrite_ratio": "",
            "outcome": "start",
            "note": note,
        }
    ]
    for record in report.rounds:
        row: dict[str, Any] = {
            "task": task_id,
            "arm": arm,
            "strategy": report.strategy,
            "round": record.round,
            "version_id": record.version_id or "",
            "met_rule": "" if record.version_accepted is None else record.version_accepted,
            "D": None,
            "categories": {},
            "words": "",
            "fk_grade": "",
            "accepted": record.accepted,
            "rejected": record.rejected,
            "cost_usd": record.cost_usd,
            "gptzero_ai": None,
            "rewrite_ratio": "" if record.rewrite_ratio is None else record.rewrite_ratio,
            "outcome": record.outcome,
            "note": "",
        }
        if record.version_id is not None and record.score_after is not None:
            version = read_chain_version(store, arm, record.version_id)
            row["D"] = record.score_after.density
            row["categories"] = dict(record.score_after.by_category)
            row["words"] = record.score_after.words
            row["fk_grade"] = _fk(version)
            row["gptzero_ai"], row["note"] = _gptzero_full(store, version)
        else:
            row["note"] = f"no version was written ({record.outcome})"
        rows.append(row)
    return rows


def _csv(rows: Sequence[Mapping[str, Any]]) -> str:
    categories = list(dict.fromkeys(name for row in rows for name in row["categories"]))
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow([*HEAD_COLUMNS, *categories, *TAIL_COLUMNS])
    for row in rows:

        def cell(value: Any) -> Any:
            return "" if value is None else value

        writer.writerow(
            [
                *(cell(row[name]) for name in HEAD_COLUMNS),
                *(cell(row["categories"].get(name)) for name in categories),
                *(cell(row[name]) for name in TAIL_COLUMNS),
            ]
        )
    return buffer.getvalue()


def _series(rows: Sequence[Mapping[str, Any]], key: str, chains: Sequence[Mapping[str, Any]], rounds: int):
    series: dict[str, list[float | None]] = {}
    for chain in chains:
        stop = f"stop: {chain['stop_reason']} after round {chain['rounds']}"
        label = f"{chain['arm']} ({chain['strategy']}; {stop})"
        values: list[float | None] = [None] * (rounds + 1)
        for row in rows:
            if row["arm"] == chain["arm"] and row[key] is not None:
                values[int(row["round"])] = float(row[key]) * (100 if key == "gptzero_ai" else 1)
        series[label] = values
    return series


def build_plateau(
    split: str,
    state: Mapping[str, Any],
    *,
    tasks: Sequence[str],
    chains: Sequence[str],
    runs_dir: Path | None = None,
    out_dir: Path | None = None,
) -> PlateauResult:
    """Build the table and the figures (module docstring). ``state`` is the split's ``runs.json``."""
    folder = Path(out_dir) if out_dir is not None else plateau_dir()
    folder.mkdir(parents=True, exist_ok=True)
    result = PlateauResult(folder=folder, rows=[], files=[])
    for task_id in tasks:
        entry = state.get("tasks", {}).get(task_id)
        run_id = (entry or {}).get("arms", {}).get("v0", {}).get("run_id")
        if not run_id:
            raise PlateauError(
                f"task {task_id} has no system run in the {split} state file; run `papertrail eval run "
                f"--split {split} --only {task_id}` first"
            )
        store = RunStore.open(run_id, runs_dir=runs_dir)
        task_chains: list[dict[str, Any]] = []
        task_rows: list[dict[str, Any]] = []
        for chain in chains:
            if not store.exists(loop_report_path(chain)):
                result.missing.append(f"{task_id}: chain {chain} was not run in {run_id}")
                continue
            report = read_loop_report(store, chain)
            if report.status != "done":
                result.missing.append(f"{task_id}: chain {chain} of {run_id} has status {report.status}")
                continue
            rows = chain_rows(store, task_id, report)
            task_rows.extend(rows)
            task_chains.append(
                {
                    "task": task_id,
                    "run_id": run_id,
                    "arm": chain,
                    "strategy": report.strategy,
                    "rounds": len(report.rounds),
                    "stop_reason": report.stop_reason,
                    "keep_going": report.keep_going,
                    "final_version_id": report.final_version_id,
                    "d_start": report.start.density,
                    "d_final": report.final.density,
                    "cost_usd": report.totals.get("cost_usd"),
                }
            )
        result.rows.extend(task_rows)
        result.chains.extend(task_chains)
        if not task_chains:
            continue
        rounds = max(chain["rounds"] for chain in task_chains)
        labels = ["v0", *(f"round {n}" for n in range(1, rounds + 1))]
        result.files.append(
            charts.lines(
                folder / f"D_{task_id}.svg",
                f"{task_id}: style density D by round (lower is better; not an AI detector)",
                labels,
                _series(task_rows, "D", task_chains, rounds),
                "weighted style issues per 1,000 words",
            )
        )
        scanned = _series(task_rows, "gptzero_ai", task_chains, rounds)
        if any(value is not None for values in scanned.values() for value in values):
            result.files.append(
                charts.lines(
                    folder / f"gptzero_{task_id}.svg",
                    f"{task_id}: GPTZero AI probability of the full text by round (scanned versions only)",
                    labels,
                    scanned,
                    "AI probability, %",
                )
            )
        else:
            result.missing.append(
                f"{task_id}: no version of these chains has a GPTZero score of its full text"
            )
    csv_path = folder / CSV_FILE
    atomic_write_bytes(csv_path, _csv(result.rows).encode("utf-8"))
    result.files.insert(0, csv_path)
    summary = folder / SUMMARY_FILE
    atomic_write_bytes(summary, summary_markdown(split, result).encode("utf-8"))
    result.files.append(summary)
    return result


def summary_markdown(split: str, result: PlateauResult) -> str:
    lines = [
        "# Plateau experiment (E1): chains read",
        "",
        f"Split `{split}`. Generated by `papertrail eval plateau`; every number is read from the run",
        "archives.",
        "D is our own style diagnostic (weighted issues per 1,000 words), not an AI-detection score.",
        "",
        "| task | chain | strategy | keep going | rounds | stop reason | final version | D start | D final "
        "| cost USD |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for chain in result.chains:
        cost = "" if chain["cost_usd"] is None else f"{float(chain['cost_usd']):.4f}"
        lines.append(
            f"| {chain['task']} | {chain['arm']} | {chain['strategy']} "
            f"| {'yes' if chain['keep_going'] else 'no'} "
            f"| {chain['rounds']} | {chain['stop_reason']} | {chain['final_version_id']} | "
            f"{chain['d_start']:.2f} | {chain['d_final']:.2f} | {cost} |"
        )
    lines += ["", "Final version: the last version that met the chain's rule (v0 when none did).", ""]
    if result.missing:
        lines += ["## Missing", ""] + [f"- {item}" for item in result.missing] + [""]
    lines += (
        ["## Files", ""] + [f"- `{path.name}`" for path in result.files if path.name != SUMMARY_FILE] + [""]
    )
    return "\n".join(lines)


__all__ = ["PlateauError", "PlateauResult", "build_plateau", "chain_rows", "plateau_dir", "summary_markdown"]
