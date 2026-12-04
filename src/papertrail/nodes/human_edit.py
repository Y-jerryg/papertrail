"""Guarded human edits of one paragraph (SPEC §9, strategy ladder "human_edit"; build step 12).

A person edits one paragraph of any archived version of a run (v0, a version of a revision chain, or an
earlier human edit) in the UI. The edit goes through the guard pipeline of a strategy-O paragraph candidate
(:mod:`papertrail.nodes.revision`, D-063):

1. the deterministic checks of :func:`~papertrail.nodes.revision.review_candidate`: format (still exactly one
   paragraph, no list, heading or line break), "unchanged", the quality guard ``check_revision`` in strict
   mode (numbers, citation keys, protected terms and acronyms, result claims in planned sections, length
   0.75-1.30, unicode, grammar, readability shift at most 3 grades) and the per-sentence citation re-check of
   ``verify_citations`` (any error or warning the original did not have rejects the edit);
2. an edit that was rejected before (the same original, the same new text) is rejected again without asking
   the audit a second time (``previously_rejected``, D-063 #7);
3. the revision audit (``revision_audit``, role judge, :func:`~papertrail.nodes.revision.audit_candidates`):
   meaning preserved, citations still on the statements they supported, fluent. Any check false rejects it.

Two rules of strategy O do not apply to a person's edit: ``no_gain`` (a person may edit for clarity without
lowering the linter's score; the scores before and after are still recorded) and ``unflagged_changed`` (a
person may rewrite the whole paragraph).

The audit needs a model. Without a gateway (no API key) an edit that passes the deterministic checks is
**not** accepted and nothing is written: :func:`submit_human_edit` returns the outcome
``audit_unavailable`` and says why. The audit is never skipped silently.

Records (the chain ``human``; D-061 layout and names, ids prefixed with the chain name):

- ``chains/human/edits.json``: every attempt (number, base version, paragraph, outcome, reasons, files) and
  the guard settings. Human edits are not rounds of a loop (a rejected attempt does not end anything and
  every edit may start from any version), so the chain has no ``loop_report.json``;
  ``style_loop.list_chains`` therefore does not list it, and the "final" version of the pipeline (``scan``,
  finalize) never becomes a human edit by accident;
- ``chains/human/versions/human-v<k>.json`` / ``.md``: the version made by accepted attempt k (write-once;
  strategy ``human_edit``, parent = the edited version, one ``BlockDecision``);
- ``chains/human/audit/revision_r<k>.json``: the revision audit of attempt k (when it ran);
- ``chains/human/rejected/r<k>-<paragraph id>.json``: a rejected attempt with the original, the edited
  text, the reasons and every check; each also one line in ``eval/failures.jsonl`` (stage ``human_edit``,
  D-064 types);
- ``chains/human/scores/style_<version>.json``: the style score of the edited version and of its base.

Model calls are booked under the node ``style_loop/human`` and events are logged under the same name.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from typing import Any, Literal

from papertrail import config
from papertrail.llm import LLMGateway, load_prompt
from papertrail.nodes import run_data
from papertrail.nodes.checked import clip
from papertrail.nodes.revision import (
    AUDIT_PROMPT_ID,
    PREVIOUSLY_REJECTED,
    Candidate,
    GuardSettings,
    Review,
    WorkItem,
    audit_candidates,
    block_decision,
    citation_regressions_in_sections,
    edit_key,
    review_candidate,
    score_sections,
)
from papertrail.nodes.style_loop import (
    LOOP_REPORT_FILE,
    STAGE_PREFIX,
    chain_dir,
    chain_versions_folder,
    revision_protected_terms,
)
from papertrail.nodes.verify import run_context
from papertrail.schemas import (
    BLOCK_ID_RE,
    SAFE_ID_RE,
    Block,
    DraftVersion,
    Section,
    StyleScore,
    new_draft_version,
    utc_now,
)
from papertrail.store import BRIEF_FILE, ArchiveError, RunStore, append_failure_once
from papertrail.tools.citations import CitationContext
from papertrail.tools.style_lint import resolve_config

CHAIN = "human"
STRATEGY = "human_edit"
#: Ledger node and event node of human edits (``style_loop/<chain>``, D-061).
STAGE = f"{STAGE_PREFIX}/{CHAIN}"
#: Stage name of human-edit rejections in ``eval/failures.jsonl``.
FAILURE_STAGE = "human_edit"
EDITS_FILE = f"{chain_dir(CHAIN)}/edits.json"
_CHAIN_VERSION_RE = re.compile(r"(?P<chain>.+)-v(?P<round>[1-9]\d*)")
_ATTEMPT_FILE_RE = re.compile(r"^(?:r|revision_r)(?P<n>[1-9]\d*)\b")
#: Serialises attempt numbering and writing within this process (two browser tabs may submit at once).
_WRITE_LOCK = threading.Lock()

Outcome = Literal["accepted", "already_saved", "rejected", "audit_unavailable", "unchanged", "empty"]


class HumanEditError(RuntimeError):
    """The edit cannot be checked as asked (unknown version or paragraph, a conflicting chain folder)."""


@dataclass
class HumanEditOutcome:
    """What happened to one submitted edit.

    ``status``: ``accepted`` (a new version was written), ``already_saved`` (the same edit of the same
    version was accepted before: ``version`` is that version, nothing is written), ``rejected`` (a check or
    the audit refused it; the attempt is recorded), ``audit_unavailable`` (the deterministic checks passed
    but no model was available for the revision audit; nothing was written), ``unchanged`` / ``empty``
    (nothing to check; nothing written). ``reasons`` are readable sentences with their reason codes;
    ``checks`` holds every check's details."""

    status: Outcome
    base_version_id: str
    block_id: str
    reasons: list[str] = field(default_factory=list)
    reason_codes: list[str] = field(default_factory=list)
    checks: dict[str, Any] = field(default_factory=dict)
    attempt: int | None = None
    version: DraftVersion | None = None
    rejected_file: str | None = None
    audit_file: str | None = None
    style_before: float | None = None
    style_after: float | None = None

    @property
    def accepted(self) -> bool:
        return self.status == "accepted"


