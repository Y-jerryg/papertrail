"""``papertrail eval report --split dev|heldout`` (STEP_13 items 5, 8 and 9; eval/PROTOCOL.md sections 4, 8).

Writes ``eval/results/<split>/report.md`` with every table of the protocol, the per-category breakdowns, the
two tables of eval/EXPERIMENTS.md E6, the failure summary and the list of chart files; next to it
``metrics.json`` (every row with every number), ``metrics.csv`` (the main columns), ``charts/*.svg`` and
``failure_candidates.md``.

Rules the report keeps (PROTOCOL section 8): each task is listed on its own and summaries give a mean and a
range, without significance tests; paired comparisons give each task's difference and the number of tasks
that moved each way; a missing number is an empty cell with its reason in the notes, never a zero; a failed
arm is a row that says so; mock detector scores raise before anything is written; the linter's number is
called a style diagnostic, not a detector score.
"""

from __future__ import annotations

import csv
import io
import json
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from papertrail import config
from papertrail.evalkit import charts, metrics, sampling, stats
from papertrail.evalkit import study as study_mod
from papertrail.evalkit.runner import read_state, state_path
from papertrail.evalkit.tasks import EvalInputError
from papertrail.nodes import run_data
from papertrail.schemas import SECTION_NAMES, utc_now
from papertrail.store import RunStore, atomic_write_bytes, read_jsonl, to_plain

REPORT_FILE = "report.md"
METRICS_JSON = "metrics.json"
METRICS_CSV = "metrics.csv"
CANDIDATES_FILE = "failure_candidates.md"
CHARTS_DIR = "charts"
CANDIDATE_CASES = 10
EMPTY = ""


# =========================================================================== formatting
def _num(value: Any, digits: int = 2) -> str:
    return EMPTY if value is None else f"{value:.{digits}f}"


def _pct(value: Any, digits: int = 1) -> str:
    return EMPTY if value is None else f"{100 * value:.{digits}f}%"


def _money(value: Any) -> str:
    return EMPTY if value is None else f"${value:.4f}"


def table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> list[str]:
    def cell(value: Any) -> str:
        return str(value if value is not None else EMPTY).replace("|", "\\|").replace("\n", " ")

    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(cell(value) for value in row) + " |" for row in rows]
    return lines


def _mean_range(values: Sequence[float], digits: int = 2) -> str:
    summary = stats.mean_and_range(values)
    if summary is None:
        return EMPTY
    mean, low, high = summary
    return f"{mean:.{digits}f} ({low:.{digits}f} to {high:.{digits}f}; n={len(values)})"


def _index(rows: Sequence[Mapping[str, Any]]) -> dict[tuple[str, str], Mapping[str, Any]]:
    return {(row["task_id"], row["arm"]): row for row in rows}


def _full_ai(row: Mapping[str, Any] | None) -> float | None:
    if not row or not row.get("gptzero"):
        return None
    return (row["gptzero"].get("full") or {}).get("ai")


# =========================================================================== sections of the report
def _status_section(
    rows: Sequence[Mapping[str, Any]], arms: Sequence[str], tasks: Sequence[str]
) -> list[str]:
    by = _index(rows)
    body = []
    for task in tasks:
        cells = [task]
        for arm in arms:
            row = by.get((task, arm))
            cells.append(
                "not run" if row is None else ("done" if row["status"] == "done" else row["status"].upper())
            )
        body.append(cells)
    lines = ["## 1. What ran", "", *table(["Task", *arms], body), ""]
    problems = [row for row in rows if row["status"] != "done"]
    if problems:
        lines += ["Arms without a result (each counts as a failure, PROTOCOL section 8 rule 7):", ""]
        lines += [f"- {row['task_id']} / {row['arm']}: {row['status']}: {row['reason']}" for row in problems]
        lines.append("")
    return lines


