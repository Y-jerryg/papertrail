"""``ideate`` stage (SPEC §8; build step 06): candidate ideas grounded in the run's evidence, each with a
novelty check.

1. **Ideation** (role writer). ``ideate`` proposes 3 ideas; when the brief brings an idea, ``idea_refine``
   restates it precisely (the first candidate, origin ``user_given``) and adds up to 2 variants
   (``user_refined``). Code checks every idea: its gap cites at least one evidence id, and every cited id
   exists in this run's evidence and passed the verbatim check. A reply with problems is re-asked once with
   the concrete problems (prompt ``check_retry``, sent through the gateway's follow-up messages after the
   previous reply). An idea that still cites unusable evidence is dropped; the drop is recorded in
   ``ideation_report.json``, as an event and in ``eval/failures.jsonl``. If the user's own idea cannot be
   grounded even then, the stage fails: its variants are not offered without it.
   Names in an idea (acronyms, CamelCase words, capitalised words inside a sentence) that appear neither in
   the evidence nor in the source titles nor in the brief are listed as warnings for the person who picks
   (step 06 FAQ); nothing is removed automatically.
2. **Novelty check** of every candidate (D-050). ``novelty_queries`` (role judge) gives 2 queries of 2 to 4
   keywords (code counts them and re-asks once). Each runs through the literature tools
   (:func:`run_novelty_query`): Semantic Scholar first; after an outage the session uses arXiv only; no venue
   or year filter, since prior work of any venue and year counts; an arXiv query that finds fewer than 3
   papers is retried without one keyword at a time. The judge (``novelty_judge``) then compares the idea
   with at most 8 papers: up to 3 sources
   that the idea's gap cites, and the search results in the services' relevance order (the two queries
   interleaved). Papers that are already sources keep their keys. Every other paper shown to a judge gets a
   new key before the judge sees it, continuing after the scout's keys, and keeps that key for the rest of
   the stage; the judge answers with keys. A verdict naming a key that was not shown, an overlap verdict
   without a paper, or ``likely_already_done`` with a high score is re-asked once; a key still unknown
   after that is removed (recorded).
3. **New sources.** Papers named as closest prior work that are not sources yet join the run's sources in
   files of their own (``novelty_sources.json``); their evidence is extracted and checked exactly as in the
   read stage (``novelty_evidence.json``, ``novelty_evidence_report.json``). ``sources.json`` and
   ``evidence.json`` are never rewritten, so the scout and read stages stay reusable; later stages read the
   union through :mod:`papertrail.nodes.run_data`.

Artefacts: ``ideas.json`` (the candidates with their ``NoveltyCheck``), ``ideation_report.json`` (prompt,
attempts, problems, dropped ideas, name warnings), ``novelty.json`` (per idea: queries, searches, the papers
compared and why, the verdict and its attempts; which services answered; the new sources) and the three
novelty files above. Choosing among the candidates is the separate ``pick_idea`` stage
(:mod:`papertrail.nodes.pick_idea`): LangGraph re-runs a node from its start when it resumes after
``interrupt()``, so the paid generation and the wait for a person must not share a node.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

from langchain_core.tools import BaseTool
from pydantic import BaseModel

from papertrail import config
from papertrail import text as textutils
from papertrail.agents.scout import ScoutSession
from papertrail.llm import LLMGateway, load_prompt
from papertrail.nodes import run_data
from papertrail.nodes.read import extract_evidence, log_dropped_quotes
from papertrail.nodes.scout import SessionFactory, default_session_factory, services_summary, stage_calls
from papertrail.schemas import (
    SOURCE_KEY_RE,
    Brief,
    CallRecord,
    Evidence,
    Idea,
    IdeaDraft,
    IdeationDraft,
    NoveltyCheck,
    NoveltyJudgeDraft,
    NoveltyQueriesDraft,
    Source,
    contract_context,
    make_idea_id,
    make_source_key,
    novelty_from_draft,
)
from papertrail.store import BRIEF_FILE, RunStore, append_failure_once, file_sha256, input_hash
from papertrail.tools.arxiv import keywords as query_keywords
from papertrail.tools.literature import CandidateStore, PaperRecord, canonical_id
from papertrail.tools.paper_tools import make_literature_tools

STAGE = "ideate"
# 2: code checks of the query length and of status against score; names check ignores our ids. 3: novelty
# queries broadened by leaving out one keyword at a time (DEVLOG step 06, after the first real runs).
STAGE_VERSION = 3
SOURCES_FILE = run_data.SOURCES_FILE
EVIDENCE_FILE = run_data.EVIDENCE_FILE
SCOUT_CANDIDATES_FILE = "candidates.json"
IDEAS_FILE = run_data.IDEAS_FILE
IDEATION_REPORT_FILE = "ideation_report.json"
NOVELTY_FILE = "novelty.json"
NOVELTY_SOURCES_FILE = run_data.NOVELTY_SOURCES_FILE
NOVELTY_EVIDENCE_FILE = run_data.NOVELTY_EVIDENCE_FILE
NOVELTY_EVIDENCE_REPORT_FILE = "novelty_evidence_report.json"
OUTPUTS = (
    IDEAS_FILE,
    IDEATION_REPORT_FILE,
    NOVELTY_FILE,
    NOVELTY_SOURCES_FILE,
    NOVELTY_EVIDENCE_FILE,
    NOVELTY_EVIDENCE_REPORT_FILE,
)
RETRY_PROMPT_ID = "check_retry"
PROMPT_IDS = (
    "ideate",
    "idea_refine",
    "novelty_queries",
    "novelty_judge",
    RETRY_PROMPT_ID,
    "evidence_extract",
)
#: Novelty statuses that say listed papers overlap: the verdict must name them in closest_prior.
OVERLAP_STATUSES = frozenset({"likely_already_done", "related_work_exists"})


class IdeateError(RuntimeError):
    """The ideate stage cannot produce usable candidates (the message says why)."""


@dataclass(frozen=True)
class IdeateOptions:
    """``use_s2``: ask Semantic Scholar at all in the novelty searches. The rest default to ``config``."""

    use_s2: bool = True
    max_ideas: int = config.IDEATE_MAX_IDEAS
    queries_per_idea: int = config.NOVELTY_QUERIES
    query_min_keywords: int = config.NOVELTY_QUERY_MIN_KEYWORDS
    query_max_keywords: int = config.NOVELTY_QUERY_MAX_KEYWORDS
    done_max_score: int = config.NOVELTY_DONE_MAX_SCORE
    broaden_below: int = config.NOVELTY_BROADEN_BELOW
    max_broaden: int = config.NOVELTY_MAX_BROADEN
    min_compared: int = config.NOVELTY_MIN_COMPARED
    max_compared: int = config.NOVELTY_MAX_COMPARED
    gap_sources: int = config.NOVELTY_GAP_SOURCES
    abstract_chars: int = config.NOVELTY_ABSTRACT_CHARS
    max_closest: int = config.NOVELTY_MAX_CLOSEST
    max_items: int = config.EVIDENCE_MAX_ITEMS
    max_workers: int = config.READ_MAX_WORKERS


@dataclass
class IdeateStageResult:
    ideas: list[Idea]
    report: dict[str, Any]
    novelty: dict[str, Any]
    new_sources: list[Source]
    new_evidence: list[Evidence]
    reused: bool


# =========================================================================== text for the prompts
def constraints_text(brief: Brief) -> str:
    return "; ".join(brief.constraints) if brief.constraints else "none"


def evidence_table(evidence: Sequence[Evidence]) -> str:
    """Rows ``evidence id | source key | kind | paraphrase | quote`` of the verified evidence."""
    return "\n".join(
        f'{e.id} | {e.source_key} | {e.kind} | {e.paraphrase} | "{e.quote}"'
        for e in evidence
        if e.verbatim_ok
    )


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit].rstrip() + "..."


# =========================================================================== checking a reply
@dataclass
class CheckedReply:
    """A structured reply after code checked it (and re-asked once if needed). ``problems`` are the ones
    left in the final reply; ``attempts`` records every reply with its problems, cost and cache use."""

    draft: Any
    problems: list[str]
    attempts: list[dict[str, Any]] = field(default_factory=list)


def ask_checked(
    store: RunStore,
    gateway: LLMGateway,
    role: str,
    prompt_id: str,
    variables: Mapping[str, Any],
    schema: type[BaseModel],
    check: Callable[[Any], list[str]],
    *,
    what: str,
) -> CheckedReply:
    """One call; if ``check`` finds problems, one re-ask that shows the model its previous reply and the
    problems (``check_retry``). Problems left after that are returned, not hidden: the caller decides
    (drop the idea, remove a key) and records it."""

    def attempt_log(number: int, draft: BaseModel, record: CallRecord, problems: list[str]) -> dict:
        return {
            "attempt": number,
            "prompt": record.prompt_id,
            "cache_key": record.cache_key,
            "cache_hit": record.cache_hit,
            "cost_usd": record.cost_usd,
            "problems": problems,
            "reply": draft.model_dump(mode="json"),
        }

    draft, record = gateway.call_structured(role, prompt_id, variables, schema)
    problems = check(draft)
    attempts = [attempt_log(1, draft, record, problems)]
    if problems:
        store.log_event(
            STAGE,
            "progress",
            _clip(f"Re-asking {prompt_id} once ({what}): " + "; ".join(problems), 1500),
            {"prompt": prompt_id, "problems": problems},
        )
        retry = load_prompt(RETRY_PROMPT_ID).render({"problems": "\n".join(f"- {p}" for p in problems)})
        draft, record = gateway.call_structured(
            role,
            prompt_id,
            variables,
            schema,
            followup=[("assistant", draft.model_dump_json()), ("user", retry)],
        )
        problems = check(draft)
        attempts.append(attempt_log(2, draft, record, problems))
        outcome = "fixed" if not problems else "still: " + "; ".join(problems)
        store.log_event(
            STAGE, "progress", _clip(f"{prompt_id} after the re-ask: {outcome}", 1500), {"problems": problems}
        )
    return CheckedReply(draft=draft, problems=problems, attempts=attempts)


def idea_problems_in_draft(item: IdeaDraft, evidence_index: Mapping[str, Evidence]) -> list[str]:
    """What makes one proposed idea unusable: a gap without evidence ids, an id that is not in this run's
    evidence, an id whose quote failed the verbatim check. Ids must match exactly (no repairs)."""
    problems: list[str] = []
    if not item.gap_evidence_ids:
        problems.append(
            "gap_evidence_ids is empty; cite at least one evidence id from the table that shows the gap"
        )
    for evidence_id in dict.fromkeys(item.gap_evidence_ids):
        found = evidence_index.get(evidence_id.strip())
        if found is None:
            problems.append(
                f"cites {evidence_id}, which is not in the evidence table; cite only ids listed there, "
                "exactly as written (for example E03-2)"
            )
        elif not found.verbatim_ok:
            problems.append(
                f"cites {evidence_id}, whose quote failed the verbatim check; it must not be cited"
            )
    return problems


def ideation_problems(
    draft: IdeationDraft, evidence_index: Mapping[str, Evidence], *, max_ideas: int
) -> list[str]:
    """Problems of the first ``max_ideas`` ideas, one line per idea (``idea 2 ("<title>"): ...``)."""
    lines = []
    for position, item in enumerate(draft.ideas[:max_ideas], start=1):
        problems = idea_problems_in_draft(item, evidence_index)
        if problems:
            lines.append(f'idea {position} ("{_clip(item.title, 80)}"): ' + "; ".join(problems))
    return lines


# =========================================================================== names not in the evidence
_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-'’][A-Za-z0-9]+)*")
#: Capitalised words that are not names of datasets, papers, tools or organisations: units, tickers,
#: standard metric names and calendar words (the first real run flagged BTC, AUC, F1 and Sharpe).
_NOT_NAMES = frozenset(
    {
        "i",
        "ai",
        "ml",
        "nlp",
        "id",
        "ids",
        "us",
        "usd",
        "usdt",
        "btc",
        "eth",
        "utc",
        "api",
        "csv",
        "url",
        "gpu",
        "cpu",
        "ohlc",
        "ohlcv",
        "auc",
        "roc",
        "f1",
        "mae",
        "mse",
        "rmse",
        "mape",
        "mcc",
        "sharpe",
        "sortino",
        "january",
        "february",
        "march",
        "april",
        "may",
        "june",
        "july",
        "august",
        "september",
        "october",
        "november",
        "december",
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
    }
)
_INITIAL_AFTER = set(":;()[]-–—•*\"“'‘")


#: Our own ids written into an idea's text (evidence E03-2, source S03, idea I2) are not names.
_OWN_ID_RE = re.compile(r"(?:E\d{2,3}-\d+|S\d{2,3}|I\d+)")


def _name_like(token: str, *, position_initial: bool, title_field: bool) -> bool:
    letters = re.sub(r"[-'’]", "", token)
    if letters.lower() in _NOT_NAMES or len(letters) < 2 or _OWN_ID_RE.fullmatch(token):
        return False
    uppers = sum(ch.isupper() for ch in letters)
    if uppers >= 2 or (uppers == 1 and not letters[0].isupper()):
        return True  # LSTM, XGBoost, LightGBM, iShares
    if any(ch.isdigit() for ch in letters) and uppers:
        return True
    return letters[0].isupper() and not position_initial and not title_field  # Binance, Kaggle


def _in_corpus(token: str, corpus: str) -> bool:
    lowered = token.lower()
    forms = {lowered, lowered[:-1]} if lowered.endswith("s") and len(lowered) > 3 else {lowered}
    return any(re.search(rf"(?<![a-z0-9]){re.escape(form)}(?![a-z0-9])", corpus) for form in forms)


def _field_names(text: str, *, title_field: bool) -> list[str]:
    names: list[str] = []
    for sentence in textutils.split_sentences(text) or [text]:
        first = True
        for match in _TOKEN_RE.finditer(sentence):
            before = sentence[: match.start()].rstrip()
            initial = first or (bool(before) and (before[-1] in _INITIAL_AFTER or before[-1].isdigit()))
            first = False
            if _name_like(match.group(0), position_initial=initial, title_field=title_field):
                names.append(match.group(0))
    return names


def unknown_names(idea: Idea | IdeaDraft, corpus: str) -> list[str]:
    """Names in the idea that occur nowhere in ``corpus`` (lower-case text of the evidence, the source
    titles and the brief). A hyphenated name counts as found when it or each of its name-like parts is.
    Heuristic, for warnings only: a word at the start of a sentence or in the title-case title is checked
    only when it is an acronym or written in CamelCase."""
    found: list[str] = []
    fields = [(idea.title, True)] + [
        (text, False)
        for text in (idea.one_line, idea.gap, idea.method_sketch, idea.planned_evaluation, *idea.risks)
    ]
    for text, title_field in fields:
        for name in _field_names(text, title_field=title_field):
            if _in_corpus(name, corpus):
                continue
            parts = [p for p in re.split(r"[-'’]", name) if len(p) >= 2]
            if len(parts) > 1 and all(
                _in_corpus(p, corpus) for p in parts if _name_like(p, position_initial=True, title_field=True)
            ):
                continue
            if name not in found:
                found.append(name)
    return found


def names_corpus(brief: Brief, sources: Sequence[Source], evidence: Sequence[Evidence]) -> str:
    parts = [brief.area, brief.given_idea or "", *brief.constraints]
    parts += [s.title for s in sources]
    parts += [f"{e.quote} {e.paraphrase}" for e in evidence]
    return " \n ".join(parts).lower()


# =========================================================================== novelty: keys and records
def _source_ids(source: Source) -> set[str]:
    ids = {canonical_id(source.external_id)}
    if source.source_db == "arxiv":
        ids.add(canonical_id(f"ARXIV:{source.external_id}"))
    if source.arxiv_id:
        ids.add(canonical_id(f"ARXIV:{source.arxiv_id}"))
    if source.doi:
        ids.add(canonical_id(f"DOI:{source.doi}"))
    return ids


def record_for_source(source: Source, scout_candidates: Sequence[PaperRecord]) -> PaperRecord | None:
    """The scout's stored record of a source (it carries every alias), or one built from the source;
    ``None`` for an uploaded source, which no search can return."""
    if source.source_db == "upload":
        return None
    wanted = _source_ids(source)
    for record in scout_candidates:
        if record.ids() & wanted:
            return record
    return PaperRecord(
        paper_id=f"ARXIV:{source.external_id}" if source.source_db == "arxiv" else source.external_id,
        source_db=source.source_db,
        external_id=source.external_id,
        doi=source.doi,
        arxiv_id=source.arxiv_id,
        title=source.title,
        authors=tuple(source.authors),
        year=source.year,
        venue=source.venue,
        url=source.url,
        pdf_url=source.pdf_url,
        abstract=source.abstract,
        tldr=source.tldr,
        citation_count=source.citation_count,
        access_mode="cache" if source.access_mode == "cache" else "live",
        retrieved_at=source.retrieved_at,
    )


def _key_number(key: str) -> int:
    return int(key[1:])


class KeyRegistry:
    """Source keys of every paper the novelty check deals with. Scout sources keep theirs; any other paper
    gets the next free key the first time it is shown to a judge and keeps it for the whole stage, under
    whichever of its ids it turns up again (the candidate store merges records of the same paper)."""

    def __init__(self, sources: Sequence[Source], seeded: Mapping[str, PaperRecord]) -> None:
        self.by_id: dict[str, str] = {}
        self.source_keys = {s.key for s in sources}
        self.new: dict[str, PaperRecord] = {}  # key -> newest record, for papers that were not sources
        self.shown_for: dict[str, list[str]] = {}
        for source in sources:
            ids = _source_ids(source)
            record = seeded.get(source.key)
            if record is not None:
                ids |= record.ids()
            for paper_id in ids:
                self.by_id.setdefault(paper_id, source.key)
        numbers = [_key_number(k) for k in self.source_keys if SOURCE_KEY_RE.fullmatch(k)]
        self.next_number = max(numbers, default=0) + 1

    def lookup(self, record: PaperRecord) -> str | None:
        keys = {self.by_id[i] for i in record.ids() if i in self.by_id}
        return min(keys, key=_key_number) if keys else None

    def key_for(self, record: PaperRecord) -> str:
        key = self.lookup(record)
        if key is None:
            key = make_source_key(self.next_number)
            self.next_number += 1
        for paper_id in record.ids():
            self.by_id.setdefault(paper_id, key)
        if key not in self.source_keys:
            self.new[key] = record
        return key


@dataclass
class Compared:
    """One paper the judge compares an idea with."""

    key: str
    title: str
    year: int | None
    abstract: str | None
    paper_id: str | None
    existing_source: bool
    why: list[str]  # "search" and/or "gap"
    record: PaperRecord | None = None

    def line(self, abstract_chars: int) -> str:
        year = self.year if self.year is not None else "year unknown"
        abstract = _clip(" ".join(self.abstract.split()), abstract_chars) if self.abstract else None
        return f"{self.key} | {year} | {self.title} | {abstract or 'no abstract available'}"

    def log(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "paper_id": self.paper_id,
            "title": self.title,
            "year": self.year,
            "has_abstract": self.abstract is not None,
            "existing_source": self.existing_source,
            "why": self.why,
        }


def _interleave(lists: Sequence[Sequence[PaperRecord]]) -> list[PaperRecord]:
    merged: list[PaperRecord] = []
    for rank in range(max((len(x) for x in lists), default=0)):
        for results in lists:
            if rank < len(results):
                merged.append(results[rank])
    return merged


def choose_compared(
    idea: Idea,
    results_per_query: Sequence[Sequence[str]],
    resolve: Callable[[str], PaperRecord | None],
    registry: KeyRegistry,
    sources_by_key: Mapping[str, Source],
    evidence_index: Mapping[str, Evidence],
    options: IdeateOptions,
) -> list[Compared]:
    """The papers the judge sees for ``idea`` (module docstring, step 2), keys assigned. ``results_per_query``
    holds the paper ids each query returned, most relevant first; ``resolve`` gives the stored record of an
    id as it is now (a later search may have merged two descriptions of one paper)."""
    gap_keys: list[str] = []
    for evidence_id in idea.gap_evidence_ids:
        key = evidence_index[evidence_id].source_key
        if key not in gap_keys and key in sources_by_key:
            gap_keys.append(key)
    gap_keys = gap_keys[: options.gap_sources]
    resolved = [[r for r in (resolve(pid) for pid in ids) if r is not None] for ids in results_per_query]
    results: list[PaperRecord] = []
    seen: set[str] = set()
    for record in _interleave(resolved):
        identity = registry.lookup(record) or record.paper_id
        if identity not in seen:
            seen.add(identity)
            results.append(record)
    result_keys = {registry.lookup(r) for r in results}
    missing_gap = [k for k in gap_keys if k not in result_keys]
    taken = results[: max(options.max_compared - len(missing_gap), 0)]
    compared: list[Compared] = []
    for record in taken:
        key = registry.key_for(record)
        source = sources_by_key.get(key)
        compared.append(
            Compared(
                key=key,
                title=source.title if source else record.title,
                year=source.year if source else record.year,
                abstract=source.abstract if source else record.abstract,
                paper_id=record.paper_id,
                existing_source=source is not None,
                why=["search", "gap"] if key in gap_keys else ["search"],
                record=record,
            )
        )
    for key in missing_gap:
        source = sources_by_key[key]
        compared.append(
            Compared(
                key=key,
                title=source.title,
                year=source.year,
                abstract=source.abstract,
                paper_id=None,
                existing_source=True,
                why=["gap"],
            )
        )
    return compared


def judge_problems(
    draft: NoveltyJudgeDraft, shown: Sequence[str], *, done_max_score: int = config.NOVELTY_DONE_MAX_SCORE
) -> list[str]:
    """What code rejects in a verdict: keys that were not shown, an overlap verdict without a paper, and
    ``likely_already_done`` with a high defensibility score (the two contradict each other)."""
    problems: list[str] = []
    unknown = [k for k in dict.fromkeys(draft.closest_prior) if k.strip() not in shown]
    if unknown:
        problems.append(
            f"closest_prior names {', '.join(unknown)}, which {'is' if len(unknown) == 1 else 'are'} not in "
            f"the candidate list; use only keys from the list ({', '.join(shown)})"
        )
    named = [k for k in draft.closest_prior if k.strip() in shown]
    if draft.status in OVERLAP_STATUSES and not named:
        problems.append(
            f"status is {draft.status} but closest_prior names no listed paper; name the overlapping "
            "paper(s), closest first"
        )
    if draft.status == "likely_already_done" and draft.score > done_max_score:
        problems.append(
            f"status likely_already_done contradicts score {draft.score}/5: if a listed paper already "
            f"answers the same question, the idea is hard to defend (score 1 to {done_max_score}); if your "
            "rationale names a substantial difference, the status is related_work_exists"
        )
    return problems


def query_problems(
    queries: Sequence[str],
    *,
    min_keywords: int = config.NOVELTY_QUERY_MIN_KEYWORDS,
    max_keywords: int = config.NOVELTY_QUERY_MAX_KEYWORDS,
) -> list[str]:
    """Novelty queries the search cannot use well: none at all, or a query with too few or too many
    keywords (counted as the arXiv search counts them: stop words and boolean words left out)."""
    if not queries:
        return ["queries is empty; give 2 queries"]
    problems = []
    for number, query in enumerate(queries, start=1):
        count = len(query_keywords(query))
        if count > max_keywords or count < min_keywords:
            problems.append(
                f"query {number} ('{query}') has {count} keyword(s); use {min_keywords} to {max_keywords}: "
                "the search returns only papers whose abstract contains every keyword"
            )
    return problems


# =========================================================================== the stage
def ideate_input_hash(store: RunStore, brief: Brief, gateway: LLMGateway, options: IdeateOptions) -> str:
    prompts = {}
    for prompt_id in PROMPT_IDS:
        prompt = load_prompt(prompt_id)
        prompts[prompt_id] = f"{prompt.ref}:{prompt.sha256}"
    candidates = store.path(SCOUT_CANDIDATES_FILE)
    return input_hash(
        stage=STAGE,
        stage_version=STAGE_VERSION,
        brief=brief,
        sources_sha256=file_sha256(store.path(SOURCES_FILE)),
        evidence_sha256=file_sha256(store.path(EVIDENCE_FILE)),
        candidates_sha256=file_sha256(candidates) if candidates.is_file() else None,
        prompts=prompts,
        models={"writer": gateway.model_for("writer"), "judge": gateway.model_for("judge")},
        options=asdict(options),
        search={"results_per_query": config.TOOL_DEFAULT_LIMIT},
    )


def _reused(store: RunStore, reason: str) -> IdeateStageResult:
    store.log_event(STAGE, "progress", f"Reusing the archived ideas and novelty checks: {reason}")
    return IdeateStageResult(
        ideas=run_data.run_ideas(store),
        report=store.read_json(IDEATION_REPORT_FILE),
        novelty=store.read_json(NOVELTY_FILE),
        new_sources=store.read_json(NOVELTY_SOURCES_FILE, list[Source]),
        new_evidence=store.read_json(NOVELTY_EVIDENCE_FILE, list[Evidence]),
        reused=True,
    )


def run_ideate(
    store: RunStore,
    gateway: LLMGateway,
    options: IdeateOptions | None = None,
    *,
    session_factory: SessionFactory | None = None,
) -> IdeateStageResult:
    """Run (or reuse) the ideate stage of ``store``'s run (module docstring). ``session_factory(use_s2=...,
    **session_kwargs)`` builds the literature session of the novelty searches (tests inject offline
    clients). Raises :class:`IdeateError` when no usable candidate results,
    :class:`~papertrail.llm.BudgetExceeded` at a spending cap, and the gateway's errors when a model call
    fails for good (successful calls are cached, so running again repeats only what failed)."""
    options = options or IdeateOptions()
    brief = store.read_json(BRIEF_FILE, Brief)
    gateway = gateway.bind(store=store, node=STAGE)
    h = ideate_input_hash(store, brief, gateway, options)
    reuse = store.check_reuse(STAGE, input_hash=h)
    if reuse.reusable:
        return _reused(store, reuse.reason)
    store.stage_started(STAGE, input_hash=h)
    started = time.monotonic()
    calls_before = len(stage_calls(store, STAGE))
    session: ScoutSession | None = None
    try:
        sources = store.read_json(SOURCES_FILE, list[Source])
        evidence = store.read_json(EVIDENCE_FILE, list[Evidence])
        evidence_index = {e.id: e for e in evidence}
        ideas, report = _generate(store, gateway, brief, sources, evidence, evidence_index, options)
        factory = session_factory or default_session_factory
        scout_candidates: list[PaperRecord] = []
        if store.exists(SCOUT_CANDIDATES_FILE):
            scout_candidates = store.read_json(SCOUT_CANDIDATES_FILE, list[PaperRecord])
        seeded = {
            s.key: record for s in sources if (record := record_for_source(s, scout_candidates)) is not None
        }
        candidates = CandidateStore()
        candidates.add(seeded.values())
        session = factory(
            use_s2=options.use_s2,
            brief=brief.model_copy(update={"target_venue": None, "year_from": None}),
            min_sources=1,
            max_sources=options.max_compared,
            max_tool_calls=None,
            store=store,
            task_id=brief.task_id,
            node=STAGE,
            candidates=candidates,
        )
        registry = KeyRegistry(sources, seeded)
        novelty = _check_novelty(
            store, gateway, brief, ideas, sources, evidence_index, session, registry, options
        )
        duplicates = _fold_late_duplicates(ideas, registry, session.candidates)
        if duplicates:
            store.log_event(
                STAGE,
                "progress",
                "A later search showed that some keys name the same paper; closest_prior now uses one key: "
                + ", ".join(f"{k} -> {v}" for k, v in duplicates.items()),
                {"duplicates": duplicates},
            )
        merged_keys = sorted(
            {
                k
                for idea in ideas
                for k in idea.novelty.closest_prior  # type: ignore[union-attr]
                if k in registry.new and k not in duplicates
            },
            key=_key_number,
        )
        new_sources = [
            (session.candidates.get(registry.new[key].paper_id) or registry.new[key]).to_source(
                key,
                selected_reason=(
                    "closest prior work found by the novelty check of "
                    + ", ".join(i.id for i in ideas if i.novelty and key in i.novelty.closest_prior)
                ),
            )
            for key in merged_keys
        ]
        _check_union([*sources, *new_sources])
        if new_sources:
            listing = "; ".join(f"{s.key} {_clip(s.title, 70)}" for s in new_sources)
            store.log_event(
                STAGE,
                "progress",
                f"Novelty check: {len(new_sources)} closest-prior paper(s) join the sources: {listing}",
                {"new_sources": merged_keys},
            )
        new_evidence, evidence_report = extract_evidence(
            store,
            gateway,
            new_sources,
            node=STAGE,
            stage_version=STAGE_VERSION,
            max_items=options.max_items,
            max_workers=options.max_workers,
        )
        novelty["new_sources"] = merged_keys
        novelty["same_paper_keys"] = duplicates
        novelty["shown_papers"] = {
            key: {
                "paper_id": record.paper_id,
                "title": record.title,
                "year": record.year,
                "shown_for": registry.shown_for.get(key, []),
                "joined_the_sources": key in merged_keys,
            }
            for key, record in sorted(registry.new.items(), key=lambda kv: _key_number(kv[0]))
        }
        calls = stage_calls(store, STAGE)[calls_before:]
        elapsed = round(time.monotonic() - started, 3)
        totals = {
            "cost_usd": round(sum(c.cost_usd for c in calls), 6),
            "model_calls": len(calls),
            "cache_hits": sum(c.cache_hit for c in calls),
            "elapsed_s": elapsed,
        }
        novelty.update(totals)
        report["totals"] = totals
        context = contract_context(evidence=evidence)
        store.write_json(IDEAS_FILE, ideas, schema=list[Idea], context=context)
        store.write_json(IDEATION_REPORT_FILE, report)
        store.write_json(NOVELTY_FILE, novelty)
        store.write_json(NOVELTY_SOURCES_FILE, new_sources, schema=list[Source])
        store.write_json(NOVELTY_EVIDENCE_FILE, new_evidence, schema=list[Evidence])
        store.write_json(NOVELTY_EVIDENCE_REPORT_FILE, evidence_report)
    except Exception as exc:
        store.stage_failed(STAGE, error=f"{type(exc).__name__}: {exc}"[:1000], input_hash=h)
        store.log_event(STAGE, "error", f"Ideate failed: {type(exc).__name__}: {exc}"[:2000])
        raise
    finally:
        if session is not None:
            session.close()
    log_dropped_quotes(store, evidence_report, stage=STAGE, report_file=NOVELTY_EVIDENCE_REPORT_FILE)
    store.stage_done(STAGE, input_hash=h, outputs=list(OUTPUTS))
    summary = ", ".join(
        f"{i.id} {i.novelty.status} {i.novelty.score}/5" for i in ideas if i.novelty is not None
    )
    store.log_event(
        STAGE,
        "end",
        f"Ideate: {len(ideas)} candidate(s) ({summary}); {len(new_sources)} new source(s) with "
        f"{len(new_evidence)} evidence item(s); ${totals['cost_usd']:.4f} in {totals['model_calls']} model "
        f"call(s), {totals['cache_hits']} from the cache; {elapsed:.0f} s",
        {"ideas": [i.id for i in ideas], "new_sources": merged_keys, **totals},
    )
    return IdeateStageResult(
        ideas=ideas,
        report=report,
        novelty=novelty,
        new_sources=new_sources,
        new_evidence=new_evidence,
        reused=False,
    )


def _check_union(sources: Sequence[Source]) -> None:
    keys = [s.key for s in sources]
    if len(set(keys)) != len(keys):
        raise IdeateError(f"source keys are not unique after the novelty check: {keys}")


def _fold_late_duplicates(
    ideas: list[Idea], registry: KeyRegistry, candidates: CandidateStore
) -> dict[str, str]:
    """When a later search merged two papers that had been given different keys (the store learnt they are
    one paper), keep the lower key: every ``closest_prior`` names it instead, so that no paper joins the
    sources twice. Returns ``{dropped key: kept key}``; normally empty."""
    duplicates: dict[str, str] = {}
    for key, record in registry.new.items():
        latest = candidates.get(record.paper_id) or record
        owner = registry.lookup(latest)
        if owner is not None and owner != key:
            duplicates[key] = owner
    if not duplicates:
        return duplicates
    for idea in ideas:
        if idea.novelty is None:
            continue
        renamed = list(dict.fromkeys(duplicates.get(k, k) for k in idea.novelty.closest_prior))
        if renamed != idea.novelty.closest_prior:
            idea.novelty = idea.novelty.model_copy(update={"closest_prior": renamed})
    return duplicates


# =========================================================================== step 1: ideation
def _generate(
    store: RunStore,
    gateway: LLMGateway,
    brief: Brief,
    sources: list[Source],
    evidence: list[Evidence],
    evidence_index: Mapping[str, Evidence],
    options: IdeateOptions,
) -> tuple[list[Idea], dict[str, Any]]:
    refine = brief.given_idea is not None
    prompt_id = "idea_refine" if refine else "ideate"
    usable = [e for e in evidence if e.verbatim_ok]
    if not usable:
        raise IdeateError("the run has no verified evidence to ground ideas in (evidence.json is empty)")
    variables: dict[str, Any] = {
        "area": brief.area,
        "constraints": constraints_text(brief),
        "evidence_table": evidence_table(usable),
    }
    if refine:
        variables["given_idea"] = brief.given_idea
    store.log_event(
        STAGE,
        "start",
        f"Generating ideas with {prompt_id}"
        + (" (the brief brings an idea: restate it and add variants)" if refine else "")
        + f" from {len(usable)} evidence items of {len({e.source_key for e in usable})} sources",
        {"prompt": prompt_id, "evidence": len(usable)},
    )
    reply = ask_checked(
        store,
        gateway,
        "writer",
        prompt_id,
        variables,
        IdeationDraft,
        lambda d: ideation_problems(d, evidence_index, max_ideas=options.max_ideas),
        what="evidence ids",
    )
    draft: IdeationDraft = reply.draft
    if not draft.ideas:
        raise IdeateError(f"{prompt_id} returned no idea" + (f": {draft.note}" if draft.note else ""))
    trimmed = [item.title for item in draft.ideas[options.max_ideas :]]
    kept: list[tuple[int, IdeaDraft]] = []
    dropped: list[dict[str, Any]] = []
    for position, item in enumerate(draft.ideas[: options.max_ideas], start=1):
        problems = idea_problems_in_draft(item, evidence_index)
        if problems:
            dropped.append({"position": position, "title": item.title, "problems": problems})
        else:
            kept.append((position, item))
    task_id = brief.task_id
    for item in dropped:
        store.log_event(
            STAGE,
            "progress",
            _clip(
                f"Dropped idea {item['position']} ('{item['title']}'): " + "; ".join(item["problems"]), 1500
            ),
            item,
        )
        append_failure_once(
            stage=STAGE,
            type="other",
            severity=2,
            summary=_clip(
                f"{prompt_id}: idea {item['position']} ('{item['title']}') dropped after one re-ask: "
                + "; ".join(item["problems"]),
                500,
            ),
            detected_by="guard",
            run_id=store.run_id,
            task_id=task_id,
            evidence_path=f"runs/{store.run_id}/{IDEATION_REPORT_FILE}",
        )
    if refine and (not kept or kept[0][0] != 1):
        raise IdeateError(
            "the restatement of the user's idea cites evidence that does not exist or failed the verbatim "
            "check, even after one re-ask; its variants are not offered without it (see the events)"
        )
    if not kept:
        raise IdeateError("no idea survived the evidence check, even after one re-ask (see the events)")
    context = contract_context(evidence=evidence)
    corpus = names_corpus(brief, sources, evidence)
    ideas: list[Idea] = []
    idea_logs: list[dict[str, Any]] = []
    for number, (position, item) in enumerate(kept, start=1):
        if refine:
            origin = "user_given" if position == 1 else "user_refined"
        else:
            origin = "generated"
        data = {
            **item.model_dump(),
            "gap_evidence_ids": list(dict.fromkeys(i.strip() for i in item.gap_evidence_ids)),
            "id": make_idea_id(number),
            "origin": origin,
            "novelty": None,
        }
        idea = Idea.model_validate(data, context=context)
        ideas.append(idea)
        warnings = []
        names = unknown_names(idea, corpus)
        if names:
            warnings.append(
                "names not found in the evidence, the source titles or the brief (they may come from the "
                "model's memory; check them): " + ", ".join(names)
            )
        if not 2 <= len(idea.risks) <= 3:
            warnings.append(f"{len(idea.risks)} risk(s) given; the prompt asks for 2 or 3")
        idea_logs.append(
            {
                "id": idea.id,
                "position": position,
                "origin": origin,
                "unknown_names": names,
                "warnings": warnings,
            }
        )
    listing = "; ".join(f"{i.id} {_clip(i.title, 70)}" for i in ideas)
    store.log_event(
        STAGE,
        "progress",
        f"{len(ideas)} candidate idea(s) kept: {listing}"
        + (f"; {len(dropped)} dropped" if dropped else "")
        + (f"; {len(trimmed)} beyond the first {options.max_ideas} ignored" if trimmed else ""),
        {"ideas": [i.id for i in ideas], "dropped": len(dropped), "trimmed": trimmed},
    )
    prompt = load_prompt(prompt_id)
    report = {
        "stage_version": STAGE_VERSION,
        "prompt": prompt.ref,
        "mode": "refine" if refine else "generate",
        "model": gateway.model_for("writer"),
        "evidence_shown": len(usable),
        "attempts": reply.attempts,
        "note": draft.note,
        "trimmed": trimmed,
        "dropped": dropped,
        "ideas": idea_logs,
    }
    return ideas, report


# =========================================================================== step 2: novelty
def run_novelty_query(
    session: ScoutSession, tools: Mapping[str, BaseTool], query: str, options: IdeateOptions
) -> None:
    """One novelty query (D-050): Semantic Scholar first when it is usable (no venue or year filter),
    arXiv otherwise. On arXiv every keyword must be in the abstract, so a query that finds fewer than
    ``options.broaden_below`` papers is run again without one keyword at a time, the last keyword first
    and never the first (the core subject), until a retry finds that many; at most
    ``options.max_broaden`` retries, each logged with ``broadened_from``. (The scout keeps the first three
    keywords instead, D-044; in the first real runs that kept the very word that found nothing, e.g.
    'bitcoin leakage embargo', while 'bitcoin leakage evaluation' finds the leakage critiques.)"""
    limit = config.TOOL_DEFAULT_LIMIT
    if "search_papers" in tools and "semantic_scholar" not in session.unavailable:
        tools["search_papers"].invoke({"query": query, "limit": limit})
        if session.outcomes[-1].error is None:
            return
    tools["search_arxiv"].invoke({"query": query, "limit": limit})
    if "search_papers" in tools:
        session.annotate_last(note="run on arXiv because Semantic Scholar was not usable")
    words = query_keywords(query)
    found = session.outcomes[-1]
    if found.error is not None or len(found.papers) >= options.broaden_below or len(words) < 3:
        return
    for retry, drop in enumerate(range(len(words) - 1, 0, -1), start=1):
        if retry > options.max_broaden:
            break
        shorter = " ".join(w for i, w in enumerate(words) if i != drop)
        why = (
            f"'{query}' found {len(found.papers)} paper(s) on arXiv, where every keyword must be in the "
            f"abstract; run again without '{words[drop]}'"
        )
        tools["search_arxiv"].invoke({"query": shorter, "limit": limit})
        session.annotate_last(broadened_from=query, broadened_because=why)
        session.event(f"Broadened '{query}' to '{shorter}': {why}", {"query": query, "to": shorter})
        outcome = session.outcomes[-1]
        if outcome.error is None and len(outcome.papers) >= options.broaden_below:
            return


def _ids_of(entries: Sequence[dict[str, Any]]) -> list[str]:
    """Paper ids that the searches of one query returned (the broadened repeat included), in order."""
    return [paper_id for e in entries if not e["error"] and not e["refused"] for paper_id in e["ids"]]


def _check_novelty(
    store: RunStore,
    gateway: LLMGateway,
    brief: Brief,
    ideas: list[Idea],
    sources: list[Source],
    evidence_index: Mapping[str, Evidence],
    session: ScoutSession,
    registry: KeyRegistry,
    options: IdeateOptions,
) -> dict[str, Any]:
    tools = {t.name: t for t in make_literature_tools(session)}
    sources_by_key = {s.key: s for s in sources}
    per_idea: list[dict[str, Any]] = []
    for idea in ideas:
        warnings: list[str] = []
        idea_vars = {"title": idea.title, "one_line": idea.one_line, "method_sketch": idea.method_sketch}

        def used_queries(draft: NoveltyQueriesDraft) -> list[str]:
            return list(dict.fromkeys(" ".join(q.split()) for q in draft.queries))[: options.queries_per_idea]

        def check_queries(draft: NoveltyQueriesDraft) -> list[str]:
            return query_problems(
                used_queries(draft),
                min_keywords=options.query_min_keywords,
                max_keywords=options.query_max_keywords,
            )

        asked = ask_checked(
            store,
            gateway,
            "judge",
            "novelty_queries",
            {"area": brief.area, **idea_vars},
            NoveltyQueriesDraft,
            check_queries,
            what=f"queries for {idea.id}",
        )
        queries = used_queries(asked.draft)
        if len(queries) < options.queries_per_idea:
            warnings.append(f"{len(queries)} usable query(ies) instead of {options.queries_per_idea}")
        if asked.problems:
            warnings.append("queries used as they are after one re-ask: " + "; ".join(asked.problems))
        store.log_event(
            STAGE,
            "progress",
            f"Novelty check of {idea.id}: queries " + ", ".join(f"'{q}'" for q in queries),
            {"idea": idea.id, "queries": queries},
        )
        results_per_query: list[list[str]] = []
        search_numbers: list[int] = []
        for query in queries:
            before = len(session.query_log)
            run_novelty_query(session, tools, query, options)
            entries = session.query_log[before:]
            for entry in entries:
                entry.update(idea_id=idea.id, novelty_query=query)
                search_numbers.append(entry["n"])
            results_per_query.append(_ids_of(entries))
        found = len({pid for ids in results_per_query for pid in ids})
        if found == 0:
            warnings.append("the novelty searches returned no paper")
            append_failure_once(
                stage=STAGE,
                type="retrieval_empty",
                severity=2,
                summary=f"novelty check of {idea.id} ('{_clip(idea.title, 80)}'): queries "
                + ", ".join(f"'{q}'" for q in queries)
                + " returned no paper; the judge saw only the sources the gap cites",
                detected_by="runtime",
                run_id=store.run_id,
                task_id=brief.task_id,
                evidence_path=f"runs/{store.run_id}/{NOVELTY_FILE}",
            )
        compared = choose_compared(
            idea, results_per_query, session.candidates.get, registry, sources_by_key, evidence_index, options
        )
        for item in compared:
            registry.shown_for.setdefault(item.key, []).append(idea.id)
        if len(compared) < options.min_compared:
            warnings.append(
                f"compared with {len(compared)} paper(s), fewer than {options.min_compared}: a thin "
                "novelty check"
            )
        shown = [c.key for c in compared]
        listing = ", ".join(
            f"{c.key} ({'source' if c.existing_source else 'new'}; {'+'.join(c.why)})" for c in compared
        )
        store.log_event(
            STAGE,
            "progress",
            f"Novelty check of {idea.id}: the judge compares it with {len(compared)} paper(s): {listing}",
            {"idea": idea.id, "compared": [c.log() for c in compared]},
        )
        judged = ask_checked(
            store,
            gateway,
            "judge",
            "novelty_judge",
            {**idea_vars, "candidates": "\n".join(c.line(options.abstract_chars) for c in compared)},
            NoveltyJudgeDraft,
            lambda d, shown=shown: judge_problems(d, shown, done_max_score=options.done_max_score),
            what=f"verdict for {idea.id}",
        )
        verdict: NoveltyJudgeDraft = judged.draft
        named = [k.strip() for k in dict.fromkeys(verdict.closest_prior)]
        removed = [k for k in named if k not in shown]
        closest = [k for k in named if k in shown]
        if removed:
            warnings.append(f"closest_prior keys that were not shown were removed: {', '.join(removed)}")
        if len(closest) > options.max_closest:
            warnings.append(
                f"closest_prior trimmed to the first {options.max_closest} of {len(closest)} keys"
            )
            closest = closest[: options.max_closest]
        if verdict.status in OVERLAP_STATUSES and not closest:
            warnings.append(f"the verdict {verdict.status} names no listed paper")
        if judged.problems:
            append_failure_once(
                stage=STAGE,
                type="novelty_miss",
                severity=2,
                summary=_clip(
                    f"novelty_judge for {idea.id} ('{_clip(idea.title, 80)}') after one re-ask: "
                    + "; ".join(judged.problems),
                    500,
                ),
                detected_by="guard",
                run_id=store.run_id,
                task_id=brief.task_id,
                evidence_path=f"runs/{store.run_id}/{NOVELTY_FILE}",
            )
        check: NoveltyCheck = novelty_from_draft(
            verdict.model_copy(update={"closest_prior": closest}), queries=queries, candidate_keys=shown
        )
        idea.novelty = check
        store.log_event(
            STAGE,
            "progress",
            f"Novelty verdict for {idea.id}: {check.status}, score {check.score}/5; closest prior: "
            + (", ".join(check.closest_prior) or "none"),
            {"idea": idea.id, "verdict": check.model_dump(mode="json"), "warnings": warnings},
        )
        per_idea.append(
            {
                "idea_id": idea.id,
                "queries": queries,
                "query_attempts": asked.attempts,
                "searches": search_numbers,
                "papers_found": found,
                "compared": [c.log() for c in compared],
                "judge_attempts": judged.attempts,
                "verdict": check.model_dump(mode="json"),
                "warnings": warnings,
            }
        )
    prompts = {name: load_prompt(name).ref for name in ("novelty_queries", "novelty_judge")}
    return {
        "stage_version": STAGE_VERSION,
        "prompts": prompts,
        "model": gateway.model_for("judge"),
        "services": services_summary([session]),
        "notices": list(session.notices),
        "queries": session.query_log,
        "ideas": per_idea,
    }
