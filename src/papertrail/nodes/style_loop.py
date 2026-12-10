"""``style_loop``: a revision chain from v0, round by round (SPEC §9; build step 09).

One chain = one strategy applied to the run's frozen v0 for at most N rounds. Every round (the pieces are in
:mod:`papertrail.nodes.revision`):

1. scores the current accepted version: D_k (stop ``target_reached`` when a ``target_density`` is configured
   and D_k is at or below it; none is configured in the MVP, D-034);
2. selects the work items (none left: stop ``no_work_items``);
3. asks the writer for one candidate per item (at most 3 calls in flight);
4. reviews every candidate: format, quality guard, citation checks, and for strategy O the unflagged-sentence
   rule and ``no_gain``; the survivors go to one ``revision_audit`` call; anything false is rejected;
5. assembles a new version from the accepted candidates (none accepted: stop ``no_accepted_changes``, no
   version is written) and checks its citations again;
6. scores it: D_{k+1} <= D_k x (1 - min_gain) accepts it and the next round starts from it; otherwise it is
   archived with ``accepted=false`` and the chain stops at a ``plateau`` (a result to report, not an error);
7. stops with ``max_rounds`` after the last allowed round.

Layout (D-061; steps 09B, 10 and 11 rely on it): every chain lives in ``runs/<id>/chains/<chain>/`` (chain =
the strategy letter by default, ``--chain`` names another one):

- ``versions/<chain>-v<k>.json`` / ``.md``: the version of round k (write-once; parent ``v0`` or the previous
  accepted version; strategy O or G; a ``BlockDecision`` per work item);
- ``audit/revision_r<k>.json``: the revision audit of round k (pairs, records, attempts);
- ``rejected/r<k>-<target>.json``: every rejected candidate with the original, the candidate and the reasons
  (each also one line in ``eval/failures.jsonl``);
- ``scores/style_<version>.json``: the style score of v0 and of every version of the chain;
- ``loop_report.json``: :class:`~papertrail.schemas.LoopReport` (strategy, rounds, stop_reason,
  final_version_id = the last accepted version or "v0", per-round D, categories, work items,
  accepted/rejected counts with reasons, cost and time).

The manifest records the chain as stage ``style_loop/<chain>`` (input hash and output fingerprints); model
calls are booked under the same node name. Running the same chain again (D-061): with the same inputs a
finished chain is reported from the archive without any call, unless it stopped at ``max_rounds`` and more
rounds are asked for, in which case it continues from its last accepted version; an interrupted chain
resumes after its last completed round (model calls come from the cache). With other inputs (prompts,
models, settings, v0, plan or literature changed) it refuses: versions are never replaced; run the changed
loop as another chain.

Step 09C adds two things. Strategy R (:mod:`papertrail.nodes.reauthor`) rewrites every paragraph from claim
cards; its round writes a version that is accepted when D did not rise, and the chain stops with ``plateau``
when an accepted round gained less than ``min_gain`` (that version stays the final one). ``keep_going``
(``revise --keep-going``, experiments only, strategies O, G and R) keeps a chain running through plateaus:
the latest version is the input of the next round whether or not it met the gain rule, every version is
still recorded with ``accepted`` true or false, and ``final_version_id`` stays the last version that met the
rule. Such a chain stops only at the round limit, with ``no_work_items``, with ``no_accepted_changes`` or on
an error. The pipeline never uses it, and without it nothing changes.
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from papertrail import config
from papertrail.agents.rewriter import PROMPT_ID as REWRITE_PROMPT_ID
from papertrail.agents.rewriter import HumanizerSettings, SkillFileError, skill_text
from papertrail.human_refs import HumanRefsError, RefParagraph, pool_fingerprint, require_exemplar_pool
from papertrail.llm import LLMGateway, load_prompt
from papertrail.nodes import run_data
from papertrail.nodes.checked import CHECK_RETRY_PROMPT_ID, clip, prompt_fingerprints
from papertrail.nodes.plan import PLAN_FILE, read_plan
from papertrail.nodes.revision import (
    AUDIT_PROMPT_ID,
    H_AUDIT_PROMPT_ID,
    PREVIOUSLY_REJECTED,
    STRATEGY_PROMPT_IDS,
    GuardSettings,
    Review,
    assemble_sections,
    audit_candidates,
    block_decision,
    citation_regressions_in_sections,
    edit_key,
    generate_candidates,
    review_candidate,
    score_sections,
    select_work_items,
)
from papertrail.nodes.scout import stage_calls
from papertrail.nodes.verify import AUDIT_PROMPT_ID as SUPPORT_AUDIT_PROMPT_ID
from papertrail.nodes.verify import run_context
from papertrail.schemas import (
    SAFE_ID_RE,
    DraftVersion,
    LoopReport,
    RevisionRound,
    StyleScore,
    new_draft_version,
    utc_now,
)
from papertrail.store import BRIEF_FILE, ArchiveError, RunStore, append_failure_once, file_sha256, input_hash
from papertrail.tools.citations import CitationContext
from papertrail.tools.style_lint import DEFAULT_RULE_SET, resolve_config, rule_set_of

STAGE_PREFIX = "style_loop"
# 2: an edit rejected in an earlier round of the chain stays rejected and is not audited again (trial run 1 on
# DEV-01, DEVLOG step 09: the same cached candidate failed the audit in round 1 and passed it in round 2).
# 3: the revision audit's answers are matched by the number their pair id starts with (step 09C, D-105);
# before, a reply that named its pairs "Pair 1 (Introduction, paragraph 2)" lost every verdict. The same
# inputs can now give other decisions, so an O or G chain archived under version 2 is kept as it is and the
# loop runs as another chain.
STAGE_VERSION = 3
# Strategy H (build step 09B) has its own stage version, so that changes to it never alter the input hash of
# the archived O and G chains (and the other way round).
H_STAGE_VERSION = 1
# Strategy R (build step 09C) likewise. 2: after the first real runs (advisor directive S-004) candidates are
# ranked by the section's weighted issue count instead of its density, and the claim cards are checked for
# protected terms and for planned work recorded as a statement.
# 3: a round's version is accepted on the full text's weighted issue count instead of D (S-005, D-108).
R_STAGE_VERSION = 3
CHAINS_DIR = "chains"
LOOP_REPORT_FILE = "loop_report.json"
STRATEGIES = (*STRATEGY_PROMPT_IDS, "H", "R")  # O and G (step 09), H (step 09B), R (step 09C)
STRATEGY_LABELS = {
    "O": "targeted edits of the linter's findings",
    "G": "generic 'write like a human' rewrite of every section (control arm)",
    "H": "humanizer rewrite agent with evidence tools, one session per body section",
    "R": "full rewrite of every paragraph from its claim cards, guided by human-written examples",
}
#: The prompts of a strategy-R chain (step 09C, part D): claim cards, three candidates per paragraph, the
#: audit, and check_retry (re-asks of the cards and of the audit).
R_CARDS_PROMPT_ID = "reauthor_cards"
R_WRITE_PROMPT_ID = "reauthor_write"
R_AUDIT_PROMPT_ID = "reauthor_audit"
R_PROMPT_IDS = (R_CARDS_PROMPT_ID, R_WRITE_PROMPT_ID, R_AUDIT_PROMPT_ID, CHECK_RETRY_PROMPT_ID)
#: How strategy R decides about a round's version; recorded in the loop report's settings.
R_ROUND_ACCEPTANCE = (
    "a round's version is accepted when at least one paragraph was accepted and the full text's weighted "
    "issue count is not above the previous version's (D is recorded, not the gate); the chain stops with "
    "'plateau' when D gained less than min_gain (that version stays accepted) or when the count rose (that "
    "version is archived with accepted=false)"
)
#: Strategies `revise --keep-going` works with (H decides on a version without the gain rule).
KEEP_GOING_STRATEGIES = ("O", "G", "R")
#: The prompts of a strategy-H chain: the agent's system prompt (wrapper + upstream SKILL.md), the support
#: audit of new and reworded cited sentences, the H revision audit, and check_retry (support audit re-asks).
H_PROMPT_IDS = (REWRITE_PROMPT_ID, SUPPORT_AUDIT_PROMPT_ID, H_AUDIT_PROMPT_ID, CHECK_RETRY_PROMPT_ID)
#: How strategy H decides about a round's version (D-070); recorded in the loop report's settings.
H_ROUND_ACCEPTANCE = (
    "a round's version is accepted when at least one section passed every post-submission check; D is "
    "recorded but is not a gate for strategy H (D-070)"
)


class ReviseError(RuntimeError):
    """A revision chain cannot run as asked (the message says why)."""


class ReviseArgumentError(ReviseError):
    """Unusable arguments: an unknown strategy, a round limit out of range, a bad chain name."""


class ChainConflict(ReviseError):
    """The chain exists with other inputs or files than this run would produce; nothing is replaced."""


@dataclass(frozen=True)
class RevisionOptions:
    """Loop and guard parameters (defaults: ``config.REVISION_*``). ``lint_config`` is a style-lint
    configuration as ``tools.style_lint.load_config`` returns it (None: the built-in initial values, not
    calibrated); its ``target_density`` is the loop's stopping target.

    Strategy H (step 09B) also reads ``humanizer`` (tool budget, step limit, length range, ...) and
    ``agent_model``: a function that returns the chat model for one section's agent (tests give each section
    a scripted model; None: the gateway's agent model, ``LLMGateway.agent_chat_model``). ``agent_model`` is
    not part of the chain's input hash; every turn's request is (through the booking middleware's cache
    key)."""

    min_gain: float = config.REVISION_MIN_GAIN
    guard: GuardSettings = field(default_factory=GuardSettings)
    max_workers: int = config.REVISION_MAX_WORKERS
    lint_config: Mapping[str, Any] | None = None
    humanizer: HumanizerSettings = field(default_factory=HumanizerSettings)
    agent_model: Callable[[str], Any] | None = None
    #: Strategy R (step 09C): the folder with the human reference paragraphs (None: ``config.HUMAN_REFS_DIR``,
    #: the repository's ``eval/human_refs``; tests pass their own).
    human_refs_dir: Path | None = None


@dataclass
class ChainResult:
    """What :func:`run_revision_chain` returns. ``new_rounds`` are the rounds run by this call (empty when the
    archived chain was reused); ``final_version`` is the chain's last accepted version (v0 if none)."""

    chain: str
    strategy: str
    report: LoopReport
    final_version: DraftVersion
    reused: bool
    new_rounds: list[int]


