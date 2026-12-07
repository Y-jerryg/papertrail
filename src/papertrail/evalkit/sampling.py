"""Human spot-check sheets (STEP_13 item 6; eval/PROTOCOL.md section 4: M3, M3a, M7b).

``eval audit-sample`` draws, with a fixed seed and before anyone looks at the texts:

- the support sample (M3): at most ``config.AUDIT_SAMPLE_MAX`` cited sentences of each system draft (all of
  them when there are fewer; fewer than ``AUDIT_SAMPLE_MIN`` is reported), each with the sources it cites
  and their verbatim evidence quotes; and ``AUDIT_SAMPLE_BASELINE`` cited sentences of each baseline, each
  with the reference entries it points to and what the citation screen found;
- the edit sample (M7b): ``config.EDIT_SAMPLE_SIZE`` accepted edits of each revision chain that made it into
  the chain's final version, as before/after pairs.

The sheets have empty ``human_verdict`` and ``human_notes`` columns. The automatic audit's verdicts are kept
out of the sheet (they would bias the reader) in ``support_key.json``. ``eval audit-import`` reads the
filled sheets back and writes ``summary.json``: the distribution of the human verdicts and their agreement
with the automatic audit (M3a) on the sentences the automatic audit judged in the same wording.

Which system version is sampled: the final version of the arm given with ``--arm``; without it the
pre-registered ``selected_arm``; without a pre-registration, v0 (the version the automatic audit judged and
the common starting point of every arm). The choice is printed and stored in the key file.
"""

from __future__ import annotations

import csv
import io
import json
import random
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from papertrail import config
from papertrail import text as textutils
from papertrail.evalkit import baseline as baseline_mod
from papertrail.evalkit.tasks import EvalInputError, read_preregistration
from papertrail.nodes import run_data
from papertrail.nodes.style_loop import read_chain_version, read_loop_report
from papertrail.schemas import DraftVersion, utc_now
from papertrail.store import RunStore, atomic_write_bytes, to_plain
from papertrail.tools.citations import section_sentences

AUDIT_DIR = "audit"
SUPPORT_SHEET = "support_sample.csv"
SUPPORT_KEY = "support_key.json"
EDITS_SHEET = "edits_sample.csv"
SUMMARY_FILE = "summary.json"
SUPPORT_FIELDS = (
    "sample_id",
    "task_id",
    "arm",
    "version_id",
    "sentence_id",
    "section",
    "sentence",
    "cited",
    "cited_sources",
    "evidence_quotes",
    "human_verdict",
    "human_notes",
)
EDIT_FIELDS = (
    "sample_id",
    "task_id",
    "arm",
    "round",
    "target",
    "section",
    "before",
    "after",
    "human_verdict",
    "human_notes",
)
SUPPORT_AUDIT_FILE = "audit/support_v0.json"


def audit_dir(split: str) -> Path:
    return config.eval_results_dir(split) / AUDIT_DIR


def _rng(*parts: Any) -> random.Random:
    """A generator that depends only on the seed and the named parts (same seed, same sample)."""
    return random.Random(":".join(str(part) for part in (config.EVAL_SAMPLE_SEED, *parts)))


def sample_items(items: Sequence[Any], k: int, *parts: Any) -> list[Any]:
    """``k`` of ``items`` (all of them when there are fewer), drawn with the fixed seed and returned in
    their original order."""
    if len(items) <= k:
        return list(items)
    chosen = sorted(_rng(*parts).sample(range(len(items)), k))
    return [items[index] for index in chosen]


