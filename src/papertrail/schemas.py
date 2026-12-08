"""Data contracts (SPEC §4): archive models, LLM-facing drafts, and the anti-fabrication rules.

Three layers live here.

1. **Archive models** (``Brief``, ``Source``, ``Evidence`` ... ``RunManifest``) are what gets written under
   ``runs/<run_id>/``. Ids, hashes, timestamps and costs are produced by code, never by a model.
2. **Draft models** (``EvidenceDraft``, ``IdeaDraft`` ...) are the small schemas a model is asked to fill.
   They carry no ids, hashes, timestamps or costs. Every field is required (``X | None`` where a value may
   be absent) and they avoid what OpenAI strict structured outputs reject: defaults, free-form dicts,
   tuples, and length/pattern/range keywords (range checks are validators, which the JSON schema does not
   show). The ``*_from_draft`` functions turn them into archive models.
3. **Contract rules.** A rule about one object is a validator on its model. A rule that needs other
   objects (the run's brief, its evidence) reads a :class:`ContractContext`, passed either as
   ``Model.model_validate(data, context=ctx)`` (nested models see it too) or through the explicit
   ``check_*`` functions for objects built in code (DECISIONS D-024). The ``observed_system_result`` rule
   is fail-closed: without a context whose brief has ``user_results`` such a claim is always rejected.

Conventions: unknown is ``None``. Optional text fields turn ``""``, whitespace and the placeholders
"N/A", "none", "null" into ``None``; required text fields reject them. Datetimes must be timezone-aware
and are stored in UTC. Business thresholds (word counts, number of ideas ...) are not contract rules;
the nodes check them.

Task files (``eval/tasks/**/*.yaml``) are a superset of ``Brief``: :func:`load_task` splits one into a
``Brief`` and its ``TaskMeta``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from types import MappingProxyType
from typing import Annotated, Any, Literal, Self, get_args

import yaml
from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_serializer,
    model_validator,
)

from papertrail import text as textutils

# =========================================================================== vocabularies
SectionName = Literal["abstract", "introduction", "related_work", "methodology", "experiments", "conclusion"]
BodySectionName = Literal["introduction", "related_work", "methodology", "experiments", "conclusion"]
SECTION_NAMES: tuple[str, ...] = get_args(SectionName)
BODY_SECTION_NAMES: tuple[str, ...] = get_args(BodySectionName)
SECTION_TITLES: dict[str, str] = {
    "abstract": "Abstract",
    "introduction": "Introduction",
    "related_work": "Related Work",
    "methodology": "Methodology",
    "experiments": "Experiments",
    "conclusion": "Conclusion",
}

EvidenceKind = Literal["finding", "method", "dataset", "limitation", "definition", "background"]
EvidenceLocation = Literal["abstract", "tldr", "fulltext"]
NoveltyStatus = Literal["no_close_match_found", "related_work_exists", "likely_already_done"]
IdeaOrigin = Literal["generated", "user_given", "user_refined"]
ClaimKind = Literal[
    "literature_fact",
    "proposal",
    "hypothesis",
    "planned_experiment",
    "observed_external_result",
    "observed_system_result",
]
SupportStatus = Literal["supported", "partial", "unsupported", "contradicted", "unverified", "not_applicable"]
SupportVerdict = Literal["supported", "partial", "unsupported", "contradicted"]
RevisionVerdict = Literal["pass", "fail"]
VersionStrategy = Literal["draft", "repair", "G", "H", "O", "R", "S3", "S4", "human_edit"]
Detector = Literal["gptzero", "style_lint", "llm_judge", "mock"]
ScoreSourceMode = Literal["api", "manual", "mock"]
Auditor = Literal["support", "revision"]
Role = Literal["writer", "agent", "judge", "base"]  # config.ALL_ROLES: the pipeline roles and the probe's
EventType = Literal["start", "progress", "end", "error", "interrupt"]
RevisionStrategy = Literal["O", "G", "H", "R"]
#: Why a revision chain stopped (SPEC §9; ``no_work_items``: the linter found nothing to revise, D-062).
StopReason = Literal["target_reached", "no_work_items", "no_accepted_changes", "plateau", "max_rounds"]
#: How one round of a revision chain ended (D-062).
RoundOutcome = Literal["accepted", "plateau", "no_accepted_changes", "no_work_items"]
ChainStatus = Literal["running", "done", "failed"]
RunMode = Literal["quick", "full"]
RunStatus = Literal["created", "running", "interrupted", "failed", "completed"]
StageState = Literal["running", "done", "failed"]
TaskSplit = Literal["dev", "heldout"]

#: Claim kinds that state something about prior work and therefore must cite evidence.
EVIDENCE_REQUIRED_KINDS: frozenset[str] = frozenset({"literature_fact", "observed_external_result"})

# =========================================================================== ids and field types
SOURCE_KEY_RE = re.compile(r"S\d{2,3}")
EVIDENCE_ID_RE = re.compile(r"E(\d{2,3})-([1-9]\d*)")
IDEA_ID_RE = re.compile(r"I[1-9]\d*")
_SECTION_ALTERNATIVES = "|".join(SECTION_NAMES)
BLOCK_ID_RE = re.compile(rf"(?:{_SECTION_ALTERNATIVES})-p[1-9]\d*")
CLAIM_ID_RE = re.compile(rf"(?:{_SECTION_ALTERNATIVES})-c[1-9]\d*")
REVISION_TARGET_RE = re.compile(rf"{BLOCK_ID_RE.pattern}|section:(?:{_SECTION_ALTERNATIVES})")
RUN_ID_RE = re.compile(r"\d{8}-\d{6}-[a-z0-9]+(?:-[a-z0-9]+)*-[0-9a-f]{4}")
SAFE_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")  # one path component: no slashes, no ".."
SHA256_RE = re.compile(r"[0-9a-f]{64}")
GIT_COMMIT_RE = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")

_PLACEHOLDERS = frozenset({"n/a", "none", "null"})


def _required_text(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("must not be empty")
    if stripped.lower() in _PLACEHOLDERS:
        raise ValueError(f"{stripped!r} is a placeholder, not a value (an unknown value is null)")
    return stripped


def _optional_text(value: Any) -> Any:
    if isinstance(value, str):
        stripped = value.strip()
        return None if not stripped or stripped.lower() in _PLACEHOLDERS else stripped
    return value


def _matches(regex: re.Pattern[str], what: str) -> AfterValidator:
    def check(value: str) -> str:
        if not regex.fullmatch(value):
            raise ValueError(f"{value!r} is not a valid {what}")
        return value

    return AfterValidator(check)


def _to_utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


Text = Annotated[str, AfterValidator(_required_text)]
OptionalText = Annotated[str | None, BeforeValidator(_optional_text)]
SourceKey = Annotated[str, _matches(SOURCE_KEY_RE, "source key (S01, S02, ...)")]
EvidenceId = Annotated[str, _matches(EVIDENCE_ID_RE, "evidence id (E03-2 = 2nd item of source S03)")]
IdeaId = Annotated[str, _matches(IDEA_ID_RE, "idea id (I1, I2, ...)")]
BlockId = Annotated[str, _matches(BLOCK_ID_RE, "block id (<section>-p<n>, e.g. introduction-p2)")]
ClaimId = Annotated[str, _matches(CLAIM_ID_RE, "claim id (<section>-c<n>, e.g. related_work-c3)")]
RevisionTarget = Annotated[str, _matches(REVISION_TARGET_RE, "revision target (block id or section:<name>)")]
RunId = Annotated[str, _matches(RUN_ID_RE, "run id (YYYYMMDD-HHMMSS-<slug>-<4 hex>)")]
SafeId = Annotated[str, _matches(SAFE_ID_RE, "id (letters, digits, '_', '.', '-'; no slashes)")]
Sha256 = Annotated[str, _matches(SHA256_RE, "SHA-256 hex digest")]
GitCommit = Annotated[str, _matches(GIT_COMMIT_RE, "git commit hash")]
UtcDatetime = Annotated[AwareDatetime, AfterValidator(_to_utc)]
Year = Annotated[int, Field(ge=1000, le=2999)]
NonNegativeInt = Annotated[int, Field(ge=0)]
NonNegativeFloat = Annotated[float, Field(ge=0)]
Score1to5 = Annotated[int, Field(ge=1, le=5)]


def utc_now() -> datetime:
    """Current time, timezone-aware, in UTC. Use this instead of ``datetime.now()``."""
    return datetime.now(UTC)


def make_source_key(n: int) -> str:
    """Key of the n-th selected source: 1 -> "S01", 12 -> "S12", 100 -> "S100"."""
    if not 1 <= n <= 999:
        raise ValueError(f"source number must be between 1 and 999, got {n}")
    return f"S{n:02d}"


def make_evidence_id(source_key: str, n: int) -> str:
    """Id of the n-th evidence item of a source: ("S03", 2) -> "E03-2"."""
    if not SOURCE_KEY_RE.fullmatch(source_key) or n < 1:
        raise ValueError(f"cannot make an evidence id from {source_key!r} and {n}")
    return f"E{source_key[1:]}-{n}"


def make_idea_id(n: int) -> str:
    if n < 1:
        raise ValueError(f"idea number must be at least 1, got {n}")
    return f"I{n}"


def make_block_id(section: str, n: int) -> str:
    """Id of the n-th paragraph of a section: ("introduction", 2) -> "introduction-p2"."""
    if section not in SECTION_NAMES or n < 1:
        raise ValueError(f"cannot make a block id from {section!r} and {n}")
    return f"{section}-p{n}"


def make_claim_id(section: str, n: int) -> str:
    """Id of the n-th planned claim of a section: ("related_work", 3) -> "related_work-c3"."""
    if section not in SECTION_NAMES or n < 1:
        raise ValueError(f"cannot make a claim id from {section!r} and {n}")
    return f"{section}-c{n}"


# =========================================================================== contract context
@dataclass(frozen=True)
class ContractContext:
    """What the cross-object rules need to know about the run.

    Build it with :func:`contract_context` and pass it as ``context=`` to ``model_validate`` /
    ``model_validate_json`` (or to ``RunStore.read_json``). A rule whose input is missing is skipped,
    except the ``observed_system_result`` rule, which fails closed.
    """

    brief: Brief | None = None
    evidence: Mapping[str, Evidence] | None = None  # by evidence id
    for_report: bool = False  # data on its way into a report or chart: mock scores are refused


def contract_context(
    *,
    brief: Brief | None = None,
    evidence: Iterable[Evidence] | Mapping[str, Evidence] | None = None,
    for_report: bool = False,
) -> ContractContext:
    """Build a :class:`ContractContext`; ``evidence`` may be a list or a mapping (re-keyed by id)."""
    index: Mapping[str, Evidence] | None = None
    if evidence is not None:
        items = evidence.values() if isinstance(evidence, Mapping) else evidence
        built: dict[str, Evidence] = {}
        for item in items:
            if item.id in built:
                raise ValueError(f"evidence id {item.id} appears twice")
            built[item.id] = item
        index = MappingProxyType(built)
    return ContractContext(brief=brief, evidence=index, for_report=for_report)


_NO_CONTEXT = ContractContext()


def _context(info: ValidationInfo) -> ContractContext:
    ctx = info.context
    if ctx is None:
        return _NO_CONTEXT
    if isinstance(ctx, ContractContext):
        return ctx
    raise TypeError(
        f"validation context must be a papertrail.schemas.ContractContext, not {type(ctx).__name__}"
    )


def _raise_problems(problems: Sequence[str]) -> None:
    if problems:
        raise ValueError("; ".join(problems))


class ContractViolation(ValueError):
    """Raised by the explicit ``check_*`` functions; ``problems`` lists every violation found."""

    def __init__(self, problems: Sequence[str]) -> None:
        self.problems = list(problems)
        super().__init__("contract violated:\n- " + "\n- ".join(self.problems))


# =========================================================================== base classes
class ArchiveModel(BaseModel):
    """Base of everything stored in a run archive: unknown fields are errors, assignments re-validated."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class FrozenArchiveModel(ArchiveModel):
    """Parts of a draft version. Frozen because a version never changes once made (SPEC §4 rule 4)."""

    model_config = ConfigDict(frozen=True)