# =========================================================================== layout and reading
def chain_dir(chain: str) -> str:
    """``chains/<chain>`` (relative to the run folder)."""
    return f"{CHAINS_DIR}/{chain}"


def chain_versions_folder(chain: str) -> str:
    return f"{chain_dir(chain)}/versions"


def chain_stage(chain: str) -> str:
    """The manifest stage and ledger node of a chain: ``style_loop/<chain>``."""
    return f"{STAGE_PREFIX}/{chain}"


def loop_report_path(chain: str) -> str:
    return f"{chain_dir(chain)}/{LOOP_REPORT_FILE}"


def version_id_for(chain: str, round_number: int) -> str:
    """``<chain>-v<k>``: chain-prefixed, so that version ids (and GPTZero unit ids) stay unique in a run."""
    return f"{chain}-v{round_number}"


def list_chains(store: RunStore) -> list[str]:
    """The chains of a run that have a loop report, sorted by name."""
    folder = store.path(CHAINS_DIR)
    if not folder.is_dir():
        return []
    return sorted(p.name for p in folder.iterdir() if (p / LOOP_REPORT_FILE).is_file())


def read_loop_report(store: RunStore, chain: str) -> LoopReport:
    """``chains/<chain>/loop_report.json``, validated; ``FileNotFoundError`` when the chain was never run."""
    relpath = loop_report_path(chain)
    if not store.exists(relpath):
        raise FileNotFoundError(
            f"run {store.run_id} has no revision chain {chain!r} ({relpath} does not exist): run "
            f"`papertrail revise --run-id {store.run_id} --strategy <O|G|H>` first"
        )
    return store.read_json(relpath, LoopReport)


