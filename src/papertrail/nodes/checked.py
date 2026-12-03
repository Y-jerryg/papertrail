"""Ask a model, check the reply with code, and re-ask once with the problems found (D-053).

Shared by the stages that check model output with rules of their own: ideate (step 06), plan, draft and
verify (step 07). The re-ask continues the conversation through the gateway's follow-up messages: the
previous reply as an assistant message, then the problems as a user message rendered from a versioned prompt
(``check_retry`` for JSON replies, ``text_retry`` for plain text). Problems left after the re-ask are
returned, never hidden: the caller decides what happens (drop an item, record a warning, fail the stage).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from papertrail.llm import LLMGateway, load_prompt
from papertrail.schemas import CallRecord
from papertrail.store import RunStore

CHECK_RETRY_PROMPT_ID = "check_retry"
TEXT_RETRY_PROMPT_ID = "text_retry"


def clip(text: str, limit: int) -> str:
    """``text`` cut to ``limit`` characters (with "..." when cut)."""
    return text if len(text) <= limit else text[:limit].rstrip() + "..."


def prompt_fingerprints(prompt_ids: Sequence[str]) -> dict[str, str]:
    """``{id: "<id>@<version>:<text sha256>"}`` of the prompts a stage uses: part of its input hash, so that
    editing a prompt (even without a version bump) makes the stage run again."""
    fingerprints = {}
    for prompt_id in prompt_ids:
        prompt = load_prompt(prompt_id)
        fingerprints[prompt_id] = f"{prompt.ref}:{prompt.sha256}"
    return fingerprints


def problem_list(problems: list[str]) -> str:
    return "\n".join(f"- {problem}" for problem in problems)


@dataclass
class CheckedReply:
    """A structured reply after code checked it (and re-asked once if needed). ``problems`` are the ones
    left in the final reply; ``attempts`` records every reply with its problems, cost and cache use."""

    draft: Any
    problems: list[str]
    attempts: list[dict[str, Any]] = field(default_factory=list)


def _attempt_log(number: int, record: CallRecord, problems: list[str], reply: Any) -> dict[str, Any]:
    return {
        "attempt": number,
        "prompt": record.prompt_id,
        "cache_key": record.cache_key,
        "cache_hit": record.cache_hit,
        "cost_usd": record.cost_usd,
        "problems": problems,
        "reply": reply,
    }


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
    stage: str,
) -> CheckedReply:
    """One structured call; if ``check`` finds problems, one re-ask that shows the model its previous reply
    and the problems (``check_retry``). Events go to ``stage``."""
    draft, record = gateway.call_structured(role, prompt_id, variables, schema)
    problems = check(draft)
    attempts = [_attempt_log(1, record, problems, draft.model_dump(mode="json"))]
    if problems:
        store.log_event(
            stage,
            "progress",
            clip(f"Re-asking {prompt_id} once ({what}): " + "; ".join(problems), 1500),
            {"prompt": prompt_id, "problems": problems},
        )
        retry = load_prompt(CHECK_RETRY_PROMPT_ID).render({"problems": problem_list(problems)})
        draft, record = gateway.call_structured(
            role,
            prompt_id,
            variables,
            schema,
            followup=[("assistant", draft.model_dump_json()), ("user", retry)],
        )
        problems = check(draft)
        attempts.append(_attempt_log(2, record, problems, draft.model_dump(mode="json")))
        outcome = "fixed" if not problems else "still: " + "; ".join(problems)
        store.log_event(
            stage, "progress", clip(f"{prompt_id} after the re-ask: {outcome}", 1500), {"problems": problems}
        )
    return CheckedReply(draft=draft, problems=problems, attempts=attempts)


@dataclass
class CheckedText:
    """A plain-text reply after code checked it (and re-asked once if needed); see :class:`CheckedReply`."""

    text: str
    problems: list[str]
    attempts: list[dict[str, Any]] = field(default_factory=list)


def ask_text_checked(
    store: RunStore,
    gateway: LLMGateway,
    prompt_id: str,
    variables: Mapping[str, Any],
    check: Callable[[str], list[str]],
    *,
    what: str,
    stage: str,
    role: str = "writer",
) -> CheckedText:
    """One plain-text call; if ``check`` finds problems, one re-ask with the previous reply and the problems
    (``text_retry``). The attempts keep every reply's text, so a rewrite can be compared with the first
    try."""
    text, record = gateway.call_text(role, prompt_id, variables)
    problems = check(text)
    attempts = [_attempt_log(1, record, problems, text)]
    if problems:
        store.log_event(
            stage,
            "progress",
            clip(f"Re-asking {prompt_id} once ({what}): " + "; ".join(problems), 1500),
            {"prompt": prompt_id, "problems": problems},
        )
        retry = load_prompt(TEXT_RETRY_PROMPT_ID).render({"problems": problem_list(problems)})
        text, record = gateway.call_text(
            role, prompt_id, variables, followup=[("assistant", text), ("user", retry)]
        )
        problems = check(text)
        attempts.append(_attempt_log(2, record, problems, text))
        outcome = "fixed" if not problems else "still: " + "; ".join(problems)
        store.log_event(
            stage,
            "progress",
            clip(f"{prompt_id} after the re-ask ({what}): {outcome}", 1500),
            {"problems": problems},
        )
    return CheckedText(text=text, problems=problems, attempts=attempts)
