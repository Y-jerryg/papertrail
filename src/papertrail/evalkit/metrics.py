"""The numbers of one paper and version, read from the archives (STEP_13 item 5; eval/PROTOCOL.md section 4).

One row per task and arm (B0, v0, and the final version of each revision chain):

- M1 structure: are the six sections there, and their word counts;
- M2 citations: system drafts: the share of citation keys that resolve to a retrieved source; the baseline:
  the citation screen's counts and, once a person filled the table in, the reviewed counts;
- automatic audit: the support audit's verdicts for the cited sentences of v0;
- M4 style diagnostics: density D and its categories (a diagnostic of our own, not a detector score);
- M5 GPTZero: the score of each scan unit when there is a valid one, else why not;
- M6 readability: the Flesch-Kincaid grade;
- M7(a) content preservation: candidates accepted and rejected by the guards and the audit, with reasons;
- M8 cost and time: of the arm, and of the whole run (v0 plus the arm).

Nothing is estimated or filled in: a number that cannot be read is None and the row's ``notes`` say why.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from papertrail import config, scans
from papertrail import text as textutils
from papertrail.evalkit import baseline as baseline_mod
from papertrail.evalkit.runner import CITATION_TABLES_DIR, project_relative
from papertrail.nodes import run_data
from papertrail.nodes.revision import score_sections
from papertrail.nodes.style_loop import loop_report_path, read_chain_version, read_loop_report
from papertrail.schemas import SECTION_NAMES, ContractViolation, DraftVersion, LoopReport
from papertrail.store import RunStore
from papertrail.tools.style_lint import CATEGORIES, V2_CATEGORIES, lint, resolve_config, rule_set_of

SUPPORT_AUDIT_FILE = "audit/support_v0.json"
#: The six symptom classes the course names, in the linter's category names (the linter also has two
#: word- and construction-level categories, shown after these).
COURSE_CATEGORIES = ("scaffolding", "hedge_stack", "triad", "promo", "symmetry", "transition")


def lint_config() -> dict[str, Any]:
    """The linter configuration every evaluation number uses: the built-in values of the default rule set
    (v2 since D-117; not calibrated yet: a calibrated threshold file would be passed here once step 08's
    calibration exists)."""
    return resolve_config(None)


def lint_rule_set() -> str:
    """The style rule set of :func:`lint_config` (named in the report)."""
    return rule_set_of(lint_config())


def _sentences(version: DraftVersion) -> list[str]:
    return [
        textutils.normalize_text(sentence)
        for section in version.sections
        for paragraph in textutils.split_paragraphs(section.text)
        for sentence in textutils.split_sentences(paragraph)
    ]


def changed_share(version: DraftVersion, v0: DraftVersion) -> float | None:
    """Share of the version's sentences that are not a sentence of v0, whitespace aside (the measure of
    strategy R's rewrite ratio, for every arm). None for a version without sentences."""
    known = set(_sentences(v0))
    mine = _sentences(version)
    if not mine:
        return None
    return round(sum(sentence not in known for sentence in mine) / len(mine), 6)


# =========================================================================== one version
def version_numbers(version: DraftVersion) -> dict[str, Any]:
    """M1, M4 and M6 of a draft version."""
    score, _reports = score_sections(version.version_id, version.sections, lint_config())
    present = [name for name in SECTION_NAMES if version.section(name) is not None]
    body = "\n\n".join(section.text for section in version.sections)
    return {
        "six_sections": len(present) == len(SECTION_NAMES),
        "sections_missing": [name for name in SECTION_NAMES if name not in present],
        "words_total": score.words,
        "words_by_section": {name: style.words for name, style in score.by_section.items()},
        "density": score.density,
        "weighted_total": score.weighted_total,
        "by_category": dict(score.by_category),
        "density_by_section": {name: style.density for name, style in score.by_section.items()},
        "fk_grade": round(textutils.fk_grade(body), 2),
    }


