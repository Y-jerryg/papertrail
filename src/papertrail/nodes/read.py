"""``read`` stage (SPEC §8): extract checkable evidence from the abstract of every selected source.

For each source with an abstract one ``evidence_extract`` call (role judge, at most three at a time)
returns 2-5 items: a quote, its kind and a paraphrase. Code then decides what is kept (D-047):

- a quote is kept only if it occurs in the abstract character for character, compared after Unicode (NFC)
  and whitespace normalisation (``papertrail.text.is_verbatim_quote``); there is no "close enough";
- an exact repeat of a quote already kept for the source is dropped, and at most
  ``config.EVIDENCE_MAX_ITEMS`` (5) items are kept per source;
- kept items are numbered per source in the order the model gave them: ``E03-1``, ``E03-2`` ... Dropped
  items get no evidence id, so nothing can ever cite them.

Artefacts: ``evidence.json`` (the kept items; all ``verbatim_ok=true``) and ``evidence_report.json`` (per
source: items returned, kept, dropped and the call's cost; every dropped item with its reason and a
diagnosis of how the quote differs from the text). Every quote dropped as not verbatim is also a failure
case in ``eval/failures.jsonl`` (type ``evidence_not_verbatim``). Sources without an abstract produce no
evidence (read level ``metadata``).
"""

from __future__ import annotations

import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from papertrail import config
from papertrail.llm import BudgetExceeded, LLMError, LLMGateway, load_prompt
from papertrail.schemas import (
    CallRecord,
    Evidence,
    EvidenceExtractionDraft,
    Source,
    evidence_from_draft,
    make_evidence_id,
)
from papertrail.store import RunStore, append_failure_once, file_sha256, input_hash

STAGE = "read"
STAGE_VERSION = 1
SOURCES_FILE = "sources.json"
EVIDENCE_FILE = "evidence.json"
EVIDENCE_REPORT_FILE = "evidence_report.json"
PROMPT_ID = "evidence_extract"


class ReadError(RuntimeError):
    """Evidence extraction failed for at least one source (the successful calls are cached)."""


@dataclass(frozen=True)
class ReadOptions:
    max_workers: int = config.READ_MAX_WORKERS
    max_items: int = config.EVIDENCE_MAX_ITEMS


@dataclass
class ReadStageResult:
    evidence: list[Evidence]
    report: dict[str, Any]
    reused: bool


# =========================================================================== the check
def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip()


_QUOTE_MARKS = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", "‐": "-"})


def diagnose_quote(quote: str, text: str) -> str:
    """How a quote that failed the verbatim check differs from the text (for the failure analysis; the
    check itself never accepts any of these)."""
    q, t = _squash(quote), _squash(text)
    if not q:
        return "empty quote"
    if q.lower() in t.lower():
        return "differs from the text only in letter case"
    if q.translate(_QUOTE_MARKS) in t.translate(_QUOTE_MARKS):
        return "differs from the text only in quote marks or dashes"

    def letters(s: str) -> str:
        return re.sub(r"[^0-9a-z]", "", s.lower())

    if letters(q) and letters(q) in letters(t):
        return "differs from the text only in punctuation or spacing"
    if "..." in q or "…" in q:
        return "contains an ellipsis (joins separate parts of the text)"
    return "not in the text, even ignoring case, punctuation and spacing (reworded or joined)"


def check_evidence(
    draft: EvidenceExtractionDraft, *, source_key: str, text: str, max_items: int
) -> tuple[list[Evidence], list[dict[str, Any]]]:
    """Kept evidence (renumbered E<nn>-1 ...) and the dropped items with their reasons (module docstring)."""
    checked = evidence_from_draft(draft, source_key=source_key, text=text, location="abstract")
    kept: list[Evidence] = []
    dropped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for position, item in enumerate(checked, start=1):
        base = {
            "source_key": source_key,
            "position": position,
            "kind": item.kind,
            "quote": item.quote,
            "paraphrase": item.paraphrase,
        }
        normalised = _squash(item.quote)
        if not item.verbatim_ok:
            dropped.append({**base, "reason": "not_verbatim", "diagnosis": diagnose_quote(item.quote, text)})
        elif normalised in seen:
            dropped.append({**base, "reason": "duplicate", "diagnosis": "the same quote was already kept"})
        elif len(kept) >= max_items:
            dropped.append(
                {**base, "reason": "over_limit", "diagnosis": f"only {max_items} items are kept per source"}
            )
        else:
            seen.add(normalised)
            data = item.model_dump()
            data["id"] = make_evidence_id(source_key, len(kept) + 1)
            kept.append(Evidence.model_validate(data))
    return kept, dropped