def read_chain_version(store: RunStore, chain: str, version_id: str) -> DraftVersion:
    """A version of the chain (``v0`` is the run's frozen v0); the text hash is checked on reading."""
    if version_id == run_data.V0_ID:
        return run_data.read_v0(store)
    return store.read_version(version_id, folder=chain_versions_folder(chain))


def chain_final_version(store: RunStore, chain: str) -> DraftVersion:
    """The chain's final version: its last accepted version, or v0 when no round was accepted. Raises when
    the chain has not finished (status other than done)."""
    report = read_loop_report(store, chain)
    if report.status != "done":
        raise ReviseError(
            f"revision chain {chain} of run {store.run_id} has not finished (status {report.status}); run "
            f"`papertrail revise --run-id {store.run_id} --strategy {report.strategy}"
            + ("" if chain == report.strategy else f" --chain {chain}")
            + "` again to resume it"
        )
    version = read_chain_version(store, chain, report.final_version_id)
    if not version.accepted:
        raise ArchiveError(f"the final version {version.version_id} of chain {chain} is not marked accepted")
    return version


def explain_stop(report: LoopReport) -> str:
    """Why a finished chain stopped, in one clause for people (``revise`` and the pipeline print it)."""
    last = report.rounds[-1] if report.rounds else None
    reason = report.stop_reason
    if reason == "target_reached":
        return f"the density {report.final.density:.2f} is at or below the target {report.target_density}"
    if reason == "no_work_items":
        return "the linter found nothing left to revise (no finding with a weight above 0)"
    if reason == "no_accepted_changes" and last is not None:
        return f"no candidate of round {last.round} passed the checks and the revision audit"
    if reason == "plateau" and last is not None and last.score_after is not None:
        drop = last.relative_drop or 0.0
        kept = (
            f"{last.version_id} met its strategy's version rule, so it stays the final version"
            if last.version_accepted
            else f"{last.version_id} is archived with accepted=false"
        )
        return (
            f"round {last.round} changed the density by {-drop:+.1%} ({last.score_before.density:.2f} -> "
            f"{last.score_after.density:.2f}), short of the required -{report.min_gain:.0%}; {kept}"
        )
    if reason == "max_rounds":
        return f"ran the maximum of {report.max_rounds} round(s)"
    return str(reason)


def round_accepted(before: float, after: float, min_gain: float) -> bool:
    """SPEC §9 step 6: a round's version is accepted when D_after <= D_before x (1 - min_gain) (a tolerance
    of 1e-9 absorbs floating-point error at the boundary)."""
    return after <= before * (1 - min_gain) + 1e-9


def _stop_after(record: RevisionRound, strategy: str, min_gain: float, keep_going: bool) -> str | None:
    """Why the chain stops after ``record``, or None when the next round may run. Without ``keep_going`` any
    round that was not accepted stops the chain with its outcome, and an accepted round of strategy R whose
    gain is below ``min_gain`` stops it with ``plateau`` (step 09C, part C, step 8). With ``keep_going`` only
    ``no_work_items`` and ``no_accepted_changes`` stop it (there is nothing new to read)."""
    if record.outcome in ("no_work_items", "no_accepted_changes"):
        return record.outcome
    if keep_going:
        return None
    if record.outcome != "accepted":
        return record.outcome
    if strategy == "R" and record.score_after is not None:
        if not round_accepted(record.score_before.density, record.score_after.density, min_gain):
            return "plateau"
    return None


def revision_protected_terms(store: RunStore) -> list[str]:
    """``plan.json``'s protected terms and terminology names (the guard adds the text's acronyms itself)."""
    plan = read_plan(store)
    return list(dict.fromkeys([*plan.protected_terms, *plan.terminology.values()]))


def prompt_ids_for(strategy: str) -> tuple[str, ...]:
    if strategy == "H":
        return H_PROMPT_IDS
    if strategy == "R":
        return R_PROMPT_IDS
    return (*STRATEGY_PROMPT_IDS[strategy], AUDIT_PROMPT_ID, CHECK_RETRY_PROMPT_ID)


# =========================================================================== the chain's state
@dataclass
class _Loop:
    store: RunStore
    gateway: LLMGateway
    strategy: str
    chain: str
    stage: str
    options: RevisionOptions
    cfg: dict[str, Any]
    protected: list[str]
    context: CitationContext
    task_id: str | None
    #: ``revise --keep-going`` (step 09C, part F): a plateau does not stop the chain.
    keep_going: bool = False
    #: Strategy R: the human example paragraphs it may show, by section type (None for other strategies).
    exemplars: dict[str, list[RefParagraph]] | None = None