def citation_keys(store: RunStore, version: DraftVersion) -> dict[str, Any]:
    """M2, system side: how many of the version's citation keys resolve to a source of the run."""
    known = {source.key for source in run_data.run_sources(store)}
    keys = [key for section in version.sections for key in textutils.cite_keys(section.text)]
    valid = sum(1 for key in keys if key in known)
    return {
        "cite_keys": len(keys),
        "cite_keys_valid": valid,
        "cite_key_validity": (valid / len(keys)) if keys else None,
        "cited_sources": len({key for key in keys if key in known}),
        "sources": len(known),
    }


def support_audit_counts(store: RunStore) -> dict[str, Any] | None:
    """The automatic support audit of v0's cited sentences (``audit/support_v0.json``), or None."""
    if not store.exists(SUPPORT_AUDIT_FILE):
        return None
    summary = store.read_json(SUPPORT_AUDIT_FILE).get("summary", {})
    return {
        "cited_sentences": summary.get("v0_cited_sentences"),
        "verdicts": summary.get("v0_verdicts"),
    }


def gptzero_units(store: RunStore, version: DraftVersion) -> dict[str, dict[str, Any]]:
    """The GPTZero state of each of the version's 7 scan units: ``ai`` (0-1) when a valid score exists for
    the unit's current text, else the reason. Mock scores raise (``scans.load_scores``)."""
    try:
        units = scans.units_of(store, version)
    except scans.ScanInputError as exc:
        return {"full": {"state": "not_scannable", "reason": str(exc), "ai": None}}
    out: dict[str, dict[str, Any]] = {}
    for status in scans.unit_statuses(store, units):
        unit = status.unit
        item: dict[str, Any] = {
            "state": status.state,
            "words": unit.words,
            "unit_id": unit.unit_id,
            "ai": None,
            "reason": None,
        }
        if status.state == "scanned" and status.record is not None:
            values = status.record.values
            item.update(
                {
                    "ai": float(values["ai"]),
                    "human": float(values["human"]),
                    "mixed": float(values["mixed"]),
                    "predicted_class": values.get("predicted_class"),
                    "mode": status.record.source_mode,
                    "scanned_on": scans.scan_day(status.record),
                    "via": status.via,
                }
            )
        elif status.state == "rescan_needed":
            item["reason"] = "the text changed after the scan: scan again"
        else:
            item["reason"] = "pending: not scanned yet"
        out[unit.scope] = item
    return out


def _decision_class(codes: Sequence[str]) -> str:
    if any(code.startswith("audit") for code in codes):
        return "audit"
    if any(code == "no_gain" for code in codes):
        return "no_gain"
    return "guard"


def chain_counts(report: LoopReport) -> dict[str, Any]:
    """M7(a) of one chain: candidates, accepted, and the rejected ones by who rejected them (a hard guard
    or deterministic check, the audit, or the no-gain rule), with the distribution of reason codes."""
    reasons: Counter[str] = Counter()
    rejected: Counter[str] = Counter()
    extras: dict[str, list[Any]] = {}
    for item in report.rounds:
        reasons.update(item.rejection_reasons)
        for decision in item.decisions:
            if not decision.accepted:
                rejected[_decision_class((decision.guard or {}).get("reason_codes", []))] += 1
        dumped = item.model_dump()
        for key in ("candidates_total", "candidates_passed_checks", "rewrite_ratio"):  # strategy R (step 09C)
            if dumped.get(key) is not None:
                extras.setdefault(key, []).append(dumped[key])
    return {
        "rounds": len(report.rounds),
        "max_rounds": report.max_rounds,
        "stop_reason": report.stop_reason,
        "final_version_id": report.final_version_id,
        "candidates": sum(item.candidates for item in report.rounds),
        "accepted": sum(item.accepted for item in report.rounds),
        "rejected": sum(item.rejected for item in report.rounds),
        "rejected_by_guard": rejected.get("guard", 0),
        "rejected_by_audit": rejected.get("audit", 0),
        "rejected_no_gain": rejected.get("no_gain", 0),
        "rejection_reasons": dict(sorted(reasons.items())),
        "rounds_density": [
            {
                "round": item.round,
                "outcome": item.outcome,
                "before": item.score_before.density,
                "after": item.score_after.density if item.score_after is not None else None,
            }
            for item in report.rounds
        ],
        **extras,
    }


