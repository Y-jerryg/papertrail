"""``uv run papertrail ideate --run-id <id> [--auto | --choice N]`` (SPEC §11; build step 06).

Continues a run that has finished the scout and read stages (``papertrail scout``): runs or reuses the ideate
stage (candidates and their novelty checks), prints the candidates, and records a choice with the pick_idea
stage. The choice comes from ``--auto`` (the rule in :mod:`papertrail.nodes.pick_idea`), from
``--choice N``, or from a question in the terminal. The question is asked only when standard input is an
interactive terminal; otherwise, and at end of input, the command stops with a message instead of waiting
(D-052). A choice already recorded for the same candidates is kept unless ``--choice`` names another one.
"""

from __future__ import annotations

import sys
import time
from typing import Any, TextIO

from papertrail.llm import BudgetExceeded, LLMError, LLMGateway
from papertrail.nodes import run_data
from papertrail.nodes.ideate import IdeateError, IdeateOptions, IdeateStageResult, run_ideate
from papertrail.nodes.pick_idea import (
    ChoiceAnswer,
    ChoiceRequest,
    Decider,
    InvalidChoice,
    NoIdeaPicked,
    PickResult,
    auto_decider,
    choice_request,
    fixed_decider,
    parse_choice,
    recorded_choice,
    run_pick_idea,
)
from papertrail.nodes.read import ReadError
from papertrail.nodes.scout import SessionFactory
from papertrail.schemas import CallRecord, Idea, Source
from papertrail.store import CALLS_FILE, ArchiveError, RunStore

#: How often the terminal prompt asks again after an answer it cannot use.
MAX_PROMPT_ATTEMPTS = 3
NON_INTERACTIVE_HINT = "use --auto or pass --choice N"


class ChoiceNotGiven(RuntimeError):
    """No answer could be read from the terminal (not interactive, end of input, or the person quit)."""


# =========================================================================== printing
def _wrap(label: str, text: str, out: TextIO, width: int = 100) -> None:
    import textwrap

    lines = textwrap.wrap(" ".join(text.split()), width=width - len(label) - 4) or [""]
    print(f"    {label}{lines[0]}", file=out)
    for line in lines[1:]:
        print(f"    {' ' * len(label)}{line}", file=out)


def print_candidates(
    ideas: list[Idea], sources: list[Source], report: dict[str, Any], novelty: dict[str, Any], out: TextIO
) -> None:
    by_key = {s.key: s for s in sources}
    warnings = {item["id"]: item.get("warnings", []) for item in report.get("ideas", [])}
    novelty_notes = {item["idea_id"]: item.get("warnings", []) for item in novelty.get("ideas", [])}
    for number, idea in enumerate(ideas, start=1):
        print("", file=out)
        origin = {
            "user_given": " (the user's idea, restated)",
            "user_refined": " (variant of the user's idea)",
        }
        print(f"[{number}] {idea.id}  {idea.title}{origin.get(idea.origin, '')}", file=out)
        _wrap("Claim: ", idea.one_line, out)
        _wrap("Gap: ", f"{idea.gap} (evidence: {', '.join(idea.gap_evidence_ids)})", out)
        check = idea.novelty
        if check is None:
            print("    Novelty: not checked", file=out)
            continue
        score = f"{check.score}/5" if check.score is not None else "no score"
        _wrap(
            "Novelty: ",
            f"{check.status}, score {score}; queries: " + ", ".join(f"'{q}'" for q in check.queries),
            out,
        )
        if check.closest_prior:
            for position, key in enumerate(check.closest_prior):
                source = by_key.get(key)
                if source is None:
                    text = f"{key} (not among the run's sources)"
                else:
                    added = ", added by the novelty check" if key in novelty.get("new_sources", []) else ""
                    year = source.year if source.year is not None else "year unknown"
                    text = f"{key} ({year}{added}) {source.title}"
                _wrap("Closest prior: " if position == 0 else "               ", text, out)
        else:
            print("    Closest prior: none named", file=out)
        _wrap("Rationale: ", check.rationale, out)
        for warning in [*warnings.get(idea.id, []), *novelty_notes.get(idea.id, [])]:
            _wrap("Warning: ", warning, out)


def _calls_since(store: RunStore, start: int) -> list[CallRecord]:
    return store.read_jsonl(CALLS_FILE, CallRecord, missing_ok=True)[start:]


