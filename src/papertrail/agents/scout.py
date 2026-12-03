"""The scout (SPEC §8 ``scout``; build step 05): find 6-12 real papers for a brief.

Two variants produce the same result, a :class:`Selection` of papers from the session's candidate store:

- **scripted** (:func:`scripted_scout`): one ``scout_queries`` call proposes 4-6 queries; each runs once
  (Semantic Scholar with the target venue first where asked for, repeated without the venue when that gives
  fewer than 5 relevant results; arXiv otherwise, or whenever Semantic Scholar is unavailable; an arXiv
  query of more than 3 keywords that finds fewer than 3 papers is run once more with its first 3
  keywords); one ``scout_rank`` call selects from all candidates; code checks the ids. Simple and
  predictable: the fallback of the agent and the safe choice for a live demo.
- **agent** (:func:`agent_scout`): LangChain ``create_agent`` with ``search_papers`` (when Semantic Scholar
  is switched on), ``search_arxiv``, ``get_paper`` and ``select_papers``. The model decides what to search,
  how often and when to stop. Three gates keep it in bounds: a budget of tool calls enforced inside the
  tools (:class:`ScoutSession`), LangGraph's ``recursion_limit``, and code that accepts only ids from the
  candidate store. Every model turn is booked through the LLM gateway
  (:class:`~papertrail.agents.booking.GatewayBookingMiddleware`).

Neither variant writes files; ``papertrail.nodes.scout`` runs them, decides about the fallback and archives
the results. Events (``events.jsonl``) are written as the search goes, so the agent's tool calls can be
followed and reconstructed afterwards.
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Literal

from langchain_core.messages import HumanMessage
from langchain_core.tools import BaseTool, tool

from papertrail import config
from papertrail.agents.booking import AgentTurn, GatewayBookingMiddleware
from papertrail.llm import LLMCallError, LLMGateway, load_prompt
from papertrail.schemas import (
    Brief,
    CallRecord,
    PaperChoiceDraft,
    PaperSelectionDraft,
    ScoutQueriesDraft,
    SearchQueryDraft,
    utc_now,
)
from papertrail.tools.arxiv import keywords as query_keywords
from papertrail.tools.literature import CandidateStore, PaperRecord
from papertrail.tools.paper_tools import (
    LiteratureSession,
    ToolOutcome,
    docstring_description,
    make_literature_tools,
)

NODE = "scout"
#: Tools whose calls count against the agent's budget (select_papers never does).
COUNTED_TOOLS = frozenset({"search_papers", "search_arxiv", "get_paper"})
#: The words the budget refusal starts with (step 05: "budget used up, call select_papers now").
BUDGET_USED_UP = "budget used up, call select_papers now"
#: A rejected selection may be corrected once; the second attempt is final.
MAX_SELECTION_ATTEMPTS = 2
#: The user message that starts the agent; the brief and the rules are in the system prompt.
AGENT_KICKOFF = "Start now: search for papers on the brief, then register your choice with select_papers."
SERVICE_OF_TOOL = {"search_papers": "semantic_scholar", "search_arxiv": "arxiv", "get_paper": None}
KINDS = ("method", "survey", "evaluation", "dataset", "other")


class ScoutError(RuntimeError):
    """The scout could not produce a valid selection (and there is nothing left to fall back to)."""


# =========================================================================== selection checks
@dataclass(frozen=True)
class SelectedPaper:
    """One paper of a selection: the stored record (with every alias), the model's reason and kind."""

    record: PaperRecord
    reason: str
    kind: str


@dataclass
class Selection:
    """An accepted selection, in the order the model gave it (that order becomes S01, S02 ...)."""

    papers: list[SelectedPaper]
    note: str | None
    warnings: list[str] = field(default_factory=list)
    attempts: int = 1

    def composition(self) -> dict[str, int]:
        return _composition(paper.kind for paper in self.papers)


def _composition(kinds: Iterable[str]) -> dict[str, int]:
    counts = dict.fromkeys(KINDS, 0)
    for kind in kinds:
        counts[kind] = counts.get(kind, 0) + 1
    return counts