def chain_input_hash(
    store: RunStore,
    gateway: LLMGateway,
    *,
    strategy: str,
    chain: str,
    options: RevisionOptions,
    cfg: Mapping[str, Any],
    keep_going: bool = False,
    exemplars: Mapping[str, Sequence[RefParagraph]] | None = None,
) -> str:
    """Everything a chain depends on, except the round limit (D-061). Strategy H hashes its own settings
    (agent model, tool budget, step limit, length range, the pinned upstream skill); the hash of O and G
    chains is computed exactly as in step 09, so their archived chains stay reusable. Strategy R hashes its
    own settings and the exemplar pool. ``keep_going`` enters the hash only when it is on, so that the chains
    made without it keep their hash."""
    guard = options.guard
    extra: dict[str, Any] = {"keep_going": True} if keep_going else {}
    if strategy == "R":
        return input_hash(
            stage=STAGE_PREFIX,
            stage_version=R_STAGE_VERSION,
            chain=chain,
            strategy=strategy,
            v0_sha256=file_sha256(store.path(run_data.V0_FILE)),
            plan_sha256=file_sha256(store.path(PLAN_FILE)),
            idea_sha256=file_sha256(store.path(run_data.IDEA_FILE)),
            literature=run_data.literature_sha256(store),
            prompts=prompt_fingerprints(prompt_ids_for(strategy)),
            models={"writer": gateway.model_for("writer"), "judge": gateway.model_for("judge")},
            options={
                "min_gain": options.min_gain,
                "length_ratio": list(guard.length_ratio),
                "max_grade_shift": guard.max_grade_shift,
                "grade_band": list(guard.grade_band) if guard.grade_band else None,
                "candidates": config.REAUTHOR_CANDIDATES,
                "max_audits_per_paragraph": config.REAUTHOR_MAX_AUDITS_PER_PARAGRAPH,
                "exemplars_per_call": config.REAUTHOR_EXEMPLARS,
                "overlap_words": config.REAUTHOR_OVERLAP_WORDS,
                "exemplar_types": dict(config.REAUTHOR_EXEMPLAR_TYPE),
            },
            exemplar_pool=pool_fingerprint(exemplars or {}),
            lint_config=dict(cfg),
            **extra,
        )
    if strategy == "H":
        return input_hash(
            stage=STAGE_PREFIX,
            stage_version=H_STAGE_VERSION,
            chain=chain,
            strategy=strategy,
            v0_sha256=file_sha256(store.path(run_data.V0_FILE)),
            plan_sha256=file_sha256(store.path(PLAN_FILE)),
            idea_sha256=file_sha256(store.path(run_data.IDEA_FILE)),
            literature=run_data.literature_sha256(store),
            prompts=prompt_fingerprints(prompt_ids_for(strategy)),
            models={"agent": gateway.model_for("agent"), "judge": gateway.model_for("judge")},
            options={
                **options.humanizer.to_dict(),
                "max_grade_shift": guard.max_grade_shift,
                "grade_band": list(guard.grade_band) if guard.grade_band else None,
            },
            upstream_skill={"commit": config.HUMANIZER_COMMIT, "sha256": config.HUMANIZER_SKILL_SHA256},
            lint_config=dict(cfg),
        )
    return input_hash(
        stage=STAGE_PREFIX,
        stage_version=STAGE_VERSION,
        chain=chain,
        strategy=strategy,
        v0_sha256=file_sha256(store.path(run_data.V0_FILE)),
        plan_sha256=file_sha256(store.path(PLAN_FILE)),
        idea_sha256=file_sha256(store.path(run_data.IDEA_FILE)),
        literature=run_data.literature_sha256(store),
        prompts=prompt_fingerprints(prompt_ids_for(strategy)),
        models={"writer": gateway.model_for("writer"), "judge": gateway.model_for("judge")},
        options={
            "min_gain": options.min_gain,
            "length_ratio": list(guard.length_ratio),
            "max_grade_shift": guard.max_grade_shift,
            "grade_band": list(guard.grade_band) if guard.grade_band else None,
            "min_unflagged_kept": guard.min_unflagged_kept,
        },
        lint_config=dict(cfg),
        **extra,
    )


def _settings(loop: _Loop, gateway: LLMGateway) -> dict[str, Any]:
    """The loop report's settings. The style rule set is named only when it is not v1 (the lint v2
    experiment), so that the settings of v1 chains stay exactly as they were; its rules and weights are in
    ``lint_config_values`` and in the chain's input hash either way."""
    settings = _strategy_settings(loop, gateway)
    rule_set = rule_set_of(loop.cfg)
    if rule_set != DEFAULT_RULE_SET:
        settings["lint_rule_set"] = rule_set
    return settings


def _strategy_settings(loop: _Loop, gateway: LLMGateway) -> dict[str, Any]:
    guard = loop.options.guard
    if loop.strategy == "R":
        pool = loop.exemplars or {}
        return {
            "guard": {
                "mode": "strict",
                "anchor": "every check compares a candidate with the v0 paragraph",
                "length_ratio": list(guard.length_ratio),
                "max_grade_shift": guard.max_grade_shift,
                "grade_band": list(guard.grade_band) if guard.grade_band else None,
                "exemplar_overlap_words": config.REAUTHOR_OVERLAP_WORDS,
            },
            "candidates_per_paragraph": config.REAUTHOR_CANDIDATES,
            "max_audits_per_paragraph": config.REAUTHOR_MAX_AUDITS_PER_PARAGRAPH,
            "exemplars_per_call": config.REAUTHOR_EXEMPLARS,
            "exemplar_pool": {name: [p.id for p in paragraphs] for name, paragraphs in pool.items()},
            "exemplar_types": dict(config.REAUTHOR_EXEMPLAR_TYPE),
            "round_acceptance": R_ROUND_ACCEPTANCE,
            "lint_config": "built-in initial values (not calibrated)"
            if loop.options.lint_config is None
            else "custom",
            "lint_config_values": loop.cfg,
            "protected_terms": loop.protected,
            "prompts": {pid: load_prompt(pid).ref for pid in prompt_ids_for(loop.strategy)},
            "models": {"writer": gateway.model_for("writer"), "judge": gateway.model_for("judge")},
            "max_workers": loop.options.max_workers,
        }
    if loop.strategy == "H":
        humanizer = loop.options.humanizer
        return {
            "guard": {
                "mode": "additive",
                "length_ratio": list(humanizer.length_ratio),
                "max_grade_shift": guard.max_grade_shift,
                "grade_band": list(guard.grade_band) if guard.grade_band else None,
            },
            "agent": {
                **humanizer.to_dict(),
                "max_workers": max(1, min(loop.options.max_workers, config.HUMANIZER_MAX_WORKERS)),
            },
            "upstream_skill": {
                "repo": config.HUMANIZER_REPO,
                "commit": config.HUMANIZER_COMMIT,
                "downloaded_on": config.HUMANIZER_DOWNLOADED_ON,
                "skill_sha256": config.HUMANIZER_SKILL_SHA256,
                "licence": "MIT (prompts/third_party/humanizer/LICENSE)",
            },
            "abstract": "kept unchanged: strategy H sends only the body sections to the agent (D-069)",
            "round_acceptance": H_ROUND_ACCEPTANCE,
            "lint_config": "built-in initial values (not calibrated)"
            if loop.options.lint_config is None
            else "custom",
            "lint_config_values": loop.cfg,
            "protected_terms": loop.protected,
            "prompts": {pid: load_prompt(pid).ref for pid in prompt_ids_for(loop.strategy)},
            "models": {"agent": gateway.model_for("agent"), "judge": gateway.model_for("judge")},
            "max_workers": loop.options.max_workers,
        }
    return {
        "guard": {
            "mode": "strict",
            "length_ratio": list(guard.length_ratio),
            "max_grade_shift": guard.max_grade_shift,
            "grade_band": list(guard.grade_band) if guard.grade_band else None,
            "min_unflagged_kept": guard.min_unflagged_kept,
        },
        "lint_config": "built-in initial values (not calibrated)"
        if loop.options.lint_config is None
        else "custom",
        "lint_config_values": loop.cfg,
        "protected_terms": loop.protected,
        "prompts": {pid: load_prompt(pid).ref for pid in prompt_ids_for(loop.strategy)},
        "models": {"writer": gateway.model_for("writer"), "judge": gateway.model_for("judge")},
        "max_workers": loop.options.max_workers,
    }