# =========================================================================== one row per task and arm
def _empty_row(task_id: str, entry: Mapping[str, Any], arm: str) -> dict[str, Any]:
    category = entry.get("category", {})
    return {
        "task_id": task_id,
        "brief_type": category.get("brief_type"),
        "domain": category.get("domain"),
        "arm": arm,
        "status": "not_run",
        "reason": None,
        "run_id": None,
        "version_id": None,
        "six_sections": None,
        "sections_missing": None,
        "words_total": None,
        "words_by_section": None,
        "density": None,
        "by_category": None,
        "density_by_section": None,
        "fk_grade": None,
        "changed_share": None,
        "cite_keys": None,
        "cite_key_validity": None,
        "support_audit": None,
        "baseline_citations": None,
        "chain": None,
        "cost_usd": None,
        "elapsed_s": None,
        "run_cost_usd": None,
        "run_elapsed_s": None,
        "gptzero": None,
        "notes": [],
    }


def reviewed_citation_counts(split: str, task_id: str) -> dict[str, Any] | None:
    """The human-reviewed counts of a baseline's citation table (``eval/results/<split>/baseline_citations/
    <task>.csv``), or None when there is no such file. ``reviewed`` counts the rows a person filled in."""
    path: Path = config.eval_results_dir(split) / CITATION_TABLES_DIR / f"{task_id}.csv"
    if not path.is_file():
        return None
    rows = baseline_mod.read_citation_rows(path)
    counts = Counter(row["human_verdict"] for row in rows if row["human_verdict"])
    return {
        "rows": len(rows),
        "reviewed": sum(counts.values()),
        "counts": {name: counts.get(name, 0) for name in baseline_mod.HUMAN_CITATION_VERDICTS},
        "file": project_relative(path),
    }


def _b0_row(row: dict[str, Any], record: Mapping[str, Any], split: str, runs_dir: Path | None) -> None:
    store = RunStore.open(record["run_id"], runs_dir=runs_dir)
    analysis = baseline_mod.read_analysis(store)
    row.update(
        {
            "version_id": "B0",
            "six_sections": analysis["structure"] == "complete",
            "sections_missing": analysis["sections_missing"],
            "words_total": analysis["words_total"],
            "words_by_section": analysis["words_by_section"],
            "cost_usd": record.get("cost_usd"),
            "elapsed_s": record.get("elapsed_s"),
            "run_cost_usd": record.get("cost_usd"),
            "run_elapsed_s": record.get("elapsed_s"),
        }
    )
    screen = (
        store.read_json(baseline_mod.CITATIONS_JSON) if store.exists(baseline_mod.CITATIONS_JSON) else None
    )
    row["baseline_citations"] = {
        "references": len(analysis["references"]),
        "reference_list_found": analysis["reference_list_found"],
        "own_markers": analysis["own_citation_markers"]["counts"],
        "auto": screen["counts"] if screen else None,
        "human": reviewed_citation_counts(split, row["task_id"]),
    }
    if screen is None:
        row["notes"].append("citation screen not run")
    if run_data.v0_exists(store):
        version = run_data.read_v0(store)
        numbers = version_numbers(version)
        # The word counts of M1 stay those of the reply as written (with its citation markers).
        for key in ("density", "by_category", "density_by_section", "fk_grade"):
            row[key] = numbers[key]
        row["gptzero"] = gptzero_units(store, version)
    else:
        missing = ", ".join(analysis["sections_missing"])
        row["notes"].append(
            f"structure incomplete (missing: {missing}): no style, readability or scan numbers"
        )