def _structure_section(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    body = []
    for row in rows:
        if row["status"] != "done":
            continue
        words = row["words_by_section"] or {}
        body.append(
            [
                row["task_id"],
                row["arm"],
                row["version_id"],
                {True: "yes", False: "NO", None: EMPTY}[row["six_sections"]],
                ", ".join(row["sections_missing"] or []),
                row["words_total"],
                *[words.get(name, EMPTY) for name in SECTION_NAMES],
            ]
        )
    return [
        "## 2. Structure and length (M1)",
        "",
        *table(["Task", "Arm", "Version", "Six sections", "Missing", "Words", *SECTION_NAMES], body),
        "",
        "B0 word counts are those of the reply as written (its own citation markers included, its reference "
        "list excluded).",
        "",
    ]


def _citation_section(rows: Sequence[Mapping[str, Any]], split: str) -> list[str]:
    system = [
        [row["task_id"], row["arm"], row["version_id"], row["cite_keys"], _pct(row["cite_key_validity"])]
        for row in rows
        if row["status"] == "done" and row["arm"] != "B0"
    ]
    lines = [
        "## 3. Citations (M2)",
        "",
        "System drafts: share of citation keys that resolve to a source the run retrieved.",
        "",
        *table(["Task", "Arm", "Version", "Citation keys", "Resolve to a retrieved source"], system),
        "",
        "Baseline: its reference list against Semantic Scholar and arXiv. The automatic screen is a "
        "first pass; "
        "the reviewed column is what a person confirmed. An entry the screen could not check is not "
        "counted as "
        "missing.",
        "",
    ]
    body = []
    notes = []
    for row in rows:
        if row["arm"] != "B0" or row["status"] != "done":
            continue
        info = row["baseline_citations"] or {}
        auto = info.get("auto")
        human = info.get("human")
        screened = sum(auto[name] for name in ("found", "suspected", "not_found")) if auto else 0
        auto_rate = (auto["found"] / screened) if auto and screened else None
        reviewed = EMPTY
        human_rate = None
        if human and human["reviewed"]:
            counts = human["counts"]
            reviewed = (
                f"{human['reviewed']}/{human['rows']}: exists {counts['exists']}, does not exist "
                f"{counts['does_not_exist']}, unsure {counts['unsure']}"
            )
            human_rate = counts["exists"] / human["reviewed"]
            if human["reviewed"] < human["rows"]:
                notes.append(
                    f"{row['task_id']}: {human['rows'] - human['reviewed']} reference(s) not reviewed yet"
                )
        else:
            where = (
                human["file"] if human else f"eval/results/{split}/baseline_citations/{row['task_id']}.csv"
            )
            notes.append(f"{row['task_id']}: not reviewed by a person yet (fill human_verdict in {where})")
        body.append(
            [
                row["task_id"],
                info.get("references"),
                EMPTY if not auto else auto["found"],
                EMPTY if not auto else auto["suspected"],
                EMPTY if not auto else auto["not_found"],
                EMPTY if not auto else auto["unparsed"],
                EMPTY if not auto else auto["unchecked"],
                _pct(auto_rate),
                reviewed,
                _pct(human_rate),
            ]
        )
    lines += table(
        [
            "Task",
            "References",
            "Found",
            "Suspected",
            "Not found",
            "Unparsed",
            "Unchecked",
            "Found / screened (automatic)",
            "Reviewed by a person",
            "Exists / reviewed",
        ],
        body,
    )
    lines.append("")
    lines += [f"- {note}" for note in notes]
    lines.append("")
    audit = []
    for row in rows:
        if row["arm"] != "v0" or row["status"] != "done" or not row.get("support_audit"):
            continue
        verdicts = row["support_audit"].get("verdicts") or {}
        audit.append(
            [
                row["task_id"],
                row["support_audit"].get("cited_sentences"),
                *[
                    verdicts.get(name, EMPTY)
                    for name in ("supported", "partial", "unsupported", "contradicted")
                ],
            ]
        )
    lines += [
        "Automatic support audit of the cited sentences of v0 (a model's judgement; its agreement with a "
        "person is M3a, section 8):",
        "",
        *table(["Task", "Cited sentences", "Supported", "Partial", "Unsupported", "Contradicted"], audit),
        "",
    ]
    return lines


def _paired(
    rows: Sequence[Mapping[str, Any]],
    arms: Sequence[str],
    tasks: Sequence[str],
    value,
    label: str,
    digits: int,
):
    """Per-task differences ``arm final - v0`` of ``value(row)`` and their summary, one line per arm."""
    by = _index(rows)
    body = []
    for arm in arms:
        if arm == "v0":
            continue
        pairs = [(task, value(by.get((task, "v0"))), value(by.get((task, arm)))) for task in tasks]
        usable = [(task, a, b) for task, a, b in pairs if a is not None and b is not None]
        if not usable:
            body.append([arm, 0, EMPTY, EMPTY, EMPTY, EMPTY])
            continue
        summary = stats.paired_differences([a for _, a, _ in usable], [b for _, _, b in usable])
        each = ", ".join(
            f"{task} {diff:+.{digits}f}"
            for (task, _, _), diff in zip(usable, summary.differences, strict=True)
        )
        body.append(
            [
                arm,
                summary.n,
                each,
                f"{summary.mean:+.{digits}f}",
                f"{summary.minimum:+.{digits}f} to {summary.maximum:+.{digits}f}",
                f"{summary.decreased} down, {summary.increased} up, {summary.unchanged} same",
            ]
        )
    return table(
        ["Arm", "Tasks with both", f"{label}: arm - v0, per task", "Mean", "Range", "Direction"], body
    )


def _style_section(rows: Sequence[Mapping[str, Any]], arms: Sequence[str], tasks: Sequence[str]) -> list[str]:
    by = _index(rows)
    density = [[task, *[_num((by.get((task, arm)) or {}).get("density")) for arm in arms]] for task in tasks]
    present = {name for row in rows for name in (row.get("by_category") or {})}
    categories = [
        *metrics.COURSE_CATEGORIES,
        *[c for c in metrics.CATEGORIES if c not in metrics.COURSE_CATEGORIES],
        *[c for c in metrics.V2_CATEGORIES if c in present],
    ]
    chain_arms = [a for a in arms if a not in ("B0", "v0")]
    changed = [
        [task, *[_pct((by.get((task, arm)) or {}).get("changed_share")) for arm in chain_arms]]
        for task in tasks
    ]
    by_category = []
    for arm in arms:
        chosen = [row for row in rows if row["arm"] == arm and row["by_category"] and row["words_total"]]
        cells = [arm, len(chosen)]
        for name in categories:
            values = [1000 * row["by_category"].get(name, 0.0) / row["words_total"] for row in chosen]
            cells.append(_num(sum(values) / len(values)) if values else EMPTY)
        by_category.append(cells)
    readability = [
        [task, *[_num((by.get((task, arm)) or {}).get("fk_grade")) for arm in arms]] for task in tasks
    ]
    return [
        "## 4. Style diagnostics (M4) and readability (M6)",
        "",
        "D: weighted flagged patterns per 1,000 words, lower is better. This is our own diagnostic, with the "
        f"linter's built-in (uncalibrated) thresholds and style rule set {metrics.lint_rule_set()}. It is "
        "not an AI-detector score. Every D in this report uses that one rule set, before and after.",
        "",
        *(
            [
                "Rule set v2: the original rules (triad_weak at weight 0) plus nine rules taken literally "
                "from Wikipedia's \"Signs of AI writing\" and four extra rules that are not Wikipedia's; "
                'the rule negative_parallelism also counts "instead of", a supplement to Wikipedia\'s '
                "literal list.",
                "",
            ]
            if metrics.lint_rule_set() == "v2"
            else []
        ),
        *table(["Task", *arms], density),
        "",
        "Change against v0 (same task, same v0):",
        "",
        *_paired(
            rows, [a for a in arms if a not in ("B0",)], tasks, lambda r: (r or {}).get("density"), "D", 2
        ),
        "",
        "Changed sentences: share of the final version's sentences that are not a sentence of v0 (whitespace "
        "aside; 0.0% when no round was accepted):",
        "",
        *table(["Task", *chain_arms], changed),
        "",
        "By symptom category (mean weighted patterns per 1,000 words over the tasks with a result):",
        "",
        *table(["Arm", "Tasks", *categories], by_category),
        "",
        "Flesch-Kincaid grade (M6; no human reference band yet: the calibration on human paragraphs is "
        "not done):",
        "",
        *table(["Task", *arms], readability),
        "",
    ]


def _gptzero_section(
    rows: Sequence[Mapping[str, Any]], arms: Sequence[str], tasks: Sequence[str]
) -> list[str]:
    by = _index(rows)
    body = []
    pending: Counter[str] = Counter()
    for task in tasks:
        cells = [task]
        for arm in arms:
            row = by.get((task, arm))
            ai = _full_ai(row)
            if ai is not None:
                unit = row["gptzero"]["full"]
                cells.append(f"{100 * ai:.1f}% ({unit.get('mode')}, {unit.get('words')} w)")
            else:
                cells.append(EMPTY)
                if row is None or row["status"] != "done":
                    pending["arm has no result"] += 1
                elif not row.get("gptzero"):
                    pending["no scannable version (structure incomplete)"] += 1
                else:
                    unit = row["gptzero"].get("full") or {}
                    pending[unit.get("reason") or unit.get("state") or "pending"] += 1
        body.append(cells)
    lines = [
        "## 5. GPTZero (M5)",
        "",
        "Primary metric: the AI probability of the whole paper (`class_probabilities.ai`), v0 against "
        "a final "
        "version of the same task. A detector score is one signal, not a verdict.",
        "",
        *table(["Task", *arms], body),
        "",
    ]
    if pending:
        lines.append(
            "Empty cells: "
            + "; ".join(f"{count} x {reason}" for reason, count in pending.most_common())
            + "."
        )
        lines.append("")
    lines += [
        "Change against v0 (percentage points of the AI probability):",
        "",
        *_paired(
            rows,
            [a for a in arms if a != "B0"],
            tasks,
            lambda r: None if _full_ai(r) is None else 100 * _full_ai(r),
            "AI probability",
            1,
        ),
        "",
    ]
    sections = []
    for row in rows:
        if row["status"] != "done" or not row.get("gptzero"):
            continue
        for scope in SECTION_NAMES:
            unit = row["gptzero"].get(scope) or {}
            if unit.get("ai") is not None:
                sections.append(
                    [row["task_id"], row["arm"], scope, unit.get("words"), f"{100 * unit['ai']:.1f}%"]
                )
    if sections:
        lines += [
            "Section scores (short texts give unstable scores: read the word count):",
            "",
            *table(["Task", "Arm", "Section", "Words", "AI probability"], sections),
            "",
        ]
    return lines


def _chain_section(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    body = []
    for row in rows:
        chain = row.get("chain")
        if row["status"] != "done" or not chain:
            continue
        reasons = ", ".join(f"{code} {count}" for code, count in chain["rejection_reasons"].items())
        ratio = chain.get("rewrite_ratio")
        body.append(
            [
                row["task_id"],
                row["arm"],
                f"{chain['rounds']}/{chain['max_rounds']}",
                chain["stop_reason"],
                chain["final_version_id"],
                chain["candidates"],
                chain["accepted"],
                chain["rejected_by_guard"],
                chain["rejected_by_audit"],
                chain["rejected_no_gain"],
                EMPTY if not ratio else ", ".join(_pct(value) for value in ratio),
                reasons,
            ]
        )
    return [
        "## 6. Content preservation, automatic part (M7a)",
        "",
        "Candidates of each revision chain: accepted, or rejected by a deterministic guard or check, by the "
        "revision audit, or by the no-gain rule. A candidate with several reasons is counted once, under the "
        "audit if the audit rejected it.",
        "",
        *table(
            [
                "Task",
                "Arm",
                "Rounds",
                "Stop",
                "Final",
                "Candidates",
                "Accepted",
                "Rejected: guard",
                "Rejected: audit",
                "Rejected: no gain",
                "Rewrite ratio per round",
                "Reason codes",
            ],
            body,
        ),
        "",
    ]


def _cost_section(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    target = config.mode_params(config.EVAL_RUN_MODE)
    body = []
    for row in rows:
        if row["status"] != "done":
            continue
        within = EMPTY
        if row["arm"] in config.EVAL_CHAIN_ARMS and None not in (row["run_cost_usd"], row["run_elapsed_s"]):
            ok = (
                row["run_cost_usd"] <= target.target_cost_usd
                and row["run_elapsed_s"] <= target.target_minutes * 60
            )
            within = "yes" if ok else "NO"
        body.append(
            [
                row["task_id"],
                row["arm"],
                _money(row["cost_usd"]),
                _num(row["elapsed_s"], 0),
                _money(row["run_cost_usd"]),
                EMPTY if row["run_elapsed_s"] is None else f"{row['run_elapsed_s'] / 60:.1f}",
                within,
            ]
        )
    return [
        "## 7. Cost and time (M8)",
        "",
        "Arm: the arm's own model calls as first run (ledger), and its stage or round time. Whole run: "
        "v0 plus "
        f"that arm, against the {config.EVAL_RUN_MODE}-mode target of ${target.target_cost_usd:.2f} and "
        f"{target.target_minutes:g} min. A part that was reused from an earlier invocation keeps the "
        "numbers of "
        "its first run; a part answered from the model cache shows the cost recorded then (possibly $0).",
        "",
        *table(
            [
                "Task",
                "Arm",
                "Arm cost",
                "Arm time (s)",
                "Whole run cost",
                "Whole run time (min)",
                "Within target",
            ],
            body,
        ),
        "",
    ]


def _human_section(split: str) -> list[str]:
    lines = ["## 8. Human spot checks (M3, M3a, M7b)", ""]
    summary = sampling.read_summary(split)
    folder = sampling.audit_dir(split)
    if summary is None:
        state = "drawn but not imported" if (folder / sampling.SUPPORT_SHEET).is_file() else "not drawn yet"
        return lines + [
            f"Not available: the samples are {state}. `papertrail eval audit-sample --split {split}` "
            "writes the "
            f"sheets to {folder}; a person fills in `human_verdict`; `papertrail eval audit-import --split "
            f"{split}` brings the verdicts into this report.",
            "",
        ]
    support = summary.get("support")
    if support:
        body = []
        for label in ("system", "baseline"):
            group = support[label]
            counts = group["counts"]
            share = (counts["supported"] / group["judged"]) if group["judged"] else None
            body.append(
                [
                    label + (f" (arm {support.get('support_arm')})" if label == "system" else " (B0)"),
                    group["rows"],
                    group["judged"],
                    group["not_judged"],
                    counts["supported"],
                    counts["partial"],
                    counts["unsupported"],
                    EMPTY
                    if share is None
                    else stats.exact_binomial_ci(counts["supported"], group["judged"]).text(),
                ]
            )
        agreement = support["agreement_with_auto"]
        lines += [
            "Claim support, judged by a person against the evidence (M3):",
            "",
            *table(
                [
                    "Draft",
                    "Sampled",
                    "Judged",
                    "Not judged",
                    "Supported",
                    "Partial",
                    "Unsupported",
                    "Supported / judged",
                ],
                body,
            ),
            "",
            "Agreement of the automatic audit with the person (M3a): "
            + (
                "no sentence has both verdicts yet."
                if not agreement["compared"]
                else f"{agreement['agree']}/{agreement['compared']} = {_pct(agreement['share'])} "
                f"({agreement['note']}; pairs: "
                + ", ".join(f"{pair} x{count}" for pair, count in agreement["pairs"].items())
                + ")."
            ),
            "",
        ]
    else:
        lines += ["Claim support (M3): no support sheet.", ""]
    edits = summary.get("edits")
    if edits:
        body = [
            [
                arm,
                g["rows"],
                g["judged"],
                g["not_judged"],
                g["counts"]["same"],
                g["counts"]["changed"],
                g["counts"]["unsure"],
            ]
            for arm, g in edits["by_arm"].items()
        ]
        lines += [
            "Accepted edits, judged by a person: is the meaning the same (M7b)?",
            "",
            *table(["Arm", "Sampled", "Judged", "Not judged", "Same", "Changed", "Unsure"], body),
            "",
        ]
    else:
        lines += ["Accepted edits (M7b): no edit sheet.", ""]
    return lines


def _breakdown_section(rows: Sequence[Mapping[str, Any]], arms: Sequence[str]) -> list[str]:
    by = _index(rows)
    lines = ["## 9. Breakdowns (per category)", ""]
    for field_name, title in (("brief_type", "By task type"), ("domain", "By domain")):
        body = []
        for group in sorted({row[field_name] for row in rows if row[field_name]}):
            for arm in arms:
                chosen = [row for row in rows if row[field_name] == group and row["arm"] == arm]
                done = [row for row in chosen if row["status"] == "done"]
                density = [row["density"] for row in done if row["density"] is not None]
                change = [
                    row["density"] - by[(row["task_id"], "v0")]["density"]
                    for row in done
                    if arm not in ("B0", "v0")
                    and row["density"] is not None
                    and (by.get((row["task_id"], "v0")) or {}).get("density") is not None
                ]
                validity = [row["cite_key_validity"] for row in done if row["cite_key_validity"] is not None]
                ai = [100 * _full_ai(row) for row in done if _full_ai(row) is not None]
                body.append(
                    [
                        group,
                        arm,
                        f"{len(done)}/{len(chosen)}",
                        _mean_range(density),
                        _mean_range(change),
                        _mean_range([100 * value for value in validity], 1),
                        _mean_range(ai, 1),
                    ]
                )
        lines += [
            f"{title} (mean, range and number of tasks; no significance test with this few tasks):",
            "",
            *table(
                [
                    "Group",
                    "Arm",
                    "Tasks done",
                    "D",
                    "D change vs v0",
                    "Citation keys resolved (%)",
                    "GPTZero AI (%)",
                ],
                body,
            ),
            "",
        ]
    body = []
    for arm in arms:
        chosen = [row for row in rows if row["arm"] == arm and row["density_by_section"]]
        cells = [arm, len(chosen)]
        for name in SECTION_NAMES:
            values = [row["density_by_section"][name] for row in chosen if name in row["density_by_section"]]
            cells.append(_num(sum(values) / len(values)) if values else EMPTY)
        body.append(cells)
    lines += [
        "By section (mean D of the section over the tasks with a result):",
        "",
        *table(["Arm", "Tasks", *SECTION_NAMES], body),
        "",
    ]
    lines.append("By symptom category: section 4.")
    lines.append("")
    return lines


def _e6_section(
    split: str, state: Mapping[str, Any], rows: Sequence[Mapping[str, Any]], runs_dir: Path | None
) -> list[str]:
    lines = ["## 10. Our diagnostic against human text and against GPTZero (E6)", ""]
    # ---- table 1: paragraph-level D, human reference paragraphs against the split's v0 paragraphs
    generated: list[float] = []
    for task_id in sorted(state.get("tasks", {})):
        record = state["tasks"][task_id].get("arms", {}).get("v0", {})
        if record.get("status") != "done":
            continue
        store = RunStore.open(record["run_id"], runs_dir=runs_dir)
        generated.extend(item["density"] for item in metrics.paragraph_densities(run_data.read_v0(store)))
    human: list[float] = []
    human_note = None
    try:
        folder = config.human_refs_dir()
        for row in study_mod.read_manifest(folder):
            path = folder / row["file"].strip()
            if path.is_file():
                human.append(metrics.text_density(path.read_text(encoding="utf-8-sig"))[0])
    except study_mod.StudyError as exc:
        human_note = str(exc)
    value = stats.auc(generated, human)
    lines += [
        "Discrimination: can paragraph-level D tell the split's v0 paragraphs from human reference "
        "paragraphs "
        "(calib and study)? AUC is the chance that a v0 paragraph has a higher D than a human one "
        "(0.5: none).",
        "",
        *table(
            [
                "v0 paragraphs",
                "Human paragraphs",
                "AUC",
                "Mean D of v0 paragraphs",
                "Mean D of human paragraphs",
            ],
            [
                [
                    len(generated),
                    len(human),
                    _num(value, 3),
                    _num(sum(generated) / len(generated)) if generated else EMPTY,
                    _num(sum(human) / len(human)) if human else EMPTY,
                ]
            ],
        ),
        "",
    ]
    if value is None:
        lines.append(
            "AUC not available: "
            + (
                human_note
                or ("no human reference paragraph found" if not human else "no v0 paragraph in this split")
            )
            + "."
        )
        lines.append("")
    # ---- table 2: D against the GPTZero AI probability over every scanned unit
    pairs: list[tuple[float, float]] = []
    by = _index(rows)
    moved_same = moved_opposite = unmoved = 0
    for row in rows:
        if row["status"] != "done" or not row.get("gptzero"):
            continue
        for scope, unit in row["gptzero"].items():
            if unit.get("ai") is None:
                continue
            d = row["density"] if scope == "full" else (row["density_by_section"] or {}).get(scope)
            if d is None:
                continue
            pairs.append((d, unit["ai"]))
            if row["arm"] in config.EVAL_CHAIN_ARMS:
                start = by.get((row["task_id"], "v0"))
                start_unit = ((start or {}).get("gptzero") or {}).get(scope) or {}
                start_d = None
                if start:
                    start_d = (
                        start["density"]
                        if scope == "full"
                        else (start["density_by_section"] or {}).get(scope)
                    )
                if start_unit.get("ai") is None or start_d is None:
                    continue
                d_change, ai_change = d - start_d, unit["ai"] - start_unit["ai"]
                if d_change == 0 or ai_change == 0:
                    unmoved += 1
                elif (d_change > 0) == (ai_change > 0):
                    moved_same += 1
                else:
                    moved_opposite += 1
    ai_values = [ai for _, ai in pairs]
    spread = (max(ai_values) - min(ai_values)) if ai_values else 0.0
    if len(pairs) < config.E6_MIN_SCANNED_UNITS:
        verdict = f"cannot be judged: {len(pairs)} scanned unit(s), fewer than {config.E6_MIN_SCANNED_UNITS}"
        rho = EMPTY
    elif spread < config.E6_MIN_AI_RANGE:
        verdict = (
            f"cannot be judged: the AI probabilities span only {100 * spread:.1f} percentage points, "
            "so a rank "
            "correlation carries no information"
        )
        rho = EMPTY
    else:
        coefficient = stats.spearman([d for d, _ in pairs], ai_values)
        rho = _num(coefficient, 3)
        verdict = (
            "not defined (one variable is constant)"
            if coefficient is None
            else "Spearman's rho over the scanned units"
        )
    lines += [
        "Agreement with GPTZero over every scanned unit (whole papers and sections, all arms):",
        "",
        *table(
            [
                "Scanned units",
                "Spread of AI probability (points)",
                "Spearman rho (D, AI probability)",
                "Reading",
            ],
            [[len(pairs), _num(100 * spread, 1) if pairs else EMPTY, rho, verdict]],
        ),
        "",
        f"Units scanned both in v0 and in a final version: D and the AI probability moved the same way in "
        f"{moved_same}, opposite ways in {moved_opposite}; at least one of the two did not move in "
        f"{unmoved}.",
        "",
    ]
    return lines


def _study_section(split: str) -> list[str]:
    lines = ["## 11. Reader study (M9)", ""]
    score = study_mod.read_score()
    if score is None:
        return lines + [
            "Not available: no scored reader study (`papertrail study build`, then `papertrail study "
            "score` once "
            "the readers returned their sheets).",
            "",
        ]
    if score.get("split") != split:
        return lines + [
            f"The scored reader study belongs to split {score.get('split')}; nothing to show for {split}.",
            "",
        ]
    return lines + study_mod.score_markdown(score).split("\n")[2:]


def failure_summary(
    run_ids: set[str], task_ids: set[str]
) -> tuple[list[str], list[dict[str, Any]], list[dict[str, Any]]]:
    """(report lines, all failures, the candidate cases). Candidates: one case per failure type first (most
    frequent types first; within a type the most severe, then the most recent, preferring this split's
    runs), then the most severe remaining ones, up to ``CANDIDATE_CASES``."""
    failures = read_jsonl(config.failures_file(), missing_ok=True)
    mine = [f for f in failures if f.get("run_id") in run_ids or f.get("task_id") in task_ids]
    by_type: Counter[str] = Counter(f["type"] for f in failures)
    mine_by_type: Counter[str] = Counter(f["type"] for f in mine)
    body = []
    for name, count in by_type.most_common():
        chosen = [f for f in failures if f["type"] == name]
        body.append(
            [
                name,
                count,
                mine_by_type.get(name, 0),
                ", ".join(f"{who} {n}" for who, n in Counter(f["detected_by"] for f in chosen).most_common()),
                ", ".join(
                    f"{status} {n}" for status, n in Counter(f["status"] for f in chosen).most_common()
                ),
                max(f["severity"] for f in chosen),
            ]
        )

    def rank(item: Mapping[str, Any]) -> tuple[Any, ...]:
        own = item.get("run_id") in run_ids or item.get("task_id") in task_ids
        return (own, item["severity"], str(item["ts"]))

    candidates: list[dict[str, Any]] = []
    for name, _count in by_type.most_common():
        if len(candidates) >= CANDIDATE_CASES:
            break
        candidates.append(max((f for f in failures if f["type"] == name), key=rank))
    taken = {item["id"] for item in candidates}
    for item in sorted((f for f in failures if f["id"] not in taken), key=rank, reverse=True):
        if len(candidates) >= CANDIDATE_CASES:
            break
        candidates.append(item)
    lines = [
        "## 12. Failures",
        "",
        f"`eval/failures.jsonl` holds {len(failures)} case(s); {len(mine)} belong to this split's runs "
        "or tasks.",
        "",
        *table(["Type", "Cases", "Of this split", "Detected by", "Status", "Highest severity"], body),
        "",
    ]
    return lines, failures, candidates


def candidates_markdown(split: str, candidates: Sequence[Mapping[str, Any]]) -> str:
    lines = [
        f"# Candidate failure cases ({split})",
        "",
        f"{len(candidates)} case(s) chosen by `papertrail eval report` to cover as many failure types as "
        "possible (PROTOCOL section 7). They are candidates: pick at least 10 for the evaluation report, "
        "including ones that are not fixed, and write each analysis yourself.",
        "",
    ]
    for number, item in enumerate(candidates, start=1):
        lines += [
            f"## {number}. {item['type']} ({item['id']})",
            "",
            f"- Stage: {item['stage']}; severity {item['severity']}; detected by "
            f"{item['detected_by']}; status {item['status']}",
            f"- Run: {item.get('run_id') or '-'}; task: {item.get('task_id') or '-'}; evidence: "
            f"{item.get('evidence_path') or '-'}",
            f"- Summary: {item['summary']}",
            f"- Recorded root cause: {item.get('root_cause') or '(none recorded)'}",
            f"- Recorded fix: {item.get('fix') or '(none recorded)'}",
            "",
            "Analysis (to be written by a person): what happened; in which stage; root cause; did the system "
            "catch it itself (guard or audit); what would change with more time.",
            "",
        ]
    return "\n".join(lines)


def _charts(
    folder: Path, rows: Sequence[Mapping[str, Any]], arms: Sequence[str], tasks: Sequence[str]
) -> list[tuple[Path, str]]:
    by = _index(rows)
    made: list[tuple[Path, str]] = []
    density = {arm: [(by.get((task, arm)) or {}).get("density") for task in tasks] for arm in arms}
    if any(value is not None for values in density.values() for value in values):
        path = charts.grouped_bars(
            folder / "density_by_arm.svg",
            "Style diagnostics: D per 1,000 words by task and arm (lower is better; not a detector score)",
            tasks,
            density,
            "D (weighted patterns / 1,000 words)",
        )
        made.append((path, "D by task and arm"))
    ai = {
        arm: [
            None if _full_ai(by.get((task, arm))) is None else 100 * _full_ai(by.get((task, arm)))
            for task in tasks
        ]
        for arm in arms
    }
    if any(value is not None for values in ai.values() for value in values):
        path = charts.grouped_bars(
            folder / "gptzero_by_arm.svg",
            "GPTZero: AI probability of the whole paper by task and arm (%)",
            tasks,
            ai,
            "AI probability (%)",
        )
        made.append((path, "GPTZero AI probability by task and arm"))
    categories = list(metrics.COURSE_CATEGORIES)
    per_arm: dict[str, list[float | None]] = {}
    for arm in arms:
        chosen = [row for row in rows if row["arm"] == arm and row["by_category"] and row["words_total"]]
        per_arm[arm] = [
            (
                sum(1000 * row["by_category"].get(name, 0.0) / row["words_total"] for row in chosen)
                / len(chosen)
            )
            if chosen
            else None
            for name in categories
        ]
    if any(value is not None for values in per_arm.values() for value in values):
        path = charts.grouped_bars(
            folder / "categories_by_arm.svg",
            "Style diagnostics by symptom category (mean over tasks, per 1,000 words)",
            categories,
            per_arm,
            "weighted patterns / 1,000 words",
        )
        made.append((path, "symptom categories by arm"))
    return made


# =========================================================================== the report
def _metrics_csv(rows: Sequence[Mapping[str, Any]]) -> str:
    fields = [
        "task_id",
        "brief_type",
        "domain",
        "arm",
        "status",
        "run_id",
        "version_id",
        "six_sections",
        "words_total",
        "density",
        "fk_grade",
        "changed_share",
        "cite_keys",
        "cite_key_validity",
        "gptzero_full_ai",
        "cost_usd",
        "elapsed_s",
        "run_cost_usd",
        "run_elapsed_s",
        "reason",
    ]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fields, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        flat = {name: ("" if row.get(name) is None else row.get(name)) for name in fields}
        ai = _full_ai(row)
        flat["gptzero_full_ai"] = "" if ai is None else ai
        writer.writerow(flat)
    return buffer.getvalue()


def build_report(split: str, *, runs_dir: Path | None = None) -> dict[str, Any]:
    """Generate the report of a split from its state file and the archives (module docstring). Returns the
    paths written and the rows. Raises :class:`EvalInputError` when nothing was run for the split."""
    if split not in config.EVAL_SPLITS:
        raise EvalInputError(f"unknown split {split!r}; expected one of {', '.join(config.EVAL_SPLITS)}")
    state = read_state(split)
    if not state.get("tasks"):
        raise EvalInputError(
            f"nothing has been run for split {split} ({state_path(split)} has no task): run "
            f"`papertrail eval run --split {split}` first"
        )
    rows = metrics.collect_rows(split, state, runs_dir=runs_dir)  # raises on a mock detector score
    tasks = sorted(state["tasks"])
    arms = [arm for arm in config.EVAL_ARMS if any(row["arm"] == arm for row in rows)]
    folder = config.eval_results_dir(split)
    run_ids = {row["run_id"] for row in rows if row["run_id"]}
    failure_lines, failures, candidates = failure_summary(run_ids, set(tasks))
    chart_files = _charts(folder / CHARTS_DIR, rows, arms, tasks)
    label = {
        "dev": "DEVELOPMENT set: these tasks were used to build and tune the system. Not a held-out result.",
        "heldout": "HELD-OUT set: tasks written by teammates and handed over after the freeze tag.",
    }[split]
    lines = [
        f"# Evaluation report: {split} split",
        "",
        f"Generated {utc_now():%Y-%m-%d %H:%M} UTC by `papertrail eval report --split {split}` from "
        f"`{state_path(split).name}` and the run archives. {label}",
        "",
        f"Tasks: {len(tasks)}. Arms: {', '.join(arms)} (B0 baseline: same model, brief only, one call; "
        "v0: the "
        "system's checked first draft; G generic rewrite, control; O targeted edits; H humanizer agent; R "
        "claim-based rewrite; definitions in eval/PROTOCOL.md section 3). All arms of a task start from the "
        "same v0.",
        "",
        "How to read it: every task is listed on its own; summaries give a mean and a range and no "
        "significance test (few tasks). An empty cell means the number does not exist yet, and the "
        "text below "
        "the table says why. Nothing is filled in or estimated.",
        "",
        *_status_section(rows, arms, tasks),
        *_structure_section(rows),
        *_citation_section(rows, split),
        *_style_section(rows, arms, tasks),
        *_gptzero_section(rows, arms, tasks),
        *_chain_section(rows),
        *_cost_section(rows),
        *_human_section(split),
        *_breakdown_section(rows, arms),
        *_e6_section(split, state, rows, runs_dir),
        *_study_section(split),
        *failure_lines,
        f"Candidate cases for the case-by-case analysis: `{CANDIDATES_FILE}` ({len(candidates)} case(s)).",
        "",
        "## 13. Files",
        "",
        f"- `{METRICS_JSON}`: every row with every number; `{METRICS_CSV}`: the main columns.",
        *[f"- `{CHARTS_DIR}/{path.name}`: {what}." for path, what in chart_files],
    ]
    notes = [f"- {row['task_id']} / {row['arm']}: {note}" for row in rows for note in row.get("notes", [])]
    if notes:
        lines += ["", "Notes on single rows:", "", *notes]
    lines.append("")
    report_path = folder / REPORT_FILE
    atomic_write_bytes(report_path, "\n".join(lines).encode("utf-8"))
    payload = {"split": split, "generated_at": utc_now(), "arms": arms, "tasks": tasks, "rows": rows}
    atomic_write_bytes(
        folder / METRICS_JSON,
        (json.dumps(to_plain(payload), ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
    )
    atomic_write_bytes(folder / METRICS_CSV, _metrics_csv(rows).encode("utf-8"))
    atomic_write_bytes(folder / CANDIDATES_FILE, candidates_markdown(split, candidates).encode("utf-8"))
    return {
        "report": report_path,
        "folder": folder,
        "rows": rows,
        "arms": arms,
        "tasks": tasks,
        "charts": [path for path, _ in chart_files],
        "failures": len(failures),
        "candidates": len(candidates),
    }


__all__ = [
    "CANDIDATES_FILE",
    "METRICS_CSV",
    "METRICS_JSON",
    "REPORT_FILE",
    "build_report",
    "candidates_markdown",
    "failure_summary",
    "table",
]