def _venue_label(source: Source) -> str:
    if source.venue:
        return source.venue
    return "arXiv preprint" if source.source_db == "arxiv" else "venue unknown"


# =========================================================================== extraction (shared)
def extract_evidence(
    store: RunStore,
    gateway: LLMGateway,
    sources: list[Source],
    *,
    node: str,
    stage_version: int,
    max_items: int,
    max_workers: int,
) -> tuple[list[Evidence], dict[str, Any]]:
    """Extract and check the evidence of ``sources`` (module docstring): one ``evidence_extract`` call per
    source with an abstract, at most ``max_workers`` at a time. Returns the kept evidence and the report
    (``evidence_report.json`` format; ``stage_version`` is the calling stage's). Events go to ``node``.

    Used by the read stage for the scout's sources and by the ideate stage for the novelty check's new
    sources (step 06). ``gateway`` must already be bound to the run and node. Raises :class:`ReadError`
    when an extraction failed for good (the successful calls are cached) and
    :class:`~papertrail.llm.BudgetExceeded` when a cap is reached."""
    readable = [s for s in sources if s.abstract]
    for source in sources:
        if not source.abstract:
            store.log_event(
                node, "progress", f"{source.key} has no abstract: no evidence (read level metadata)"
            )

    def extract(source: Source) -> tuple[EvidenceExtractionDraft, CallRecord]:
        variables = {
            "title": source.title,
            "year": source.year if source.year is not None else "year unknown",
            "venue": _venue_label(source),
            "text": source.abstract,
        }
        draft, record = gateway.call_structured("judge", PROMPT_ID, variables, EvidenceExtractionDraft)
        return draft, record  # type: ignore[return-value]

    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as pool:
        futures = [(source, pool.submit(extract, source)) for source in readable]
    evidence: list[Evidence] = []
    dropped_all: list[dict[str, Any]] = []
    per_source: list[dict[str, Any]] = []
    errors: list[str] = []
    for source in sources:
        row: dict[str, Any] = {
            "key": source.key,
            "title": source.title,
            "has_abstract": source.abstract is not None,
            "returned": 0,
            "kept": 0,
            "dropped": 0,
            "evidence_ids": [],
            "cost_usd": 0.0,
            "cache_hit": None,
            "error": None,
        }
        per_source.append(row)
    rows = {row["key"]: row for row in per_source}
    for source, future in futures:
        row = rows[source.key]
        try:
            draft, record = future.result()
        except BudgetExceeded:
            raise
        except LLMError as exc:
            row["error"] = f"{type(exc).__name__}: {exc}"[:500]
            errors.append(f"{source.key}: {row['error']}")
            store.log_event(node, "error", f"{source.key}: evidence extraction failed: {row['error']}")
            continue
        kept, dropped = check_evidence(
            draft, source_key=source.key, text=source.abstract or "", max_items=max_items
        )
        evidence.extend(kept)
        dropped_all.extend(dropped)
        row.update(
            returned=len(draft.items),
            kept=len(kept),
            dropped=len(dropped),
            evidence_ids=[e.id for e in kept],
            cost_usd=record.cost_usd,
            cache_hit=record.cache_hit,
        )
        reasons = ", ".join(sorted({d["reason"] for d in dropped}))
        store.log_event(
            node,
            "progress",
            f"{source.key}: {len(kept)} evidence item(s) kept, {len(dropped)} dropped"
            + (f" ({reasons})" if reasons else ""),
            {"key": source.key, "kept": [e.id for e in kept], "dropped": dropped},
        )
    if errors:
        raise ReadError("evidence extraction failed for " + "; ".join(errors))
    by_reason: dict[str, int] = {}
    for item in dropped_all:
        by_reason[item["reason"]] = by_reason.get(item["reason"], 0) + 1
    prompt = load_prompt(PROMPT_ID)
    report = {
        "stage_version": stage_version,
        "prompt": prompt.ref,
        "model": gateway.model_for("judge"),
        "totals": {
            "sources": len(sources),
            "with_abstract": len(readable),
            "returned": sum(r["returned"] for r in per_source),
            "kept": len(evidence),
            "dropped": len(dropped_all),
            "dropped_by_reason": by_reason,
            "kept_per_source_with_abstract": round(len(evidence) / len(readable), 2) if readable else None,
            "all_kept_verbatim": all(e.verbatim_ok for e in evidence),
            "cost_usd": round(sum(r["cost_usd"] for r in per_source), 6),
        },
        "per_source": per_source,
        "dropped": dropped_all,
    }
    return evidence, report