# =========================================================================== populations
def cited_sentences(store: RunStore, version: DraftVersion) -> list[dict[str, Any]]:
    """Every sentence of a system version that carries a citation marker, with its sources and evidence."""
    sources = {source.key: source for source in run_data.run_sources(store)}
    evidence: dict[str, list[Any]] = {}
    for item in run_data.run_evidence(store):
        if item.verbatim_ok:
            evidence.setdefault(item.source_key, []).append(item)
    out: list[dict[str, Any]] = []
    for section in version.sections:
        for ref in section_sentences(section):
            keys = list(dict.fromkeys(textutils.cite_keys(ref.text)))
            if not keys:
                continue
            described = []
            quotes = []
            for key in keys:
                source = sources.get(key)
                if source is None:
                    described.append(f"{key}: not a source of this run")
                    continue
                described.append(f"{key}: {source.title} ({source.year or 'n.d.'}) {source.url}")
                quotes.extend(f"{item.id}: {item.quote}" for item in evidence.get(key, []))
            out.append(
                {
                    "sentence_id": ref.sentence_id,
                    "section": ref.section,
                    "sentence": ref.text,
                    "cited": "; ".join(keys),
                    "cited_sources": "\n".join(described),
                    "evidence_quotes": "\n".join(quotes),
                }
            )
    return out


def auto_verdicts(store: RunStore) -> dict[str, str]:
    """The automatic support audit's verdict for each cited sentence of v0, by the sentence's exact text
    (a reworded sentence in a later version has no automatic verdict of its own)."""
    if not store.exists(SUPPORT_AUDIT_FILE):
        return {}
    data = store.read_json(SUPPORT_AUDIT_FILE)
    return {" ".join(item["text"].split()): item["verdict"] for item in data.get("v0_sentences", [])}


def accepted_edits(store: RunStore, chain: str) -> list[dict[str, Any]]:
    """The accepted edits of a chain that are part of an accepted round's version (so of the final version
    or an ancestor of it), as before/after texts of the edited paragraph or section. Edits whose target
    cannot be found in both versions, or whose text did not change, are left out and counted."""
    report = read_loop_report(store, chain)
    edits: list[dict[str, Any]] = []
    for item in report.rounds:
        if item.outcome != "accepted" or item.version_id is None:
            continue
        before = read_chain_version(store, chain, item.parent_id)
        after = read_chain_version(store, chain, item.version_id)
        for decision in item.decisions:
            if not decision.accepted:
                continue
            old, new, section = (
                _target_text(before, decision.target),
                _target_text(after, decision.target),
                None,
            )
            if old is None or new is None:
                continue
            section = decision.target.removeprefix("section:").rsplit("-p", 1)[0]
            if old.strip() == new.strip():  # a changed paragraph break is an edit too, a no-op is not
                continue
            edits.append(
                {
                    "round": item.round,
                    "target": decision.target,
                    "section": section,
                    "before": old,
                    "after": new,
                }
            )
    return edits


def _target_text(version: DraftVersion, target: str) -> str | None:
    if target.startswith("section:"):
        section = version.section(target.removeprefix("section:"))
        return section.text if section is not None else None
    for section in version.sections:
        for block in section.blocks:
            if block.id == target:
                return block.text
    return None


