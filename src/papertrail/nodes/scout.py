"""``scout`` stage (SPEC §8): select 6-12 sources for the brief and archive how they were found.

Runs the agent scout or the scripted scout (``papertrail.agents.scout``). When the agent fails (step
limit, no ``select_papers`` call, a selection rejected twice, a failed model call) the scripted scout takes
over with a fresh session, the reason is logged as an event and a failure case (``agent_fallback``) is
appended to ``eval/failures.jsonl``. Budget and configuration errors are not fallbacks: they stop the stage.

Artefacts (paths relative to the run folder):

- ``sources.json``: the selected papers as ``Source`` records, keyed S01, S02 ... in selection order;
- ``search_log.json``: every query (tool, filters, results, ids, cache, time, venue handling), which
  services answered, how the target venue was handled, the selection attempts and checks, the agent's
  turns and the fallback, if any;
- ``candidates.json``: every paper the producing session's tools returned, the pool that the selected ids
  were checked against;
- ``scout_agent_messages.json``: the agent's whole conversation (agent runs only).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from papertrail import config
from papertrail.agents.scout import (
    AgentOutcome,
    ScoutSession,
    Selection,
    agent_scout,
    scripted_scout,
    short_unavailable_reason,
)
from papertrail.llm import LLMGateway, load_prompt
from papertrail.schemas import Brief, CallRecord, RunMode, Source, make_source_key
from papertrail.store import (
    BRIEF_FILE,
    CALLS_FILE,
    RunStore,
    append_failure_once,
    input_hash,
)
from papertrail.tools.arxiv import ArxivClient
from papertrail.tools.literature import PaperRecord
from papertrail.tools.scholar import ScholarClient

STAGE = "scout"
STAGE_VERSION = 1
SOURCES_FILE = "sources.json"
SEARCH_LOG_FILE = "search_log.json"
CANDIDATES_FILE = "candidates.json"
AGENT_MESSAGES_FILE = "scout_agent_messages.json"
SCOUT_PROMPTS = ("scout_agent", "scout_queries", "scout_rank")


@dataclass(frozen=True)
class ScoutOptions:
    """``scout``: which variant; ``mode``: selection size and tool budget (``config.MODE_PARAMS``);
    ``use_s2``: ask Semantic Scholar at all (it is switched off only on request)."""

    scout: Literal["agent", "scripted"] = "agent"
    mode: RunMode = "full"
    use_s2: bool = True
    recursion_limit: int = config.SCOUT_AGENT_RECURSION_LIMIT


@dataclass
class ScoutStageResult:
    sources: list[Source]
    search_log: dict[str, Any]
    reused: bool


SessionFactory = Callable[..., ScoutSession]


def default_session_factory(*, use_s2: bool, **kwargs: Any) -> ScoutSession:
    """A session with the real clients and the project's disk caches."""
    return ScoutSession(arxiv=ArxivClient(), scholar=ScholarClient() if use_s2 else None, **kwargs)


def session_factory_after_outage(base: SessionFactory, reason: str, *, found_in: str) -> SessionFactory:
    """Run-level memo of a Semantic Scholar outage (D-080): sessions made by the returned factory treat
    Semantic Scholar as unavailable from their start, for the ``reason`` an earlier stage of the same run
    (``found_in``) recorded, so a later stage goes straight to arXiv instead of waiting through the back-off
    again (about 45 s without a key, B-001). Each new session says so in one event of its stage."""

    def factory(*, use_s2: bool, **kwargs: Any) -> ScoutSession:
        session = base(use_s2=use_s2, **kwargs)
        if session.scholar is not None and "semantic_scholar" not in session.unavailable:
            session.unavailable["semantic_scholar"] = reason
            store = kwargs.get("store")
            if store is not None:
                why = short_unavailable_reason(reason)
                store.log_event(
                    kwargs.get("node", STAGE),
                    "progress",
                    f"Semantic Scholar was unavailable earlier in this run ({why}, found by the {found_in} "
                    "stage), so these searches go straight to arXiv instead of waiting for it again.",
                    {"service": "semantic_scholar", "reason": reason, "found_in": found_in},
                )
        return session

    return factory


