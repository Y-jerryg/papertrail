"""The lint v2 experiment (branch exp/lint-v2): style rule set v2 on the four dev tasks.

    uv run python scripts/lint_v2_experiment.py selfcheck
    uv run python scripts/lint_v2_experiment.py run --arms O [--only DEV-01,DEV-04]
    uv run python scripts/lint_v2_experiment.py summary

- ``selfcheck``: on the dev v0 drafts, the share of sentences the rules flag (a sentence counts when it has a
  sentence-level finding with a weight above 0), for rule set v1 and for parts of rule set v2, and v2's
  findings by category and source. No model, no service.
- ``run``: the revision chains G, O, H and R from each task's frozen v0 with rule set v2, as chains named
  ``<arm>-w2``, with the rounds ``papertrail eval run`` uses (``config.EVAL_ARM_ROUNDS``) and the same
  function (``run_revision_chain``). Model calls are paid; a finished chain is reused, not paid again.
- ``summary``: ``eval/results/lint_v2/summary.md`` from the archives (no model, no service): D under rule set
  v2 before and after, the share of changed sentences, Flesch-Kincaid grade, GPTZero where a scan exists, the
  findings on v0, the candidates of O-w2, three example edits and the verdict by the criteria fixed before the
  run.

The B0 and v0 runs and the v1 chains are read from ``eval/results/dev_lint_v1/runs.json`` (the snapshot of
``eval/results/dev/``). Nothing is written to ``eval/results/dev/``: ``papertrail eval run`` would update its
``runs.json``, so this script keeps its own state in ``eval/results/lint_v2/runs.json``.
"""

from __future__ import annotations

import argparse
import difflib
import json
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

from papertrail import config
from papertrail.evalkit import metrics
from papertrail.nodes import run_data
from papertrail.nodes.reauthor import rewrite_ratio
from papertrail.nodes.revision import score_sections
from papertrail.nodes.style_loop import (
    RevisionOptions,
    read_chain_version,
    read_loop_report,
    run_revision_chain,
)
from papertrail.schemas import DraftVersion, utc_now
from papertrail.store import RunStore, append_failure_once, atomic_write_bytes, to_plain
from papertrail.text import fk_grade, split_paragraphs, split_sentences
from papertrail.tools import style_lint as sl

ROOT = Path(__file__).resolve().parents[1]
SOURCE_STATE = ROOT / "eval" / "results" / "dev_lint_v1" / "runs.json"
OUT_DIR = ROOT / "eval" / "results" / "lint_v2"
STATE = OUT_DIR / "runs.json"
SUMMARY = OUT_DIR / "summary.md"
NP_EDITS = OUT_DIR / "negative_parallelism_edits.md"
RULES = {sl.RULE_SET_KEY: "v2"}
SUFFIX = "-w2"
ARMS = ("G", "O", "H", "R")
TASKS = ("DEV-01", "DEV-02", "DEV-03", "DEV-04")
#: GPTZero tasks scanned first (their v0 was scanned before), and the arms scanned there (task step 3).
FIRST_SCAN_TASKS = ("DEV-01", "DEV-04")
FIRST_SCAN_ARMS = ("O", "R")
#: Verdict criteria, fixed before the run (task step 4).
FEASIBLE_MAX_AI = 0.50
PROMISING_DROP = 0.10


# =========================================================================== reading the archives
def source_state() -> dict[str, Any]:
    return json.loads(SOURCE_STATE.read_text(encoding="utf-8"))


def read_state() -> dict[str, Any]:
    if STATE.is_file():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {
        "experiment": "lint v2",
        "rule_set": "v2",
        "source_state": SOURCE_STATE.relative_to(ROOT).as_posix(),
        "tasks": {},
    }