def _system_row(
    row: dict[str, Any],
    arm: str,
    record: Mapping[str, Any],
    v0_record: Mapping[str, Any],
    runs_dir: Path | None,
) -> None:
    store = RunStore.open(record["run_id"], runs_dir=runs_dir)
    if arm == "v0":
        version = run_data.read_v0(store)
        row["support_audit"] = support_audit_counts(store)
        row["cost_usd"], row["elapsed_s"] = record.get("cost_usd"), record.get("elapsed_s")
        row["run_cost_usd"], row["run_elapsed_s"] = row["cost_usd"], row["elapsed_s"]
    else:
        chain = str(record.get("chain") or arm)  # a rerun arm lives in another chain (eval run --chains)
        report = read_loop_report(store, chain)
        version = read_chain_version(store, chain, report.final_version_id)
        row["chain"] = chain_counts(report)
        row["cost_usd"], row["elapsed_s"] = record.get("cost_usd"), record.get("elapsed_s")
        if None not in (row["cost_usd"], v0_record.get("cost_usd")):
            row["run_cost_usd"] = round(row["cost_usd"] + v0_record["cost_usd"], 6)
        if None not in (row["elapsed_s"], v0_record.get("elapsed_s")):
            row["run_elapsed_s"] = round(row["elapsed_s"] + v0_record["elapsed_s"], 3)
        if report.final_version_id == run_data.V0_ID:
            row["notes"].append("no round was accepted: the final version is v0")
        row["changed_share"] = changed_share(version, run_data.read_v0(store))
    row["version_id"] = version.version_id
    row.update(version_numbers(version))
    row.update(
        {k: v for k, v in citation_keys(store, version).items() if k in ("cite_keys", "cite_key_validity")}
    )
    row["gptzero"] = gptzero_units(store, version)


def collect_rows(
    split: str, state: Mapping[str, Any], *, runs_dir: Path | None = None
) -> list[dict[str, Any]]:
    """One row per task and arm recorded in the state file, in task order and the arms' canonical order. An
    arm that failed or was never run gives a row with ``status`` and ``reason`` and no numbers; a row whose
    archive cannot be read is reported the same way (the error is the reason)."""
    rows: list[dict[str, Any]] = []
    for task_id in sorted(state.get("tasks", {})):
        entry = state["tasks"][task_id]
        arms = entry.get("arms", {})
        for arm in config.EVAL_ARMS:
            if arm not in arms:
                continue
            record = arms[arm]
            row = _empty_row(task_id, entry, arm)
            row["run_id"] = record.get("run_id")
            row["status"] = record.get("status", "not_run")
            if row["status"] != "done":
                row["reason"] = record.get("error") or "not finished"
                rows.append(row)
                continue
            try:
                if arm == "B0":
                    _b0_row(row, record, split, runs_dir)
                else:
                    _system_row(row, arm, record, arms.get("v0", {}), runs_dir)
            except ContractViolation:
                raise  # a mock detector score never reaches a report: stop, do not turn it into an empty row
            except Exception as exc:  # an unreadable archive is a missing row with its reason, not a crash
                failed = _empty_row(task_id, entry, arm)
                failed.update(
                    {
                        "run_id": record.get("run_id"),
                        "status": "unreadable",
                        "reason": " ".join(f"{type(exc).__name__}: {exc}".split())[:600],
                    }
                )
                rows.append(failed)
                continue
            rows.append(row)
    return rows


def paragraph_densities(version: DraftVersion) -> list[dict[str, Any]]:
    """The style density of every paragraph on its own (E6: "paragraph-level D")."""
    cfg = lint_config()
    out: list[dict[str, Any]] = []
    for section in version.sections:
        for block in section.blocks:
            report = lint(block.text, cfg)
            weighted = sum(f.weight for f in report.findings)
            out.append(
                {
                    "block": block.id,
                    "section": section.name,
                    "words": report.words,
                    "density": (1000 * weighted / report.words) if report.words else 0.0,
                }
            )
    return out


def text_density(text: str) -> tuple[float, int]:
    """(style density, words) of one free-standing paragraph (a human reference paragraph)."""
    report = lint(text, lint_config())
    weighted = sum(f.weight for f in report.findings)
    return ((1000 * weighted / report.words) if report.words else 0.0), report.words


__all__ = [
    "CATEGORIES",
    "COURSE_CATEGORIES",
    "V2_CATEGORIES",
    "changed_share",
    "lint_rule_set",
    "chain_counts",
    "citation_keys",
    "collect_rows",
    "gptzero_units",
    "lint_config",
    "loop_report_path",
    "paragraph_densities",
    "reviewed_citation_counts",
    "support_audit_counts",
    "text_density",
    "version_numbers",
]