def scout_input_hash(brief: Brief, options: ScoutOptions, gateway: LLMGateway) -> str:
    """Everything the scout's outcome depends on, apart from the services' answers."""
    params = config.mode_params(options.mode)
    prompts = {}
    for prompt_id in SCOUT_PROMPTS:
        prompt = load_prompt(prompt_id)
        prompts[prompt_id] = f"{prompt.ref}:{prompt.sha256}"
    return input_hash(
        stage=STAGE,
        stage_version=STAGE_VERSION,
        brief=brief,
        scout=options.scout,
        mode=options.mode,
        use_s2=options.use_s2,
        recursion_limit=options.recursion_limit,
        min_sources=params.min_sources,
        max_sources=params.max_sources,
        tool_calls=params.scout_tool_calls,
        venue_min_relevant=config.SCOUT_VENUE_MIN_RELEVANT,
        min_method_papers=config.SCOUT_MIN_METHOD_PAPERS,
        recent_years=config.SCOUT_RECENT_YEARS,
        rank_abstract_chars=config.SCOUT_RANK_ABSTRACT_CHARS,
        prompts=prompts,
        models={"agent": gateway.model_for("agent"), "judge": gateway.model_for("judge")},
    )


def stage_calls(store: RunStore, stage: str) -> list[CallRecord]:
    """The run's ledger lines of one stage."""
    return [c for c in store.read_jsonl(CALLS_FILE, CallRecord, missing_ok=True) if c.node == stage]


# =========================================================================== summaries for the log
def services_summary(sessions: list[ScoutSession]) -> dict[str, Any]:
    """Which services answered. "arXiv only" is said only when Semantic Scholar answered no search at all;
    when it answered some before it became unavailable, the note says how many."""
    entries = [e for s in sessions for e in s.query_log]
    unavailable = next(
        (s.unavailable["semantic_scholar"] for s in sessions if "semantic_scholar" in s.unavailable), None
    )
    answered = sum(1 for e in entries if e["tool"] == "search_papers" and not e["error"] and not e["refused"])
    if any(s.scholar is None for s in sessions):
        s2 = "switched off"
    elif unavailable and answered:
        s2 = f"used for {answered} search(es), then unavailable ({short_unavailable_reason(unavailable)})"
    elif unavailable:
        s2 = f"unavailable ({short_unavailable_reason(unavailable)})"
    elif answered:
        s2 = f"used for {answered} search(es)"
    else:
        s2 = "not asked"
    arxiv = "used" if any(e["tool"] == "search_arxiv" and not e["refused"] for e in entries) else "not asked"
    note = None
    if unavailable and answered:
        reason = short_unavailable_reason(unavailable)
        note = (
            f"Semantic Scholar answered {answered} search(es), then became unavailable ({reason}): the "
            "remaining searches used arXiv only."
        )
    elif unavailable:
        reason = short_unavailable_reason(unavailable)
        note = f"Semantic Scholar was unavailable ({reason}): this run used arXiv only."
    elif s2 == "switched off":
        note = "Semantic Scholar was switched off: this run used arXiv only."
    return {
        "semantic_scholar": s2,
        "semantic_scholar_searches_answered": answered,
        "arxiv": arxiv,
        "single_source_note": note,
        "s2_error": unavailable,
    }


def venue_summary(brief: Brief, session: ScoutSession) -> dict[str, Any]:
    target = brief.target_venue
    if not target:
        return {"target": None, "status": "not requested", "note": None}
    entries = session.query_log
    applied = [
        e
        for e in entries
        if e["tool"] == "search_papers" and e["filters"].get("venue") and not e["error"] and not e["refused"]
    ]
    relaxed = [e for e in entries if e.get("relaxed_venue")]
    if relaxed:
        status = "relaxed"
        note = (
            f"Searched Semantic Scholar with venue {target} first, then without it "
            f"({len(applied)} venue-filtered search(es), {len(relaxed)} repeated without the venue)."
        )
    elif applied:
        status = "applied"
        note = f"{len(applied)} Semantic Scholar search(es) used venue {target}; none was relaxed."
    else:
        status = "not applied"
        if "semantic_scholar" in session.unavailable or session.scholar is None:
            note = (
                f"Venue {target} could not be applied: Semantic Scholar was not usable and arXiv has no "
                "venues."
            )
        else:
            note = f"No Semantic Scholar search used venue {target}."
    return {"target": target, "status": status, "note": note}


def _selection_log(selection: Selection, sources: list[Source], session: ScoutSession) -> dict[str, Any]:
    return {
        "attempts": session.selection_attempts,
        "note": selection.note,
        "warnings": selection.warnings,
        "composition": selection.composition(),
        "papers": [
            {
                "key": source.key,
                "paper_id": paper.record.paper_id,
                "aliases": list(paper.record.aliases),
                "kind": paper.kind,
                "year": source.year,
                "title": source.title,
                "reason": paper.reason,
            }
            for paper, source in zip(selection.papers, sources, strict=True)
        ],
    }