class DraftModel(BaseModel):
    """Base of the LLM-facing output schemas (see the module docstring)."""

    model_config = ConfigDict(extra="forbid")


# =========================================================================== archive models
class Brief(ArchiveModel):
    """What the user asks for (SPEC §1). ``user_results`` holds results the user really obtained."""

    task_id: OptionalText = None
    area: Text
    given_idea: OptionalText = None
    target_venue: OptionalText = None
    year_from: Year | None = 2018
    constraints: list[Text] = Field(default_factory=list)
    user_results: OptionalText = None
    notes: OptionalText = None


class Source(ArchiveModel):
    """One selected paper. ``key`` (S01, S02 ...) is assigned by code in selection order."""

    key: SourceKey
    source_db: Literal["semantic_scholar", "arxiv", "upload"]
    external_id: Text
    doi: OptionalText = None
    arxiv_id: OptionalText = None
    title: Text
    authors: list[Text] = Field(default_factory=list)
    year: Year | None = None
    venue: OptionalText = None
    url: Text
    pdf_url: OptionalText = None
    abstract: OptionalText = None
    tldr: OptionalText = None
    citation_count: NonNegativeInt | None = None
    read_level: Literal["metadata", "abstract", "fulltext"]
    access_mode: Literal["live", "cache", "upload"]
    retrieved_at: UtcDatetime
    selected_reason: OptionalText = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.read_level == "abstract" and self.abstract is None:
            raise ValueError("read_level is 'abstract' but the source has no abstract")
        if (self.source_db == "upload") != (self.access_mode == "upload"):
            raise ValueError("source_db 'upload' and access_mode 'upload' go together")
        return self


class Evidence(ArchiveModel):
    """One checkable statement from a source; ``quote`` must occur verbatim in the text we hold.

    ``verbatim_ok`` is decided by code (:func:`evidence_from_draft`), never by a model. Evidence with
    ``verbatim_ok=False`` may be kept for the failure log but must never be cited.
    """

    id: EvidenceId
    source_key: SourceKey
    kind: EvidenceKind
    quote: Text
    paraphrase: Text
    location: EvidenceLocation
    verbatim_ok: bool

    @model_validator(mode="after")
    def _id_matches_source(self) -> Self:
        if self.id.split("-")[0][1:] != self.source_key[1:]:
            raise ValueError(f"evidence id {self.id} does not belong to source {self.source_key}")
        return self


class NoveltyCheck(ArchiveModel):
    """Result of the novelty check of one idea. ``score`` (1-5, judge) drives ``pick_idea --auto``."""

    queries: list[Text]
    closest_prior: list[SourceKey]
    status: NoveltyStatus
    rationale: Text
    score: Score1to5 | None = None


class Idea(ArchiveModel):
    """A candidate research idea. Its gap must cite verified evidence."""

    id: IdeaId
    title: Text
    one_line: Text
    gap: Text
    gap_evidence_ids: list[EvidenceId]
    method_sketch: Text
    planned_evaluation: Text
    risks: list[Text]
    novelty: NoveltyCheck | None = None
    origin: IdeaOrigin

    @model_validator(mode="after")
    def _contract(self, info: ValidationInfo) -> Self:
        _raise_problems(idea_problems(self, _context(info)))
        return self