# =========================================================================== versions of a run
def chain_of(version_id: str) -> str | None:
    """The chain of a version id ``<chain>-v<k>`` (D-061); None for v0 or any other name."""
    if version_id == run_data.V0_ID:
        return None
    match = _CHAIN_VERSION_RE.fullmatch(version_id)
    return match["chain"] if match else None


def read_any_version(store: RunStore, version_id: str) -> DraftVersion:
    """Any archived version of the run: v0, a version of a revision chain or a human edit (text hash
    checked)."""
    if version_id == run_data.V0_ID:
        if not run_data.v0_exists(store):
            raise HumanEditError(f"run {store.run_id} has no frozen v0 yet, so there is nothing to edit")
        return run_data.read_v0(store)
    chain = chain_of(version_id) if SAFE_ID_RE.fullmatch(version_id) else None
    if chain is None or not store.exists(chain_versions_folder(chain), f"{version_id}.json"):
        raise HumanEditError(f"run {store.run_id} has no version {version_id!r}")
    return store.read_version(version_id, folder=chain_versions_folder(chain))


def section_of_block(block_id: str) -> str:
    if not BLOCK_ID_RE.fullmatch(block_id):
        raise HumanEditError(f"{block_id!r} is not a paragraph id (<section>-p<n>, e.g. introduction-p2)")
    return block_id.rsplit("-p", 1)[0]


# =========================================================================== records
def read_edits(store: RunStore) -> dict[str, Any] | None:
    """``chains/human/edits.json`` or None when no edit was ever recorded."""
    return store.read_json(EDITS_FILE) if store.exists(EDITS_FILE) else None


def edit_attempts(store: RunStore) -> list[dict[str, Any]]:
    data = read_edits(store)
    return list(data.get("attempts", [])) if isinstance(data, dict) else []


def _next_attempt(store: RunStore) -> int:
    """One more than the highest attempt number found in the log or in any file of the chain folder."""
    numbers = [int(entry.get("attempt", 0)) for entry in edit_attempts(store)]
    folder = store.path(chain_dir(CHAIN))
    if folder.is_dir():
        for path in folder.rglob("*.json"):
            stem = path.stem
            version = _CHAIN_VERSION_RE.fullmatch(stem)
            if version and version["chain"] == CHAIN:
                numbers.append(int(version["round"]))
            match = _ATTEMPT_FILE_RE.match(stem)
            if match:
                numbers.append(int(match["n"]))
    return max(numbers, default=0) + 1


def previous_rejections(store: RunStore) -> dict[tuple[str, str], tuple[int, list[str]]]:
    """Every rejected human edit of the run: ``{edit_key(original, edited): (attempt, reason codes)}``."""
    seen: dict[tuple[str, str], tuple[int, list[str]]] = {}
    folder = store.path(chain_dir(CHAIN), "rejected")
    if not folder.is_dir():
        return seen
    for path in sorted(folder.glob("*.json")):
        data = store.read_json(store.relative(path))
        key = edit_key(str(data.get("original", "")), str(data.get("candidate", "")))
        seen.setdefault(key, (int(data.get("round", 0)), list(data.get("reason_codes", []))))
    return seen