def _agent_log(
    outcome: AgentOutcome, session: ScoutSession, *, recursion_limit: int, fell_back: bool
) -> dict:
    log: dict[str, Any] = {
        "model_turns": len(outcome.turns),
        "tool_calls_used": session.tool_calls_used,
        "tool_calls_budget": session.max_tool_calls,
        "recursion_limit": recursion_limit,
        "stopped_by_code_after_selection": outcome.stopped_by_code,
        "elapsed_s": outcome.elapsed_s,
        "failure": outcome.failure,
        "failure_kind": outcome.failure_kind,
        "transcript_file": AGENT_MESSAGES_FILE,
        "turns": [
            {
                "turn": t.number,
                "tool_calls": t.tool_calls,
                "text": t.text,
                "cost_usd": t.record.cost_usd,
                "cache_hit": t.record.cache_hit,
                "status": t.record.status,
                "input_tokens": t.record.input_tokens,
                "cached_input_tokens": t.record.cached_input_tokens,
                "output_tokens": t.record.output_tokens,
            }
            for t in outcome.turns
        ],
    }
    if fell_back:  # the agent's own search; the top-level "queries" are then the scripted scout's
        log["queries"] = session.query_log
        log["selection_attempts"] = session.selection_attempts
        log["candidates"] = len(session.candidates)
    return log