# =========================================================================== the terminal prompt
def terminal_decider(stdin: TextIO, out: TextIO) -> Decider:
    """Ask in the terminal. End of input (or "q") raises :class:`ChoiceNotGiven`; an idea judged
    likely_already_done needs a "y" to confirm."""

    def ask(prompt: str) -> str:
        print(prompt, end="", file=out, flush=True)
        line = stdin.readline()
        if line == "":
            print("", file=out)
            raise ChoiceNotGiven(f"no answer (end of input): {NON_INTERACTIVE_HINT}")
        return line.strip()

    def decide(request: ChoiceRequest) -> ChoiceAnswer:
        auto = request.auto.idea_id
        hint = f" (Enter = {auto}, the --auto pick)" if auto else ""
        for _ in range(MAX_PROMPT_ATTEMPTS):
            answer = ask(
                f"Pick an idea: {', '.join(request.options)} or 1-{len(request.ideas)}{hint}; q to stop: "
            )
            if answer.lower() in {"q", "quit"}:
                raise ChoiceNotGiven(f"stopped without a choice: {NON_INTERACTIVE_HINT} later")
            if not answer and auto:
                answer = auto
            try:
                idea_id = parse_choice(answer, request)
            except InvalidChoice as exc:
                print(f"  {exc}", file=out)
                continue
            idea = request.idea(idea_id)
            if idea.novelty is not None and idea.novelty.status == "likely_already_done":
                confirm = ask(
                    f"  {idea_id} was judged likely_already_done: the paper would have to present it as a "
                    "re-examination and must not claim novelty. Pick it anyway? [y/N]: "
                )
                if confirm.lower() not in {"y", "yes"}:
                    continue
            return ChoiceAnswer(
                idea_id=idea_id,
                chosen_by="user",
                method="terminal",
                reason="picked by the user in the terminal",
            )
        raise ChoiceNotGiven(f"no usable answer after {MAX_PROMPT_ATTEMPTS} tries: {NON_INTERACTIVE_HINT}")

    return decide


# =========================================================================== the command
def _prerequisites(store: RunStore) -> str | None:
    stages = store.read_manifest().stage_status
    missing = [name for name in ("scout", "read") if name not in stages or stages[name].status != "done"]
    if missing:
        return (
            f"run {store.run_id} has not finished the {' and '.join(missing)} stage(s); run "
            "`papertrail scout --brief <task file>` first and use the run id it prints"
        )
    for name in (run_data.SOURCES_FILE, run_data.EVIDENCE_FILE):
        if not store.exists(name):
            return f"run {store.run_id} has no {name}; run `papertrail scout` first"
    return None


def run_ideate_command(
    run_id: str,
    *,
    auto: bool = False,
    choice: str | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
    stdin: TextIO | None = None,
    interactive: bool | None = None,
    gateway: LLMGateway | None = None,
    session_factory: SessionFactory | None = None,
    options: IdeateOptions | None = None,
) -> int:
    """Returns 0 when an idea is chosen (or was already), 1 when a stage failed or nothing was picked
    (the message says why and what to do), 2 on unusable input (unknown run, missing stages, a bad
    ``--choice``, no way to ask)."""
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    if auto and choice is not None:
        print("error: ideate: give either --auto or --choice, not both", file=err)
        return 2
    try:
        store = RunStore.open(run_id)
    except ArchiveError as exc:
        print(f"error: ideate: {exc}", file=err)
        return 2
    problem = _prerequisites(store)
    if problem:
        print(f"error: ideate: {problem}", file=err)
        return 2
    started = time.monotonic()
    calls_start = len(store.read_jsonl(CALLS_FILE, missing_ok=True))
    manifest = store.read_manifest()
    brief = manifest.brief
    print(f"Run {store.run_id} (task {brief.task_id or '-'}, mode {manifest.mode}): ideate", file=out)
    print(f"Brief: {brief.area}", file=out)
    if brief.given_idea:
        print(f"User's idea: {' '.join(brief.given_idea.split())}", file=out)
    store.update_manifest(status="running")
    gateway = gateway or LLMGateway()
    try:
        result = run_ideate(store, gateway, options, session_factory=session_factory)
    except (BudgetExceeded, LLMError, IdeateError, ReadError, ArchiveError) as exc:
        store.update_manifest(status="failed")
        print(f"error: ideate: the ideate stage failed: {type(exc).__name__}: {exc}", file=err)
        print(
            f"The run folder keeps what was done (events.jsonl, calls.jsonl): {store.root}. Successful model "
            "calls are cached, so running the same command again repeats only what failed.",
            file=err,
        )
        return 1
    sources = run_data.run_sources(store)
    _print_stage_summary(result, out)
    print_candidates(result.ideas, sources, result.report, result.novelty, out)
    print("", file=out)
    print(_auto_line(choice_request(store)), file=out)
    code = _pick(store, auto=auto, choice=choice, stdin=stdin, interactive=interactive, out=out, err=err)
    calls = _calls_since(store, calls_start)
    cached = sum(c.cache_hit for c in calls)
    cost = sum(c.cost_usd for c in calls)
    stage_total = result.novelty.get("cost_usd", 0.0)
    print(
        f"Cost of this command: ${cost:.6f} ({len(calls)} model call(s), {cached} from the cache); "
        f"the ideate stage of this run cost ${stage_total:.6f} when it last ran"
        + (" (reused now)" if result.reused else ""),
        file=out,
    )
    elapsed = time.monotonic() - started
    # Not "completed": the pipeline continues with step 07 (or waits for a choice).
    store.update_manifest(status="interrupted")
    print(f"Time: {elapsed:.1f} s", file=out)
    return code