def log_dropped_quotes(store: RunStore, report: dict[str, Any], *, stage: str, report_file: str) -> None:
    """One ``evidence_not_verbatim`` failure case per quote the verbatim check dropped (D-047); a case
    replayed from the caches is not logged twice."""
    task_id = store.read_manifest().brief.task_id
    for item in report["dropped"]:
        if item["reason"] != "not_verbatim":
            continue
        append_failure_once(
            stage=stage,
            type="evidence_not_verbatim",
            severity=1,
            summary=(
                f"{item['source_key']} item {item['position']}: quote dropped, {item['diagnosis']}: "
                f"{item['quote'][:200]!r}"
            ),
            detected_by="guard",
            run_id=store.run_id,
            task_id=task_id,
            evidence_path=f"runs/{store.run_id}/{report_file}",
        )


# =========================================================================== the stage
def read_input_hash(store: RunStore, gateway: LLMGateway, options: ReadOptions) -> str:
    prompt = load_prompt(PROMPT_ID)
    return input_hash(
        stage=STAGE,
        stage_version=STAGE_VERSION,
        sources_sha256=file_sha256(store.path(SOURCES_FILE)),
        prompt=f"{prompt.ref}:{prompt.sha256}",
        model=gateway.model_for("judge"),
        max_items=options.max_items,
    )


def run_read(store: RunStore, gateway: LLMGateway, options: ReadOptions | None = None) -> ReadStageResult:
    """Run (or reuse) the read stage of ``store``'s run (module docstring). Raises :class:`ReadError` when
    an extraction failed for good, and :class:`~papertrail.llm.BudgetExceeded` when a cap is reached."""
    options = options or ReadOptions()
    sources = store.read_json(SOURCES_FILE, list[Source])
    gateway = gateway.bind(store=store, node=STAGE)
    h = read_input_hash(store, gateway, options)
    reuse = store.check_reuse(STAGE, input_hash=h)
    if reuse.reusable:
        store.log_event(STAGE, "progress", f"Reusing the archived evidence: {reuse.reason}")
        return ReadStageResult(
            evidence=store.read_json(EVIDENCE_FILE, list[Evidence]),
            report=store.read_json(EVIDENCE_REPORT_FILE),
            reused=True,
        )
    store.stage_started(STAGE, input_hash=h)
    readable = [s for s in sources if s.abstract]
    store.log_event(
        STAGE,
        "start",
        f"Reading {len(readable)} abstracts of {len(sources)} sources ({PROMPT_ID}, up to "
        f"{options.max_workers} at a time)",
        {"sources": len(sources), "with_abstract": len(readable)},
    )
    try:
        evidence, report = extract_evidence(
            store,
            gateway,
            sources,
            node=STAGE,
            stage_version=STAGE_VERSION,
            max_items=options.max_items,
            max_workers=options.max_workers,
        )
        store.write_json(EVIDENCE_FILE, evidence, schema=list[Evidence])
        store.write_json(EVIDENCE_REPORT_FILE, report)
    except Exception as exc:
        store.stage_failed(STAGE, error=f"{type(exc).__name__}: {exc}"[:1000], input_hash=h)
        store.log_event(STAGE, "error", f"Read failed: {type(exc).__name__}: {exc}"[:2000])
        raise
    log_dropped_quotes(store, report, stage=STAGE, report_file=EVIDENCE_REPORT_FILE)
    store.stage_done(STAGE, input_hash=h, outputs=[EVIDENCE_FILE, EVIDENCE_REPORT_FILE])
    totals = report["totals"]
    average = totals["kept_per_source_with_abstract"]
    store.log_event(
        STAGE,
        "end",
        f"Evidence: {totals['kept']} kept, {totals['dropped']} dropped; {len(readable)} of {len(sources)} "
        f"sources had an abstract"
        + (f"; {average} kept per source with an abstract" if average is not None else ""),
        totals,
    )
    return ReadStageResult(evidence=evidence, report=report, reused=False)
