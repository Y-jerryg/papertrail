"""Reader-study material and scoring (STEP_13 item 7; eval/PROTOCOL.md section 6, v1.1; M9).

``study build`` makes, for each reader, a sheet of 24 paragraphs: 8 written by human researchers
(``eval/human_refs/study/``, never ``calib/``) and 16 generated content units, each shown in one of its two
versions: A0 (the paragraph in v0) or A1 (the same paragraph in the final version of the selected arm).
Reader r sees unit u in version ``(u + r) mod 2`` (0: A0, 1: A1), so no reader sees both versions of a unit
and every unit is seen in both versions across readers. Units are paragraphs of the Introduction, Related
Work and Methodology of the split's Bitcoin tasks that differ between v0 and the final version, drawn by
section in turn with a fixed seed. Every paragraph is treated the same way: citations become ``[REF]``,
paragraphs outside 80-200 words or with figure, table, section or equation references are left out, and a
mention of 2022 or a later year is recorded (a possible cue; the scorer repeats its numbers without those
paragraphs). Each reader gets a CSV to fill in and a printable HTML page; the answer key is written to a
separate private folder.

``study score`` reads the returned CSVs and the key: accuracy per reader and pooled, with the "always
answer AI" baseline; for each class (human, A0, A1) the share judged human with its exact 95% interval; the
A1 - A0 difference (descriptive only); the same numbers without the flagged paragraphs; the most frequent
words in the readers' reasons.

``--dry-run`` is a trial of the tool: it writes into ``eval/study/dry_run/``, marks every sheet as a trial,
may run before the freeze on the development split, and goes on with a warning when there are fewer human
paragraphs or changed units than the protocol asks for. A real build refuses in those cases.
"""

from __future__ import annotations

import csv
import html
import io
import json
import random
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from papertrail import config
from papertrail import text as textutils
from papertrail.evalkit import stats
from papertrail.evalkit.baseline import AUTHOR_YEAR_RE, NUMERIC_MARKER_RE
from papertrail.evalkit.tasks import EvalInputError, read_preregistration
from papertrail.nodes import run_data
from papertrail.nodes.style_loop import read_chain_version, read_loop_report
from papertrail.schemas import utc_now
from papertrail.store import RunStore, atomic_write_bytes, to_plain

MANIFEST_FILE = "MANIFEST.csv"
MANIFEST_FIELDS = (
    "id",
    "split",
    "source_title",
    "authors",
    "year",
    "venue",
    "doi_or_url",
    "published_date",
    "license",
    "license_checked_on",
    "section_type",
    "paragraph_locator",
    "words",
    "file",
)
PRIVATE_DIR = "private"
KEY_FILE = "answer_key.json"
RESPONSES_DIR = "responses"
DRY_RUN_DIR = "dry_run"
SHEET_FIELDS = ("item", "paragraph", "guess", "confidence", "reason")
LLM_USE_ITEM = "llm_use"
LLM_USE_QUESTION = (
    "How often do you use tools such as ChatGPT or Claude? Write daily, weekly or rarely in the guess column."
)
LLM_USE_ANSWERS = ("daily", "weekly", "rarely")
REF = "[REF]"
_GENERATED_CITE_RE = re.compile(r"\s*" + textutils.CITE_RE.pattern)
_EXCLUDED_REFERENCE_RE = re.compile(
    r"\b(?:Fig(?:ure|s|\.)?|Tab(?:le|\.)|Sec(?:tion|\.)|Eqs?\.|Equation|Algorithm|Appendix|Chapter)\s*\(?\d",
    re.IGNORECASE,
)
_MATH_RE = re.compile(r"\$[^$]+\$|\\\(|\\\[|[=≤≥∑∏√]\s*\S")
_YEAR_RE = re.compile(r"(?<!\d)(20\d{2})(?!\d)")
_STOP_WORDS = frozenset(
    "the a an and or of to in is it its this that these those too very for with as on are was be by at from "
    "not no but so if than then there here like more most some any all i me my we you they them he she "
    "his her "
    "feels feel sounds sound seems seem reads read just bit lot kind sort really quite rather has have "
    "had".split()
)


class StudyError(EvalInputError):
    """The study material cannot be built or scored as asked (the message says why)."""


