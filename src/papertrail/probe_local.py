"""The local detectors in the probe step (build step 09D, level R1).

R1 asks whether an open detector tells the system's v0 paragraphs from human-written paragraphs, on the same
paragraphs as experiment E6: every v0 paragraph of the dev-set system runs (``eval/results/dev/runs.json``)
against every readable paragraph of ``eval/human_refs`` (calib and study). Both sides are scored on the text a
detector would be shown: ``scan_text@v1`` for the drafts (citation markers removed) and ``human_ref_text@v1``
for the human paragraphs (numeric bracket references removed), so that the way a paper marks its citations
cannot give the label away.

AUC is the chance that a v0 paragraph gets a higher AI score than a human paragraph (0.5: none). A detector
qualifies at ``config.LOCAL_DETECTOR_MIN_AUC``; the best qualifying one becomes the ranker of the generating
levels (``rank_by`` in ``local_detector_auc.json``; ties go to the first of ``config.LOCAL_DETECTORS``).
The word counts of both groups are reported with the result: the human paragraphs are few and shorter or
longer texts could separate for that reason alone.
"""

from __future__ import annotations

import json
import random
import statistics
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from papertrail import calibration_scan, config, probe
from papertrail import human_refs as refs
from papertrail.store import RunStore, atomic_write_bytes
from papertrail.text import word_count

AUC_JSON = "local_detector_auc.json"
AUC_MD = "local_detector_auc.md"
BOOTSTRAP_SAMPLES = 2000
BOOTSTRAP_SEED = 20261208
Scorer = Callable[[Sequence[str]], Mapping[str, Sequence[float]]]


def dev_v0_paragraphs(*, split: str = "dev", runs_dir: Path | None = None) -> list[dict[str, Any]]:
    """Every v0 paragraph of the split's finished system runs, as scan text."""
    from papertrail.nodes import run_data

    state_file = config.eval_results_dir(split) / "runs.json"
    if not state_file.is_file():
        raise probe.ProbeError(
            f"{state_file} does not exist; run `papertrail eval run --split {split}` first"
        )
    state = json.loads(state_file.read_text(encoding="utf-8"))
    out: list[dict[str, Any]] = []
    for task_id in sorted(state.get("tasks", {})):
        record = state["tasks"][task_id].get("arms", {}).get("v0", {})
        if record.get("status") != "done":
            continue
        v0 = run_data.read_v0(RunStore.open(record["run_id"], runs_dir=runs_dir))
        for section in v0.sections:
            for block in section.blocks:
                text = probe.scan_text(block.text)
                out.append(
                    {
                        "id": f"{task_id}/{block.id}",
                        "group": "v0",
                        "section": section.name,
                        "text": text,
                        "words": word_count(text),
                    }
                )
    return out


def human_paragraphs(root: Path | None = None) -> list[dict[str, Any]]:
    """Every readable paragraph of the human reference set (calib and study), as ``human_ref_text@v1``."""
    out = []
    for paragraph in sorted(refs.validate(root).paragraphs, key=lambda p: p.id):
        text = calibration_scan.scan_text(paragraph.text)
        out.append(
            {
                "id": paragraph.id,
                "group": "human",
                "section": paragraph.section_type,
                "split": paragraph.split,
                "source_title": paragraph.source_title,
                "text": text,
                "words": word_count(text),
            }
        )
    return out


def word_summary(counts: Sequence[int]) -> dict[str, float]:
    """Minimum, quartiles, maximum and mean of a group's word counts."""
    ordered = sorted(counts)
    quartiles = (
        statistics.quantiles(ordered, n=4, method="inclusive") if len(ordered) > 1 else [ordered[0]] * 3
    )
    return {
        "n": len(ordered),
        "min": ordered[0],
        "q1": round(quartiles[0], 1),
        "median": round(quartiles[1], 1),
        "q3": round(quartiles[2], 1),
        "max": ordered[-1],
        "mean": round(statistics.fmean(ordered), 1),
    }


def auc_interval(positives: Sequence[float], negatives: Sequence[float]) -> tuple[float, float]:
    """A 95% percentile bootstrap interval of the AUC (both groups resampled, fixed seed)."""
    from papertrail.evalkit import stats

    rng = random.Random(BOOTSTRAP_SEED)
    values = []
    for _ in range(BOOTSTRAP_SAMPLES):
        value = stats.auc(rng.choices(positives, k=len(positives)), rng.choices(negatives, k=len(negatives)))
        if value is not None:
            values.append(value)
    values.sort()
    return round(values[int(0.025 * len(values))], 4), round(
        values[min(int(0.975 * len(values)), len(values) - 1)], 4
    )