def write_state(state: dict[str, Any]) -> None:
    state["updated_at"] = utc_now()
    payload = json.dumps(to_plain(state), ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    atomic_write_bytes(STATE, payload.encode("utf-8"))


def system_store(task_id: str, source: dict[str, Any]) -> RunStore:
    return RunStore.open(source["tasks"][task_id]["arms"]["v0"]["run_id"])


def baseline_version(task_id: str, source: dict[str, Any]) -> tuple[RunStore, DraftVersion]:
    store = RunStore.open(source["tasks"][task_id]["arms"]["B0"]["run_id"])
    return store, run_data.read_v0(store)


def sentence_count(version: DraftVersion) -> int:
    return sum(len(split_sentences(p)) for s in version.sections for p in split_paragraphs(s.text))


def flagged_sentences(version: DraftVersion, cfg: dict[str, Any]) -> int:
    flagged = 0
    for section in version.sections:
        report = sl.lint(section.text, cfg)
        flagged += len(
            {(f.paragraph, f.sentence) for f in report.findings if f.paragraph >= 0 and f.weight > 0}
        )
    return flagged


def body_text(version: DraftVersion) -> str:
    return "\n\n".join(section.text for section in version.sections)


# =========================================================================== selfcheck
def _off(cfg: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return sl.resolve_config({**cfg, "weights": {**cfg["weights"], **{key: 0.0 for key in keys}}})


def selfcheck_configs() -> dict[str, dict[str, Any]]:
    v2 = sl.resolve_config(RULES)
    v1_keys = tuple(sl.DEFAULT_CONFIG["weights"])
    return {
        "v1 rules (rule set v1)": sl.resolve_config(None),
        "Wikipedia rules only": _off(v2, (*v1_keys, *sl.V2_EXTRA_CATEGORIES)),
        "v1 rules (v2 weights) + Wikipedia": _off(v2, sl.V2_EXTRA_CATEGORIES),
        "Wikipedia + extra rules": _off(v2, v1_keys),
        "rule set v2 (v1 rules + Wikipedia + extra)": v2,
    }


def v0_finding_counts(version: DraftVersion) -> Counter[tuple[str, str]]:
    """(source, category) -> findings with a weight above 0 under rule set v2."""
    cfg = sl.resolve_config(RULES)
    counts: Counter[tuple[str, str]] = Counter()
    for section in version.sections:
        for f in sl.lint(section.text, cfg).findings:
            if f.weight > 0:
                counts[(str(f.source), f.category)] += 1
    return counts


def cmd_selfcheck(_: argparse.Namespace) -> int:
    source = source_state()
    configs = selfcheck_configs()
    print("Share of v0 sentences with a finding (weight above 0):")
    for label, cfg in configs.items():
        cells = []
        for task_id in TASKS:
            v0 = run_data.read_v0(system_store(task_id, source))
            flagged, total = flagged_sentences(v0, cfg), sentence_count(v0)
            cells.append(f"{task_id} {flagged}/{total} = {flagged / total:.1%}")
        print(f"  {label}: " + "; ".join(cells))
    print("Findings on v0 under rule set v2 (weight above 0), by source and category:")
    for task_id in TASKS:
        counts = v0_finding_counts(run_data.read_v0(system_store(task_id, source)))
        print(f"  {task_id}: " + ", ".join(f"{s}/{c} {n}" for (s, c), n in sorted(counts.items())))
    return 0


# =========================================================================== run
def cmd_run(args: argparse.Namespace) -> int:
    config.load_env()
    from papertrail.llm import LLMError, LLMGateway

    arms = [arm.strip() for arm in args.arms.split(",") if arm.strip()]
    unknown = [arm for arm in arms if arm not in ARMS]
    if unknown:
        print(f"error: unknown arm(s) {unknown}; use {', '.join(ARMS)}", file=sys.stderr)
        return 2
    only = [t.strip() for t in args.only.split(",")] if args.only else list(TASKS)
    source = source_state()
    state = read_state()
    gateway = LLMGateway()
    options = RevisionOptions(lint_config=RULES)
    failed = 0
    for task_id in only:
        store = system_store(task_id, source)
        entry = state["tasks"].setdefault(task_id, {"run_id": store.run_id, "arms": {}})
        for arm in arms:
            chain = f"{arm}{SUFFIX}"
            rounds = config.EVAL_ARM_ROUNDS[arm]
            record = entry["arms"].setdefault(arm, {})
            record.update({"chain": chain, "rounds_requested": rounds, "status": "running", "error": None})
            record["started_at"] = utc_now()
            started = time.monotonic()
            print(
                f"{task_id} {arm}: chain {chain} in run {store.run_id}, at most {rounds} round(s)", flush=True
            )
            try:
                result = run_revision_chain(store, gateway, arm, rounds, chain=chain, options=options)
            except Exception as exc:  # recorded and reported, never hidden; the other arms still run
                failed += 1
                error = " ".join(f"{type(exc).__name__}: {exc}".split())[:1200]
                record.update({"status": "failed", "error": error, "finished_at": utc_now()})
                append_failure_once(
                    stage="eval_run",
                    type="infra" if isinstance(exc, LLMError | OSError) else "other",
                    severity=2,
                    summary=f"lint v2 experiment: arm {arm} of task {task_id} failed: {error}"[:900],
                    detected_by="runtime",
                    run_id=store.run_id,
                    task_id=task_id,
                    evidence_path=None,
                )
                write_state(state)
                print(f"  FAILED: {error}", flush=True)
                continue
            store.update_manifest(status="interrupted")  # as after `papertrail eval run`
            report = result.report
            record.update(
                {
                    "status": "done",
                    "strategy": arm,
                    "rounds_run": len(report.rounds),
                    "stop_reason": report.stop_reason,
                    "final_version_id": report.final_version_id,
                    "density_v0": report.start.density,
                    "density_final": report.final.density,
                    "cost_usd": round(float(report.totals.get("cost_usd", 0.0)), 6),
                    "model_calls": report.totals.get("model_calls"),
                    "cache_hits": report.totals.get("cache_hits"),
                    "elapsed_s": round(time.monotonic() - started, 3),
                    "reused": result.reused,
                    "finished_at": utc_now(),
                }
            )
            write_state(state)
            print(
                f"  {len(report.rounds)} round(s), stop {report.stop_reason}, "
                f"final {report.final_version_id}, "
                f"D(v2) {report.start.density:.2f} -> {report.final.density:.2f}, "
                f"${record['cost_usd']:.4f}" + (" (reused)" if result.reused else ""),
                flush=True,
            )
    return 1 if failed else 0


# =========================================================================== summary
def _pct(value: float | None) -> str:
    return "" if value is None else f"{100 * value:.1f}%"


def _ai_cell(cell: dict[str, Any]) -> str:
    """A chain's GPTZero cell; when its final version is v0 the score is v0's scan of the same text."""
    if cell.get("ai") is None:
        return ""
    return _pct(cell["ai"]) + (" (final = v0: v0's scan)" if cell.get("is_v0") else "")


def gptzero_full(store: RunStore, version: DraftVersion) -> tuple[float | None, int | None]:
    unit = metrics.gptzero_units(store, version).get("full", {})
    return unit.get("ai"), unit.get("words")


def _chain_row(store: RunStore, chain: str, v0: DraftVersion, cfg: dict[str, Any]) -> dict[str, Any]:
    report = read_loop_report(store, chain)
    final = read_chain_version(store, chain, report.final_version_id)
    start, _ = score_sections("v0", v0.sections, cfg)
    end, _ = score_sections(final.version_id, final.sections, cfg)
    ai, words = gptzero_full(store, final)
    return {
        "report": report,
        "final": final,
        "d_before": start.density,
        "d_after": end.density,
        "changed": rewrite_ratio(final.sections, v0),
        "fk": fk_grade(body_text(final)),
        "ai": ai,
        "ai_words": words,
        "is_v0": report.final_version_id == run_data.V0_ID,
    }


def _flat_sentences(text: str) -> list[tuple[int, int, str]]:
    return [
        (p_idx, s_idx, sentence)
        for p_idx, paragraph in enumerate(split_paragraphs(text))
        for s_idx, sentence in enumerate(split_sentences(paragraph))
    ]


def _edited_region(
    before_text: str, after_text: str, paragraph: int, sentence: int
) -> tuple[list[str], list[str]]:
    """The sentences around the flagged one that the edit replaced, and what replaced them (a diff of the
    two sentence lists, so a split or merged sentence shows in full). Empty lists when the sentence is
    unchanged."""
    before = _flat_sentences(before_text)
    after = [s for _, _, s in _flat_sentences(after_text)]
    index = next((i for i, (p, s, _) in enumerate(before) if (p, s) == (paragraph, sentence)), None)
    if index is None:
        return [], []
    old = [s for _, _, s in before]
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, after, autojunk=False).get_opcodes():
        if tag != "equal" and i1 <= index < i2:
            return old[i1:i2], after[j1:j2]
    return [], []


def example_edits(store: RunStore, chain: str) -> list[dict[str, Any]]:
    """Accepted edits of a chain's accepted rounds, one entry per v2 finding: the sentences the edit replaced
    around the flagged one and the sentences that replaced them, exactly as archived."""
    report = read_loop_report(store, chain)
    found: list[dict[str, Any]] = []
    for record in report.rounds:
        if not record.version_accepted or record.version_id is None:
            continue
        parent = read_chain_version(store, chain, record.parent_id)
        child = read_chain_version(store, chain, record.version_id)
        accepted = {d.target for d in record.decisions if d.accepted}
        for item in record.work_items:
            if item["target"] not in accepted:
                continue
            section = item["section"]
            if item["kind"] == "paragraph":
                index = int(item["target"].rsplit("-p", 1)[1]) - 1
                before_text = parent.section(section).blocks[index].text
                after_text = child.section(section).blocks[index].text
                located = [(f, 0, f["sentence"]) for f in item["findings"]]
            else:
                before_text, after_text = parent.section(section).text, child.section(section).text
                located = [(f, f["paragraph"], f["sentence"]) for f in item["sentence_findings"]]
            for f, paragraph, sentence in located:
                if f.get("source") not in ("wikipedia", "extra"):
                    continue
                old, new = _edited_region(before_text, after_text, paragraph, sentence)
                if old:
                    found.append(
                        {
                            "category": f["category"],
                            "match": f["match"],
                            "before": old,
                            "after": new,
                            "round": record.round,
                            "target": item["target"],
                        }
                    )
    return found


def logged_problems() -> list[dict[str, Any]]:
    """The failure cases this experiment logged for accepted edits (content deleted, meaning or status
    changed) that the guards and the revision audit let through."""
    path = ROOT / "eval" / "failures.jsonl"
    cases = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [
        case
        for case in cases
        if case.get("type") in ("guard_false_negative", "status_upgrade")
        and case.get("summary", "").startswith("Lint v2 experiment")
    ]


def cmd_summary(_: argparse.Namespace) -> int:
    source = source_state()
    state = read_state()
    cfg = sl.resolve_config(RULES)
    lines: list[str] = []
    say = lines.append
    rows: dict[str, dict[str, Any]] = {}
    v0s: dict[str, DraftVersion] = {}
    for task_id in TASKS:
        store = system_store(task_id, source)
        v0 = run_data.read_v0(store)
        v0s[task_id] = v0
        b0_store, b0 = baseline_version(task_id, source)
        v0_score, _ = score_sections("v0", v0.sections, cfg)
        b0_score, _ = score_sections("B0", b0.sections, cfg)
        rows[task_id] = {
            "B0": {"d": b0_score.density, "fk": fk_grade(body_text(b0)), "ai": gptzero_full(b0_store, b0)[0]},
            "v0": {"d": v0_score.density, "fk": fk_grade(body_text(v0)), "ai": gptzero_full(store, v0)[0]},
        }
        for arm in ARMS:
            record = state["tasks"].get(task_id, {}).get("arms", {}).get(arm)
            if record and record.get("status") == "done":
                rows[task_id][arm] = _chain_row(store, f"{arm}{SUFFIX}", v0, cfg)
            else:
                rows[task_id][arm] = {"missing": (record or {}).get("error") or "not run"}
    # the v1 chains of the snapshot, for the share of changed sentences only
    v1_changed: dict[str, dict[str, float]] = {}
    for task_id in TASKS:
        store = system_store(task_id, source)
        v1_changed[task_id] = {}
        for arm in ARMS:
            chain = source["tasks"][task_id]["arms"][arm]["chain"]
            report = read_loop_report(store, chain)
            final = read_chain_version(store, chain, report.final_version_id)
            v1_changed[task_id][arm] = (chain, rewrite_ratio(final.sections, v0s[task_id]))

    say("# Lint v2 experiment: summary")
    say("")
    say(
        f"Generated {utc_now():%Y-%m-%d %H:%M} UTC by `uv run python scripts/lint_v2_experiment.py "
        "summary` from the run archives. Dev tasks only (DEV-01 to DEV-04), branch `exp/lint-v2`."
    )
    say("")
    say(
        '**Rule set.** Every D in this file is computed with style rule set **v2** (`{"rule_set": "v2"}`: '
        "the v1 rules with `triad_weak` at weight 0, plus 9 Wikipedia rules and 4 extra rules at weight "
        "0.5). Before and after are scored with the same rule set. D under v2 cannot be compared with D "
        "under v1 (`eval/results/dev_lint_v1/report.md`)."
    )
    say("")
    say(
        "**Deviation from Wikipedia.** `triad_weak` (three-item lists that are not adjective triads) has "
        'weight 0 in v2, although Wikipedia\'s "Signs of AI writing" still counts lists of three as a sign. '
        "Reason given for the experiment: in 3 of the 8 meaning-audit rejections on the dev set the writer "
        "had deleted real list items to break such a list. `triad_strong` keeps weight 1."
    )
    say("")
    say(
        "**Where the rules come from.** Rules 1-9 (`wikipedia`) are the phrase lists of the task, taken from "
        'Wikipedia\'s "Signs of AI writing" (October 2026 version) literally, without added synonyms. Rules '
        "10-13 (`extra`) are not Wikipedia's: their phrases are the ones the task lists; the "
        "humanizer skill's sections 2, 7, 17 and 25 "
        "(`src/papertrail/prompts/third_party/humanizer/SKILL.md`) describe these patterns but do not "
        "contain these phrases word for word, so nothing was added from them."
    )
    say("")
    say(
        "**GPTZero.** Step 3 scanned the final versions of O-w2 and R-w2 on DEV-01 and DEV-04 (the "
        "tasks whose v0 was scanned before). All four came back at 100%, so the second step (the other "
        "two tasks and their v0) was not run; G-w2 and H-w2 were not scanned. Words sent: 7,771 "
        "(budget 12,000). Raw answers: `runs/<run_id>/scores/gptzero/raw/`."
    )
    say("")
    # ------------------------------------------------------------------ main table
    say("## 1. Each task and arm")
    say("")
    say(
        "D (rule set v2): weighted findings per 1,000 words, lower is better; for G, O, H, R: v0 -> final "
        "version of the `<arm>-w2` chain. Changed sentences: share of the final version's sentences that are "
        "not a sentence of v0 (whitespace aside). FK: Flesch-Kincaid grade of the six sections. GPTZero: AI "
        "probability of the whole text (`class_probabilities.ai`, official API); empty = not scanned."
    )
    say("")
    say("| Task | Arm | Chain / version | D (v2) | Changed sentences | FK grade | GPTZero AI (full text) |")
    say("|---|---|---|---|---|---|---|")
    for task_id in TASKS:
        row = rows[task_id]
        for arm in ("B0", "v0"):
            cell = row[arm]
            say(f"| {task_id} | {arm} | {arm} | {cell['d']:.2f} | | {cell['fk']:.2f} | {_pct(cell['ai'])} |")
        for arm in ARMS:
            cell = row[arm]
            if "missing" in cell:
                say(f"| {task_id} | {arm} | {arm}{SUFFIX}: {cell['missing']} | | | | |")
                continue
            version = cell["final"].version_id
            say(
                f"| {task_id} | {arm} | {arm}{SUFFIX} / {version} | {cell['d_before']:.2f} -> "
                f"{cell['d_after']:.2f} | {_pct(cell['changed'])} | {cell['fk']:.2f} | {_ai_cell(cell)} |"
            )
    say("")
    say(
        "For comparison of how much was changed (not of D): share of changed sentences in the final versions "
        "of the v1 chains of `eval/results/dev_lint_v1/` (same v0, rule set v1)."
    )
    say("")
    say(
        "| Task | "
        + " | ".join(f"{arm} (v1 chain)" for arm in ARMS)
        + " | "
        + " | ".join(f"{arm}{SUFFIX}" for arm in ARMS)
        + " |"
    )
    say("|---|" + "---|" * (2 * len(ARMS)))
    for task_id in TASKS:
        old = [f"{_pct(v1_changed[task_id][arm][1])} ({v1_changed[task_id][arm][0]})" for arm in ARMS]
        new = ["" if "missing" in rows[task_id][arm] else _pct(rows[task_id][arm]["changed"]) for arm in ARMS]
        say(f"| {task_id} | " + " | ".join(old) + " | " + " | ".join(new) + " |")
    say("")
    # ------------------------------------------------------------------ findings on v0
    say("## 2. Findings on v0 (rule set v2), by source and category")
    say("")
    say(
        "Findings with a weight above 0. Source `wikipedia`: rules 1-9; `extra`: rules 10-13 (not from "
        "Wikipedia); `v1`: the rules carried over from rule set v1. A phrase is counted once: a match that "
        "lies inside a phrase an earlier rule already counted in the same sentence is skipped (v1 rules "
        "first, then the v2 rules in their listed order)."
    )
    say("")
    counts = {task_id: v0_finding_counts(v0s[task_id]) for task_id in TASKS}
    keys = sorted(
        {key for c in counts.values() for key in c},
        key=lambda k: (
            ("wikipedia", "extra", "v1").index(k[0]),
            (*sl.V2_CATEGORIES, *sl.CATEGORIES).index(k[1]),
        ),
    )
    say("| Source | Category | " + " | ".join(TASKS) + " | Total |")
    say("|---|---|" + "---|" * (len(TASKS) + 1))
    for key in keys:
        values = [counts[t].get(key, 0) for t in TASKS]
        say(f"| {key[0]} | {key[1]} | " + " | ".join(str(v) for v in values) + f" | {sum(values)} |")
    for src in ("wikipedia", "extra", "v1"):
        values = [sum(n for (s, _), n in counts[t].items() if s == src) for t in TASKS]
        say(f"| **{src}** | all | " + " | ".join(str(v) for v in values) + f" | {sum(values)} |")
    say("")
    say(
        "Share of v0 sentences with at least one finding (weight above 0). The task expected about 13-18% "
        "for the Wikipedia rules alone and about 25-40% with the extra rules added:"
    )
    say("")
    say("| Rules | " + " | ".join(TASKS) + " |")
    say("|---|" + "---|" * len(TASKS))
    for label, rule_cfg in selfcheck_configs().items():
        cells = []
        for task_id in TASKS:
            flagged, total = flagged_sentences(v0s[task_id], rule_cfg), sentence_count(v0s[task_id])
            cells.append(f"{flagged}/{total} = {flagged / total:.1%}")
        say(f"| {label} | " + " | ".join(cells) + " |")
    say("")
    # ------------------------------------------------------------------ candidates
    say("## 3. Candidates of the revision chains")
    say("")
    say(
        "Accepted candidates passed every deterministic guard and the revision audit; a candidate with "
        "several reasons is counted once in the guard / audit / no-gain columns (audit first), as in the dev "
        "report. "
        "Reason codes count every code of every rejected candidate."
    )
    say("")
    say(
        "| Task | Chain | Rounds | Stop | Final | Candidates | Accepted | Rejected: guard | "
        "Rejected: audit | Rejected: no gain | Reason codes |"
    )
    say("|---|---|---|---|---|---|---|---|---|---|---|")
    for arm in ARMS:
        for task_id in TASKS:
            cell = rows[task_id][arm]
            if "missing" in cell:
                continue
            c = metrics.chain_counts(cell["report"])
            reasons = ", ".join(f"{k} {v}" for k, v in c["rejection_reasons"].items())
            say(
                f"| {task_id} | {arm}{SUFFIX} | {c['rounds']}/{c['max_rounds']} | {c['stop_reason']} | "
                f"{c['final_version_id']} | {c['candidates']} | {c['accepted']} | {c['rejected_by_guard']} | "
                f"{c['rejected_by_audit']} | {c['rejected_no_gain']} | {reasons} |"
            )
    say("")
    say(
        "O-w2 and the rule negative_parallelism (candidates whose work item had a negative_parallelism "
        "finding):"
    )
    say("")
    say(
        "| Task | Such candidates | Accepted | Rejected by the meaning audit (audit:meaning) | "
        "Other rejections |"
    )
    say("|---|---|---|---|---|")
    total = Counter()
    for task_id in TASKS:
        cell = rows[task_id]["O"]
        if "missing" in cell:
            continue
        store = system_store(task_id, source)
        n = acc = meaning = other = 0
        for record in cell["report"].rounds:
            decisions = {d.target: d for d in record.decisions}
            rejected_files = {}
            for relpath in record.rejected_files:
                data = store.read_json(relpath)
                rejected_files[data["target"]] = data
            for item in record.work_items:
                rules = {f["category"] for f in [*item["findings"], *item["sentence_findings"]]}
                if "negative_parallelism" not in rules or item["target"] not in decisions:
                    continue
                n += 1
                if decisions[item["target"]].accepted:
                    acc += 1
                elif "audit:meaning" in rejected_files.get(item["target"], {}).get("reason_codes", []):
                    meaning += 1
                else:
                    other += 1
        total.update({"n": n, "acc": acc, "meaning": meaning, "other": other})
        say(f"| {task_id} | {n} | {acc} | {meaning} | {other} |")
    say(f"| all | {total['n']} | {total['acc']} | {total['meaning']} | {total['other']} |")
    say("")
    # ------------------------------------------------------------------ examples
    say("## 4. Three accepted edits (O-w2, before -> after, verbatim)")
    say("")
    pool: list[dict[str, Any]] = []
    for task_id in TASKS:
        if "missing" not in rows[task_id]["O"]:
            for example in example_edits(system_store(task_id, source), f"O{SUFFIX}"):
                pool.append({**example, "task": task_id})
    pool.sort(key=lambda e: len(e["before"]) + len(e["after"]))
    shown: list[dict[str, Any]] = []

    def pick(wanted: str) -> dict[str, Any] | None:
        fits = [
            e
            for e in pool
            if e["category"] == wanted
            and len(e["before"]) <= 2
            and len(e["after"]) <= 3
            and all(s["before"] != e["before"] for s in shown)
        ]
        fresh = [e for e in fits if all(s["task"] != e["task"] for s in shown)]  # another task first
        return (fresh or fits or [None])[0]

    for wanted in (
        "negative_parallelism",
        "copula_avoidance",
        "significance",
        "ai_vocab",
        "staged_opener",
        "superficial_ing",
        "vague_connection",
        "about_the_document",
        "corrective_framing",
    ):
        if len(shown) == 3:
            break
        chosen = pick(wanted)
        if chosen is not None:
            shown.append(chosen)
    if not shown:
        say("No accepted O-w2 edit with a v2 finding (nothing to show).")
    for number, example in enumerate(shown, start=1):
        say(
            f'{number}. {example["task"]}, rule `{example["category"]}` (flagged: "{example["match"]}"), '
            f"round {example['round']}, work item `{example['target']}`"
        )
        say(f"   - before: {' '.join(example['before'])}")
        say(f"   - after: {' '.join(example['after']) if example['after'] else '(deleted)'}")
    say("")
    np_edits = [e for e in pool if e["category"] == "negative_parallelism"]
    np_edits.sort(key=lambda e: (e["task"], e["round"], e["target"]))
    swaps = [
        e
        for e in np_edits
        if "rather than" in " ".join(e["before"]).lower()
        and "rather than" not in " ".join(e["after"]).lower()
        and "instead of" in " ".join(e["after"]).lower()
    ]
    say(
        f"All {len(np_edits)} accepted O-w2 edits of a sentence flagged `negative_parallelism` are listed "
        f'verbatim in `{NP_EDITS.name}`. In {len(swaps)} of them "rather than" became "instead of", which '
        "rule set v2 does not flag: the construction stays and the score falls."
    )
    say("")
    problems = logged_problems()
    say(
        "Problems in accepted O-w2 edits that the guards and the revision audit let through, found by "
        "reading the edits (all the negative_parallelism edits above and the three examples; the other "
        "accepted edits were not read one by one). Each is logged in `eval/failures.jsonl` (detected by "
        "build_agent): "
        f"{len(problems)} case(s), "
        + ", ".join(f"{n} {t}" for t, n in sorted(Counter(c["type"] for c in problems).items()))
        + "."
    )
    say("")
    for case in problems:
        say(f"- {case['task_id']}, `{case['id']}` ({case['type']}): {case['summary'].split(' Before:')[0]}")
    say("")
    np_lines = [
        "# Lint v2 experiment: accepted O-w2 edits of sentences flagged negative_parallelism",
        "",
        "Generated by `uv run python scripts/lint_v2_experiment.py summary` from the run archives. Each "
        "entry: the sentences the accepted edit replaced around the flagged sentence, and what replaced "
        "them, exactly as archived (round's parent version -> round's version).",
        "",
    ]
    for number, example in enumerate(np_edits, start=1):
        np_lines.append(
            f"{number}. {example['task']}, round {example['round']}, work item `{example['target']}`, "
            f'flagged: "{example["match"]}"'
        )
        np_lines.append(f"   - before: {' '.join(example['before'])}")
        np_lines.append(f"   - after: {' '.join(example['after']) if example['after'] else '(deleted)'}")
    NP_EDITS.parent.mkdir(parents=True, exist_ok=True)
    NP_EDITS.write_text("\n".join(np_lines) + "\n", encoding="utf-8")
    # ------------------------------------------------------------------ verdict
    say("## 5. Verdict (criteria fixed before the run)")
    say("")
    say(
        '"Feasible" (可行): the final version passed the guards and the audit (every edit in it was '
        "accepted by both) and the GPTZero AI probability of the whole text is at most "
        f'{FEASIBLE_MAX_AI:.0%} on both scanned tasks ({", ".join(FIRST_SCAN_TASKS)}). "Promising" (有苗头): '
        f"on some task the AI probability fell by at least {PROMISING_DROP * 100:.0f} percentage points "
        """against that task's v0. Otherwise "not feasible" (不可行)."""
    )
    say("")
    say("| Arm | " + " | ".join(f"GPTZero {t} (v0 -> arm)" for t in FIRST_SCAN_TASKS) + " | Verdict |")
    say("|---|" + "---|" * (len(FIRST_SCAN_TASKS) + 1))
    for arm in ("B0", "v0", *ARMS):
        cells, ais, drops = [], [], []
        for task_id in FIRST_SCAN_TASKS:
            base = rows[task_id]["v0"]["ai"]
            cell = rows[task_id][arm]
            ai = cell.get("ai") if "missing" not in cell else None
            ais.append(ai)
            if ai is not None and base is not None:
                drops.append(base - ai)
            shown = _ai_cell(cell) if arm in ARMS and "missing" not in cell else _pct(ai)
            cells.append(f"{_pct(base)} -> {shown}" if ai is not None else f"{_pct(base)} -> not scanned")
        # any other scanned task counts for "promising" too
        for task_id in TASKS:
            if task_id in FIRST_SCAN_TASKS:
                continue
            cell, base = rows[task_id][arm], rows[task_id]["v0"]["ai"]
            ai = cell.get("ai") if "missing" not in cell else None
            if ai is not None and base is not None:
                drops.append(base - ai)
        if all(a is not None and a <= FEASIBLE_MAX_AI for a in ais):
            verdict = "可行 (feasible)"
        elif any(d >= PROMISING_DROP for d in drops):
            verdict = "有苗头 (promising)"
        else:
            verdict = "不可行 (not feasible)" + ("" if any(a is not None for a in ais) else ": not scanned")
        say(f"| {arm} | " + " | ".join(cells) + f" | {verdict} |")
    say("")
    # ------------------------------------------------------------------ cost
    say("## 6. Cost of the chains")
    say("")
    say(
        "OpenAI cost of each `<arm>-w2` chain as recorded in its loop report (calls answered from the cache "
        "cost $0)."
    )
    say("")
    say("| Task | " + " | ".join(f"{arm}{SUFFIX}" for arm in ARMS) + " | Task total |")
    say("|---|" + "---|" * (len(ARMS) + 1))
    grand = 0.0
    for task_id in TASKS:
        costs = []
        for arm in ARMS:
            cell = rows[task_id][arm]
            costs.append(None if "missing" in cell else float(cell["report"].totals.get("cost_usd", 0.0)))
        task_total = sum(c for c in costs if c is not None)
        grand += task_total
        say(
            f"| {task_id} | "
            + " | ".join("" if c is None else f"${c:.4f}" for c in costs)
            + f" | ${task_total:.4f} |"
        )
    say("| all | " + " | ".join("" for _ in ARMS) + f" | ${grand:.4f} |")
    say("")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    SUMMARY.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Written: {SUMMARY}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("selfcheck").set_defaults(func=cmd_selfcheck)
    run = sub.add_parser("run")
    run.add_argument("--arms", required=True, help="comma-separated, out of G, O, H, R")
    run.add_argument("--only", help="comma-separated task ids (default: all four)")
    run.set_defaults(func=cmd_run)
    sub.add_parser("summary").set_defaults(func=cmd_summary)
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