@dataclass(frozen=True)
class SelectionCheck:
    """What code found in a selection (``check_selection``).

    ``resolved`` are the choices whose id is in the candidate store, each stored paper once, in the order
    given. ``hard_problems`` make the selection unusable (fewer valid papers than the minimum);
    ``soft_problems`` are worth one correction: too many papers, or the composition rule (SPEC §8) is not
    met.
    """

    resolved: list[SelectedPaper]
    unknown_ids: list[str]
    duplicate_ids: list[str]
    hard_problems: list[str]
    soft_problems: list[str]
    composition: dict[str, int]

    @property
    def problems(self) -> list[str]:
        return [*self.hard_problems, *self.soft_problems]

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid_ids": [p.record.paper_id for p in self.resolved],
            "unknown_ids": self.unknown_ids,
            "duplicate_ids": self.duplicate_ids,
            "composition": self.composition,
            "hard_problems": self.hard_problems,
            "soft_problems": self.soft_problems,
        }


def first_recent_year(now_year: int) -> int:
    """First year that counts as "the last three years": 2024 when the current year is 2026."""
    return now_year - config.SCOUT_RECENT_YEARS + 1


def check_selection(
    draft: PaperSelectionDraft,
    candidates: CandidateStore,
    *,
    min_sources: int,
    max_sources: int,
    now_year: int,
) -> SelectionCheck:
    """Map every chosen id to the candidate store and check the selection rules (SPEC §8, step 05 FAQ).

    Ids the tools never returned are removed (``unknown_ids``), as are repeats of a paper already chosen
    under another id (``duplicate_ids``; a preprint and its published version are one stored paper).
    Composition counts use the model's ``kind`` labels (D-045).
    """
    resolved: list[SelectedPaper] = []
    unknown: list[str] = []
    duplicates: list[str] = []
    seen: set[str] = set()
    for choice in draft.selections:
        record = candidates.get(choice.paper_id)
        if record is None:
            unknown.append(choice.paper_id)
            continue
        if record.paper_id in seen:
            duplicates.append(choice.paper_id)
            continue
        seen.add(record.paper_id)
        resolved.append(SelectedPaper(record=record, reason=choice.reason, kind=choice.kind))
    composition = _composition(p.kind for p in resolved)
    hard: list[str] = []
    soft: list[str] = []
    if len(resolved) < min_sources:
        why = ""
        if unknown:
            why = f" ({len(unknown)} id(s) never appeared in a tool result: {', '.join(unknown)})"
        hard.append(
            f"only {len(resolved)} valid paper(s){why}; select at least {min_sources} papers whose ids "
            "appeared in tool results"
        )
    if len(resolved) > max_sources:
        soft.append(f"{len(resolved)} papers selected; select at most {max_sources}")
    if composition["method"] < config.SCOUT_MIN_METHOD_PAPERS:
        soft.append(
            f"only {composition['method']} method paper(s) (kind 'method'); include at least "
            f"{config.SCOUT_MIN_METHOD_PAPERS} if the results hold them"
        )
    if composition["survey"] + composition["evaluation"] == 0:
        soft.append(
            "no survey or critical evaluation paper; include one if any result is a survey, review or "
            "evaluation of the area, otherwise say in the note that none was found"
        )
    first_recent = first_recent_year(now_year)
    recent_available = sum(1 for r in candidates.records() if r.year is not None and r.year >= first_recent)
    if recent_available and not any(
        p.record.year is not None and p.record.year >= first_recent for p in resolved
    ):
        soft.append(
            f"no paper from {first_recent} or later, although {recent_available} result(s) are that recent; "
            "add one if any is on topic, otherwise say why in the note"
        )
    return SelectionCheck(
        resolved=resolved,
        unknown_ids=unknown,
        duplicate_ids=duplicates,
        hard_problems=hard,
        soft_problems=soft,
        composition=composition,
    )


# =========================================================================== relevance for the venue rule
def _stem(word: str) -> str:
    """Crude stem for keyword matching: "prediction" -> "predict", "prices" -> "pric", "bitcoin" -> "bitc"."""
    return word[: max(4, len(word) - 3)]