def _write_report(store: RunStore, chain: str, report: LoopReport) -> LoopReport:
    report = LoopReport.model_validate({**report.model_dump(), "updated_at": utc_now()})
    store.write_json(loop_report_path(chain), report)
    return report


def _updated(report: LoopReport, **changes: Any) -> LoopReport:
    return LoopReport.model_validate({**report.model_dump(), **changes})


def _chain_outputs(store: RunStore, chain: str) -> list[str]:
    root = store.path(chain_dir(chain))
    return sorted(
        store.relative(path) for path in root.rglob("*") if path.is_file() and not path.name.startswith(".")
    )


def _totals(report: LoopReport) -> dict[str, Any]:
    rounds = report.rounds
    return {
        "cost_usd": round(sum(r.cost_usd for r in rounds), 6),
        "model_calls": sum(r.model_calls for r in rounds),
        "cache_hits": sum(r.cache_hits for r in rounds),
        "elapsed_s": round(sum(r.elapsed_s for r in rounds), 3),
        "candidates": sum(r.candidates for r in rounds),
        "accepted": sum(r.accepted for r in rounds),
        "rejected": sum(r.rejected for r in rounds),
    }


# =========================================================================== one round
def _safe_target(target: str) -> str:
    return target.replace(":", "-")


def _write_score(loop: _Loop, score: StyleScore, reports: Mapping[str, Any]) -> None:
    loop.store.write_json(
        f"{chain_dir(loop.chain)}/scores/style_{score.version_id}.json",
        {
            "score": score.model_dump(mode="json"),
            "lint_config": loop.cfg,
            "findings": {name: report.to_dict()["findings"] for name, report in reports.items()},
        },
    )


def _write_version(loop: _Loop, version: DraftVersion) -> DraftVersion:
    """Write the round's version once. On a resumed round the version may exist already: it is kept when it
    is the same text with the same acceptance; anything else is a conflict (versions are never replaced)."""
    folder = chain_versions_folder(loop.chain)
    if loop.store.exists(folder, f"{version.version_id}.json"):
        existing = loop.store.read_version(version.version_id, folder=folder)
        same = (
            existing.text_sha256 == version.text_sha256
            and existing.accepted == version.accepted
            and existing.parent_id == version.parent_id
        )
        if not same:
            raise ChainConflict(
                f"{folder}/{version.version_id}.json exists with another text or decision than this round "
                "produced; versions are immutable, so the chain cannot continue here"
            )
        return existing
    loop.store.write_version(version, folder=folder)
    return version


def _rejected_record(loop: _Loop, number: int, review: Review) -> str:
    relpath = f"{chain_dir(loop.chain)}/rejected/r{number}-{_safe_target(review.item.target)}.json"
    loop.store.write_json(
        relpath,
        {
            "chain": loop.chain,
            "strategy": loop.strategy,
            "round": number,
            "target": review.item.target,
            "kind": review.item.kind,
            "section": review.item.section,
            "reason_codes": review.codes,
            "reasons": review.messages,
            "original": review.item.text,
            "candidate": review.text,
            "findings": review.item.to_dict()["findings"],
            "sentence_findings": review.item.to_dict()["sentence_findings"],
            "checks": review.checks,
            "soft_flags": review.soft_flags,
            "audit": review.audit.model_dump(mode="json") if review.audit is not None else None,
            "style_before": review.style_before,
            "style_after": review.style_after,
            "call": review.candidate.call,
        },
    )
    return relpath


def _failure_type(codes: Sequence[str]) -> tuple[str, str]:
    """(failure type, detected_by) of a rejected candidate for eval/failures.jsonl (D-064)."""
    if any(code.startswith("audit:") for code in codes) and not any(
        code.startswith(("guard:", "format", "citation_check", "unflagged", "unchanged", "no_gain"))
        for code in codes
    ):
        return "revision_rejected_audit", "audit"
    if codes == ["no_gain"]:
        return "no_gain", "guard"
    if any(code == "guard:readability" for code in codes) and all(
        code in ("guard:readability", "no_gain") for code in codes
    ):
        return "readability_out_of_band", "guard"
    return "revision_rejected_hard", "guard"


def _log_rejection(loop: _Loop, number: int, review: Review, relpath: str) -> None:
    if PREVIOUSLY_REJECTED in review.codes:
        return  # the same edit of the same text was logged when it was first rejected
    failure_type, detected_by = _failure_type(review.codes)
    summary = clip(
        f"Strategy {loop.strategy} round {number}, {review.item.target}: candidate rejected "
        f"({', '.join(review.codes)}). "
        + " | ".join(review.messages)
        + f". Original: '{clip(review.item.text, 220)}' Candidate: '{clip(review.text, 220)}'",
        1400,
    )
    append_failure_once(
        stage=STAGE_PREFIX,
        type=failure_type,
        severity=1,
        summary=summary,
        detected_by=detected_by,
        run_id=loop.store.run_id,
        task_id=loop.task_id,
        evidence_path=f"runs/{loop.store.run_id}/{relpath}",
    )