ChoiceMethod = Literal["auto_rule", "choice_option", "terminal", "interrupt"]


class IdeaChoice(ArchiveModel):
    """``idea.json``: the idea picked for the paper (``pick_idea``, D-051), how and why.

    ``chosen_by`` is ``auto`` for the ``--auto`` rule and ``user`` for a person's choice; ``method`` says
    through which channel (the ``--choice`` option, the terminal prompt, or a LangGraph ``interrupt``
    resume value). ``novelty_claim_forbidden`` is true when the novelty check judged the idea
    ``likely_already_done``: a person may still pick it, but the paper must not claim novelty, and the
    reason is in ``warnings``. ``candidates_sha256`` is the SHA-256 of the ``ideas.json`` the choice was
    made from.
    """

    idea: Idea
    chosen_by: Literal["auto", "user"]
    method: ChoiceMethod
    reason: Text
    novelty_claim_forbidden: bool
    warnings: list[Text] = Field(default_factory=list)
    candidates_sha256: Sha256
    chosen_at: UtcDatetime

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        novelty = self.idea.novelty
        if novelty is None:
            raise ValueError("an idea is picked only after its novelty check (idea.novelty is missing)")
        if (self.chosen_by == "auto") != (self.method == "auto_rule"):
            raise ValueError("chosen_by 'auto' and method 'auto_rule' go together")
        if novelty.status == "likely_already_done":
            if self.chosen_by == "auto":
                raise ValueError("the --auto rule never picks an idea judged likely_already_done")
            if not self.novelty_claim_forbidden or not self.warnings:
                raise ValueError(
                    "an idea judged likely_already_done is recorded with novelty_claim_forbidden=true and a "
                    "warning that the paper must not claim novelty"
                )
        elif self.novelty_claim_forbidden:
            raise ValueError("novelty_claim_forbidden is only set for an idea judged likely_already_done")
        return self


class Claim(ArchiveModel):
    """One planned statement of the paper. See the module docstring for the contract rules."""

    id: ClaimId
    section: SectionName
    text: Text
    kind: ClaimKind
    evidence_ids: list[EvidenceId] = Field(default_factory=list)
    support_status: SupportStatus

    @model_validator(mode="after")
    def _contract(self, info: ValidationInfo) -> Self:
        if not self.id.startswith(f"{self.section}-c"):
            raise ValueError(f"claim id {self.id} does not belong to section {self.section}")
        _raise_problems(claim_problems(self, _context(info)))
        return self


class SectionPlan(ArchiveModel):
    """Goal, claims and word budget (min, max) of one section."""

    goal: Text
    claims: list[Claim]
    word_budget: tuple[int, int]

    @field_validator("word_budget")
    @classmethod
    def _budget_is_a_range(cls, value: tuple[int, int]) -> tuple[int, int]:
        low, high = value
        if not 0 < low <= high:
            raise ValueError(f"word_budget must be (min, max) with 0 < min <= max, got {value}")
        return value


class PaperPlan(ArchiveModel):
    """The outline: shared terminology, protected terms and the plan of every section."""

    title: Text
    terminology: dict[Text, Text]
    protected_terms: list[Text]
    sections: dict[SectionName, SectionPlan]

    @model_validator(mode="after")
    def _claims_are_consistent(self) -> Self:
        seen: set[str] = set()
        for name, plan in self.sections.items():
            for claim in plan.claims:
                if claim.section != name:
                    raise ValueError(f"claim {claim.id} says section {claim.section} but sits under {name}")
                if claim.id in seen:
                    raise ValueError(f"claim id {claim.id} is used twice")
                seen.add(claim.id)
        return self

    def all_claims(self) -> list[Claim]:
        return [claim for plan in self.sections.values() for claim in plan.claims]


class Block(FrozenArchiveModel):
    """One paragraph of a draft, e.g. ``introduction-p2``."""

    id: BlockId
    text: Text

    @field_validator("text")
    @classmethod
    def _one_paragraph(cls, value: str) -> str:
        if re.search(r"\n\s*\n", value):
            raise ValueError("a block is one paragraph and must not contain a blank line")
        if any(line.lstrip().startswith("#") for line in value.splitlines()):
            raise ValueError("a block must not contain Markdown heading lines")
        return value


class Section(FrozenArchiveModel):
    """One section of a draft as a list of paragraph blocks."""

    name: SectionName
    blocks: list[Block]

    @model_validator(mode="after")
    def _block_ids(self) -> Self:
        ids = [block.id for block in self.blocks]
        if len(set(ids)) != len(ids):
            raise ValueError(f"duplicate block ids in section {self.name}: {ids}")
        foreign = [block_id for block_id in ids if not block_id.startswith(f"{self.name}-p")]
        if foreign:
            raise ValueError(f"block ids {foreign} do not belong to section {self.name}")
        return self

    @property
    def text(self) -> str:
        return "\n\n".join(block.text for block in self.blocks)


class BlockDecision(FrozenArchiveModel):
    """Whether one revision work item (a block, or a whole section) was accepted, and why."""

    target: RevisionTarget
    accepted: bool
    reasons: list[Text] = Field(default_factory=list)
    guard: dict[str, Any] | None = None
    style_before: NonNegativeFloat
    style_after: NonNegativeFloat | None = None


def sections_markdown(sections: Iterable[Section]) -> str:
    """Canonical Markdown of a draft: ``## Title`` per section, paragraphs separated by blank lines."""
    parts: list[str] = []
    for section in sections:
        parts.append(f"## {SECTION_TITLES[section.name]}")
        parts.extend(block.text for block in section.blocks)
    return "\n\n".join(parts) + "\n" if parts else ""


def sections_sha256(sections: Iterable[Section]) -> str:
    """Hash that ties a version to its exact text (whitespace-insensitive, see text.text_sha256)."""
    return textutils.text_sha256(sections_markdown(sections))


class DraftVersion(FrozenArchiveModel):
    """An immutable version of the whole draft. Build it with :func:`new_draft_version`.

    ``text_sha256`` must equal :func:`sections_sha256` of ``sections``; this is checked on every load.
    Rejected versions are archived too, with ``accepted=False``.
    """

    version_id: SafeId
    parent_id: SafeId | None
    round: NonNegativeInt
    strategy: VersionStrategy
    sections: list[Section]
    text_sha256: Sha256
    accepted: bool
    block_decisions: list[BlockDecision] = Field(default_factory=list)
    created_at: UtcDatetime

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        names = [section.name for section in self.sections]
        if len(set(names)) != len(names):
            raise ValueError(f"a section appears twice: {names}")
        if self.parent_id == self.version_id:
            raise ValueError("a version cannot be its own parent")
        if self.text_sha256 != sections_sha256(self.sections):
            raise ValueError(
                "text_sha256 does not match the text of the sections (build versions with new_draft_version)"
            )
        return self

    @property
    def markdown(self) -> str:
        return sections_markdown(self.sections)

    def section(self, name: str) -> Section | None:
        return next((section for section in self.sections if section.name == name), None)


class ScoreRecord(ArchiveModel):
    """One score of one text unit. ``text_sha256`` ties the score to the exact text that was scored."""

    unit_id: Text  # "<run_id>/<version_id>/<scope>", scope = "full" or a section name
    detector: Detector
    text_sha256: Sha256
    words: NonNegativeInt
    values: dict[str, Any]
    source_mode: ScoreSourceMode
    raw_path: OptionalText = None
    screenshot_path: OptionalText = None
    detector_version: OptionalText = None
    scanned_at: UtcDatetime

    @model_validator(mode="after")
    def _mock_rules(self, info: ValidationInfo) -> Self:
        if (self.detector == "mock") != (self.source_mode == "mock"):
            raise ValueError("detector 'mock' and source_mode 'mock' go together")
        _raise_problems(score_problems(self, _context(info)))
        return self