# =========================================================================== sheets
def _csv(fields: Sequence[str], rows: Sequence[Mapping[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(fields), lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({field: row.get(field, "") for field in fields})
    return buffer.getvalue()


def read_sheet(path: Path, allowed: Sequence[str]) -> list[dict[str, str]]:
    """A filled-in sheet; a ``human_verdict`` outside ``allowed`` (other than empty) is an error."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for number, row in enumerate(rows, start=2):
        verdict = (row.get("human_verdict") or "").strip().lower()
        if verdict and verdict not in allowed:
            raise EvalInputError(
                f"{path}, line {number}: human_verdict {verdict!r} is not one of {', '.join(allowed)}"
            )
        row["human_verdict"] = verdict
    return rows


def _write_sheet(path: Path, text: str, allowed: Sequence[str]) -> str:
    """Write a sheet unless a person has started to fill the existing one in; returns what happened."""
    if path.is_file():
        rows = read_sheet(path, allowed)
        if any(row["human_verdict"] or (row.get("human_notes") or "").strip() for row in rows):
            return "kept (a person has filled in verdicts; delete the file to draw it again)"
    atomic_write_bytes(path, ("﻿" + text).encode("utf-8"))  # BOM: spreadsheet programs read UTF-8 then
    return "written"


def resolve_sample_arm(arm: str | None, preregistration: Path | None = None) -> tuple[str, str]:
    """(arm, why) for the support sample (module docstring)."""
    if arm:
        if arm not in ("v0", *config.EVAL_CHAIN_ARMS):
            raise EvalInputError(f"--arm {arm!r} is not v0 or one of {', '.join(config.EVAL_CHAIN_ARMS)}")
        return arm, "--arm"
    path = preregistration or config.preregistration_file()
    if path.is_file():
        selected = read_preregistration(path).get("selected_arm")
        if selected:
            return selected, f"selected_arm of {path.name}"
    return "v0", "no --arm and no pre-registered selected_arm: v0, the version the automatic audit judged"


def build_samples(
    split: str,
    state: Mapping[str, Any],
    *,
    only: Sequence[str] | None = None,
    arm: str | None = None,
    edit_arms: Sequence[str] | None = None,
    runs_dir: Path | None = None,
    preregistration: Path | None = None,
) -> dict[str, Any]:
    """Draw both samples for the tasks of the state file and write the sheets and the key (module
    docstring). Returns a summary of what was drawn, including every task or arm that could not be sampled
    and why."""
    support_arm, why = resolve_sample_arm(arm, preregistration)
    task_ids = sorted(state.get("tasks", {}))
    if only:
        unknown = [item for item in only if item not in task_ids]
        if unknown:
            raise EvalInputError(f"no runs recorded for task(s) {', '.join(unknown)} in split {split}")
        task_ids = [item for item in task_ids if item in only]
    if not task_ids:
        raise EvalInputError(
            f"no runs recorded for split {split}: run `papertrail eval run --split {split}` first"
        )
    support_rows: list[dict[str, Any]] = []
    key_rows: list[dict[str, Any]] = []
    edit_rows: list[dict[str, Any]] = []
    populations: dict[str, Any] = {}
    skipped: list[str] = []
    for task_id in task_ids:
        arms = state["tasks"][task_id].get("arms", {})
        info: dict[str, Any] = {}
        populations[task_id] = info
        # ---- support sample: the system draft
        source_arm = "v0" if support_arm == "v0" else support_arm
        record = arms.get(source_arm, {})
        if record.get("status") == "done":
            store = RunStore.open(record["run_id"], runs_dir=runs_dir)
            if support_arm == "v0":
                version = run_data.read_v0(store)
            else:
                chain_name = str(record.get("chain") or support_arm)
                version = read_chain_version(
                    store, chain_name, read_loop_report(store, chain_name).final_version_id
                )
            population = cited_sentences(store, version)
            chosen = sample_items(population, config.AUDIT_SAMPLE_MAX, "support", task_id, support_arm)
            verdicts = auto_verdicts(store)
            info["system"] = {
                "arm": support_arm,
                "version_id": version.version_id,
                "cited_sentences": len(population),
                "sampled": len(chosen),
                "below_minimum": len(chosen) < config.AUDIT_SAMPLE_MIN,
            }
            for number, item in enumerate(chosen, start=1):
                sample_id = f"{task_id}-{support_arm}-{number:02d}"
                support_rows.append(
                    {
                        "sample_id": sample_id,
                        "task_id": task_id,
                        "arm": support_arm,
                        "version_id": version.version_id,
                    }
                    | item
                )
                key_rows.append(
                    {
                        "sample_id": sample_id,
                        "auto_verdict": verdicts.get(" ".join(item["sentence"].split())),
                        "auto_source": "support audit of v0 (same wording)",
                    }
                )
        else:
            skipped.append(
                f"{task_id}: arm {support_arm} is {record.get('status', 'not run')}; no support sample"
            )
        # ---- support sample: the baseline
        b0 = arms.get("B0", {})
        if b0.get("status") == "done":
            store = RunStore.open(b0["run_id"], runs_dir=runs_dir)
            analysis = baseline_mod.read_analysis(store)
            population = baseline_mod.cited_sentences(analysis)
            chosen = sample_items(population, config.AUDIT_SAMPLE_BASELINE, "support", task_id, "B0")
            screen = {}
            if store.exists(baseline_mod.CITATIONS_JSON):
                screen = {row["ref"]: row for row in store.read_json(baseline_mod.CITATIONS_JSON)["rows"]}
            info["baseline"] = {"cited_sentences": len(population), "sampled": len(chosen)}
            for number, item in enumerate(chosen, start=1):
                refs = item["references"]
                found = []
                for ref in refs:
                    row = screen.get(str(ref.get("number") or ref["index"]), {})
                    verdict = row.get("auto_verdict", "not screened")
                    match = (
                        f" -> {row['best_match_title']} {row['best_match_url']}"
                        if row.get("best_match_url")
                        else ""
                    )
                    found.append(f"[{ref.get('number') or ref['index']}] screen: {verdict}{match}")
                support_rows.append(
                    {
                        "sample_id": f"{task_id}-B0-{number:02d}",
                        "task_id": task_id,
                        "arm": "B0",
                        "version_id": "B0",
                        "sentence_id": item["sentence_id"],
                        "section": item["section"],
                        "sentence": item["text"],
                        "cited": "; ".join(item["markers"]),
                        "cited_sources": "\n".join(ref["raw"] for ref in refs)
                        or "the marker could not be matched to a reference entry",
                        "evidence_quotes": "\n".join(found),
                    }
                )
                key_rows.append(
                    {
                        "sample_id": f"{task_id}-B0-{number:02d}",
                        "auto_verdict": None,
                        "auto_source": "the baseline has no automatic support audit",
                    }
                )
        elif "B0" in arms:
            skipped.append(f"{task_id}: arm B0 is {b0.get('status', 'not run')}; no baseline sample")
        # ---- edit sample
        wanted = list(edit_arms) if edit_arms else [a for a in config.EVAL_CHAIN_ARMS if a in arms]
        info["edits"] = {}
        for chain in wanted:
            record = arms.get(chain, {})
            if record.get("status") != "done":
                skipped.append(f"{task_id}: arm {chain} is {record.get('status', 'not run')}; no edit sample")
                continue
            store = RunStore.open(record["run_id"], runs_dir=runs_dir)
            population = accepted_edits(store, str(record.get("chain") or chain))
            chosen = sample_items(population, config.EDIT_SAMPLE_SIZE, "edits", task_id, chain)
            info["edits"][chain] = {"accepted_edits": len(population), "sampled": len(chosen)}
            for number, item in enumerate(chosen, start=1):
                edit_rows.append(
                    {"sample_id": f"{task_id}-{chain}-e{number:02d}", "task_id": task_id, "arm": chain} | item
                )
    folder = audit_dir(split)
    support_state = _write_sheet(
        folder / SUPPORT_SHEET, _csv(SUPPORT_FIELDS, support_rows), config.HUMAN_SUPPORT_VERDICTS
    )
    edits_state = _write_sheet(folder / EDITS_SHEET, _csv(EDIT_FIELDS, edit_rows), config.HUMAN_EDIT_VERDICTS)
    key = {
        "split": split,
        "seed": config.EVAL_SAMPLE_SEED,
        "support_arm": support_arm,
        "support_arm_reason": why,
        "limits": {
            "system_sentences": config.AUDIT_SAMPLE_MAX,
            "system_minimum": config.AUDIT_SAMPLE_MIN,
            "baseline_sentences": config.AUDIT_SAMPLE_BASELINE,
            "edits": config.EDIT_SAMPLE_SIZE,
        },
        "populations": populations,
        "skipped": skipped,
        "rows": key_rows,
        "drawn_at": utc_now(),
    }
    if support_state == "written":
        atomic_write_bytes(
            folder / SUPPORT_KEY,
            (json.dumps(to_plain(key), ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        )
    return {
        "folder": folder,
        "support_rows": len(support_rows),
        "edit_rows": len(edit_rows),
        "support_sheet": support_state,
        "edits_sheet": edits_state,
        "support_arm": support_arm,
        "support_arm_reason": why,
        "populations": populations,
        "skipped": skipped,
    }


# =========================================================================== import
_AUTO_TO_HUMAN = {
    "supported": "supported",
    "partial": "partial",
    "unsupported": "unsupported",
    "contradicted": "unsupported",
}


def import_samples(split: str) -> dict[str, Any]:
    """Read the filled sheets and write ``summary.json``. Rows without a verdict are counted as "not judged"
    and enter no share. M3a compares the human verdict with the automatic one on the rows that have both
    (the automatic audit's "contradicted" counts as the human "unsupported")."""
    folder = audit_dir(split)
    support_path, edits_path, key_path = folder / SUPPORT_SHEET, folder / EDITS_SHEET, folder / SUPPORT_KEY
    if not support_path.is_file() and not edits_path.is_file():
        raise EvalInputError(
            f"no sample sheet in {folder}: run `papertrail eval audit-sample --split {split}` first"
        )
    summary: dict[str, Any] = {"split": split, "imported_at": utc_now(), "support": None, "edits": None}
    if support_path.is_file():
        rows = read_sheet(support_path, config.HUMAN_SUPPORT_VERDICTS)
        key = json.loads(key_path.read_text(encoding="utf-8")) if key_path.is_file() else {"rows": []}
        auto = {item["sample_id"]: item.get("auto_verdict") for item in key.get("rows", [])}
        groups: dict[str, Any] = {}
        for label, wanted in (("system", lambda a: a != "B0"), ("baseline", lambda a: a == "B0")):
            chosen = [row for row in rows if wanted(row["arm"])]
            judged = [row for row in chosen if row["human_verdict"]]
            counts = Counter(row["human_verdict"] for row in judged)
            groups[label] = {
                "rows": len(chosen),
                "judged": len(judged),
                "not_judged": len(chosen) - len(judged),
                "counts": {name: counts.get(name, 0) for name in config.HUMAN_SUPPORT_VERDICTS},
                "by_task": {
                    task: {
                        name: sum(1 for r in judged if r["task_id"] == task and r["human_verdict"] == name)
                        for name in config.HUMAN_SUPPORT_VERDICTS
                    }
                    for task in sorted({r["task_id"] for r in chosen})
                },
            }
        both = [
            (row["human_verdict"], _AUTO_TO_HUMAN.get(auto.get(row["sample_id"]) or ""))
            for row in rows
            if row["arm"] != "B0" and row["human_verdict"] and auto.get(row["sample_id"])
        ]
        agree = sum(1 for human, machine in both if human == machine)
        summary["support"] = {
            "sheet": support_path,
            "support_arm": key.get("support_arm"),
            **groups,
            "agreement_with_auto": {
                "compared": len(both),
                "agree": agree,
                "share": (agree / len(both)) if both else None,
                "pairs": dict(Counter(f"human {human} / auto {machine}" for human, machine in both)),
                "note": "rows with a human verdict and an automatic verdict for the same wording",
            },
        }
    if edits_path.is_file():
        rows = read_sheet(edits_path, config.HUMAN_EDIT_VERDICTS)
        by_arm: dict[str, Any] = {}
        for arm in sorted({row["arm"] for row in rows}):
            chosen = [row for row in rows if row["arm"] == arm]
            judged = [row for row in chosen if row["human_verdict"]]
            counts = Counter(row["human_verdict"] for row in judged)
            by_arm[arm] = {
                "rows": len(chosen),
                "judged": len(judged),
                "not_judged": len(chosen) - len(judged),
                "counts": {name: counts.get(name, 0) for name in config.HUMAN_EDIT_VERDICTS},
            }
        summary["edits"] = {"sheet": edits_path, "by_arm": by_arm}
    atomic_write_bytes(
        folder / SUMMARY_FILE,
        (json.dumps(to_plain(summary), ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
    )
    return summary


def read_summary(split: str) -> dict[str, Any] | None:
    path = audit_dir(split) / SUMMARY_FILE
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


__all__ = [
    "EDITS_SHEET",
    "SUPPORT_KEY",
    "SUPPORT_SHEET",
    "accepted_edits",
    "audit_dir",
    "auto_verdicts",
    "build_samples",
    "cited_sentences",
    "import_samples",
    "read_sheet",
    "read_summary",
    "resolve_sample_arm",
    "sample_items",
]
