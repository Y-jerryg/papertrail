"""``pick_idea`` stage (SPEC §8; build step 06): a person picks one candidate idea, or the --auto rule does.

The stage does two things only: it hands out the candidates with their novelty verdicts (a
:class:`ChoiceRequest`, JSON-ready through :meth:`ChoiceRequest.payload`) and it records the answer in
``idea.json`` (:class:`~papertrail.schemas.IdeaChoice`). How the answer is obtained is the caller's
``decide`` function (D-052):

- :func:`auto_decider`: the --auto rule (:func:`auto_pick`);
- :func:`fixed_decider`: a choice given up front, e.g. ``papertrail ideate --choice 2``;
- :func:`interrupt_decider`: LangGraph's ``interrupt()`` for step 11. The graph pauses with the request's
  payload and later resumes with ``Command(resume=<answer>)``; the answer may be ``"I2"``, ``2``,
  ``"2"`` or ``{"idea_id": "I2"}``;
- the terminal prompt of ``papertrail ideate`` (``papertrail.ideate_command``).

LangGraph re-runs an interrupted node from its start when it resumes. So :func:`run_pick_idea` writes nothing
before ``decide`` returns: reading ``ideas.json`` twice is harmless, whereas generating the ideas twice would
cost money and could show the person different candidates. That is why generating (``ideate``) and waiting
(``pick_idea``) are two stages.

The --auto rule: candidates judged ``likely_already_done`` are excluded; of the rest, the highest judge score
wins (a missing score ranks lowest); a tie goes to the earlier candidate. When every candidate is excluded,
nothing is picked (:class:`NoIdeaPicked`): the user should change direction, nothing is forced. A person may
still pick an excluded idea; ``idea.json`` then has ``novelty_claim_forbidden=true`` and a warning that the
paper must not claim novelty.

A recorded choice is reused as long as ``ideas.json`` is unchanged, unless the caller overrides it (a new
explicit choice).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from papertrail.nodes import run_data
from papertrail.schemas import ChoiceMethod, Idea, IdeaChoice, contract_context, utc_now
from papertrail.store import ArchiveError, RunStore, file_sha256, input_hash

STAGE = "pick_idea"
STAGE_VERSION = 1
IDEAS_FILE = run_data.IDEAS_FILE
IDEA_FILE = run_data.IDEA_FILE
EXCLUDED_STATUS = "likely_already_done"


class NoIdeaPicked(RuntimeError):
    """No idea was picked: every candidate is excluded by the --auto rule, or the person declined."""


class InvalidChoice(ValueError):
    """The answer does not name one of the candidates."""


# =========================================================================== the --auto rule
@dataclass(frozen=True)
class AutoPick:
    """What the --auto rule picks (``idea_id`` None: nothing) and why."""

    idea_id: str | None
    reason: str
    excluded: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"idea_id": self.idea_id, "reason": self.reason, "excluded": list(self.excluded)}


def auto_pick(ideas: list[Idea]) -> AutoPick:
    """The --auto rule (module docstring)."""
    excluded = tuple(i.id for i in ideas if i.novelty is not None and i.novelty.status == EXCLUDED_STATUS)
    eligible = [i for i in ideas if i.id not in excluded]
    if not eligible:
        return AutoPick(
            idea_id=None,
            reason=(
                f"all {len(ideas)} candidate(s) were judged {EXCLUDED_STATUS}: change the research direction "
                "(edit the brief and run scout again), or pick one explicitly, which records a warning that "
                "the paper must not claim novelty"
            ),
            excluded=excluded,
        )

    def score(idea: Idea) -> int:
        return idea.novelty.score if idea.novelty is not None and idea.novelty.score is not None else 0

    best = max(score(i) for i in eligible)
    winners = [i for i in eligible if score(i) == best]  # in candidate order
    chosen = winners[0]
    shown = f"{best}/5" if best else "no score"
    reason = (
        f"highest novelty score ({shown}) among the {len(eligible)} candidate(s) not judged {EXCLUDED_STATUS}"
    )
    if len(winners) > 1:
        reason += f"; tie with {', '.join(i.id for i in winners[1:])}, the earlier candidate wins"
    if excluded:
        reason += f"; excluded as {EXCLUDED_STATUS}: {', '.join(excluded)}"
    return AutoPick(idea_id=chosen.id, reason=reason, excluded=excluded)


# =========================================================================== the request
@dataclass(frozen=True)
class ChoiceRequest:
    """The candidates, as handed to whoever decides. ``payload()`` is the JSON-ready form."""

    run_id: str
    ideas: tuple[Idea, ...]
    titles: Mapping[str, str]  # source key -> "title (year)", for the closest prior work
    auto: AutoPick
    candidates_sha256: str

    @property
    def options(self) -> list[str]:
        return [i.id for i in self.ideas]

    def idea(self, idea_id: str) -> Idea:
        for idea in self.ideas:
            if idea.id == idea_id:
                return idea
        raise InvalidChoice(f"{idea_id!r} is not a candidate; choose one of {', '.join(self.options)}")

    def payload(self) -> dict[str, Any]:
        candidates = []
        for number, idea in enumerate(self.ideas, start=1):
            novelty = idea.novelty
            candidates.append(
                {
                    "number": number,
                    "id": idea.id,
                    "title": idea.title,
                    "one_line": idea.one_line,
                    "gap": idea.gap,
                    "gap_evidence_ids": list(idea.gap_evidence_ids),
                    "method_sketch": idea.method_sketch,
                    "planned_evaluation": idea.planned_evaluation,
                    "risks": list(idea.risks),
                    "origin": idea.origin,
                    "novelty": None
                    if novelty is None
                    else {
                        "status": novelty.status,
                        "score": novelty.score,
                        "rationale": novelty.rationale,
                        "queries": list(novelty.queries),
                        "closest_prior": [
                            {"key": k, "title": self.titles.get(k, "unknown source")}
                            for k in novelty.closest_prior
                        ],
                    },
                    "excluded_by_auto_rule": idea.id in self.auto.excluded,
                }
            )
        return {
            "kind": "pick_idea",
            "run_id": self.run_id,
            "question": "Which idea should the paper be about?",
            "options": self.options,
            "answer_format": 'an idea id such as "I2", or its number',
            "candidates": candidates,
            "auto_pick": self.auto.to_dict(),
        }


def choice_request(store: RunStore) -> ChoiceRequest:
    """Read the candidates (no side effects: safe before ``interrupt()``)."""
    ideas = run_data.run_ideas(store)
    if not ideas:
        raise ArchiveError(f"{IDEAS_FILE} of run {store.run_id} holds no candidate")
    missing = [i.id for i in ideas if i.novelty is None]
    if missing:
        raise ArchiveError(f"candidates without a novelty check in run {store.run_id}: {', '.join(missing)}")
    titles = {
        s.key: f"{s.title} ({s.year if s.year is not None else 'year unknown'})"
        for s in run_data.run_sources(store)
    }
    return ChoiceRequest(
        run_id=store.run_id,
        ideas=tuple(ideas),
        titles=titles,
        auto=auto_pick(ideas),
        candidates_sha256=file_sha256(store.path(IDEAS_FILE)),
    )


# =========================================================================== answers and deciders
@dataclass(frozen=True)
class ChoiceAnswer:
    idea_id: str
    chosen_by: Literal["auto", "user"]
    method: ChoiceMethod
    reason: str


Decider = Callable[[ChoiceRequest], ChoiceAnswer]


def parse_choice(value: Any, request: ChoiceRequest) -> str:
    """The idea id an answer names: ``"I2"``/``"i2"``, a number (1-based position) as int or text, or a
    mapping with ``idea_id`` or ``choice``. Raises :class:`InvalidChoice` otherwise."""
    if isinstance(value, Mapping):
        value = value.get("idea_id", value.get("choice"))
    if isinstance(value, bool):
        value = None
    if isinstance(value, int):
        if 1 <= value <= len(request.ideas):
            return request.ideas[value - 1].id
    elif isinstance(value, str):
        text = value.strip()
        if text.isdigit():
            return parse_choice(int(text), request)
        if text.upper() in request.options:
            return text.upper()
    raise InvalidChoice(
        f"{value!r} does not name a candidate; answer with one of {', '.join(request.options)} "
        f"or a number from 1 to {len(request.ideas)}"
    )


def auto_decider(request: ChoiceRequest) -> ChoiceAnswer:
    """The --auto rule; raises :class:`NoIdeaPicked` when every candidate is excluded."""
    if request.auto.idea_id is None:
        raise NoIdeaPicked(f"No idea picked: {request.auto.reason}.")
    return ChoiceAnswer(
        idea_id=request.auto.idea_id, chosen_by="auto", method="auto_rule", reason=request.auto.reason
    )


def fixed_decider(choice: Any) -> Decider:
    """A choice made up front (``--choice N``); validated against the candidates when the stage runs."""

    def decide(request: ChoiceRequest) -> ChoiceAnswer:
        idea_id = parse_choice(choice, request)
        return ChoiceAnswer(
            idea_id=idea_id,
            chosen_by="user",
            method="choice_option",
            reason=f"picked by the user (--choice {choice})",
        )

    return decide


def interrupt_decider(request: ChoiceRequest) -> ChoiceAnswer:
    """For a LangGraph node (step 11): pause the graph with the request's payload and return the person's
    answer once the graph resumes with ``Command(resume=<answer>)``. Must run inside a graph that has a
    checkpointer. Proven offline in ``tests/test_pick_idea.py``."""
    from langgraph.types import interrupt

    value = interrupt(request.payload())
    idea_id = parse_choice(value, request)
    return ChoiceAnswer(
        idea_id=idea_id, chosen_by="user", method="interrupt", reason="picked by the user (graph resumed)"
    )


# =========================================================================== the stage
@dataclass
class PickResult:
    choice: IdeaChoice
    reused: bool
    previous_idea_id: str | None = None


def pick_input_hash(store: RunStore) -> str:
    return input_hash(
        stage=STAGE, stage_version=STAGE_VERSION, ideas_sha256=file_sha256(store.path(IDEAS_FILE))
    )


def recorded_choice(store: RunStore) -> IdeaChoice | None:
    """The choice recorded for the current ``ideas.json``, or None (none yet, or the ideas changed)."""
    if not store.exists(IDEAS_FILE):
        return None
    if not store.check_reuse(STAGE, input_hash=pick_input_hash(store)).reusable:
        return None
    return run_data.run_choice(store)


def choice_warnings(idea: Idea) -> tuple[bool, list[str]]:
    """``(novelty_claim_forbidden, warnings)`` that go into ``idea.json`` with the picked idea."""
    novelty = idea.novelty
    if novelty is None:
        return False, []
    if novelty.status == EXCLUDED_STATUS:
        closest = ", ".join(novelty.closest_prior) or "no paper named"
        return True, [
            f"The novelty check judged this idea {EXCLUDED_STATUS} (closest prior: {closest}). The paper "
            "must not claim novelty: present the work as a re-examination or replication of that prior work."
        ]
    if novelty.status == "no_close_match_found":
        return False, [
            "The novelty check found no close match among the papers it compared; that is not proof of "
            "novelty, so the paper must not claim to be the first."
        ]
    return False, []


def run_pick_idea(store: RunStore, decide: Decider, *, override: bool = False) -> PickResult:
    """Run (or reuse) the pick_idea stage (module docstring). With ``override=False`` a choice already
    recorded for the current ``ideas.json`` is reused and ``decide`` is not called. Raises
    :class:`NoIdeaPicked` or :class:`InvalidChoice` from ``decide``; nothing is written then."""
    h = pick_input_hash(store)
    if not override and store.check_reuse(STAGE, input_hash=h).reusable:
        choice = run_data.run_choice(store)
        store.log_event(
            STAGE, "progress", f"Reusing the recorded choice: {choice.idea.id} ({choice.chosen_by})"
        )
        return PickResult(choice=choice, reused=True)
    request = choice_request(store)
    answer = decide(request)  # LangGraph: interrupt() raises here the first time; nothing is written before
    idea = request.idea(answer.idea_id)
    previous: str | None = None
    if store.exists(IDEA_FILE):
        try:
            previous = store.read_json(IDEA_FILE, IdeaChoice).idea.id
        except ArchiveError:
            previous = None
    forbidden, warnings = choice_warnings(idea)
    choice = IdeaChoice(
        idea=idea,
        chosen_by=answer.chosen_by,
        method=answer.method,
        reason=answer.reason,
        novelty_claim_forbidden=forbidden,
        warnings=warnings,
        candidates_sha256=request.candidates_sha256,
        chosen_at=utc_now(),
    )
    store.stage_started(STAGE, input_hash=h)
    try:
        store.write_json(IDEA_FILE, choice, context=contract_context(evidence=run_data.run_evidence(store)))
    except Exception as exc:
        store.stage_failed(STAGE, error=f"{type(exc).__name__}: {exc}"[:1000], input_hash=h)
        raise
    store.stage_done(STAGE, input_hash=h, outputs=[IDEA_FILE])
    how = "by the --auto rule" if answer.chosen_by == "auto" else f"by the user ({answer.method})"
    changed = f"; replaces the earlier choice {previous}" if previous and previous != idea.id else ""
    store.log_event(
        STAGE,
        "end",
        f"Chose {idea.id} '{idea.title}' {how}: {answer.reason}{changed}"
        + (f". Warning: {' '.join(warnings)}" if warnings else ""),
        {
            "idea_id": idea.id,
            "chosen_by": answer.chosen_by,
            "method": answer.method,
            "novelty_status": idea.novelty.status if idea.novelty else None,
            "novelty_claim_forbidden": forbidden,
            "previous_idea_id": previous,
        },
    )
    return PickResult(choice=choice, reused=False, previous_idea_id=previous)