def previous_rejections(store: RunStore, report: LoopReport) -> dict[tuple[str, str], tuple[int, list[str]]]:
    """Every edit rejected in the chain's earlier rounds: ``{edit_key(original, candidate): (round, reason
    codes)}``, read from the archived rejected candidates."""
    seen: dict[tuple[str, str], tuple[int, list[str]]] = {}
    for record in report.rounds:
        for relpath in record.rejected_files:
            data = store.read_json(relpath)
            seen.setdefault(
                edit_key(data["original"], data["candidate"]), (record.round, data["reason_codes"])
            )
    return seen


def _run_round(
    loop: _Loop,
    number: int,
    parent: DraftVersion,
    parent_score: StyleScore,
    previous: Mapping[tuple[str, str], tuple[int, list[str]]],
) -> tuple[RevisionRound, DraftVersion | None]:
    store = loop.store
    started = time.monotonic()
    calls_before = len(stage_calls(store, loop.stage))
    _, reports = score_sections(parent.version_id, parent.sections, loop.cfg)
    items = select_work_items(parent, reports, loop.strategy)
    kinds = Counter(item.kind for item in items)
    store.log_event(
        loop.stage,
        "start",
        f"Round {number} from {parent.version_id}: D = {parent_score.density:.2f}; {len(items)} work item(s)"
        + (f" ({', '.join(f'{k} {v}' for k, v in sorted(kinds.items()))})" if items else ""),
        {"round": number, "parent": parent.version_id, "targets": [item.target for item in items]},
    )

    def finish(**fields: Any) -> RevisionRound:
        calls = stage_calls(store, loop.stage)[calls_before:]
        return RevisionRound(
            round=number,
            parent_id=parent.version_id,
            score_before=parent_score,
            work_items=[item.to_dict() for item in items],
            cost_usd=round(sum(c.cost_usd for c in calls), 6),
            model_calls=len(calls),
            cache_hits=sum(c.cache_hit for c in calls),
            elapsed_s=round(time.monotonic() - started, 3),
            **fields,
        )

    if not items:
        return finish(outcome="no_work_items", candidates=0, accepted=0, rejected=0), None

    candidates = generate_candidates(
        loop.gateway,
        items,
        strategy=loop.strategy,
        protected=loop.protected,
        cfg=loop.cfg,
        max_workers=loop.options.max_workers,
    )
    reviews = [
        review_candidate(
            candidate,
            strategy=loop.strategy,
            parent=parent,
            protected=loop.protected,
            context=loop.context,
            cfg=loop.cfg,
            settings=loop.options.guard,
        )
        for candidate in candidates
    ]
    for review in reviews:  # a rejected edit stays rejected: never audited a second time (D-063)
        earlier = previous.get(edit_key(review.item.text, review.text))
        if review.passed_checks and earlier is not None:
            review.reject(
                PREVIOUSLY_REJECTED,
                f"round {earlier[0]} rejected exactly this edit of this text ({', '.join(earlier[1])}); a "
                "rejected edit is not sent to the revision audit again",
            )
    audit_log = audit_candidates(
        store, loop.gateway, reviews, stage=loop.stage, what=f"revision audit, round {number}"
    )
    audit_file = f"{chain_dir(loop.chain)}/audit/revision_r{number}.json"
    store.write_json(
        audit_file, {"chain": loop.chain, "round": number, "parent_id": parent.version_id, **audit_log}
    )

    accepted = [review for review in reviews if review.accepted]
    rejected = [review for review in reviews if not review.accepted]
    rejected_files = [_rejected_record(loop, number, review) for review in rejected]
    decisions = [block_decision(review) for review in reviews]
    reasons = Counter(code for review in rejected for code in review.codes)
    for review in reviews:
        state = "accepted" if review.accepted else "rejected (" + ", ".join(review.codes) + ")"
        store.log_event(
            loop.stage,
            "progress",
            clip(f"Round {number}, {review.item.target}: {state}", 1500),
            {"round": number, "target": review.item.target, "reasons": review.messages},
        )
    common = {
        "candidates": len(reviews),
        "accepted": len(accepted),
        "rejected": len(rejected),
        "rejection_reasons": dict(sorted(reasons.items())),
        "decisions": decisions,
        "audit_file": audit_file,
        "rejected_files": rejected_files,
    }
    for review, relpath in zip(rejected, rejected_files, strict=True):
        _log_rejection(loop, number, review, relpath)
    if not accepted:
        return finish(outcome="no_accepted_changes", **common), None

    sections = assemble_sections(parent, accepted)
    regressions = citation_regressions_in_sections(parent.sections, sections, context=loop.context)
    if regressions:  # every candidate passed the same per-sentence checks, so this is a bug, not a result
        raise ReviseError(
            "internal: the assembled version has citation problems its parent did not have although every "
            "accepted candidate passed the citation checks: " + "; ".join(regressions)
        )
    version_id = version_id_for(loop.chain, number)
    score, new_reports = score_sections(version_id, sections, loop.cfg)
    version_accepted = round_accepted(parent_score.density, score.density, loop.options.min_gain)
    version = _write_version(
        loop,
        new_draft_version(
            version_id=version_id,
            parent_id=parent.version_id,
            round=number,
            strategy=loop.strategy,
            sections=sections,
            accepted=version_accepted,
            block_decisions=decisions,
        ),
    )
    _write_score(loop, score, new_reports)
    drop = 1 - score.density / parent_score.density if parent_score.density else None
    record = finish(
        outcome="accepted" if version_accepted else "plateau",
        score_after=score,
        relative_drop=round(drop, 6) if drop is not None else None,
        version_id=version.version_id,
        version_accepted=version_accepted,
        **common,
    )
    if not version_accepted:
        rose = score.density > parent_score.density
        append_failure_once(
            stage=STAGE_PREFIX,
            type="score_regression" if rose else "no_gain",
            severity=1,
            # No chain name or version id in the summary: a chain that replays another from the cache
            # (same texts, same numbers) is the same case and is logged once (append_failure_once, D-064).
            summary=(
                f"Strategy {loop.strategy} round {number}: plateau. D {parent_score.density:.4f} -> "
                f"{score.density:.4f} ({'rose' if rose else f'fell by {drop:.1%}'}; at least "
                f"{loop.options.min_gain:.0%} needed) with {len(accepted)} accepted candidate(s) "
                f"({', '.join(r.item.target for r in accepted)}); the round's version is archived with "
                "accepted=false and "
                + (
                    "the chain went on from it (--keep-going, an experiment chain)."
                    if loop.keep_going
                    else "the chain stopped."
                )
            ),
            detected_by="runtime",
            run_id=store.run_id,
            task_id=loop.task_id,
            evidence_path=f"runs/{store.run_id}/{loop_report_path(loop.chain)}",
        )
    return record, version if version_accepted else None