class AuditRecord(ArchiveModel):
    """Verdict of the support audit (one cited sentence) or the revision audit (one edit).

    ``reason`` is the support auditor's one-sentence justification; ``checks`` holds the revision
    auditor's named yes/no checks (a revision passes only if all of them are true).
    """

    auditor: Auditor
    target: Text
    verdict: Text
    issues: list[Text] = Field(default_factory=list)
    reason: OptionalText = None
    checks: dict[Text, bool] = Field(default_factory=dict)
    model: Text
    prompt_id: Text

    @model_validator(mode="after")
    def _verdict_fits_the_auditor(self) -> Self:
        allowed = get_args(SupportVerdict) if self.auditor == "support" else get_args(RevisionVerdict)
        if self.verdict not in allowed:
            raise ValueError(f"verdict {self.verdict!r} is not one of {allowed} for the {self.auditor} audit")
        if self.auditor == "revision" and self.checks:
            expected = "pass" if all(self.checks.values()) else "fail"
            if self.verdict != expected:
                raise ValueError(f"verdict {self.verdict!r} contradicts the checks {self.checks}")
        return self


# --------------------------------------------------------------------------- revision chains (step 09)
class SectionStyle(ArchiveModel):
    """Style-lint score of one section: weighted issues and words (density = 1000 x weighted / words)."""

    words: NonNegativeInt
    weighted_total: NonNegativeFloat
    density: NonNegativeFloat


class StyleScore(ArchiveModel):
    """Style-lint score of one draft version (SPEC §9): every section linted on its own, combined as
    D = 1000 x total weight / total words (``density``, not rounded; ``lint --file`` prints it to 2
    decimals). ``text_sha256`` ties the score to the version's exact text."""

    version_id: SafeId
    text_sha256: Sha256
    words: NonNegativeInt
    weighted_total: NonNegativeFloat
    density: NonNegativeFloat
    by_category: dict[Text, float]
    by_section: dict[SectionName, SectionStyle]