def guard_settings_record(settings: GuardSettings, protected: list[str]) -> dict[str, Any]:
    return {
        "mode": "strict",
        "length_ratio": list(settings.length_ratio),
        "max_grade_shift": settings.max_grade_shift,
        "grade_band": list(settings.grade_band) if settings.grade_band else None,
        "no_gain": "not applied to human edits (scores are recorded, not a gate)",
        "unflagged_changed": "not applied to human edits (a person may rewrite the whole paragraph)",
        "previously_rejected": "an edit rejected before is rejected again without a second audit (D-063 #7)",
        "protected_terms": protected,
        "lint_config": "built-in initial values (not calibrated)",
    }


def _failure_type(codes: list[str]) -> tuple[str, str]:
    """(failure type, detected_by) of a rejected human edit, with the rules of D-064 (no ``no_gain`` here)."""
    audit_only = any(code.startswith("audit:") for code in codes) and not any(
        code.startswith(("guard:", "format", "citation_check", "unchanged")) for code in codes
    )
    if audit_only:
        return "revision_rejected_audit", "audit"
    if codes and all(code == "guard:readability" for code in codes):
        return "readability_out_of_band", "guard"
    return "revision_rejected_hard", "guard"


def _write_score(store: RunStore, score: StyleScore, reports: dict[str, Any], cfg: dict[str, Any]) -> str:
    relpath = f"{chain_dir(CHAIN)}/scores/style_{score.version_id}.json"
    store.write_json(
        relpath,
        {
            "score": score.model_dump(mode="json"),
            "lint_config": cfg,
            "findings": {name: report.to_dict()["findings"] for name, report in reports.items()},
        },
    )
    return relpath


# =========================================================================== the edit
def _replace_block(base: DraftVersion, block_id: str, text: str) -> list[Section]:
    sections: list[Section] = []
    for section in base.sections:
        blocks = [Block(id=b.id, text=text) if b.id == block_id else b for b in section.blocks]
        sections.append(Section(name=section.name, blocks=blocks))
    return sections