def _auto_line(request: ChoiceRequest) -> str:
    pick = request.auto
    rule = "Auto rule (exclude likely_already_done; highest score; ties -> earlier)"
    if pick.idea_id is None:
        return f"{rule}: no pick, {pick.reason}"
    return f"{rule}: {pick.idea_id}, {pick.reason}"


def _print_stage_summary(result: IdeateStageResult, out: TextIO) -> None:
    report, novelty = result.report, result.novelty
    state = "reused from the archive" if result.reused else "generated now"
    print("", file=out)
    print(
        f"Ideas ({report['prompt']}, {report['mode']}; {state}): {len(result.ideas)} candidate(s) from "
        f"{report['evidence_shown']} evidence items",
        file=out,
    )
    if len(report.get("attempts", [])) > 1:
        print("  The first reply was re-asked once (see ideation_report.json):", file=out)
        for problem in report["attempts"][0]["problems"]:
            print(f"    {problem}", file=out)
    for item in report.get("dropped", []):
        print(
            f"  Dropped idea {item['position']} ('{item['title']}'): {'; '.join(item['problems'])}", file=out
        )
    if report.get("note"):
        print(f"  Note from the model: {report['note']}", file=out)
    services = novelty.get("services", {})
    print(
        f"Novelty check: {len(novelty.get('queries', []))} search(es); Semantic Scholar: "
        f"{services.get('semantic_scholar', '?')}; arXiv: {services.get('arxiv', '?')}",
        file=out,
    )
    if services.get("s2_error"):
        print("  After Semantic Scholar became unavailable, the novelty searches used arXiv only.", file=out)
    new = novelty.get("new_sources", [])
    if new:
        print(
            f"  {len(new)} closest-prior paper(s) joined the sources: {', '.join(new)} "
            f"({len(result.new_evidence)} evidence item(s) extracted)",
            file=out,
        )
    else:
        print("  No new source: every closest-prior paper was already a source.", file=out)


def _pick(
    store: RunStore,
    *,
    auto: bool,
    choice: str | None,
    stdin: TextIO | None,
    interactive: bool | None,
    out: TextIO,
    err: TextIO,
) -> int:
    recorded = recorded_choice(store)
    decide: Decider
    override = False
    if choice is not None:
        if recorded is not None:
            try:
                wanted = parse_choice(choice, choice_request(store))
            except InvalidChoice as exc:
                print(f"error: ideate: --choice {choice}: {exc}", file=err)
                return 2
            override = wanted != recorded.idea.id
        decide = fixed_decider(choice)
    elif auto:
        decide = auto_decider
    else:
        if recorded is None:
            stream = sys.stdin if stdin is None else stdin
            is_tty = (
                interactive if interactive is not None else bool(getattr(stream, "isatty", lambda: False)())
            )
            if not is_tty:
                print(
                    "error: ideate: no choice given and standard input is not an interactive terminal: "
                    f"{NON_INTERACTIVE_HINT} (for example `papertrail ideate --run-id {store.run_id} "
                    "--choice 1`)",
                    file=err,
                )
                store.log_event(
                    "pick_idea", "interrupt", "Waiting for a choice: the terminal is not interactive"
                )
                return 2
            decide = terminal_decider(stream, out)
        else:
            decide = auto_decider  # never called: the recorded choice is reused
    try:
        picked: PickResult = run_pick_idea(store, decide, override=override)
    except InvalidChoice as exc:
        print(f"error: ideate: --choice {choice}: {exc}", file=err)
        return 2
    except ChoiceNotGiven as exc:
        print(
            f"error: ideate: {exc} (for example `papertrail ideate --run-id {store.run_id} --choice 1`)",
            file=err,
        )
        store.log_event("pick_idea", "interrupt", f"Waiting for a choice: {exc}")
        return 2
    except NoIdeaPicked as exc:
        print(f"error: ideate: {exc}", file=err)
        store.log_event("pick_idea", "interrupt", f"{exc}")
        return 1
    selected = picked.choice
    idea = selected.idea
    how = "the --auto rule" if selected.chosen_by == "auto" else f"the user ({selected.method})"
    if picked.reused:
        print(
            f"Choice: {idea.id} '{idea.title}' (recorded earlier by {how}; kept, pass --choice N to change "
            "it)",
            file=out,
        )
    else:
        changed = (
            f"; replaces {picked.previous_idea_id}" if picked.previous_idea_id not in (None, idea.id) else ""
        )
        print(f"Choice: {idea.id} '{idea.title}' by {how}: {selected.reason}{changed}", file=out)
    for warning in selected.warnings:
        _wrap("Warning: ", warning, out)
    print(f"Recorded in {store.relative(run_data.IDEA_FILE)}", file=out)
    store.log_event(
        "ideate_command",
        "interrupt",
        "Stopped after pick_idea: `papertrail ideate` runs ideate and pick_idea only; step 07 continues the "
        f"run with `papertrail draft --run-id {store.run_id}`",
    )
    print(f"Next: uv run papertrail draft --run-id {store.run_id} (step 07)", file=out)
    return 0