# =========================================================================== the chain
def run_revision_chain(
    store: RunStore,
    gateway: LLMGateway,
    strategy: str,
    rounds: int,
    *,
    chain: str | None = None,
    options: RevisionOptions | None = None,
    keep_going: bool = False,
) -> ChainResult:
    """Run (or reuse, or resume) the revision chain ``chain`` (default: the strategy letter) of ``store``'s
    run from its frozen v0, for at most ``rounds`` rounds (module docstring). ``keep_going`` is the
    experiment switch of step 09C (module docstring). Raises :class:`ReviseError`
    for unusable arguments, :class:`ChainConflict` when the chain exists with other inputs,
    ``FileNotFoundError`` when the run has no v0, :class:`~papertrail.llm.BudgetExceeded` at a spending cap
    and the gateway's errors when a call fails (the chain is then marked failed and resumes on the next
    call)."""
    options = options or RevisionOptions()
    if strategy not in STRATEGIES:
        raise ReviseArgumentError(f"unknown revision strategy {strategy!r}; expected one of {STRATEGIES}")
    limit = config.HUMANIZER_MAX_ROUNDS if strategy == "H" else config.REVISION_MAX_ROUNDS_LIMIT
    if not 1 <= rounds <= limit:
        raise ReviseArgumentError(
            f"rounds must be between 1 and {limit} for strategy {strategy}, got {rounds}"
        )
    if not 0 <= options.min_gain < 1:
        raise ReviseArgumentError(f"min_gain must be in [0, 1), got {options.min_gain}")
    if keep_going and strategy not in KEEP_GOING_STRATEGIES:
        raise ReviseArgumentError(
            f"--keep-going works with strategies {', '.join(KEEP_GOING_STRATEGIES)}; strategy {strategy} "
            "accepts a round's version without the gain rule, so there is no plateau to run through"
        )
    if strategy == "H":
        try:
            skill_text()  # the pinned upstream files must be there, unmodified, before anything runs
        except SkillFileError as exc:
            raise ReviseError(str(exc)) from exc
    exemplars = None
    if strategy == "R":
        try:  # the human examples must be there before anything runs: R has no mode without them
            exemplars = require_exemplar_pool(options.human_refs_dir)
        except HumanRefsError as exc:
            raise ReviseArgumentError(str(exc)) from exc
    chain = chain or strategy
    if not SAFE_ID_RE.fullmatch(chain) or chain == run_data.V0_ID:
        raise ReviseArgumentError(
            f"{chain!r} is not a usable chain name (letters, digits, '_', '.', '-'; not 'v0')"
        )
    stage = chain_stage(chain)
    gateway = gateway.bind(store=store, node=stage)
    v0 = run_data.read_v0(store)
    cfg = resolve_config(options.lint_config)
    h = chain_input_hash(
        store,
        gateway,
        strategy=strategy,
        chain=chain,
        options=options,
        cfg=cfg,
        keep_going=keep_going,
        exemplars=exemplars,
    )

    existing = read_loop_report(store, chain) if store.exists(loop_report_path(chain)) else None
    if existing is None and store.exists(chain_dir(chain)) and _chain_outputs(store, chain):
        raise ChainConflict(
            f"{chain_dir(chain)}/ in run {store.run_id} holds files but no {LOOP_REPORT_FILE}; versions are "
            "never replaced, so this chain cannot be started there: use another chain name"
        )
    if existing is not None:
        if existing.keep_going != keep_going:
            raise ChainConflict(
                f"revision chain {chain} of run {store.run_id} was made "
                + ("with" if existing.keep_going else "without")
                + " --keep-going and cannot be continued "
                + ("without" if existing.keep_going else "with")
                + " it; start another chain: --chain <new name>"
            )
        if existing.input_hash != h:
            raise ChainConflict(
                f"revision chain {chain} of run {store.run_id} was made with other inputs (prompts, models, "
                "settings, v0, plan or literature changed since). Its versions are immutable and are "
                "kept; to run the changed loop, start another chain: --chain <new name>, e.g. --chain "
                f"{chain}-2"
            )
        marked = store.read_manifest().stage_status.get(stage)
        # A finished report whose stage is not marked done means the process stopped in between: the loop
        # below finds nothing left to run and marks the stage done again.
        if existing.status == "done" and marked is not None and marked.status == "done":
            reuse = store.check_reuse(stage, input_hash=h)
            if not reuse.reusable:
                raise ChainConflict(f"revision chain {chain} of run {store.run_id}: {reuse.reason}")
            if existing.stop_reason != "max_rounds" or len(existing.rounds) >= rounds:
                store.log_event(
                    stage,
                    "progress",
                    f"Reusing the archived revision chain {chain} ({len(existing.rounds)} round(s), stop "
                    f"{existing.stop_reason}): same inputs, nothing to run",
                )
                return ChainResult(
                    chain=chain,
                    strategy=strategy,
                    report=existing,
                    final_version=chain_final_version(store, chain),
                    reused=True,
                    new_rounds=[],
                )

    task_id = store.read_json(BRIEF_FILE).get("task_id")
    context, _titles = run_context(store)
    loop = _Loop(
        store=store,
        gateway=gateway,
        strategy=strategy,
        chain=chain,
        stage=stage,
        options=options,
        cfg=cfg,
        protected=revision_protected_terms(store),
        context=context,
        task_id=task_id,
        keep_going=keep_going,
        exemplars=exemplars,
    )
    start_reports = None
    if existing is None:
        start, start_reports = score_sections(run_data.V0_ID, v0.sections, cfg)
        report = LoopReport(
            run_id=store.run_id,
            chain=chain,
            strategy=strategy,
            stage=stage,
            stage_version={"H": H_STAGE_VERSION, "R": R_STAGE_VERSION}.get(strategy, STAGE_VERSION),
            input_hash=h,
            status="running",
            max_rounds=rounds,
            # strategy H accepts a round's version without a minimum gain of D (D-070)
            min_gain=0.0 if strategy == "H" else options.min_gain,
            target_density=cfg["target_density"],
            settings=_settings(loop, gateway),
            start_version_id=run_data.V0_ID,
            start=start,
            final_version_id=run_data.V0_ID,
            final=start,
            updated_at=utc_now(),
            keep_going=keep_going,
        )
    else:  # rounds already archived are kept, so the limit is never below their number
        report = _updated(
            existing,
            status="running",
            stop_reason=None,
            error=None,
            max_rounds=max(rounds, len(existing.rounds)),
        )
    report = _write_report(store, chain, report)  # first, so the chain folder never holds files without it
    if start_reports is not None:
        _write_score(loop, report.start, start_reports)
    store.stage_started(stage, input_hash=h)
    store.log_event(
        stage,
        "start",
        f"Revision chain {chain} (strategy {strategy}): "
        + ("starting from v0" if not report.rounds else f"continuing after round {len(report.rounds)}")
        + f", at most {rounds} round(s); D(v0) = {report.start.density:.2f}"
        + ("; --keep-going: a plateau does not stop this chain" if keep_going else ""),
        {"chain": chain, "strategy": strategy, "max_rounds": rounds, "keep_going": keep_going},
    )

    new_rounds: list[int] = []
    try:
        current = read_chain_version(store, chain, report.final_version_id)
        current_score = report.final
        stop = None
        if report.rounds:
            stop = _stop_after(report.rounds[-1], strategy, options.min_gain, keep_going)
            written = [r for r in report.rounds if r.version_id is not None and r.score_after is not None]
            if keep_going and written:  # an experiment chain goes on from its latest version, met or not
                current = read_chain_version(store, chain, written[-1].version_id)  # type: ignore[arg-type]
                current_score = written[-1].score_after  # type: ignore[assignment]
        target = cfg["target_density"]
        while stop is None:
            if target is not None and current_score.density <= target:
                stop = "target_reached"
                break
            number = len(report.rounds) + 1
            if number > rounds:
                stop = "max_rounds"
                break
            if strategy == "H":
                from papertrail.nodes import humanizer  # imports this module; loaded only when H runs

                record, accepted_version = humanizer.run_round(loop, number, current, current_score)
            elif strategy == "R":
                from papertrail.nodes import reauthor  # imports this module; loaded only when R runs

                record, accepted_version = reauthor.run_round(loop, number, current, current_score, report)
            else:
                previous = previous_rejections(store, report)
                record, accepted_version = _run_round(loop, number, current, current_score, previous)
            new_rounds.append(number)
            changes: dict[str, Any] = {"rounds": [*report.rounds, record]}
            if accepted_version is not None and record.score_after is not None:
                current, current_score = accepted_version, record.score_after
                changes.update(final_version_id=accepted_version.version_id, final=record.score_after)
            elif keep_going and record.version_id is not None and record.score_after is not None:
                # the version missed the gain rule: it is not the final version, but the next round reads it
                current = read_chain_version(store, chain, record.version_id)
                current_score = record.score_after
            report = _write_report(store, chain, _updated(report, **changes))
            stop = _stop_after(record, strategy, options.min_gain, keep_going)
        report = _updated(report, status="done", stop_reason=stop)
        report = _write_report(store, chain, _updated(report, totals=_totals(report)))
        store.stage_done(stage, input_hash=h, outputs=_chain_outputs(store, chain))
    except Exception as exc:
        failed = _updated(report, status="failed", error=f"{type(exc).__name__}: {exc}"[:1000])
        _write_report(store, chain, _updated(failed, totals=_totals(failed)))
        store.stage_failed(stage, error=f"{type(exc).__name__}: {exc}"[:1000], input_hash=h)
        store.log_event(
            stage, "error", clip(f"Revision chain {chain} failed: {type(exc).__name__}: {exc}", 2000)
        )
        raise
    store.log_event(
        stage,
        "end",
        f"Revision chain {chain}: stop {report.stop_reason} after {len(report.rounds)} round(s); final "
        f"version {report.final_version_id}, D {report.start.density:.2f} -> {report.final.density:.2f}; "
        f"${report.totals.get('cost_usd', 0.0):.4f} in {report.totals.get('model_calls', 0)} model call(s)",
        {"stop_reason": report.stop_reason, "final_version_id": report.final_version_id},
    )
    return ChainResult(
        chain=chain,
        strategy=strategy,
        report=report,
        final_version=chain_final_version(store, chain),
        reused=False,
        new_rounds=new_rounds,
    )


__all__ = [
    "CHAINS_DIR",
    "H_PROMPT_IDS",
    "H_ROUND_ACCEPTANCE",
    "H_STAGE_VERSION",
    "KEEP_GOING_STRATEGIES",
    "LOOP_REPORT_FILE",
    "R_AUDIT_PROMPT_ID",
    "R_CARDS_PROMPT_ID",
    "R_PROMPT_IDS",
    "R_ROUND_ACCEPTANCE",
    "R_STAGE_VERSION",
    "R_WRITE_PROMPT_ID",
    "STRATEGIES",
    "STRATEGY_LABELS",
    "ChainConflict",
    "ChainResult",
    "ReviseArgumentError",
    "ReviseError",
    "RevisionOptions",
    "chain_dir",
    "chain_final_version",
    "chain_input_hash",
    "chain_stage",
    "chain_versions_folder",
    "explain_stop",
    "list_chains",
    "loop_report_path",
    "previous_rejections",
    "read_chain_version",
    "read_loop_report",
    "revision_protected_terms",
    "round_accepted",
    "run_revision_chain",
    "version_id_for",
]