def submit_human_edit(
    store: RunStore,
    *,
    base_version_id: str,
    block_id: str,
    text: str,
    gateway: LLMGateway | None,
    settings: GuardSettings | None = None,
) -> HumanEditOutcome:
    """Check a person's new text for one paragraph of ``base_version_id`` and, if every check and the revision
    audit pass, write it as a new version ``human-v<k>`` (module docstring). ``gateway`` None means no
    model is available: an edit that passes the deterministic checks is then not accepted
    (``audit_unavailable``). Raises :class:`HumanEditError` for an unknown version or paragraph, and the
    gateway's errors (``LLMError``, ``BudgetExceeded``) when the audit call fails; nothing is accepted
    then."""
    settings = settings or GuardSettings()
    if store.exists(chain_dir(CHAIN), LOOP_REPORT_FILE):
        raise HumanEditError(
            f"{chain_dir(CHAIN)}/ in run {store.run_id} holds a revision chain made by `papertrail "
            f"revise` (it has a {LOOP_REPORT_FILE}); human edits need that folder for themselves"
        )
    base = read_any_version(store, base_version_id)
    section_name = section_of_block(block_id)
    section = base.section(section_name)
    index = next((i for i, b in enumerate(section.blocks) if b.id == block_id), None) if section else None
    if section is None or index is None:
        raise HumanEditError(f"version {base_version_id} has no paragraph {block_id}")
    original = section.blocks[index].text
    new_text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    outcome = HumanEditOutcome(status="empty", base_version_id=base_version_id, block_id=block_id)
    if not new_text:
        outcome.reasons = ["The new text is empty: write the paragraph, or leave it as it is."]
        return outcome
    before_key, after_key = edit_key(original, new_text)
    if before_key == after_key:
        outcome.status = "unchanged"
        outcome.reasons = [
            "The text is the same as the original paragraph (spacing aside): nothing to check."
        ]
        return outcome
    saved = next(
        (
            entry
            for entry in edit_attempts(store)
            if entry.get("outcome") == "accepted"
            and entry.get("base_version_id") == base_version_id
            and entry.get("target") == block_id
            and edit_key(str(entry.get("original", "")), str(entry.get("edited", "")))
            == (before_key, after_key)
        ),
        None,
    )
    if saved is not None and saved.get("version_id"):
        outcome.status = "already_saved"
        outcome.attempt = saved.get("attempt")
        outcome.version = read_any_version(store, str(saved["version_id"]))
        outcome.reasons = [
            f"This exact edit of {block_id} in {base_version_id} was saved before as {saved['version_id']} "
            f"(attempt {saved.get('attempt')}); nothing new was written."
        ]
        return outcome

    context, _titles = run_context(store)
    protected = revision_protected_terms(store)
    cfg = resolve_config(None)
    item = WorkItem(target=block_id, kind="paragraph", section=section_name, block_index=index, text=original)
    candidate = Candidate(
        item=item, text=new_text, call={"source": "human", "base_version_id": base_version_id}
    )
    review = review_candidate(
        candidate,
        strategy=STRATEGY,
        parent=base,
        protected=protected,
        context=context,
        cfg=cfg,
        settings=settings,
    )
    earlier = previous_rejections(store).get(edit_key(original, new_text))
    if review.passed_checks and earlier is not None:
        review.reject(
            PREVIOUSLY_REJECTED,
            f"attempt {earlier[0]} submitted exactly this edit of this paragraph and it was rejected "
            f"({', '.join(earlier[1])}); a rejected edit is not sent to the revision audit again",
        )

    audit_log: dict[str, Any] | None = None
    if review.passed_checks:
        if gateway is None:
            outcome.status = "audit_unavailable"
            outcome.reasons = [
                "The deterministic checks passed, but the revision audit could not run: no model is "
                "available (no API key). The edit was not saved; add the key to .env, restart the app and "
                "submit again."
            ]
            outcome.checks = dict(review.checks)
            outcome.style_before, outcome.style_after = review.style_before, review.style_after
            return outcome
        bound = gateway.bind(store=store, node=STAGE)
        store.log_event(
            STAGE,
            "start",
            f"Human edit of {block_id} in {base_version_id}: the deterministic checks passed; asking the "
            "revision audit",
            {"base_version_id": base_version_id, "target": block_id},
        )
        try:
            audit_log = audit_candidates(
                store, bound, [review], stage=STAGE, what=f"revision audit, human edit of {block_id}"
            )
        except Exception as exc:
            store.log_event(
                STAGE,
                "error",
                clip(
                    f"Human edit of {block_id}: the revision audit failed: {type(exc).__name__}: {exc}", 1500
                ),
            )
            raise

    with _WRITE_LOCK:
        return _record(
            store,
            base=base,
            review=review,
            original=original,
            new_text=new_text,
            audit_log=audit_log,
            context=context,
            cfg=cfg,
            settings=settings,
            protected=protected,
        )