class RevisionRound(ArchiveModel):
    """One round of a revision chain as recorded in ``loop_report.json`` (SPEC §9; D-061, D-062).

    ``parent_id`` is the accepted version the round started from; ``version_id`` the version it wrote (None
    when no candidate was accepted or there was nothing to revise), archived with ``version_accepted``.
    ``decisions`` holds one ``BlockDecision`` per work item; ``rejection_reasons`` counts the reason codes of
    the rejected candidates (a candidate with two reasons counts under both)."""

    round: Annotated[int, Field(ge=1)]
    parent_id: SafeId
    outcome: RoundOutcome
    score_before: StyleScore
    score_after: StyleScore | None = None
    relative_drop: float | None = None  # 1 - D_after / D_before
    work_items: list[dict[str, Any]] = Field(default_factory=list)
    candidates: NonNegativeInt
    accepted: NonNegativeInt
    rejected: NonNegativeInt
    rejection_reasons: dict[Text, int] = Field(default_factory=dict)
    decisions: list[BlockDecision] = Field(default_factory=list)
    version_id: SafeId | None = None
    version_accepted: bool | None = None
    audit_file: OptionalText = None
    rejected_files: list[Text] = Field(default_factory=list)
    cost_usd: NonNegativeFloat
    model_calls: NonNegativeInt
    cache_hits: NonNegativeInt
    elapsed_s: NonNegativeFloat
    # Strategy R only (step 09C, part G); None, and left out of the stored record, for O, G and H. For R,
    # ``candidates`` / ``accepted`` / ``rejected`` count paragraphs (work items); these count the candidate
    # paragraphs written for them (3 each) and how many passed every deterministic check.
    candidates_generated: NonNegativeInt | None = None
    candidates_passed_checks: NonNegativeInt | None = None
    #: Share of the version's sentences that equal no sentence of v0 (whitespace aside). Reported only; no
    #: decision depends on it.
    rewrite_ratio: Annotated[float, Field(ge=0, le=1)] | None = None

    @model_serializer(mode="wrap")
    def _omit_unused_r_fields(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data = handler(self)
        for name in ("candidates_generated", "candidates_passed_checks", "rewrite_ratio"):
            if data.get(name) is None:
                data.pop(name, None)  # the records of O, G and H chains stay exactly as before step 09C
        return data

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.accepted + self.rejected != self.candidates:
            raise ValueError("accepted + rejected must equal the number of candidates")
        if (self.version_id is None) != (self.version_accepted is None):
            raise ValueError("version_id and version_accepted are set together")
        wrote = self.outcome in ("accepted", "plateau")
        if wrote != (self.version_id is not None) or wrote != (self.score_after is not None):
            raise ValueError(
                f"a round with outcome {self.outcome!r} writes a version and scores it if and only if "
                "it accepted or reached a plateau"
            )
        if self.version_accepted is not None and self.version_accepted != (self.outcome == "accepted"):
            raise ValueError("version_accepted must be true exactly when the outcome is 'accepted'")
        return self


class LoopReport(ArchiveModel):
    """``runs/<run_id>/chains/<chain>/loop_report.json``: one revision chain from v0 (SPEC §9; D-061).

    ``rounds`` lists the rounds in order; ``stop_reason`` is set once the chain finished (``status`` done);
    ``final_version_id`` is the last accepted version, or ``start_version_id`` ("v0") when no round was
    accepted. ``max_rounds`` is the round limit of the latest invocation; ``input_hash`` fingerprints what the
    chain depends on except that limit (asking for more rounds later extends the same chain).

    Step 09C: ``keep_going`` marks an experiment chain (``revise --keep-going``, strategies O, G and R) that
    does not stop at a plateau: a round that missed the gain rule is followed by a round that starts from its
    version, and the chain may end at the round limit on such a round; ``final_version_id`` is still the last
    version that met the rule. It is stored only when true. A strategy-R chain may stop with ``plateau`` after
    an accepted round: its version did not raise D, so it is kept, but the gain was below ``min_gain``."""

    run_id: RunId
    chain: SafeId
    strategy: RevisionStrategy
    stage: Text
    stage_version: Annotated[int, Field(ge=1)]
    input_hash: Sha256
    status: ChainStatus
    error: OptionalText = None
    max_rounds: Annotated[int, Field(ge=1)]
    min_gain: Annotated[float, Field(ge=0, lt=1)]
    target_density: NonNegativeFloat | None = None
    settings: dict[Text, Any] = Field(default_factory=dict)
    start_version_id: SafeId
    start: StyleScore
    rounds: list[RevisionRound] = Field(default_factory=list)
    stop_reason: StopReason | None = None
    final_version_id: SafeId
    final: StyleScore
    totals: dict[Text, Any] = Field(default_factory=dict)
    updated_at: UtcDatetime
    keep_going: bool = False

    @model_serializer(mode="wrap")
    def _omit_keep_going_when_off(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data = handler(self)
        if not data.get("keep_going"):
            data.pop("keep_going", None)  # a chain run without the switch is stored exactly as before
        return data

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.status == "done") != (self.stop_reason is not None):
            raise ValueError("a finished chain (status done) records its stop_reason, and only then")
        numbers = [item.round for item in self.rounds]
        if numbers != list(range(1, len(numbers) + 1)):
            raise ValueError(f"rounds must be numbered 1, 2, ... in order, got {numbers}")
        accepted = [item.version_id for item in self.rounds if item.outcome == "accepted"]
        expected = accepted[-1] if accepted else self.start_version_id
        if self.final_version_id != expected:
            raise ValueError(
                f"final_version_id {self.final_version_id!r} must be the last accepted version ({expected!r})"
            )
        if self.final.version_id != self.final_version_id:
            raise ValueError("final must be the score of final_version_id")
        may_continue = ("accepted", "plateau") if self.keep_going else ("accepted",)
        for item in self.rounds[:-1]:
            if item.outcome not in may_continue:
                raise ValueError(f"round {item.round} ended with {item.outcome!r}, yet a later round follows")
        last = self.rounds[-1].outcome if self.rounds else None
        stop = self.stop_reason
        if self.keep_going and stop == "plateau":
            raise ValueError("a keep_going chain does not stop at a plateau")
        low_gain_stop = self.strategy == "R" and stop == "plateau" and last == "accepted"
        if stop in ("plateau", "no_accepted_changes", "no_work_items") and last != stop and not low_gain_stop:
            raise ValueError(f"stop_reason {stop!r} must be the outcome of the last round ({last!r})")
        if stop == "max_rounds" and (len(self.rounds) != self.max_rounds or last not in may_continue):
            raise ValueError("stop_reason 'max_rounds' needs max_rounds rounds, the last one accepted")
        if stop == "target_reached" and last not in (None, "accepted"):
            raise ValueError("stop_reason 'target_reached' follows an accepted round or no round at all")
        return self


class CallRecord(ArchiveModel):
    """One model call in the cost ledger. Token counts the provider did not report are None.

    ``prompt_id`` is ``<id>@<version>`` (e.g. ``evidence_extract@v1``). ``cache_key`` is the SHA-256 of the
    request (model, parameters, prompt id, version and text hash, variables, schema, nonce) and names its
    disk-cache entry; the prompt text itself is never stored in the ledger (D-030).
    """

    ts: UtcDatetime
    run_id: RunId | None = None  # None for calls outside a run (e.g. doctor --probe-llm)
    node: Text
    role: Role
    model: Text
    prompt_id: Text
    cache_key: Sha256 | None = None
    input_tokens: NonNegativeInt | None
    cached_input_tokens: NonNegativeInt | None
    output_tokens: NonNegativeInt | None
    reasoning_tokens: NonNegativeInt | None = None
    cost_usd: NonNegativeFloat
    latency_s: NonNegativeFloat
    cache_hit: bool
    status: Text
    error: OptionalText = None


class Event(ArchiveModel):
    """One line of ``events.jsonl``; ``message`` is one English sentence for people."""

    ts: UtcDatetime
    run_id: RunId
    node: Text
    type: EventType
    message: Text
    data: dict[str, Any] = Field(default_factory=dict)


class StageRecord(ArchiveModel):
    """Status of one pipeline stage in ``manifest.stage_status``.

    ``input_hash`` fingerprints everything the stage depended on; ``outputs`` maps each file the stage
    wrote (path relative to the run folder) to the SHA-256 of its bytes. A stage is reusable when it is
    ``done``, the input hash is the same and every output is still there unchanged.
    """

    status: StageState
    input_hash: Sha256 | None = None
    outputs: dict[Text, Sha256] = Field(default_factory=dict)
    started_at: UtcDatetime | None = None
    finished_at: UtcDatetime | None = None
    error: OptionalText = None

    @model_validator(mode="after")
    def _done_is_complete(self) -> Self:
        if self.status == "done" and (
            self.input_hash is None or not self.outputs or self.finished_at is None
        ):
            raise ValueError("a finished stage records its input hash, its output files and when it finished")
        return self


class RunManifest(ArchiveModel):
    """``manifest.json``: what was run, with which code, packages and settings, and how far it got.

    ``config_snapshot`` holds non-secret settings only (budgets, prices); key values never appear here.
    """

    run_id: RunId
    created_at: UtcDatetime
    brief: Brief
    mode: RunMode
    # "baseline": a B0 run of `papertrail baseline` (step 13); a manifest without kind is a pipeline run
    kind: Literal["pipeline", "baseline"] = "pipeline"
    git_commit: GitCommit | None = None
    package_versions: dict[str, str | None] = Field(default_factory=dict)
    config_snapshot: dict[str, Any] = Field(default_factory=dict)
    models: dict[Role, Text] = Field(default_factory=dict)
    status: RunStatus = "created"
    stage_status: dict[Text, StageRecord] = Field(default_factory=dict)
    cost_usd: NonNegativeFloat = 0.0
    duration_s: NonNegativeFloat | None = None


# =========================================================================== cross-object rules
def _evidence_reference_problems(ids: Iterable[str], ctx: ContractContext) -> list[str]:
    if ctx.evidence is None:
        return []
    problems: list[str] = []
    for evidence_id in ids:
        item = ctx.evidence.get(evidence_id)
        if item is None:
            problems.append(f"cites evidence {evidence_id}, which does not exist in this run")
        elif not item.verbatim_ok:
            problems.append(
                f"cites evidence {evidence_id}, whose quote failed the verbatim check (verbatim_ok=false); "
                "unverified evidence must not be cited"
            )
    return problems


def claim_problems(claim: Claim, ctx: ContractContext) -> list[str]:
    """Every contract problem of one claim (empty list = fine)."""
    problems: list[str] = []
    if claim.kind in EVIDENCE_REQUIRED_KINDS and not claim.evidence_ids:
        problems.append(f"a {claim.kind} claim must cite at least one evidence id")
    if claim.kind == "observed_system_result" and (ctx.brief is None or ctx.brief.user_results is None):
        problems.append(
            "an observed_system_result claim is only allowed when the brief supplies user_results; "
            "without them a result of our own method would be fabricated"
        )
    problems.extend(_evidence_reference_problems(claim.evidence_ids, ctx))
    return problems


def idea_problems(idea: Idea, ctx: ContractContext) -> list[str]:
    """Every contract problem of one idea (empty list = fine)."""
    problems: list[str] = []
    if not idea.gap_evidence_ids:
        problems.append("the gap of an idea must cite at least one evidence id")
    problems.extend(_evidence_reference_problems(idea.gap_evidence_ids, ctx))
    return problems


def score_problems(record: ScoreRecord, ctx: ContractContext) -> list[str]:
    if ctx.for_report and record.detector == "mock":
        return [
            f"score {record.unit_id} comes from the mock detector; mock scores never reach a report or chart"
        ]
    return []


def check_claims(
    claims: Iterable[Claim],
    *,
    brief: Brief,
    evidence: Iterable[Evidence] | Mapping[str, Evidence],
) -> None:
    """Raise :class:`ContractViolation` listing every claim that breaks a cross-object rule."""
    ctx = contract_context(brief=brief, evidence=evidence)
    problems = [f"claim {claim.id}: {problem}" for claim in claims for problem in claim_problems(claim, ctx)]
    if problems:
        raise ContractViolation(problems)


def check_plan(
    plan: PaperPlan, *, brief: Brief, evidence: Iterable[Evidence] | Mapping[str, Evidence]
) -> None:
    """:func:`check_claims` for every claim of a plan."""
    check_claims(plan.all_claims(), brief=brief, evidence=evidence)


def check_ideas(ideas: Iterable[Idea], *, evidence: Iterable[Evidence] | Mapping[str, Evidence]) -> None:
    """Raise :class:`ContractViolation` listing every idea whose gap cites missing or unverified evidence."""
    ctx = contract_context(evidence=evidence)
    problems = [f"idea {idea.id}: {problem}" for idea in ideas for problem in idea_problems(idea, ctx)]
    if problems:
        raise ContractViolation(problems)


def reportable_scores(records: Iterable[ScoreRecord]) -> list[ScoreRecord]:
    """Gate for every report and chart: returns the records, or raises if any comes from the mock detector."""
    ctx = ContractContext(for_report=True)
    records = list(records)
    problems = [problem for record in records for problem in score_problems(record, ctx)]
    if problems:
        raise ContractViolation(problems)
    return records


# =========================================================================== task files
_TASK_ONLY_KEYS = ("split", "category", "author", "written_on")  # task_id goes to both parts


class TaskFileError(ValueError):
    """A task file in eval/tasks is malformed or inconsistent."""


class TaskCategory(ArchiveModel):
    brief_type: Literal["area_only", "idea_given"]
    domain: Literal["bitcoin", "other"]


class TaskMeta(ArchiveModel):
    """The part of a task file that is not a brief: id, split and the categories used in evaluation."""

    task_id: Text
    split: TaskSplit
    category: TaskCategory
    author: OptionalText = None
    written_on: date | None = None


def load_task(path: str | Path) -> tuple[Brief, TaskMeta]:
    """Load ``eval/tasks/<split>/<task_id>.yaml`` and split it into the ``Brief`` and its ``TaskMeta``.

    Unknown keys are errors. The file name must equal ``task_id``; a file inside a ``dev``/``heldout``
    folder must declare that split; ``brief_type: idea_given`` goes with a non-empty ``given_idea``.
    """
    path = Path(path)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise TaskFileError(f"{path}: not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise TaskFileError(f"{path}: expected a mapping of task fields, got {type(data).__name__}")
    meta_data = {key: data[key] for key in ("task_id", *_TASK_ONLY_KEYS) if key in data}
    brief_data = {key: value for key, value in data.items() if key not in _TASK_ONLY_KEYS}
    try:
        meta = TaskMeta.model_validate(meta_data)
        brief = Brief.model_validate(brief_data)
    except ValidationError as exc:
        raise TaskFileError(f"{path}: {exc}") from exc
    problems: list[str] = []
    if path.stem != meta.task_id:
        problems.append(f"file name {path.name!r} does not match task_id {meta.task_id!r}")
    if path.parent.name in get_args(TaskSplit) and path.parent.name != meta.split:
        problems.append(f"file is in {path.parent.name}/ but declares split {meta.split!r}")
    if (meta.category.brief_type == "idea_given") != (brief.given_idea is not None):
        problems.append(
            f"brief_type {meta.category.brief_type!r} does not fit given_idea "
            f"({'set' if brief.given_idea else 'empty'})"
        )
    if problems:
        raise TaskFileError(f"{path}: " + "; ".join(problems))
    return brief, meta


def load_tasks(directory: str | Path) -> list[tuple[Brief, TaskMeta]]:
    """Every ``*.yaml`` task in one folder, sorted by file name."""
    return [load_task(path) for path in sorted(Path(directory).glob("*.yaml"))]


# =========================================================================== LLM-facing drafts
class SearchQueryDraft(DraftModel):
    query: Text = Field(description="2 to 6 plain keywords; no hyphens, quotes or boolean operators")
    source: Literal["s2", "arxiv"]


class ScoutQueriesDraft(DraftModel):
    """Output of prompt ``scout_queries``."""

    queries: list[SearchQueryDraft]


PaperKind = Literal["method", "survey", "evaluation", "dataset", "other"]


class PaperChoiceDraft(DraftModel):
    paper_id: Text = Field(description="an id exactly as it appeared in the candidates or tool results")
    reason: Text = Field(description="one sentence grounded in the paper's abstract")
    kind: PaperKind = Field(
        description=(
            "method: proposes or applies a method and reports its results; survey: reviews a body of "
            "work; evaluation: critically evaluates, benchmarks or compares existing approaches; "
            "dataset: introduces data; other: anything else"
        )
    )


class PaperSelectionDraft(DraftModel):
    """Output of prompt ``scout_rank``; also the arguments of the scout agent's ``select_papers`` tool.

    Code maps each ``paper_id`` to the candidate it came from; ids that were never shown are dropped there.
    """

    selections: list[PaperChoiceDraft]
    note: OptionalText = Field(description="what the user should know, e.g. that the venue was relaxed")


class EvidenceDraft(DraftModel):
    quote: Text = Field(description="copied character for character from the text; one clause or sentence")
    kind: EvidenceKind
    paraphrase: Text = Field(description="one plain sentence stating what the quote establishes")


class EvidenceExtractionDraft(DraftModel):
    """Output of prompt ``evidence_extract``; converted by :func:`evidence_from_draft`."""

    items: list[EvidenceDraft]


class IdeaDraft(DraftModel):
    title: Text
    one_line: Text = Field(description="the single claim or question, stated so that it could turn out false")
    gap: Text
    gap_evidence_ids: list[Text] = Field(description="evidence ids that show the gap, e.g. E03-2")
    method_sketch: Text
    planned_evaluation: Text
    risks: list[Text]


class IdeationDraft(DraftModel):
    """Output of prompts ``ideate`` and ``idea_refine``; converted by :func:`ideas_from_draft`."""

    ideas: list[IdeaDraft]
    note: OptionalText = Field(description="why fewer ideas were returned, if so")


class NoveltyQueriesDraft(DraftModel):
    """Output of prompt ``novelty_queries``."""

    queries: list[Text]


class NoveltyJudgeDraft(DraftModel):
    """Output of prompt ``novelty_judge``; converted by :func:`novelty_from_draft`."""

    status: NoveltyStatus
    closest_prior: list[Text] = Field(description="up to 3 source keys, closest first")
    rationale: Text
    score: int = Field(description="1 to 5: how defensible the idea is given this prior work")

    @field_validator("score")
    @classmethod
    def _score_range(cls, value: int) -> int:
        if not 1 <= value <= 5:
            raise ValueError(f"score must be between 1 and 5, got {value}")
        return value


class TermDraft(DraftModel):
    concept: Text = Field(description="what is being named, e.g. 'method', 'dataset' or 'metric'")
    name: Text = Field(description="the canonical name every section must use")


class ClaimDraft(DraftModel):
    text: Text = Field(description="one sentence")
    kind: ClaimKind
    evidence_ids: list[Text]


class SectionPlanDraft(DraftModel):
    goal: Text = Field(description="one sentence")
    claims: list[ClaimDraft]


#: Field of ``PlanSectionsDraft`` for each body section. Structured output writes an object's keys in the
#: order of the schema, and the gateway sends every schema with its keys sorted alphabetically, so the
#: prefixes make that order the order of the paper. ``sec`` rather than ``s``: source keys are S01, S02 ...
#: (D-097).
PLAN_SECTION_FIELDS: dict[str, str] = {
    "introduction": "sec1_introduction",
    "related_work": "sec2_related_work",
    "methodology": "sec3_methodology",
    "experiments": "sec4_experiments",
    "conclusion": "sec5_conclusion",
}


class PlanSectionsDraft(DraftModel):
    """The plan of every body section, one required field each (``PLAN_SECTION_FIELDS``).

    A list of sections that each name themselves let a reply repeat a section or leave one out, which only
    code could catch after the call was paid for (run 20261204-025414-dev-01-b542 split Related Work in two).
    With one required field per section the strict JSON schema rules both out (D-097)."""

    sec1_introduction: SectionPlanDraft
    sec2_related_work: SectionPlanDraft
    sec3_methodology: SectionPlanDraft
    sec4_experiments: SectionPlanDraft
    sec5_conclusion: SectionPlanDraft

    @classmethod
    def from_sections(cls, sections: Mapping[str, SectionPlanDraft]) -> PlanSectionsDraft:
        """Built from ``{section name: plan}`` (the names of ``BODY_SECTION_NAMES``)."""
        return cls(**{PLAN_SECTION_FIELDS[name]: plan for name, plan in sections.items()})

    def section(self, name: str) -> SectionPlanDraft:
        """The plan of body section ``name`` (e.g. ``"related_work"``)."""
        return getattr(self, PLAN_SECTION_FIELDS[name])

    def in_order(self) -> list[tuple[str, SectionPlanDraft]]:
        """``(section name, plan)`` for every body section, in the order of ``BODY_SECTION_NAMES``."""
        return [(name, self.section(name)) for name in BODY_SECTION_NAMES]


class PlanDraft(DraftModel):
    """Output of prompt ``plan``; converted by :func:`plan_from_draft`."""

    title: Text
    terminology: list[TermDraft]
    protected_terms: list[Text]
    sections: PlanSectionsDraft


class SupportVerdictDraft(DraftModel):
    item_id: Text
    verdict: SupportVerdict
    reason: Text = Field(description="one sentence pointing to the exact words that decide it")


class SupportAuditDraft(DraftModel):
    """Output of prompt ``support_audit``; converted by :func:`support_audit_records`."""

    items: list[SupportVerdictDraft]


RepairAction = Literal["rewrite", "delete"]


class RepairItemDraft(DraftModel):
    item_id: Text
    action: RepairAction
    text: OptionalText = Field(
        description="the sentence that replaces the problem sentence; null when the action is delete"
    )

    @model_validator(mode="after")
    def _text_fits_the_action(self) -> Self:
        if self.action == "rewrite" and self.text is None:
            raise ValueError("action 'rewrite' needs the rewritten sentence in text")
        if self.action == "delete" and self.text is not None:
            raise ValueError("action 'delete' takes text null")
        return self


class RepairDraft(DraftModel):
    """Output of prompt ``repair``: one rewrite or deletion per problem sentence (D-056). Code splices the
    rewrites into the section, so every other sentence stays exactly as it was."""

    items: list[RepairItemDraft]


class RevisionVerdictDraft(DraftModel):
    pair_id: Text
    meaning_preserved: bool
    citation_attachment_ok: bool
    fluency_ok: bool
    issues: list[Text]


class RevisionAuditDraft(DraftModel):
    """Output of prompt ``revision_audit``; converted by :func:`revision_audit_records`."""

    pairs: list[RevisionVerdictDraft]


#: The checks of the strategy-H revision audit, in the order the prompt asks them (D-068).
HUMANIZER_AUDIT_CHECKS = (
    "claims_preserved",
    "citation_attachment_ok",
    "no_uncited_new_facts",
    "no_off_topic_additions",
    "fluency_ok",
)


class HumanizerAuditDraft(DraftModel):
    """Output of prompt ``revision_audit_h``: the revision audit of one section rewritten by the strategy-H
    agent (step 09B). Additions are allowed, so the checks differ from :class:`RevisionVerdictDraft`;
    converted by :func:`humanizer_audit_record`. Every check is named for what ``true`` means: the trial
    chains on DEV-01 answered fields named ``new_facts_cited`` and ``new_content_relevant`` with false (and no
    issue) whenever nothing had been added (DEVLOG step 09B)."""

    claims_preserved: bool = Field(
        description="true when every claim of the original is still there and says the same thing"
    )
    citation_attachment_ok: bool = Field(
        description="true when every citation marker of the original sits on the statement it supported "
        "before"
    )
    no_uncited_new_facts: bool = Field(
        description="true when the revision adds no sentence that states a fact without a citation marker, "
        "also when it adds nothing"
    )
    no_off_topic_additions: bool = Field(
        description="true when everything the revision adds is about the point of its paragraph, also when "
        "it adds nothing"
    )
    fluency_ok: bool = Field(description="true when the revision reads as correct, plain academic English")
    issues: list[Text] = Field(
        description="one entry naming the problem behind each false answer; empty when every answer is true"
    )


# --------------------------------------------------------------------------- strategy R (step 09C)
CardStatus = Literal["prior_work", "background", "our_plan", "our_position", "limitation"]
CardCertainty = Literal["states", "suggests", "may", "planned"]


class ClaimCardDraft(DraftModel):
    """One sentence of a paragraph as a claim card (prompt ``reauthor_cards``)."""

    n: int = Field(description="the sentence number within the paragraph, starting at 1")
    claim: Text = Field(description="what the sentence states, as a terse note of at most 30 words")
    cite: str = Field(description="the citation markers of the sentence exactly as written; empty if none")
    numbers: list[Text] = Field(description="every number of the sentence with its unit, exactly as written")
    status: CardStatus
    certainty: CardCertainty


class ParagraphCardsDraft(DraftModel):
    paragraph_id: Text = Field(description="the id of the paragraph, exactly as given")
    cards: list[ClaimCardDraft]


class ReauthorCardsDraft(DraftModel):
    """Output of prompt ``reauthor_cards``: the claim cards of the paragraphs of one section."""

    paragraphs: list[ParagraphCardsDraft]


class ReauthorCandidatesDraft(DraftModel):
    """Output of prompt ``reauthor_write``: exactly three candidate paragraphs. Three required fields, not a
    list, so that the strict JSON schema itself rules out two or four candidates (the lesson of D-097)."""

    candidate_1: Text
    candidate_2: Text
    candidate_3: Text

    def texts(self) -> list[str]:
        return [self.candidate_1, self.candidate_2, self.candidate_3]


#: The checks of the strategy-R audit, in the order the prompt asks them. Every one is true when all is well.
REAUTHOR_AUDIT_CHECKS = (
    "claims_present",
    "certainty_preserved",
    "no_new_content",
    "citation_attachment_ok",
    "fluency_ok",
)


class ReauthorVerdictDraft(DraftModel):
    item_id: Text = Field(description="the id of the item, exactly as given")
    claims_present: bool
    certainty_preserved: bool
    no_new_content: bool
    citation_attachment_ok: bool
    fluency_ok: bool
    issues: list[Text]


class ReauthorAuditDraft(DraftModel):
    """Output of prompt ``reauthor_audit``: one verdict per rewritten paragraph of a section; converted by
    :func:`reauthor_audit_record`."""

    items: list[ReauthorVerdictDraft]


# =========================================================================== drafts -> archive
def evidence_from_draft(
    draft: EvidenceExtractionDraft,
    *,
    source_key: str,
    text: str,
    location: EvidenceLocation,
) -> list[Evidence]:
    """Number the extracted items (E<nn>-1, E<nn>-2 ... in the order given) and decide ``verbatim_ok``.

    ``text`` is exactly the text the model was shown. A quote passes only if it occurs in that text,
    ignoring whitespace differences (:func:`papertrail.text.is_verbatim_quote`). Failed items are
    returned too, with ``verbatim_ok=False``, so the caller can count and log them.
    """
    return [
        Evidence(
            id=make_evidence_id(source_key, number),
            source_key=source_key,
            kind=item.kind,
            quote=item.quote,
            paraphrase=item.paraphrase,
            location=location,
            verbatim_ok=textutils.is_verbatim_quote(item.quote, text),
        )
        for number, item in enumerate(draft.items, start=1)
    ]


def ideas_from_draft(
    draft: IdeationDraft,
    *,
    evidence: Iterable[Evidence] | Mapping[str, Evidence],
    refine: bool,
) -> list[Idea]:
    """Give the ideas ids I1, I2 ... and check that every gap cites existing, verified evidence.

    ``refine=True`` is the ``idea_refine`` case: the first idea is the user's own (``user_given``), the
    rest are variants of it (``user_refined``). Raises ``pydantic.ValidationError`` on a contract problem.
    """
    ctx = contract_context(evidence=evidence)
    ideas: list[Idea] = []
    for number, item in enumerate(draft.ideas, start=1):
        if refine:
            origin = "user_given" if number == 1 else "user_refined"
        else:
            origin = "generated"
        data = {**item.model_dump(), "id": make_idea_id(number), "origin": origin, "novelty": None}
        ideas.append(Idea.model_validate(data, context=ctx))
    return ideas


def novelty_from_draft(
    draft: NoveltyJudgeDraft,
    *,
    queries: Sequence[str],
    candidate_keys: Iterable[str],
) -> NoveltyCheck:
    """Archive the judge's verdict; ``closest_prior`` may only name sources the judge was shown."""
    shown = set(candidate_keys)
    unknown = [key for key in draft.closest_prior if key not in shown]
    if unknown:
        raise ValueError(f"closest_prior names sources the judge was not shown: {unknown}")
    return NoveltyCheck(
        queries=list(queries),
        closest_prior=list(draft.closest_prior),
        status=draft.status,
        rationale=draft.rationale,
        score=draft.score,
    )


def initial_support_status(kind: str) -> SupportStatus:
    """Support status of a freshly planned claim: statements about evidence start as ``unverified``."""
    if kind in EVIDENCE_REQUIRED_KINDS or kind == "observed_system_result":
        return "unverified"
    return "not_applicable"


def plan_from_draft(
    draft: PlanDraft,
    *,
    brief: Brief,
    evidence: Iterable[Evidence] | Mapping[str, Evidence],
    word_budgets: Mapping[str, tuple[int, int]],
) -> PaperPlan:
    """Give claims ids (``<section>-c<n>``) and initial statuses and validate every contract rule.

    Raises ``ValueError`` (``pydantic.ValidationError`` for rule violations, with the location of the
    offending claim) so the caller can re-ask the model with the message.
    """
    terminology: dict[str, str] = {}
    for term in draft.terminology:
        if term.concept in terminology:
            raise ValueError(f"terminology names {term.concept!r} twice")
        terminology[term.concept] = term.name
    sections: dict[str, Any] = {}
    for name, section in draft.sections.in_order():  # each body section exactly once (D-097)
        if name not in word_budgets:
            raise ValueError(f"no word budget configured for section {name!r}")
        claims = [
            {
                "id": make_claim_id(name, number),
                "section": name,
                "text": claim.text,
                "kind": claim.kind,
                "evidence_ids": list(claim.evidence_ids),
                "support_status": initial_support_status(claim.kind),
            }
            for number, claim in enumerate(section.claims, start=1)
        ]
        sections[name] = {
            "goal": section.goal,
            "claims": claims,
            "word_budget": word_budgets[name],
        }
    data = {
        "title": draft.title,
        "terminology": terminology,
        "protected_terms": list(draft.protected_terms),
        "sections": sections,
    }
    return PaperPlan.model_validate(data, context=contract_context(brief=brief, evidence=evidence))


def section_from_text(name: str, text: str) -> Section:
    """Split a model's section text into paragraph blocks ``<name>-p1``, ``<name>-p2`` ...

    Markdown heading lines are dropped (see :func:`papertrail.text.split_paragraphs`). Empty text is an
    error, never an empty section.
    """
    paragraphs = textutils.split_paragraphs(text)
    if not paragraphs:
        raise ValueError(f"section {name!r}: the text contains no paragraph")
    blocks = [
        Block(id=make_block_id(name, number), text=paragraph)
        for number, paragraph in enumerate(paragraphs, 1)
    ]
    return Section(name=name, blocks=blocks)


def new_draft_version(
    *,
    version_id: str,
    parent_id: str | None,
    round: int,
    strategy: VersionStrategy,
    sections: Sequence[Section],
    accepted: bool,
    block_decisions: Sequence[BlockDecision] = (),
    created_at: datetime | None = None,
) -> DraftVersion:
    """Make a version with its text hash and creation time filled in by code."""
    return DraftVersion(
        version_id=version_id,
        parent_id=parent_id,
        round=round,
        strategy=strategy,
        sections=list(sections),
        text_sha256=sections_sha256(sections),
        accepted=accepted,
        block_decisions=list(block_decisions),
        created_at=created_at or utc_now(),
    )


def _check_answered_ids(answered: Sequence[str], asked: Iterable[str], what: str) -> None:
    asked_set = set(asked)
    repeated = sorted({item for item in answered if answered.count(item) > 1})
    unknown = sorted(set(answered) - asked_set)
    missing = sorted(asked_set - set(answered))
    problems = []
    if repeated:
        problems.append(f"{what} answered more than once: {repeated}")
    if unknown:
        problems.append(f"answers for {what} that were not asked: {unknown}")
    if missing:
        problems.append(f"{what} without an answer: {missing}")
    if problems:
        raise ValueError("; ".join(problems))


def support_audit_records(
    draft: SupportAuditDraft,
    *,
    targets: Mapping[str, str],
    model: str,
    prompt_id: str,
) -> list[AuditRecord]:
    """One record per audited item, in the order asked. ``targets`` maps item ids to what they audit."""
    _check_answered_ids([item.item_id for item in draft.items], targets, "audit items")
    by_id = {item.item_id: item for item in draft.items}
    return [
        AuditRecord(
            auditor="support",
            target=target,
            verdict=by_id[item_id].verdict,
            reason=by_id[item_id].reason,
            model=model,
            prompt_id=prompt_id,
        )
        for item_id, target in targets.items()
    ]


def revision_audit_records(
    draft: RevisionAuditDraft,
    *,
    targets: Mapping[str, str],
    model: str,
    prompt_id: str,
) -> list[AuditRecord]:
    """One record per audited edit, in the order asked; the verdict is ``pass`` only if all checks hold."""
    _check_answered_ids([pair.pair_id for pair in draft.pairs], targets, "edit pairs")
    by_id = {pair.pair_id: pair for pair in draft.pairs}
    records: list[AuditRecord] = []
    for pair_id, target in targets.items():
        pair = by_id[pair_id]
        checks = {
            "meaning_preserved": pair.meaning_preserved,
            "citation_attachment_ok": pair.citation_attachment_ok,
            "fluency_ok": pair.fluency_ok,
        }
        records.append(
            AuditRecord(
                auditor="revision",
                target=target,
                verdict="pass" if all(checks.values()) else "fail",
                issues=list(pair.issues),
                checks=checks,
                model=model,
                prompt_id=prompt_id,
            )
        )
    return records


def reauthor_audit_record(
    verdict: ReauthorVerdictDraft, *, target: str, model: str, prompt_id: str
) -> AuditRecord:
    """The ``AuditRecord`` of one audited strategy-R candidate; the verdict is ``pass`` only if all five
    checks hold (:data:`REAUTHOR_AUDIT_CHECKS`)."""
    checks = {name: bool(getattr(verdict, name)) for name in REAUTHOR_AUDIT_CHECKS}
    return AuditRecord(
        auditor="revision",
        target=target,
        verdict="pass" if all(checks.values()) else "fail",
        issues=list(verdict.issues),
        checks=checks,
        model=model,
        prompt_id=prompt_id,
    )


def humanizer_audit_record(
    draft: HumanizerAuditDraft, *, target: str, model: str, prompt_id: str
) -> AuditRecord:
    """The ``AuditRecord`` of one strategy-H revision audit; the verdict is ``pass`` only if all five checks
    hold (:data:`HUMANIZER_AUDIT_CHECKS`)."""
    checks = {name: bool(getattr(draft, name)) for name in HUMANIZER_AUDIT_CHECKS}
    return AuditRecord(
        auditor="revision",
        target=target,
        verdict="pass" if all(checks.values()) else "fail",
        issues=list(draft.issues),
        checks=checks,
        model=model,
        prompt_id=prompt_id,
    )