# =========================================================================== paragraph treatment
def with_ref_markers(text: str, *, human: bool) -> str:
    """The paragraph as a reader sees it: every citation replaced by ``[REF]`` (generated text: ``[@S01]``
    markers; human text: numeric brackets and author-year parentheses), Markdown emphasis marks removed,
    whitespace collapsed. Adjacent ``[REF]`` are merged."""
    if human:
        text = NUMERIC_MARKER_RE.sub(f" {REF}", text)
        text = AUTHOR_YEAR_RE.sub(f" {REF}", text)
    else:
        text = _GENERATED_CITE_RE.sub(f" {REF}", text)
    text = re.sub(r"(\*\*|__|`)", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(rf"(?:{re.escape(REF)}[\s,;]*)+{re.escape(REF)}", REF, text)
    return re.sub(r"\s+([.,;:])", r"\1", text)


def exclusion_reason(text: str) -> str | None:
    """Why a paragraph cannot be a study item (None: it can): outside the word range, or it refers to a
    figure, table, section or equation, or holds a formula (PROTOCOL section 6)."""
    words = textutils.word_count(text.replace(REF, " "))
    low, high = config.STUDY_WORD_RANGE
    if not low <= words <= high:
        return f"{words} words (outside {low}-{high})"
    if _EXCLUDED_REFERENCE_RE.search(text):
        return "refers to a numbered figure, table, section or equation"
    if _MATH_RE.search(text):
        return "contains a formula"
    return None


def mentions_recent_year(text: str) -> bool:
    return any(int(year) >= config.STUDY_RECENT_YEAR for year in _YEAR_RE.findall(text))


# =========================================================================== human paragraphs
def read_manifest(folder: Path | None = None) -> list[dict[str, str]]:
    """The rows of ``eval/human_refs/MANIFEST.csv`` (all splits). Missing file or columns: an error."""
    folder = folder or config.human_refs_dir()
    path = folder / MANIFEST_FILE
    if not path.is_file():
        raise StudyError(
            f"{path} does not exist: collect the human reference paragraphs first (see README.md)"
        )
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [name for name in MANIFEST_FIELDS if name not in (reader.fieldnames or [])]
        if missing:
            raise StudyError(f"{path}: missing column(s) {', '.join(missing)}")
        return [dict(row) for row in reader]


def human_paragraphs(
    folder: Path | None = None, *, split: str = "study"
) -> tuple[list[dict[str, Any]], list[str]]:
    """The usable human paragraphs of one split of the manifest, treated like every study item, and the
    reasons for those left out. Only rows whose licence columns are filled in are used (an unchecked licence
    must not reach readers or a public repository). Files are read from ``<folder>/<file>``; a ``study`` row
    whose file is not under ``study/`` is an error."""
    folder = folder or config.human_refs_dir()
    usable: list[dict[str, Any]] = []
    left_out: list[str] = []
    for row in read_manifest(folder):
        if row["split"].strip() != split:
            continue
        ident = row["id"].strip()
        relative = Path(row["file"].strip())
        if relative.parts[:1] != (split,):
            raise StudyError(f"{MANIFEST_FILE}: {ident} is in split {split} but its file is {row['file']!r}")
        if not row["license"].strip() or not row["license_checked_on"].strip():
            left_out.append(f"{ident}: licence not recorded")
            continue
        if row["section_type"].strip() not in config.HUMAN_REF_SECTION_TYPES:
            left_out.append(f"{ident}: section_type {row['section_type']!r} is not one of the three kinds")
            continue
        path = folder / relative
        if not path.is_file():
            left_out.append(f"{ident}: file {row['file']} is missing")
            continue
        text = with_ref_markers(path.read_text(encoding="utf-8-sig"), human=True)
        reason = exclusion_reason(text)
        if reason:
            left_out.append(f"{ident}: {reason}")
            continue
        usable.append(
            {
                "source": ident,
                "section": row["section_type"].strip(),
                "text": text,
                "recent_year": mentions_recent_year(text),
                "paper": row["source_title"].strip(),
            }
        )
    return usable, left_out


# =========================================================================== generated units
def changed_units(
    store: RunStore, task_id: str, arm: str, chain: str | None = None
) -> tuple[list[dict[str, Any]], list[str]]:
    """The content units of one system run: paragraphs of the study sections whose text differs between v0
    and the arm's final version and whose two versions are both usable as study items."""
    v0 = run_data.read_v0(store)
    chain = chain or arm  # a rerun arm lives in another chain (eval run --chains)
    final = read_chain_version(store, chain, read_loop_report(store, chain).final_version_id)
    units: list[dict[str, Any]] = []
    left_out: list[str] = []
    for name in config.STUDY_SECTIONS:
        before, after = v0.section(name), final.section(name)
        if before is None or after is None:
            continue
        after_blocks = {block.id: block for block in after.blocks}
        for block in before.blocks:
            other = after_blocks.get(block.id)
            if other is None or " ".join(block.text.split()) == " ".join(other.text.split()):
                continue
            a0 = with_ref_markers(block.text, human=False)
            a1 = with_ref_markers(other.text, human=False)
            reason = exclusion_reason(a0) or exclusion_reason(a1)
            if reason:
                left_out.append(f"{task_id}/{block.id}: {reason}")
                continue
            units.append(
                {
                    "task_id": task_id,
                    "run_id": store.run_id,
                    "block": block.id,
                    "section": name,
                    "A0": a0,
                    "A1": a1,
                    "final_version_id": final.version_id,
                }
            )
    return units, left_out


def _by_section_in_turn(items: Sequence[Mapping[str, Any]], k: int, rng: random.Random) -> list[Any]:
    """Up to ``k`` items, taking one section at a time in rotation (stratified), each section shuffled."""
    pools: dict[str, list[Any]] = {}
    for item in items:
        pools.setdefault(item["section"], []).append(item)
    for name in sorted(pools):
        rng.shuffle(pools[name])
    chosen: list[Any] = []
    names = [name for name in config.STUDY_SECTIONS if name in pools] + sorted(
        set(pools) - set(config.STUDY_SECTIONS)
    )
    while len(chosen) < k and any(pools[name] for name in names):
        for name in names:
            if pools[name] and len(chosen) < k:
                chosen.append(pools[name].pop())
    return chosen


def assigned_version(unit_index: int, reader_index: int) -> str:
    """PROTOCOL section 6: reader r sees unit u in version (u + r) mod 2 (0: A0, 1: A1); both 0-based."""
    return "A1" if (unit_index + reader_index) % 2 else "A0"


# =========================================================================== build
@dataclass
class StudyBuild:
    folder: Path
    readers: list[str]
    units: int
    human: int
    arm: str
    split: str
    dry_run: bool
    warnings: list[str]
    files: list[Path]
    key_file: Path


def resolve_study_arm(
    arm: str | None, *, dry_run: bool, available: Sequence[str], preregistration: Path | None
) -> tuple[str, str]:
    """(arm, why). A1 is the final version of the arm selected at the freeze: ``--arm``, else the
    pre-registered ``selected_arm``. Only a dry run may go on without either: it takes the first candidate
    arm that has finished chains and says so."""
    if arm:
        if arm not in config.EVAL_CANDIDATE_ARMS:
            raise StudyError(f"--arm {arm!r} is not one of {', '.join(config.EVAL_CANDIDATE_ARMS)}")
        return arm, "--arm"
    path = preregistration or config.preregistration_file()
    if path.is_file():
        selected = read_preregistration(path).get("selected_arm")
        if selected:
            return selected, f"selected_arm of {path.name}"
    if dry_run:
        for candidate in config.EVAL_CANDIDATE_ARMS:
            if candidate in available:
                return (
                    candidate,
                    "dry run without --arm or a pre-registered arm: the first arm with finished chains",
                )
        raise StudyError("no finished revision chain of a candidate arm (O, H, R) to try the tool on")
    raise StudyError(
        f"the study needs the arm selected at the freeze: pass --arm or add `selected_arm: <O|H|R>` to {path}"
    )


def _sheet_csv(items: Sequence[Mapping[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(SHEET_FIELDS), lineterminator="\n")
    writer.writeheader()
    writer.writerow(
        {"item": LLM_USE_ITEM, "paragraph": LLM_USE_QUESTION, "guess": "", "confidence": "", "reason": ""}
    )
    for item in items:
        writer.writerow(
            {"item": item["item"], "paragraph": item["text"], "guess": "", "confidence": "", "reason": ""}
        )
    return buffer.getvalue()


def _sheet_html(reader: str, items: Sequence[Mapping[str, Any]], *, trial: bool) -> str:
    title = f"Reader sheet {reader}" + (" (TRIAL - not the real study)" if trial else "")
    rows = "\n".join(
        f'<section class="item"><h2>{html.escape(str(item["item"]))}</h2><p>{html.escape(item["text"])}</p>'
        '<p class="answer">Guess (H = human, A = AI): ____ &nbsp; Confidence (1 guessing, 2 fairly sure, '
        "3 very sure): ____ &nbsp; Reason (optional): ______________________________</p></section>"
        for item in items
    )
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        f"<title>{html.escape(title)}</title><style>"
        "body{font-family:Georgia,serif;max-width:46em;margin:2em auto;line-height:1.45;padding:0 1em}"
        "h1{font-size:1.3em}h2{font-size:1em;margin:0 0 .3em}"
        ".item{border-top:1px solid #999;padding:.8em 0;page-break-inside:avoid}"
        ".answer{font-family:Arial,sans-serif;font-size:.85em;color:#333}"
        ".note{font-family:Arial,sans-serif;font-size:.9em}"
        f"</style></head><body><h1>{html.escape(title)}</h1>"
        '<p class="note">Each paragraph below was written either by human researchers or by an AI system. '
        "All citations were replaced by [REF]. For each paragraph, guess which it is, say how sure you are, "
        "and (optionally) why. Please work alone, in one sitting, without any AI tool or detector, and "
        "do not "
        "search for the paragraphs. Full instructions: READER_INSTRUCTIONS.md.</p>"
        f'<p class="note">{html.escape(LLM_USE_QUESTION.replace(" in the guess column", ""))} '
        "____________</p>"
        f"{rows}</body></html>\n"
    )


def build_study(
    state: Mapping[str, Any],
    *,
    split: str,
    arm: str | None = None,
    readers: int = config.STUDY_READERS,
    dry_run: bool = False,
    runs_dir: Path | None = None,
    human_refs: Path | None = None,
    out_dir: Path | None = None,
    preregistration: Path | None = None,
) -> StudyBuild:
    """Build the reader sheets from the runs recorded for ``split`` (module docstring)."""
    if readers < 1:
        raise StudyError("the study needs at least one reader")
    warnings: list[str] = []
    if readers < config.STUDY_READERS:
        warnings.append(f"{readers} reader(s): the protocol asks for at least {config.STUDY_READERS}")
    tasks = {
        task_id: entry
        for task_id, entry in sorted(state.get("tasks", {}).items())
        if entry.get("category", {}).get("domain") == "bitcoin"
    }
    if not tasks:
        raise StudyError(
            f"split {split} has no recorded Bitcoin task: run `papertrail eval run --split {split}` first"
        )
    available = {
        name
        for entry in tasks.values()
        for name, record in entry.get("arms", {}).items()
        if record.get("status") == "done"
    }
    chosen_arm, why = resolve_study_arm(
        arm, dry_run=dry_run, available=sorted(available), preregistration=preregistration
    )
    units: list[dict[str, Any]] = []
    left_out: list[str] = []
    for task_id, entry in tasks.items():
        record = entry.get("arms", {}).get(chosen_arm, {})
        if record.get("status") != "done":
            warnings.append(
                f"{task_id}: arm {chosen_arm} is {record.get('status', 'not run')}; no unit from it"
            )
            continue
        store = RunStore.open(record["run_id"], runs_dir=runs_dir)
        found, skipped = changed_units(store, task_id, chosen_arm, record.get("chain"))
        units.extend(found)
        left_out.extend(skipped)
    rng = random.Random(f"{config.STUDY_SEED}:{split}:{chosen_arm}")
    picked_units = _by_section_in_turn(units, config.STUDY_UNITS, rng)
    humans, human_left_out = human_paragraphs(human_refs)
    picked_humans = _by_section_in_turn(humans, config.STUDY_HUMAN_PARAGRAPHS, rng)
    problems = []
    if len(picked_units) < config.STUDY_UNITS:
        problems.append(
            f"{len(picked_units)} changed content unit(s) usable, the protocol asks for {config.STUDY_UNITS} "
            "(all of them are used; the report must state the number)"
        )
    if len(picked_humans) < config.STUDY_HUMAN_PARAGRAPHS:
        problems.append(
            f"{len(picked_humans)} usable human paragraph(s) in eval/human_refs/study/, the protocol "
            "asks for "
            f"{config.STUDY_HUMAN_PARAGRAPHS}"
        )
    if not picked_units:
        raise StudyError(
            f"no usable content unit: no paragraph of {', '.join(config.STUDY_SECTIONS)} differs between v0 "
            f"and the final version of arm {chosen_arm} within the word range"
        )
    if len(picked_humans) < config.STUDY_HUMAN_PARAGRAPHS and not dry_run:
        detail = "; ".join(human_left_out) or "none left out"
        raise StudyError(
            f"{problems[-1]}. Left out: {detail}. Add paragraphs to eval/human_refs/study/ and MANIFEST.csv "
            "(a --dry-run goes on with what there is)"
        )
    warnings.extend(problems)
    folder = out_dir or (config.study_dir() / DRY_RUN_DIR if dry_run else config.study_dir())
    reader_ids = [f"R{number}" for number in range(1, readers + 1)]
    key: dict[str, Any] = {
        "split": split,
        "arm": chosen_arm,
        "arm_reason": why,
        "seed": config.STUDY_SEED,
        "trial": dry_run,
        "built_at": utc_now(),
        "units": [
            {
                key_name: unit[key_name]
                for key_name in ("task_id", "run_id", "block", "section", "final_version_id")
            }
            | {"unit": index}
            for index, unit in enumerate(picked_units)
        ],
        "human": [{"source": item["source"], "section": item["section"]} for item in picked_humans],
        "left_out": {"units": left_out, "human": human_left_out},
        "warnings": warnings,
        "readers": {},
    }
    files: list[Path] = []
    for reader_index, reader in enumerate(reader_ids):
        entries: list[dict[str, Any]] = []
        for unit_index, unit in enumerate(picked_units):
            version = assigned_version(unit_index, reader_index)
            entries.append(
                {
                    "class": version,
                    "unit": unit_index,
                    "source": f"{unit['task_id']}/{unit['block']}",
                    "section": unit["section"],
                    "text": unit[version],
                }
            )
        for item in picked_humans:
            entries.append(
                {
                    "class": "human",
                    "unit": None,
                    "source": item["source"],
                    "section": item["section"],
                    "text": item["text"],
                }
            )
        random.Random(f"{config.STUDY_SEED}:{split}:{chosen_arm}:{reader}").shuffle(entries)
        for number, entry in enumerate(entries, start=1):
            entry["item"] = f"P{number:02d}"
            entry["recent_year"] = mentions_recent_year(entry["text"])
        key["readers"][reader] = [
            {name: entry[name] for name in ("item", "class", "unit", "source", "section", "recent_year")}
            for entry in entries
        ]
        csv_path = folder / f"reader_{reader}.csv"
        html_path = folder / f"reader_{reader}.html"
        atomic_write_bytes(csv_path, ("﻿" + _sheet_csv(entries)).encode("utf-8"))
        atomic_write_bytes(html_path, _sheet_html(reader, entries, trial=dry_run).encode("utf-8"))
        files.extend([csv_path, html_path])
    key_path = folder / PRIVATE_DIR / KEY_FILE
    atomic_write_bytes(
        key_path, (json.dumps(to_plain(key), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    )
    return StudyBuild(
        folder=folder,
        readers=reader_ids,
        units=len(picked_units),
        human=len(picked_humans),
        arm=chosen_arm,
        split=split,
        dry_run=dry_run,
        warnings=warnings,
        files=files,
        key_file=key_path,
    )


# =========================================================================== score
def read_answers(path: Path) -> dict[str, Any]:
    """One returned sheet: the reader's LLM-use answer and, per item, the guess (H or A; empty when not
    answered), the confidence (1-3 or None) and the reason. Anything else in those columns is an error."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    answers: dict[str, dict[str, Any]] = {}
    llm_use: str | None = None
    for number, row in enumerate(rows, start=2):
        item = (row.get("item") or "").strip()
        guess = (row.get("guess") or "").strip()
        if item == LLM_USE_ITEM:
            llm_use = guess.lower() or None
            if llm_use is not None and llm_use not in LLM_USE_ANSWERS:
                raise StudyError(
                    f"{path}, line {number}: LLM use {guess!r} is not one of {', '.join(LLM_USE_ANSWERS)}"
                )
            continue
        if not item:
            continue
        letter = guess.upper()
        if letter not in ("", "H", "A"):
            raise StudyError(f"{path}, line {number}: guess {guess!r} is not H or A")
        confidence = (row.get("confidence") or "").strip()
        if confidence not in ("", "1", "2", "3"):
            raise StudyError(f"{path}, line {number}: confidence {confidence!r} is not 1, 2 or 3")
        if item in answers:
            raise StudyError(f"{path}, line {number}: item {item} appears twice")
        answers[item] = {
            "guess": letter or None,
            "confidence": int(confidence) if confidence else None,
            "reason": (row.get("reason") or "").strip(),
        }
    return {"llm_use": llm_use, "answers": answers}


def _judged_human(rows: Sequence[Mapping[str, Any]], label: str) -> dict[str, Any]:
    chosen = [row for row in rows if row["class"] == label and row["guess"] is not None]
    k = sum(1 for row in chosen if row["guess"] == "H")
    if not chosen:
        return {"k": 0, "n": 0, "share": None, "ci_low": None, "ci_high": None, "text": "no judgement"}
    ci = stats.exact_binomial_ci(k, len(chosen))
    return {
        "k": k,
        "n": len(chosen),
        "share": ci.share,
        "ci_low": ci.low,
        "ci_high": ci.high,
        "text": ci.text(),
    }


def _block(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    answered = [row for row in rows if row["guess"] is not None]
    correct = sum(1 for row in answered if (row["guess"] == "H") == (row["class"] == "human"))
    generated = sum(1 for row in answered if row["class"] != "human")
    classes = {label: _judged_human(rows, label) for label in ("human", "A0", "A1")}
    a0, a1 = classes["A0"]["share"], classes["A1"]["share"]
    return {
        "judgements": len(answered),
        "not_answered": len(rows) - len(answered),
        "accuracy": (correct / len(answered)) if answered else None,
        "accuracy_ci": stats.exact_binomial_ci(correct, len(answered)).text() if answered else None,
        "always_ai_baseline": (generated / len(answered)) if answered else None,
        "judged_human": classes,
        "a1_minus_a0": (a1 - a0) if a0 is not None and a1 is not None else None,
    }


def score_study(
    *, key_file: Path | None = None, responses: Path | None = None, out_dir: Path | None = None
) -> dict[str, Any]:
    """Score the returned sheets (module docstring) and write ``score.json`` and ``score.md``."""
    study = config.study_dir()
    key_file = key_file or study / PRIVATE_DIR / KEY_FILE
    responses = responses or study / RESPONSES_DIR
    if not key_file.is_file():
        raise StudyError(f"{key_file} does not exist: build the study first (`papertrail study build`)")
    key = json.loads(key_file.read_text(encoding="utf-8"))
    if not responses.is_dir():
        raise StudyError(f"{responses} does not exist: put the returned reader_R<n>.csv files there")
    rows: list[dict[str, Any]] = []
    readers: dict[str, Any] = {}
    for reader, items in key["readers"].items():
        path = responses / f"reader_{reader}.csv"
        if not path.is_file():
            continue
        returned = read_answers(path)
        unknown = sorted(set(returned["answers"]) - {item["item"] for item in items})
        if unknown:
            raise StudyError(
                f"{path}: item(s) {', '.join(unknown)} are not in the answer key of reader {reader}"
            )
        mine = []
        for item in items:
            answer = returned["answers"].get(item["item"], {"guess": None, "confidence": None, "reason": ""})
            mine.append({**item, **answer, "reader": reader})
        rows.extend(mine)
        readers[reader] = {"llm_use": returned["llm_use"], **_block(mine)}
    if not readers:
        raise StudyError(f"no reader_R<n>.csv of the answer key's readers in {responses}")
    words: Counter[str] = Counter()
    for row in rows:
        words.update(
            word
            for word in re.findall(r"[a-z][a-z'-]+", row["reason"].lower())
            if word not in _STOP_WORDS and len(word) > 2
        )
    result = {
        "split": key.get("split"),
        "arm": key.get("arm"),
        "trial": bool(key.get("trial")),
        "readers_scored": len(readers),
        "readers_in_key": len(key["readers"]),
        "meets_minimum_readers": len(readers) >= config.STUDY_READERS,
        "units": len(key.get("units", [])),
        "human_paragraphs": len(key.get("human", [])),
        "pooled": _block(rows),
        "per_reader": readers,
        "without_recent_years": _block([row for row in rows if not row["recent_year"]]),
        "recent_year_items": sum(1 for row in rows if row["recent_year"]),
        "reason_words": words.most_common(15),
        "limits": (
            "small sample; readers know LLM writing; judgements of one reader are not independent, so pooled "
            "intervals are approximate; human paragraphs predate 2022; three section types only"
        ),
        "scored_at": utc_now(),
    }
    target = out_dir or study
    atomic_write_bytes(
        target / "score.json",
        (json.dumps(to_plain(result), ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
    )
    atomic_write_bytes(target / "score.md", score_markdown(result).encode("utf-8"))
    return result


def _pct(value: float | None) -> str:
    return "" if value is None else f"{value:.1%}"


def score_markdown(result: Mapping[str, Any]) -> str:
    pooled = result["pooled"]
    lines = [
        "# Reader study (M9)" + (" - TRIAL, not the real study" if result.get("trial") else ""),
        "",
        f"Arm of A1: {result['arm']}. Readers scored: {result['readers_scored']} of "
        f"{result['readers_in_key']}"
        + (
            ""
            if result["meets_minimum_readers"]
            else f" (the protocol asks for at least {config.STUDY_READERS})"
        )
        + f". Content units: {result['units']}; human paragraphs: {result['human_paragraphs']}.",
        "",
        "| Reader | LLM use | Judgements | Not answered | Accuracy | Always-AI baseline |",
        "|---|---|---|---|---|---|",
    ]
    for reader, block in result["per_reader"].items():
        lines.append(
            f"| {reader} | {block['llm_use'] or ''} | {block['judgements']} | {block['not_answered']} | "
            f"{_pct(block['accuracy'])} | {_pct(block['always_ai_baseline'])} |"
        )
    lines += [
        f"| pooled | | {pooled['judgements']} | {pooled['not_answered']} | {pooled['accuracy_ci'] or ''} | "
        f"{_pct(pooled['always_ai_baseline'])} |",
        "",
        "Share judged human, by class (exact 95% intervals; pooled judgements of one reader are not "
        "independent):",
        "",
        "| Class | All paragraphs | Without paragraphs that mention 2022 or later |",
        "|---|---|---|",
    ]
    for label, name in (("human", "human-written"), ("A0", "A0: v0"), ("A1", "A1: final version")):
        lines.append(
            f"| {name} | {pooled['judged_human'][label]['text']} | "
            f"{result['without_recent_years']['judged_human'][label]['text']} |"
        )
    difference = pooled["a1_minus_a0"]
    lines += [
        "",
        "A1 - A0 (share judged human, descriptive only, no significance claim): "
        + ("not available" if difference is None else f"{100 * difference:+.1f} percentage points"),
        "",
        f"Paragraph judgements that mention 2022 or later: {result['recent_year_items']}.",
        "",
        "Most frequent words in the readers' reasons: "
        + (", ".join(f"{word} ({count})" for word, count in result["reason_words"]) or "none given"),
        "",
        f"Limits: {result['limits']}.",
        "",
    ]
    return "\n".join(lines)


def read_score(folder: Path | None = None) -> dict[str, Any] | None:
    path = (folder or config.study_dir()) / "score.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


__all__ = [
    "KEY_FILE",
    "LLM_USE_ITEM",
    "MANIFEST_FIELDS",
    "PRIVATE_DIR",
    "REF",
    "StudyBuild",
    "StudyError",
    "assigned_version",
    "build_study",
    "changed_units",
    "exclusion_reason",
    "human_paragraphs",
    "mentions_recent_year",
    "read_answers",
    "read_manifest",
    "read_score",
    "score_markdown",
    "score_study",
    "with_ref_markers",
]