def _record(
    store: RunStore,
    *,
    base: DraftVersion,
    review: Review,
    original: str,
    new_text: str,
    audit_log: dict[str, Any] | None,
    context: CitationContext,
    cfg: dict[str, Any],
    settings: GuardSettings,
    protected: list[str],
) -> HumanEditOutcome:
    number = _next_attempt(store)
    block_id = review.item.target
    outcome = HumanEditOutcome(
        status="accepted" if review.accepted else "rejected",
        base_version_id=base.version_id,
        block_id=block_id,
        reason_codes=review.codes,
        checks=dict(review.checks),
        attempt=number,
        style_before=review.style_before,
        style_after=review.style_after,
    )
    if audit_log is not None:
        outcome.audit_file = f"{chain_dir(CHAIN)}/audit/revision_r{number}.json"
        store.write_json(
            outcome.audit_file,
            {"chain": CHAIN, "round": number, "parent_id": base.version_id, **audit_log},
        )
    if review.accepted:
        sections = _replace_block(base, block_id, new_text)
        regressions = citation_regressions_in_sections(base.sections, sections, context=context)
        if regressions:  # the paragraph passed the same per-sentence checks: a bug, not a result
            raise ArchiveError(
                "internal: the edited version has citation problems its base did not have although the "
                "paragraph passed the citation checks: " + "; ".join(regressions)
            )
        version = new_draft_version(
            version_id=f"{CHAIN}-v{number}",
            parent_id=base.version_id,
            round=number,
            strategy=STRATEGY,
            sections=sections,
            accepted=True,
            block_decisions=[block_decision(review)],
        )
        store.write_version(version, folder=chain_versions_folder(CHAIN))
        score, reports = score_sections(version.version_id, version.sections, cfg)
        _write_score(store, score, reports, cfg)
        if not store.exists(chain_dir(CHAIN), "scores", f"style_{base.version_id}.json"):
            base_score, base_reports = score_sections(base.version_id, base.sections, cfg)
            _write_score(store, base_score, base_reports, cfg)
        outcome.version = version
        outcome.reasons = ["passed the deterministic checks and the revision audit"]
    else:
        outcome.reasons = list(review.messages)
        outcome.rejected_file = f"{chain_dir(CHAIN)}/rejected/r{number}-{block_id}.json"
        store.write_json(
            outcome.rejected_file,
            {
                "chain": CHAIN,
                "strategy": STRATEGY,
                "round": number,
                "base_version_id": base.version_id,
                "target": block_id,
                "kind": "paragraph",
                "section": review.item.section,
                "reason_codes": review.codes,
                "reasons": review.messages,
                "original": original,
                "candidate": new_text,
                "checks": review.checks,
                "soft_flags": review.soft_flags,
                "audit": review.audit.model_dump(mode="json") if review.audit is not None else None,
                "style_before": review.style_before,
                "style_after": review.style_after,
            },
        )
        if PREVIOUSLY_REJECTED not in review.codes:
            failure_type, detected_by = _failure_type(review.codes)
            task_id = store.read_json(BRIEF_FILE).get("task_id")
            append_failure_once(
                stage=FAILURE_STAGE,
                type=failure_type,
                severity=1,
                # No attempt number or version id: the same edit of the same paragraph is one case (D-064).
                summary=clip(
                    f"Human edit of {block_id} rejected ({', '.join(review.codes)}). "
                    + " | ".join(review.messages)
                    + f". Original: '{clip(original, 220)}' Edited: '{clip(new_text, 220)}'",
                    1400,
                ),
                detected_by=detected_by,
                run_id=store.run_id,
                task_id=task_id,
                evidence_path=f"runs/{store.run_id}/{outcome.rejected_file}",
            )
    _append_attempt(store, outcome, original, new_text, settings, protected, audit_log)
    state = (
        f"accepted as {outcome.version.version_id}"
        if outcome.version is not None
        else "rejected (" + ", ".join(review.codes) + ")"
    )
    store.log_event(
        STAGE,
        "end",
        clip(f"Human edit {number} of {block_id} (from {base.version_id}): {state}", 1500),
        {"attempt": number, "target": block_id, "outcome": outcome.status, "reasons": outcome.reasons},
    )
    return outcome


def _append_attempt(
    store: RunStore,
    outcome: HumanEditOutcome,
    original: str,
    new_text: str,
    settings: GuardSettings,
    protected: list[str],
    audit_log: dict[str, Any] | None,
) -> None:
    data = read_edits(store) or {}
    attempts = list(data.get("attempts", []))
    attempts.append(
        {
            "attempt": outcome.attempt,
            "submitted_at": utc_now(),
            "base_version_id": outcome.base_version_id,
            "target": outcome.block_id,
            "section": section_of_block(outcome.block_id),
            "outcome": outcome.status,
            "reason_codes": outcome.reason_codes,
            "reasons": outcome.reasons,
            "version_id": outcome.version.version_id if outcome.version is not None else None,
            "rejected_file": outcome.rejected_file,
            "audit_file": outcome.audit_file,
            "audit_model": audit_log.get("model") if audit_log else None,
            "style_before": outcome.style_before,
            "style_after": outcome.style_after,
            "original": original,
            "edited": new_text,
        }
    )
    store.write_json(
        EDITS_FILE,
        {
            "chain": CHAIN,
            "strategy": STRATEGY,
            "run_id": store.run_id,
            "note": (
                "Paragraph edits made by a person in the UI. Each attempt went through the strict guard "
                "of strategy O and the revision audit; accepted attempts are versions human-v<attempt>."
            ),
            "settings": {
                "guard": guard_settings_record(settings, protected),
                "audit_prompt": load_prompt(AUDIT_PROMPT_ID).ref,
                "audit_role": "judge",
                "configured_judge_model": config.model_for("judge"),
            },
            "attempts": attempts,
            "updated_at": utc_now(),
        },
    )


__all__ = [
    "CHAIN",
    "EDITS_FILE",
    "FAILURE_STAGE",
    "STAGE",
    "STRATEGY",
    "HumanEditError",
    "HumanEditOutcome",
    "chain_of",
    "edit_attempts",
    "guard_settings_record",
    "previous_rejections",
    "read_any_version",
    "read_edits",
    "section_of_block",
    "submit_human_edit",
]