def run_auc(
    scorer: Scorer,
    *,
    generated: Sequence[Mapping[str, Any]] | None = None,
    human: Sequence[Mapping[str, Any]] | None = None,
    folder: Path | None = None,
) -> dict[str, Any]:
    """Score both groups with every local detector and write ``local_detector_auc.json`` / ``.md``."""
    from papertrail.evalkit import stats

    folder = folder or probe.results_dir()
    generated = list(generated if generated is not None else dev_v0_paragraphs())
    human = list(human if human is not None else human_paragraphs())
    if not generated or not human:
        raise probe.ProbeError(
            f"{len(generated)} v0 paragraph(s) and {len(human)} human paragraph(s): both needed"
        )
    items = [*generated, *human]
    scores = scorer([item["text"] for item in items])
    detectors: dict[str, Any] = {}
    for name, values in scores.items():
        positives = [float(v) for v in values[: len(generated)]]
        negatives = [float(v) for v in values[len(generated) :]]
        low, high = auc_interval(positives, negatives)
        detectors[name] = {
            "auc": round(stats.auc(positives, negatives) or 0.0, 4),
            "auc_95_interval": [low, high],
            "mean_v0": round(statistics.fmean(positives), 4),
            "mean_human": round(statistics.fmean(negatives), 4),
            "min_v0": round(min(positives), 4),
            "max_human": round(max(negatives), 4),
            "v0_at_least_half": sum(v >= 0.5 for v in positives),
            "human_at_least_half": sum(v >= 0.5 for v in negatives),
        }
    qualified = [n for n in scores if detectors[n]["auc"] >= config.LOCAL_DETECTOR_MIN_AUC]
    rank_by = max(qualified, key=lambda n: detectors[n]["auc"]) if qualified else None
    result = {
        "text_rules": {"v0": probe.TEXT_RULE, "human": calibration_scan.TEXT_RULE},
        "minimum_auc": config.LOCAL_DETECTOR_MIN_AUC,
        "models": {
            name: list(config.LOCAL_DETECTORS[name]) for name in scores if name in config.LOCAL_DETECTORS
        },
        "words": {
            "v0": word_summary([i["words"] for i in generated]),
            "human": word_summary([i["words"] for i in human]),
        },
        "detectors": detectors,
        "qualified": qualified,
        "rank_by": rank_by,
        "paragraphs": [
            {k: v for k, v in item.items() if k != "text"}
            | {"scores": {n: round(float(scores[n][i]), 6) for n in scores}}
            for i, item in enumerate(items)
        ],
    }
    probe._write_json(folder / AUC_JSON, result)
    atomic_write_bytes(folder / AUC_MD, auc_markdown(result).encode("utf-8"))
    return result


def auc_markdown(result: Mapping[str, Any]) -> str:
    words = result["words"]
    lines = [
        "# Local detectors on v0 paragraphs against human paragraphs (step 09D, R1)",
        "",
        f"{words['v0']['n']} v0 paragraphs of the dev-set system runs (text rule "
        f"`{result['text_rules']['v0']}`) "
        f"against {words['human']['n']} human reference paragraphs (calib and study, text rule "
        f"`{result['text_rules']['human']}`). AUC: the chance that a v0 paragraph gets a higher AI score "
        "than a "
        f"human one (0.5: none). A detector qualifies at {result['minimum_auc']:.2f}. The interval is a 95% "
        "bootstrap interval; with so few human paragraphs it is wide. Scores of every paragraph are in "
        f"`{AUC_JSON}`.",
        "",
        "| detector | AUC | 95% interval | mean score v0 | mean score human | lowest v0 | highest human "
        "| v0 at 0.5 or more | human at 0.5 or more | qualifies |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, item in result["detectors"].items():
        lines.append(
            f"| {name} | {item['auc']:.3f} | {item['auc_95_interval'][0]:.3f} to "
            f"{item['auc_95_interval'][1]:.3f} | "
            f"{item['mean_v0']:.3f} | {item['mean_human']:.3f} | {item['min_v0']:.3f} | "
            f"{item['max_human']:.3f} | "
            f"{item['v0_at_least_half']} of {words['v0']['n']} | {item['human_at_least_half']} of "
            f"{words['human']['n']} | {'yes' if name in result['qualified'] else 'no'} |"
        )
    lines += [
        "",
        "Ranker of the generating levels: "
        + (
            f"`{result['rank_by']}`."
            if result["rank_by"]
            else "none (no detector qualified; samples are drawn at random)."
        ),
        "",
        "## Words per paragraph",
        "",
        "| group | n | min | lower quartile | median | upper quartile | max | mean |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for group in ("v0", "human"):
        w = words[group]
        lines.append(
            f"| {group} | {w['n']} | {w['min']} | {w['q1']} | {w['median']} | {w['q3']} | {w['max']} | "
            f"{w['mean']} |"
        )
    return "\n".join(lines) + "\n"


def read_auc(folder: Path | None = None) -> dict[str, Any] | None:
    path = (folder or probe.results_dir()) / AUC_JSON
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def score_probes(scorer: Scorer, *, folder: Path | None = None) -> list[str]:
    """Give every registered probe the local scores it does not have yet; returns the ids that were scored."""
    folder = folder or probe.results_dir()
    todo = [r for r in probe.read_probes(folder) if not r.get("local")]
    if not todo:
        return []
    scores = scorer([probe.scan_text(probe.probe_text(r, folder)) for r in todo])
    for position, record in enumerate(todo):
        probe.update_probe(
            record["id"],
            folder,
            local={name: round(float(values[position]), 6) for name, values in scores.items()},
        )
    return [r["id"] for r in todo]


__all__ = [
    "AUC_JSON",
    "AUC_MD",
    "auc_interval",
    "auc_markdown",
    "dev_v0_paragraphs",
    "human_paragraphs",
    "read_auc",
    "run_auc",
    "score_probes",
    "word_summary",
]