def contains_all_keywords(record: PaperRecord, query: str) -> bool:
    """True when the title and abstract contain every keyword of ``query`` (stop words ignored; a keyword
    matches a word that starts with its stem). The scripted scout's measure of "relevant" for the venue
    rule (D-044): a venue-filtered search can return papers that share only a word or two with the query."""
    words = re.findall(r"[0-9a-z]+", f"{record.title} {record.abstract or ''}".lower())
    return all(any(w.startswith(_stem(k)) for w in words) for k in query_keywords(query))


# =========================================================================== the session
def _filters_text(args: dict[str, Any]) -> str:
    parts = []
    if args.get("venue"):
        parts.append(f"venue {args['venue']}")
    if args.get("category"):
        parts.append(f"category {args['category']}")
    if args.get("year_from"):
        parts.append(f"{args['year_from']}–")
    if args.get("date_from"):
        parts.append(f"{args['date_from']}–")
    return f" ({', '.join(parts)})" if parts else ""


_HTTP_RE = re.compile(r"HTTP (\d{3})")
_ATTEMPTS_RE = re.compile(r"after (\d+) attempts")


def short_unavailable_reason(message: str) -> str:
    """ "HTTP 429 after 5 attempts" from a SourceUnavailable message (or the message itself, shortened)."""
    status, attempts = _HTTP_RE.search(message), _ATTEMPTS_RE.search(message)
    if status and attempts:
        return f"HTTP {status.group(1)} after {attempts.group(1)} attempts"
    return message if len(message) <= 120 else message[:117] + "..."