# =========================================================================== the stage
def run_scout(
    store: RunStore,
    gateway: LLMGateway,
    options: ScoutOptions | None = None,
    *,
    session_factory: SessionFactory | None = None,
    chat_model: Any = None,
) -> ScoutStageResult:
    """Run (or reuse) the scout stage of ``store``'s run. ``session_factory(use_s2=..., **session_kwargs)``
    builds the literature sessions (tests inject offline clients); ``chat_model`` replaces the gateway's
    agent model (tests). Raises :class:`~papertrail.agents.scout.ScoutError` when even the scripted scout
    finds no usable selection."""
    options = options or ScoutOptions()
    brief = store.read_json(BRIEF_FILE, Brief)
    params = config.mode_params(options.mode)
    gateway = gateway.bind(store=store, node=STAGE)
    h = scout_input_hash(brief, options, gateway)
    reuse = store.check_reuse(STAGE, input_hash=h)
    if reuse.reusable:
        sources = store.read_json(SOURCES_FILE, list[Source])
        store.log_event(STAGE, "progress", f"Reusing the archived scout results: {reuse.reason}")
        return ScoutStageResult(sources=sources, search_log=store.read_json(SEARCH_LOG_FILE), reused=True)
    store.stage_started(STAGE, input_hash=h)
    store.log_event(
        STAGE,
        "start",
        f"Scout ({options.scout}) started: select {params.min_sources}-{params.max_sources} papers",
        {"scout": options.scout, "mode": options.mode},
    )
    started = time.monotonic()
    factory = session_factory or default_session_factory
    sessions: list[ScoutSession] = []

    def new_session(
        max_tool_calls: int | None, *, known_unavailable: dict[str, str] | None = None
    ) -> ScoutSession:
        session = factory(
            use_s2=options.use_s2,
            brief=brief,
            min_sources=params.min_sources,
            max_sources=params.max_sources,
            max_tool_calls=max_tool_calls,
            store=store,
            task_id=brief.task_id,
        )
        if known_unavailable:
            session.unavailable.update(known_unavailable)
        sessions.append(session)
        return session

    try:
        agent_session: ScoutSession | None = None
        agent_outcome: AgentOutcome | None = None
        fallback: dict[str, Any] | None = None
        scripted_queries: list[dict[str, Any]] | None = None
        outputs = [SOURCES_FILE, SEARCH_LOG_FILE, CANDIDATES_FILE]
        if options.scout == "agent":
            agent_session = new_session(params.scout_tool_calls)
            agent_outcome = agent_scout(
                agent_session, gateway, chat_model=chat_model, recursion_limit=options.recursion_limit
            )
            store.write_json(AGENT_MESSAGES_FILE, agent_outcome.transcript)
            outputs.append(AGENT_MESSAGES_FILE)
            for attempt in agent_session.selection_attempts:
                if attempt["unknown_ids"]:
                    append_failure_once(
                        stage=STAGE,
                        type="other",
                        severity=1,
                        summary=(
                            f"scout agent, select_papers attempt {attempt['attempt']}: ids that no tool "
                            f"returned were removed: {', '.join(attempt['unknown_ids'])}"
                        ),
                        detected_by="runtime",
                        run_id=store.run_id,
                        task_id=brief.task_id,
                        evidence_path=f"runs/{store.run_id}/{SEARCH_LOG_FILE}",
                    )
            if agent_outcome.selection is None:
                failure = append_failure_once(
                    stage=STAGE,
                    type="agent_fallback",
                    severity=2,
                    summary=f"scout agent fell back to the scripted scout: {agent_outcome.failure}",
                    detected_by="runtime",
                    run_id=store.run_id,
                    task_id=brief.task_id,
                    evidence_path=f"runs/{store.run_id}/{AGENT_MESSAGES_FILE}",
                )
                fallback = {
                    "reason": agent_outcome.failure,
                    "kind": agent_outcome.failure_kind,
                    "failure_id": failure["id"] if failure else "already in eval/failures.jsonl",
                }
                store.log_event(
                    STAGE,
                    "progress",
                    f"Agent fallback: {agent_outcome.failure}; running the scripted scout instead",
                    fallback,
                )
        if options.scout == "scripted" or fallback is not None:
            known = dict(agent_session.unavailable) if agent_session is not None else None
            scripted_session = new_session(None, known_unavailable=known)
            scripted = scripted_scout(scripted_session, gateway)
            scripted_queries = [q.model_dump() for q in scripted.queries]
            producing, used = scripted_session, "scripted"
        else:
            assert agent_session is not None
            producing, used = agent_session, "agent"
        selection = producing.selection
        assert selection is not None
        sources = [
            paper.record.to_source(make_source_key(n), selected_reason=paper.reason)
            for n, paper in enumerate(selection.papers, start=1)
        ]
        elapsed = round(time.monotonic() - started, 3)
        calls = stage_calls(store, STAGE)
        search_log: dict[str, Any] = {
            "stage_version": STAGE_VERSION,
            "requested_scout": options.scout,
            "used_scout": used,
            "fallback": fallback,
            "mode": options.mode,
            "brief": {
                "task_id": brief.task_id,
                "area": brief.area,
                "given_idea": brief.given_idea,
                "target_venue": brief.target_venue,
                "year_from": brief.year_from,
            },
            "limits": {
                "min_sources": params.min_sources,
                "max_sources": params.max_sources,
                "agent_tool_calls": params.scout_tool_calls if options.scout == "agent" else None,
                "agent_recursion_limit": options.recursion_limit if options.scout == "agent" else None,
            },
            "services": services_summary(sessions),
            "venue": venue_summary(brief, producing),
            "notices": [n for s in sessions for n in s.notices],
            "scripted_queries": scripted_queries,
            "queries": producing.query_log,
            "candidates": len(producing.candidates),
            "selection": _selection_log(selection, sources, producing),
            "agent": (
                _agent_log(
                    agent_outcome,
                    agent_session,  # type: ignore[arg-type]
                    recursion_limit=options.recursion_limit,
                    fell_back=fallback is not None,
                )
                if agent_outcome is not None
                else None
            ),
            "cost_usd": round(sum(c.cost_usd for c in calls), 6),
            "model_calls": len(calls),
            "cache_hits": sum(c.cache_hit for c in calls),
            "elapsed_s": elapsed,
        }
        store.write_json(SOURCES_FILE, sources, schema=list[Source])
        store.write_json(CANDIDATES_FILE, producing.candidates.records(), schema=list[PaperRecord])
        store.write_json(SEARCH_LOG_FILE, search_log)
    except Exception as exc:
        store.stage_failed(STAGE, error=f"{type(exc).__name__}: {exc}"[:1000], input_hash=h)
        store.log_event(STAGE, "error", f"Scout failed: {type(exc).__name__}: {exc}"[:2000])
        raise
    finally:
        for session in sessions:
            session.close()
    store.stage_done(STAGE, input_hash=h, outputs=outputs)
    listing = "; ".join(f"{s.key} {s.title[:60]}" for s in sources)
    store.log_event(
        STAGE,
        "end",
        f"Scout ({used}) selected {len(sources)} sources in {elapsed:.0f} s for "
        f"${search_log['cost_usd']:.4f}: {listing}",
        {"used_scout": used, "sources": [s.key for s in sources], "fallback": fallback is not None},
    )
    return ScoutStageResult(sources=sources, search_log=search_log, reused=False)