class ScoutSession(LiteratureSession):
    """The literature session of one scout run: candidate store, query log, tool-call budget, selection.

    - ``before_tool`` refuses search and lookup calls once ``max_tool_calls`` have run (``None``: no budget,
      for the scripted scout) with a text that starts with ``ERROR:`` and contains :data:`BUDGET_USED_UP`.
    - ``after_tool`` keeps the query log (query, filters, number returned, ids, cached or live, duration,
      venue handling) and writes one event per call. With a budget it appends a footer to the tool's
      answer: tool calls left and the queries used so far (step 05 FAQ: against repeated queries).
    - :meth:`register_selection` is the ``select_papers`` tool: it checks the selection and either accepts
      it or answers with the problems, once (D-045).

    Thread-safe: LangGraph may run tool calls in worker threads.
    """

    def __init__(
        self,
        *,
        brief: Brief,
        min_sources: int,
        max_sources: int,
        max_tool_calls: int | None = None,
        now_year: int | None = None,
        node: str = NODE,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.brief = brief
        self.min_sources = min_sources
        self.max_sources = max_sources
        self.max_tool_calls = max_tool_calls
        self.now_year = now_year if now_year is not None else utc_now().year
        self.node = node
        self.lock = threading.RLock()
        self.tool_calls_used = 0
        self.query_log: list[dict[str, Any]] = []
        self.selection_attempts: list[dict[str, Any]] = []
        self.selection: Selection | None = None
        self.closed = False  # the selection was rejected for good
        self.notices: list[str] = []  # one-time notes: Semantic Scholar unavailable, venue not applicable
        self._s2_reported = False
        self._venue_reported = False

    @property
    def finished(self) -> bool:
        """True once a selection is registered or finally rejected: the agent loop can end."""
        with self.lock:
            return self.selection is not None or self.closed

    # ------------------------------------------------------------------ events
    def event(
        self, message: str, data: dict[str, Any] | None = None, *, event_type: str = "progress"
    ) -> None:
        if self.store is not None:
            self.store.log_event(self.node, event_type, message, data or {})  # type: ignore[arg-type]

    def _notice(self, message: str, data: dict[str, Any]) -> None:
        self.notices.append(message)
        self.event(message, data)

    # ------------------------------------------------------------------ hooks
    def before_tool(self, tool_name: str, args: dict[str, Any]) -> str | None:
        with self.lock:
            if self.max_tool_calls is None or tool_name not in COUNTED_TOOLS:
                return None
            if self.tool_calls_used >= self.max_tool_calls:
                return (
                    f"ERROR: {BUDGET_USED_UP}. All {self.max_tool_calls} search and lookup calls of this "
                    "session are spent, so this call was not run. Choose from the papers already returned."
                )
            self.tool_calls_used += 1
            return None

    def after_tool(self, outcome: ToolOutcome) -> None:
        with self.lock:
            super().after_tool(outcome)
            entry = self._log_entry(outcome)
            self.query_log.append(entry)
            self._report(outcome, entry)
            if self.max_tool_calls is not None and not outcome.refused:
                outcome.text += self._footer()

    def annotate_last(self, **fields: Any) -> None:
        """Add facts to the newest query-log entry (the scripted scout records its venue decisions)."""
        with self.lock:
            self.query_log[-1].update(fields)

    # ------------------------------------------------------------------ query log
    def _venue_handling(self, outcome: ToolOutcome) -> str | None:
        target = self.brief.target_venue
        if outcome.tool == "search_papers":
            if outcome.args.get("venue"):
                return "applied"
            if target:
                earlier = any(
                    e["tool"] == "search_papers" and e["filters"].get("venue") and not e["refused"]
                    for e in self.query_log
                )
                return "relaxed" if earlier else "not used"
            return None
        if outcome.tool == "search_arxiv" and target:
            return "not applicable on arXiv"
        return None

    def _log_entry(self, outcome: ToolOutcome) -> dict[str, Any]:
        args = outcome.args
        filters = {
            k: args[k]
            for k in ("year_from", "venue", "category", "date_from", "limit")
            if args.get(k) is not None
        }
        return {
            "n": len(self.query_log) + 1,
            "tool": outcome.tool,
            "service": SERVICE_OF_TOOL.get(outcome.tool),
            "query": args.get("query"),
            "paper_id": args.get("paper_id"),
            "filters": filters,
            "sent_query": outcome.sent_query,
            "returned": len(outcome.papers),
            "total": outcome.total,
            "ids": [p.paper_id for p in outcome.papers],
            "from_cache": outcome.from_cache,
            "elapsed_s": outcome.elapsed_s,
            "venue": self._venue_handling(outcome),
            "relaxed_venue": self._venue_handling(outcome) == "relaxed",
            "error": outcome.error,
            "refused": outcome.refused,
        }

    def _report(self, outcome: ToolOutcome, entry: dict[str, Any]) -> None:
        """One readable event per tool call, plus one-time notices."""
        data = {k: entry[k] for k in ("n", "tool", "query", "paper_id", "filters", "returned", "error")}
        data.update({"from_cache": entry["from_cache"], "refused": entry["refused"], "venue": entry["venue"]})
        if outcome.tool in ("search_papers", "search_arxiv"):
            label = "Semantic Scholar" if outcome.tool == "search_papers" else "arXiv"
            what = f"Searching {label}: '{entry['query']}'{_filters_text(entry['filters'])}"
        else:
            what = f"Looking up {entry['paper_id']}"
        if outcome.refused:
            message = f"{what}: not run, the budget of {self.max_tool_calls} tool calls is used up"
        elif outcome.error and outcome.error.startswith("skipped"):
            message = f"{what}: skipped, Semantic Scholar was unavailable earlier in this run"
        elif outcome.error:
            message = f"{what}: failed ({outcome.error})"
        elif outcome.tool == "get_paper":
            if outcome.papers:
                paper = outcome.papers[0]
                message = f"{what}: found, abstract {'yes' if paper.abstract else 'no'}"
            else:
                message = f"{what}: not found"
        else:
            total = f" of {entry['total']} matches" if entry["total"] is not None else ""
            cache = " (from the disk cache)" if entry["from_cache"] else ""
            message = f"{what} → {entry['returned']} results{total}{cache}"
        self.event(message, data)
        if "semantic_scholar" in self.unavailable and not self._s2_reported:
            self._s2_reported = True
            reason = short_unavailable_reason(self.unavailable["semantic_scholar"])
            answered = sum(
                1
                for e in self.query_log
                if e["tool"] == "search_papers" and not e["error"] and not e["refused"]
            )
            scope = (
                f"it answered {answered} search(es) before; the rest of this run uses arXiv only"
                if answered
                else "this run uses arXiv only"
            )
            self._notice(
                f"Semantic Scholar unavailable ({reason}): {scope}",
                {"service": "semantic_scholar", "reason": self.unavailable["semantic_scholar"]},
            )
        if outcome.tool == "search_arxiv" and self.brief.target_venue and not self._venue_reported:
            self._venue_reported = True
            self._notice(
                f"Venue filter {self.brief.target_venue} not applicable on arXiv; searching without it",
                {"venue": self.brief.target_venue},
            )

    def _footer(self) -> str:
        left = max(self.max_tool_calls - self.tool_calls_used, 0) if self.max_tool_calls is not None else 0
        used = []
        for e in self.query_log:
            if e["refused"] or not e["query"]:
                continue
            extra = f", venue {e['filters']['venue']}" if e["filters"].get("venue") else ""
            used.append(f"'{e['query']}' ({e['tool']}{extra})")
        queries = "; ".join(used) if used else "none"
        return f"\n\n[Tool calls left: {left} of {self.max_tool_calls}. Queries used so far: {queries}.]"

    # ------------------------------------------------------------------ selection
    def register_selection(self, draft: PaperSelectionDraft) -> str:
        """``select_papers``: check the selection and accept it, or answer with its problems once."""
        with self.lock:
            if self.selection is not None:
                return "The selection is already registered. Nothing else to do: stop now."
            if self.closed:
                return "The selection was rejected for good; the scripted scout takes over. Stop now."
            attempt = len(self.selection_attempts) + 1
            check = check_selection(
                draft,
                self.candidates,
                min_sources=self.min_sources,
                max_sources=self.max_sources,
                now_year=self.now_year,
            )
            final = attempt >= MAX_SELECTION_ATTEMPTS
            record: dict[str, Any] = {
                "attempt": attempt,
                "ids": [c.paper_id for c in draft.selections],
                "kinds": [c.kind for c in draft.selections],
                "note": draft.note,
                **check.to_dict(),
            }
            if check.hard_problems and final:
                self.closed = True
                record["outcome"] = "rejected"
                text = (
                    "REJECTED: "
                    + "; ".join(check.hard_problems)
                    + ". This was the last attempt: the scripted scout takes over. Stop now."
                )
            elif check.problems and not final:
                record["outcome"] = "returned for correction"
                text = (
                    "NOT ACCEPTED YET. Problems: "
                    + "; ".join(check.problems)
                    + ". Fix them and call select_papers once more with the complete selection (ids only "
                    "from tool results). The next attempt is final."
                )
            else:
                warnings = list(check.soft_problems)
                papers = check.resolved
                if len(papers) > self.max_sources:
                    warnings.append(f"trimmed to the first {self.max_sources} of {len(papers)} papers")
                    papers = papers[: self.max_sources]
                if check.unknown_ids:
                    warnings.append(f"removed ids that no tool returned: {', '.join(check.unknown_ids)}")
                if check.duplicate_ids:
                    warnings.append(
                        f"removed repeats of an already chosen paper: {', '.join(check.duplicate_ids)}"
                    )
                self.selection = Selection(
                    papers=papers, note=draft.note, warnings=warnings, attempts=attempt
                )
                record["outcome"] = "accepted"
                record["warnings"] = warnings
                text = f"Selection registered: {len(papers)} papers. Nothing else to do: stop now."
            self.selection_attempts.append(record)
            composition = ", ".join(f"{n} {k}" for k, n in check.composition.items() if n)
            problems = f": {'; '.join(check.problems)}" if check.problems else ""
            self.event(
                f"select_papers attempt {attempt}: {len(draft.selections)} id(s), "
                f"{len(check.resolved)} valid ({composition or 'none'}) → {record['outcome']}{problems}",
                {"tool": "select_papers", **record},
            )
            return text


def make_select_papers_tool(session: ScoutSession) -> BaseTool:
    """``select_papers`` bound to ``session``; its arguments are :class:`PaperSelectionDraft`."""

    def select_papers(selections: list[PaperChoiceDraft], note: str | None) -> str:
        """Register your final selection of papers; this ends the search.

        When to use: once, at the end, after searching. Choose only papers whose ids appeared in tool
        results in this conversation.

        What you get back: a confirmation, or a list of problems (ids that no tool returned, too few or too
        many papers, a missing survey or evaluation paper, too few method papers, no recent work). In that
        case fix the problems and call select_papers once more with the complete selection; that second
        attempt is final.

        What it does not do: it does not search or look up papers, and it does not accept ids, titles or
        authors that are not in the tool results.
        """
        return session.register_selection(PaperSelectionDraft(selections=selections, note=note))

    return tool(
        "select_papers", description=docstring_description(select_papers), args_schema=PaperSelectionDraft
    )(select_papers)


# =========================================================================== scripted scout
@dataclass
class ScriptedOutcome:
    queries: list[SearchQueryDraft]
    selection: Selection
    calls: list[CallRecord]


def format_candidates(records: Iterable[PaperRecord]) -> str:
    """Candidate lines for ``scout_rank``: id | year | venue | citations | title | abstract excerpt."""
    lines = []
    limit = config.SCOUT_RANK_ABSTRACT_CHARS
    for r in records:
        venue = r.venue or ("arXiv preprint" if r.source_db == "arxiv" else "unknown")
        year = r.year if r.year is not None else "unknown"
        cites = r.citation_count if r.citation_count is not None else "unknown"
        if r.abstract:
            excerpt = r.abstract if len(r.abstract) <= limit else r.abstract[:limit].rstrip() + "..."
        else:
            excerpt = "no abstract"
        lines.append(f"{r.paper_id} | {year} | {venue} | {cites} | {r.title} | {excerpt}")
    return "\n".join(lines)


def _unique_queries(queries: Iterable[SearchQueryDraft]) -> list[SearchQueryDraft]:
    seen: set[str] = set()
    unique = []
    for q in queries:
        key = " ".join(q.query.lower().split())
        if key not in seen:
            seen.add(key)
            unique.append(q)
    return unique


def _run_query(session: ScoutSession, tools: dict[str, BaseTool], query: SearchQueryDraft) -> None:
    """Run one proposed query (SPEC §8): Semantic Scholar with the venue first where asked and possible,
    without it when that gives fewer than ``SCOUT_VENUE_MIN_RELEVANT`` relevant results; arXiv when the
    query was meant for arXiv or Semantic Scholar is unavailable."""
    brief = session.brief
    limit = config.TOOL_DEFAULT_LIMIT
    wants_s2 = query.source == "s2"
    s2_usable = "search_papers" in tools and "semantic_scholar" not in session.unavailable
    if wants_s2 and s2_usable:
        venue = brief.target_venue
        args: dict[str, Any] = {"query": query.query, "year_from": brief.year_from, "limit": limit}
        if venue:
            tools["search_papers"].invoke({**args, "venue": venue})
            first = session.outcomes[-1]
            if first.error is None:
                relevant = sum(contains_all_keywords(p, query.query) for p in first.papers)
                session.annotate_last(relevant=relevant)
                if relevant >= config.SCOUT_VENUE_MIN_RELEVANT:
                    return
                tools["search_papers"].invoke(args)
                why = (
                    f"the {venue} search gave {relevant} relevant result(s) of {len(first.papers)} "
                    f"(fewer than {config.SCOUT_VENUE_MIN_RELEVANT}; relevant = title and abstract contain "
                    "every query keyword)"
                )
                session.annotate_last(venue="relaxed", relaxed_venue=True, relaxed_because=why)
                session.event(f"Venue {venue} relaxed for '{query.query}': {why}", {"query": query.query})
                if session.outcomes[-1].error is None:
                    return
        else:
            tools["search_papers"].invoke(args)
            if session.outcomes[-1].error is None:
                return
    # arXiv: the query was meant for it, or Semantic Scholar is off, unavailable or failed for this query.
    date_from = str(brief.year_from) if brief.year_from else None
    tools["search_arxiv"].invoke({"query": query.query, "date_from": date_from, "limit": limit})
    if wants_s2:
        session.annotate_last(
            note="proposed for Semantic Scholar; run on arXiv because Semantic Scholar was not usable"
        )
    outcome = session.outcomes[-1]
    words = query_keywords(query.query)
    if (
        outcome.error is None
        and len(outcome.papers) < config.SCOUT_ARXIV_BROADEN_BELOW
        and len(words) > config.SCOUT_ARXIV_BROADEN_TO
    ):
        shorter = " ".join(words[: config.SCOUT_ARXIV_BROADEN_TO])
        why = (
            f"'{query.query}' found {len(outcome.papers)} paper(s) on arXiv, where every keyword must be in "
            f"the abstract; run again with its first {config.SCOUT_ARXIV_BROADEN_TO} keywords"
        )
        tools["search_arxiv"].invoke({"query": shorter, "date_from": date_from, "limit": limit})
        session.annotate_last(broadened_from=query.query, broadened_because=why)
        session.event(
            f"Broadened '{query.query}' to '{shorter}': {why}", {"query": query.query, "to": shorter}
        )


def scripted_scout(session: ScoutSession, gateway: LLMGateway, *, node: str = NODE) -> ScriptedOutcome:
    """The scripted scout (module docstring). Raises :class:`ScoutError` when no usable selection results."""
    brief = session.brief
    variables = {"area": brief.area, "given_idea": brief.given_idea}
    proposed, queries_call = gateway.call_structured(
        "judge", "scout_queries", variables, ScoutQueriesDraft, node=node
    )
    queries = _unique_queries(proposed.queries)  # type: ignore[attr-defined]
    if not queries:
        raise ScoutError("scout_queries returned no queries")
    session.event(
        f"Scripted scout: {len(queries)} queries proposed: "
        + "; ".join(f"'{q.query}' ({q.source})" for q in queries),
        {"queries": [q.model_dump() for q in queries]},
    )
    tools = {t.name: t for t in make_literature_tools(session)}
    for query in queries:
        _run_query(session, tools, query)
    records = session.candidates.records()
    if not records:
        raise ScoutError("no query returned any paper (see search_log.json)")
    rank_variables = {
        "min_sources": session.min_sources,
        "max_sources": session.max_sources,
        "area": brief.area,
        "given_idea": brief.given_idea,
        "candidates": format_candidates(records),
    }
    session.event(f"Ranking {len(records)} candidates (scout_rank)", {"candidates": len(records)})
    draft, rank_call = gateway.call_structured(
        "judge", "scout_rank", rank_variables, PaperSelectionDraft, node=node
    )
    check = check_selection(
        draft,  # type: ignore[arg-type]
        session.candidates,
        min_sources=session.min_sources,
        max_sources=session.max_sources,
        now_year=session.now_year,
    )
    record: dict[str, Any] = {
        "attempt": 1,
        "ids": [c.paper_id for c in draft.selections],  # type: ignore[attr-defined]
        "kinds": [c.kind for c in draft.selections],  # type: ignore[attr-defined]
        "note": draft.note,  # type: ignore[attr-defined]
        **check.to_dict(),
    }
    if check.hard_problems:
        record["outcome"] = "rejected"
        session.selection_attempts.append(record)
        raise ScoutError("scout_rank selection unusable: " + "; ".join(check.hard_problems))
    warnings = list(check.soft_problems)
    papers = check.resolved
    if len(papers) > session.max_sources:
        warnings.append(f"trimmed to the first {session.max_sources} of {len(papers)} papers")
        papers = papers[: session.max_sources]
    if check.unknown_ids:
        warnings.append(f"removed ids that were not among the candidates: {', '.join(check.unknown_ids)}")
    if check.duplicate_ids:
        warnings.append(f"removed repeats of an already chosen paper: {', '.join(check.duplicate_ids)}")
    selection = Selection(papers=papers, note=draft.note, warnings=warnings, attempts=1)  # type: ignore[attr-defined]
    record.update(outcome="accepted", warnings=warnings)
    session.selection_attempts.append(record)
    session.selection = selection
    composition = ", ".join(f"{n} {k}" for k, n in selection.composition().items() if n)
    session.event(
        f"scout_rank selected {len(papers)} papers ({composition})"
        + (f"; warnings: {'; '.join(warnings)}" if warnings else ""),
        {"tool": "scout_rank", **record},
    )
    return ScriptedOutcome(queries=queries, selection=selection, calls=[queries_call, rank_call])


# =========================================================================== agent scout
@dataclass
class AgentOutcome:
    """What the agent run produced. ``selection`` is None when the agent failed; ``failure`` says why."""

    selection: Selection | None
    failure: str | None
    failure_kind: Literal["recursion_limit", "no_selection", "rejected", "model_error"] | None
    turns: list[AgentTurn]
    transcript: list[dict[str, Any]]
    stopped_by_code: bool
    elapsed_s: float


def agent_scout(
    session: ScoutSession,
    gateway: LLMGateway,
    *,
    chat_model: Any = None,
    recursion_limit: int = config.SCOUT_AGENT_RECURSION_LIMIT,
    node: str = NODE,
) -> AgentOutcome:
    """Run the scout agent (module docstring). Never raises for the agent's own failures (step limit, no
    selection, rejected selection, a failed model call): they come back as ``failure`` so that the caller
    can fall back. :class:`~papertrail.llm.BudgetExceeded` and configuration errors are raised."""
    from langchain.agents import create_agent
    from langgraph.errors import GraphRecursionError

    brief = session.brief
    if session.max_tool_calls is None:
        raise ValueError("the agent scout needs a tool-call budget (max_tool_calls)")
    system_prompt = load_prompt("scout_agent").render(
        {
            "area": brief.area,
            "given_idea": brief.given_idea,
            "target_venue": brief.target_venue,
            "year_from": brief.year_from,
            "min_sources": session.min_sources,
            "max_sources": session.max_sources,
            "max_tool_calls": session.max_tool_calls,
        }
    )
    tools = [*make_literature_tools(session), make_select_papers_tool(session)]

    def on_turn(turn: AgentTurn) -> None:
        calls = ", ".join(f"{c['name']}({_args_text(c['args'])})" for c in turn.tool_calls) or "no tool call"
        cost = "cache hit, $0" if turn.record.cache_hit else f"${turn.record.cost_usd:.4f}"
        session.event(
            f"Agent turn {turn.number} ({cost}): {calls}",
            {
                "turn": turn.number,
                "tool_calls": turn.tool_calls,
                "text": turn.text[:500],
                "cost_usd": turn.record.cost_usd,
                "cache_hit": turn.record.cache_hit,
                "cache_key": turn.record.cache_key,
            },
        )

    booking = GatewayBookingMiddleware(
        gateway,
        prompt_id="scout_agent",
        role="agent",
        node=node,
        stop_when=lambda: session.finished,
        on_turn=on_turn,
    )
    model = chat_model if chat_model is not None else gateway.agent_chat_model("agent")
    agent = create_agent(model, tools=tools, system_prompt=system_prompt, middleware=[booking])
    session.event(
        f"Scout agent started: select {session.min_sources}-{session.max_sources} papers with at most "
        f"{session.max_tool_calls} tool calls (step limit {recursion_limit})",
        {"tools": [t.name for t in tools], "recursion_limit": recursion_limit},
    )
    started = time.monotonic()
    final_messages = None
    failure: str | None = None
    failure_kind: Any = None
    try:
        result = agent.invoke(
            {"messages": [HumanMessage(content=AGENT_KICKOFF)]}, config={"recursion_limit": recursion_limit}
        )
        final_messages = result["messages"]
    except GraphRecursionError:
        failure_kind = "recursion_limit"
        failure = (
            f"the agent hit the step limit (recursion_limit={recursion_limit}) after {len(booking.turns)} "
            f"model turns and {session.tool_calls_used} counted tool calls without a registered selection"
        )
    except LLMCallError as exc:
        failure_kind = "model_error"
        failure = f"a model call of the agent failed: {exc}"
    if failure is None and session.selection is None:
        if session.closed:
            failure_kind = "rejected"
            last = session.selection_attempts[-1]
            failure = "the agent's selection was rejected twice: " + "; ".join(last["hard_problems"])
        else:
            failure_kind = "no_selection"
            attempts = len(session.selection_attempts)
            failure = (
                f"the agent stopped after {len(booking.turns)} model turns without a registered selection "
                f"({attempts} select_papers attempt(s))"
            )
    if session.selection is not None:
        failure, failure_kind = None, None
    return AgentOutcome(
        selection=session.selection,
        failure=failure,
        failure_kind=failure_kind,
        turns=booking.turns,
        transcript=booking.transcript(final_messages),
        stopped_by_code=booking.stopped,
        elapsed_s=round(time.monotonic() - started, 3),
    )


def _args_text(args: dict[str, Any]) -> str:
    if "selections" in args:
        return f"{len(args.get('selections') or [])} papers"
    shown = []
    for key, value in args.items():
        if value is None:
            continue
        shown.append(f"{key}={value!r}" if key != "query" else repr(value))
    return ", ".join(shown)
