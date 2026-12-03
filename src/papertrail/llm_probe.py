"""Capability probe: ``papertrail doctor --online --probe-llm`` (SPEC section 6).

For every distinct model configured for the writer, agent and judge roles, a few tiny structured calls
find out, by the provider's real answers rather than by assumption:

- whether the key can use the model at all;
- whether Chat Completions accepts the role's reasoning effort and a temperature (tested together first;
  a rejection names the parameter, and the other one is then tested alone);
- whether the Responses API works for the model;
- whether the usage reports cached input tokens and reasoning tokens, and whether the output token count
  already includes the reasoning tokens (judged against the length of the visible reply).

Every probe call goes through the LLM gateway, so it is budgeted, written to the ledger (``run_id`` None,
node ``doctor``) and cached. Parameter rejections (HTTP 400, not billed by the provider) are cached as
well, so a second probe sends nothing and costs nothing. The answers go to ``capabilities.json``, which
the gateway reads to decide which parameters it sends; each value is "yes", "no" or "unknown".
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from importlib import metadata
from pathlib import Path
from typing import Any

from papertrail import config
from papertrail.llm import (
    BudgetExceeded,
    LLMCallError,
    LLMConfigError,
    LLMGateway,
    ModelParams,
    TokenUsage,
    load_capabilities_data,
    load_prompt,
)
from papertrail.schemas import DraftModel, utc_now
from papertrail.store import atomic_write_bytes

PROBE_PROMPT_ID = "probe_capabilities"
PROBE_NODE = "doctor"
# 487 * 36 - 1299 = 16233: small enough to be cheap, big enough that a reasoning model thinks a little.
PROBE_VARIABLES: dict[str, int] = {"a": 487, "b": 36, "c": 1299}
PROBE_EXPECTED = PROBE_VARIABLES["a"] * PROBE_VARIABLES["b"] - PROBE_VARIABLES["c"]
PROBE_PACKAGES = ("langchain", "langchain-core", "langchain-openai", "openai")
# Allowance for tokens a provider may count around a very short visible reply (message framing).
VISIBLE_OVERHEAD_TOKENS = 16


class ProbeAnswer(DraftModel):
    """Output schema of the probe prompt."""

    result: int


# --------------------------------------------------------------------------- one probe call
def _usage_dict(usage: TokenUsage) -> dict[str, int | None]:
    return {
        "input_tokens": usage.input_tokens,
        "cached_input_tokens": usage.cached_input_tokens,
        "output_tokens": usage.output_tokens,
        "reasoning_tokens": usage.reasoning_tokens,
    }


def _params(
    *, effort: str | None = None, temperature: float | None = None, responses: bool = False
) -> ModelParams:
    return ModelParams(
        max_output_tokens=config.PROBE_MAX_OUTPUT_TOKENS,
        timeout_s=config.PROBE_TIMEOUT_S,
        reasoning_effort=effort,
        temperature=temperature,
        use_responses_api=responses,
    )


def _step(gateway: LLMGateway, name: str, model: str, role: str, params: ModelParams) -> dict[str, Any]:
    """Run one probe call; returns what happened (never raises for a provider error)."""
    sent = {
        "api": "responses" if params.use_responses_api else "chat_completions",
        "reasoning_effort": params.reasoning_effort,
        "temperature": params.temperature,
        "max_output_tokens": params.max_output_tokens,
    }
    step: dict[str, Any] = {"step": name, "sent": sent}
    try:
        answer, record = gateway.invoke(
            role=role,
            model=model,
            params=params,
            prompt_id=PROBE_PROMPT_ID,
            variables=PROBE_VARIABLES,
            schema=ProbeAnswer,
            node=PROBE_NODE,
            cache_rejections=True,
        )
    except LLMCallError as exc:
        record = exc.record
        step.update(
            outcome="rejected" if exc.status == "invalid_request" else "failed",
            status=exc.status,
            error_code=exc.code,
            error_param=exc.param,
            error=record.error if record is not None else str(exc),
            from_cache=bool(record and record.cache_hit),
            cost_usd=record.cost_usd if record is not None else 0.0,
        )
        return step
    # The usage of the call that produced the answer is kept in the cache entry (a cache hit itself has
    # no usage), so a replayed probe reaches the same conclusions as the original one.
    entry = gateway.cache_entry(record.cache_key) if record.cache_key else None
    usage = (entry or {}).get("usage") or {}
    step.update(
        outcome="ok",
        status=record.status,
        from_cache=record.cache_hit,
        cost_usd=record.cost_usd,
        original_cost_usd=(entry or {}).get("cost_usd"),
        usage={name: usage.get(name) for name in _usage_dict(TokenUsage())},
        reply_chars=(entry or {}).get("reply_chars"),
        answer_correct=answer.result == PROBE_EXPECTED,
    )
    return step


def _rejected_parameter(step: Mapping[str, Any]) -> str | None:
    """Which parameter a 400 rejection is about: 'temperature', 'reasoning_effort' or None."""
    if step.get("outcome") != "rejected":
        return None
    param = str(step.get("error_param") or "").lower()
    if param:  # OpenAI names the offending parameter in the error body
        if "temperature" in param:
            return "temperature"
        if "reasoning" in param:
            return "reasoning_effort"
        return None
    text = str(step.get("error") or "").lower()
    mentions_temperature = "temperature" in text
    mentions_effort = "reasoning_effort" in text or "reasoning.effort" in text
    if mentions_temperature and not mentions_effort:
        return "temperature"
    if mentions_effort and not mentions_temperature:
        return "reasoning_effort"
    return None


def includes_reasoning(step: Mapping[str, Any]) -> str:
    """Does the output token count include the reasoning tokens? Judged from one successful call.

    Visible text needs at most one token per character, plus a few tokens the provider may count around
    it (``VISIBLE_OVERHEAD_TOKENS``). If the output count is larger than the visible reply could explain,
    but output minus reasoning fits it, the reasoning is included ("yes"). If the output count is smaller
    than the reasoning count, it cannot include it ("no"). Otherwise "unknown".
    """
    usage = step.get("usage") or {}
    output, reasoning, chars = (
        usage.get("output_tokens"),
        usage.get("reasoning_tokens"),
        step.get("reply_chars"),
    )
    if output is None or reasoning is None or chars is None or reasoning <= 0:
        return "unknown"
    if output < reasoning:
        return "no"
    visible_at_most = chars + VISIBLE_OVERHEAD_TOKENS
    if output > visible_at_most and output - reasoning <= visible_at_most:
        return "yes"
    return "unknown"


def _combine(verdicts: list[str]) -> str:
    known = {v for v in verdicts if v != "unknown"}
    return known.pop() if len(known) == 1 else "unknown"


# --------------------------------------------------------------------------- one model
def probe_model(gateway: LLMGateway, model: str, roles: list[str]) -> dict[str, Any]:
    """Probe one ``provider:model``; returns its capabilities entry (see the module docstring)."""
    role = roles[0]
    effort = config.ROLE_PARAMS[role].reasoning_effort
    temperature = config.PROBE_TEMPERATURE
    caps: dict[str, Any] = {
        "model": model,
        "roles": roles,
        "available": "unknown",
        "structured_output": "unknown",
        "reasoning_effort_tested": effort,
        "accepts_reasoning_effort": "unknown",
        "temperature_tested": temperature,
        "accepts_temperature": "unknown",
        "responses_api": "unknown",
        "usage_reports_input_output_tokens": "unknown",
        "usage_reports_cached_input_tokens": "unknown",
        "usage_reports_reasoning_tokens": "unknown",
        "output_tokens_include_reasoning": "unknown",
        "answer_correct": None,
        "notes": [],
        "steps": [],
    }
    steps: list[dict[str, Any]] = caps["steps"]

    def run(name: str, params: ModelParams) -> dict[str, Any]:
        result = _step(gateway, name, model, role, params)
        steps.append(result)
        return result

    def unavailable(step: Mapping[str, Any]) -> bool:
        if step.get("status") == "not_found":
            caps["available"] = "no"
            caps["notes"].append(f"{model} is not available to this key: {step.get('error')}")
            return True
        return False

    # 1. Chat Completions with every optional parameter the gateway may send.
    chosen: dict[str, Any] | None = None
    first = run("chat_completions_effort_temperature", _params(effort=effort, temperature=temperature))
    if unavailable(first):
        return caps
    if first["outcome"] == "ok":
        chosen = first
        caps["accepts_temperature"] = "yes"
        if effort:
            caps["accepts_reasoning_effort"] = "yes"
    else:
        rejected = _rejected_parameter(first)
        if rejected is None:
            caps["notes"].append(f"first call failed ({first.get('status')}): {first.get('error')}")
        # 2. The parameter that was not named in the rejection, alone.
        if rejected == "temperature":
            caps["accepts_temperature"] = "no"
            if effort:
                second = run("chat_completions_effort", _params(effort=effort))
                if second["outcome"] == "ok":
                    chosen = second
                    caps["accepts_reasoning_effort"] = "yes"
                elif _rejected_parameter(second) == "reasoning_effort":
                    caps["accepts_reasoning_effort"] = "no"
        elif rejected == "reasoning_effort":
            caps["accepts_reasoning_effort"] = "no"
            second = run("chat_completions_temperature", _params(temperature=temperature))
            if second["outcome"] == "ok":
                chosen = second
                caps["accepts_temperature"] = "yes"
            elif _rejected_parameter(second) == "temperature":
                caps["accepts_temperature"] = "no"
        # 3. Nothing optional at all, if needed to learn whether the model works.
        if chosen is None and rejected is not None:
            plain = run("chat_completions_plain", _params())
            if unavailable(plain):
                return caps
            if plain["outcome"] == "ok":
                chosen = plain

    if chosen is not None:
        caps["available"] = "yes"
        caps["structured_output"] = "yes"
        caps["answer_correct"] = chosen.get("answer_correct")
        usage = chosen.get("usage") or {}
        if usage.get("input_tokens") is not None and usage.get("output_tokens") is not None:
            caps["usage_reports_input_output_tokens"] = "yes"
            caps["usage_reports_cached_input_tokens"] = (
                "yes" if usage.get("cached_input_tokens") is not None else "no"
            )
            caps["usage_reports_reasoning_tokens"] = (
                "yes" if usage.get("reasoning_tokens") is not None else "no"
            )
        else:
            caps["usage_reports_input_output_tokens"] = "no"
    elif any(step.get("status") == "schema_invalid" for step in steps):
        caps["structured_output"] = "no"

    # 4. The Responses API, with the reasoning effort only if Chat Completions accepted it.
    if caps["available"] == "yes":
        responses_effort = effort if caps["accepts_reasoning_effort"] == "yes" else None
        responses = run("responses_api", _params(effort=responses_effort, responses=True))
        if responses["outcome"] == "ok":
            caps["responses_api"] = "yes"
        elif responses.get("status") in {"invalid_request", "not_found"}:
            caps["responses_api"] = "no"

    verdicts = [includes_reasoning(step) for step in steps if step.get("outcome") == "ok"]
    caps["output_tokens_include_reasoning"] = _combine(verdicts)
    if len({v for v in verdicts if v != "unknown"}) > 1:
        caps["notes"].append(f"calls disagree on whether output tokens include reasoning: {verdicts}")
    return caps


# --------------------------------------------------------------------------- all models
def configured_model_roles() -> dict[str, list[str]]:
    """Distinct configured models and the roles that use each (in role order)."""
    models: dict[str, list[str]] = {}
    for role in config.ROLES:
        models.setdefault(config.model_for(role), []).append(role)
    return models


def _package_versions() -> dict[str, str | None]:
    versions: dict[str, str | None] = {}
    for name in PROBE_PACKAGES:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    return versions


def run_probe(gateway: LLMGateway | None = None, *, path: Path | None = None) -> dict[str, Any]:
    """Probe every configured model, write ``capabilities.json`` and return its content.

    Raises :class:`LLMConfigError` (no key, no price ...) or :class:`BudgetExceeded`; a model that fails is
    recorded in the result instead.
    """
    gateway = gateway or LLMGateway(node=PROBE_NODE, capabilities={"models": {}})
    data: dict[str, Any] = {
        "written_at": utc_now().isoformat().replace("+00:00", "Z"),
        "probe_prompt": f"{PROBE_PROMPT_ID}@{_probe_prompt_version()}",
        "packages": _package_versions(),
        "call_style": "responses" if config.USE_RESPONSES_API else "chat_completions",
        "models": {},
        "fallbacks": {},
    }
    for model, roles in configured_model_roles().items():
        config.split_model(model)
        problems = config.price_problems(model)
        if problems:  # without a price the gateway cannot enforce the caps, so it refuses to call
            data["models"][model] = {
                "model": model,
                "roles": roles,
                "available": "unknown",
                "notes": [f"not probed: {'; '.join(problems)}"],
                "steps": [],
            }
            continue
        data["models"][model] = probe_model(gateway, model, roles)
    writer_model = config.model_for("writer")
    judge_model = config.model_for("judge")
    if (
        data["models"].get(judge_model, {}).get("available") == "no"
        and data["models"].get(writer_model, {}).get("available") == "yes"
    ):
        data["fallbacks"]["judge"] = writer_model
    steps = [step for entry in data["models"].values() for step in entry["steps"]]
    data["probe_calls"] = {
        "total": len(steps),
        "from_cache": sum(1 for step in steps if step.get("from_cache")),
        "billable": sum(1 for step in steps if not step.get("from_cache") and step.get("cost_usd", 0) > 0),
        "cost_usd": round(sum(float(step.get("cost_usd") or 0.0) for step in steps), 10),
    }
    target = path or config.capabilities_file()
    payload = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    atomic_write_bytes(target, payload.encode("utf-8"))
    return data


def _probe_prompt_version() -> str:
    return load_prompt(PROBE_PROMPT_ID).version


# --------------------------------------------------------------------------- doctor output
def _yes(value: Any) -> str:
    return str(value) if value in {"yes", "no", "unknown"} else "unknown"


def probe_summary_lines(data: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    """(status, name, message) lines describing a fresh probe, for ``doctor``."""
    lines: list[tuple[str, str, str]] = []
    fallbacks = data.get("fallbacks", {})
    for model, entry in data.get("models", {}).items():
        steps = entry.get("steps", [])
        cached = sum(1 for step in steps if step.get("from_cache"))
        outcomes = ", ".join(f"{step['step']}={step.get('outcome')}" for step in steps) or "no calls"
        status = {"yes": "PASS", "no": "FAIL"}.get(entry.get("available"), "WARN")
        if status == "FAIL" and any(role in fallbacks for role in entry.get("roles", [])):
            status = "WARN"  # e.g. judge falls back to the writer's model
        lines.append(
            (
                status,
                f"probe {model}",
                f"available: {_yes(entry.get('available'))} (roles {', '.join(entry.get('roles', []))}); "
                f"{len(steps)} calls, {cached} answered from the cache: {outcomes}",
            )
        )
    calls = data.get("probe_calls", {})
    lines.append(
        (
            "INFO",
            "probe cost",
            f"${float(calls.get('cost_usd', 0.0)):.6f} for this probe "
            f"({calls.get('billable', 0)} billable calls, "
            f"{calls.get('from_cache', 0)} of {calls.get('total', 0)} answered from the cache)",
        )
    )
    return lines


def capability_lines(data: Mapping[str, Any] | None) -> list[tuple[str, str, str]]:
    """(status, name, message) lines describing ``capabilities.json`` against the current configuration."""
    if data is None:
        return [
            (
                "WARN",
                "capabilities",
                f"{config.capabilities_file().name} not found: the gateway sends neither temperature "
                "nor reasoning effort until you run `uv run papertrail doctor --online --probe-llm` "
                "(costs well under $0.01)",
            )
        ]
    lines: list[tuple[str, str, str]] = []
    models = data.get("models", {})
    for model, roles in configured_model_roles().items():
        entry = models.get(model)
        if entry is None:
            lines.append(
                (
                    "WARN",
                    f"capabilities {model}",
                    f"no probe result for this model (roles {', '.join(roles)}); run "
                    "`uv run papertrail doctor --online --probe-llm`",
                )
            )
            continue
        lines.append(
            (
                "INFO",
                f"capabilities {model}",
                f"structured output {_yes(entry.get('structured_output'))}; "
                f"reasoning_effort={entry.get('reasoning_effort_tested')} "
                f"{_yes(entry.get('accepts_reasoning_effort'))}; "
                f"temperature={entry.get('temperature_tested')} {_yes(entry.get('accepts_temperature'))}; "
                f"Responses API {_yes(entry.get('responses_api'))}",
            )
        )
        lines.append(
            (
                "INFO",
                f"usage {model}",
                f"input/output tokens {_yes(entry.get('usage_reports_input_output_tokens'))}; "
                "cached input tokens "
                f"{_yes(entry.get('usage_reports_cached_input_tokens'))}; reasoning tokens "
                f"{_yes(entry.get('usage_reports_reasoning_tokens'))}; output count includes reasoning "
                f"{_yes(entry.get('output_tokens_include_reasoning'))}",
            )
        )
        if entry.get("available") == "no":
            fallback = data.get("fallbacks", {})
            fallen = [role for role in roles if role in fallback]
            if fallen:
                lines.append(
                    (
                        "WARN",
                        f"capabilities {model}",
                        f"not available to this key; {', '.join(fallen)} falls back to {fallback[fallen[0]]} "
                        "(higher cost; see DECISIONS)",
                    )
                )
            else:
                lines.append(
                    (
                        "FAIL",
                        f"capabilities {model}",
                        f"not available to this key (roles {', '.join(roles)}); choose another model in .env",
                    )
                )
            continue
        if entry.get("usage_reports_cached_input_tokens") != "yes":
            lines.append(
                (
                    "WARN",
                    f"usage {model}",
                    "cached input tokens are not reported: the ledger records None and costs assume no cache "
                    "discount (an overestimate)",
                )
            )
        if entry.get("usage_reports_reasoning_tokens") != "yes":
            lines.append(
                (
                    "WARN",
                    f"usage {model}",
                    "reasoning tokens are not reported: the ledger records None for them",
                )
            )
        if entry.get("usage_reports_input_output_tokens") == "no":
            lines.append(
                (
                    "WARN",
                    f"usage {model}",
                    "input/output token counts are not reported: every call is charged at its pre-call "
                    "upper bound",
                )
            )
        verdict = entry.get("output_tokens_include_reasoning")
        if verdict == "no" and config.OUTPUT_TOKENS_INCLUDE_REASONING:
            lines.append(
                (
                    "FAIL",
                    f"usage {model}",
                    "the probe found that output tokens do NOT include reasoning tokens, but "
                    "config.OUTPUT_TOKENS_INCLUDE_REASONING is True, so costs would be underestimated; "
                    "set it "
                    "to False",
                )
            )
        elif verdict == "yes" and not config.OUTPUT_TOKENS_INCLUDE_REASONING:
            lines.append(
                (
                    "WARN",
                    f"usage {model}",
                    "the probe found that output tokens include reasoning tokens, but "
                    "config.OUTPUT_TOKENS_INCLUDE_REASONING is False, so reasoning is counted twice "
                    "(overestimate)",
                )
            )
        elif verdict not in {"yes", "no"}:
            lines.append(
                (
                    "WARN",
                    f"usage {model}",
                    "could not tell whether output tokens include reasoning tokens; costs follow "
                    f"config.OUTPUT_TOKENS_INCLUDE_REASONING={config.OUTPUT_TOKENS_INCLUDE_REASONING}",
                )
            )
    gateway = LLMGateway(capabilities=data, warn=lambda _message: None)
    for role in config.ROLES:
        try:
            model = gateway.model_for(role)
            params = gateway.params_for(role, model)
        except (LLMConfigError, ValueError) as exc:
            lines.append(("FAIL", f"role {role}", str(exc)))
            continue
        sent = ["Responses API" if params.use_responses_api else "Chat Completions"]
        sent.append(
            f"reasoning_effort={params.reasoning_effort}"
            if params.reasoning_effort
            else "no reasoning_effort"
        )
        sent.append(
            f"temperature={params.temperature}" if params.temperature is not None else "no temperature"
        )
        lines.append(
            (
                "INFO",
                f"role {role}",
                f"{model}: {', '.join(sent)}, at most {params.max_output_tokens} output tokens, "
                f"timeout {params.timeout_s:g}s",
            )
        )
    return lines


def load_capabilities(path: Path | None = None) -> dict[str, Any] | None:
    """``capabilities.json`` (None when the probe has not been run)."""
    return load_capabilities_data(path)


__all__ = [
    "BudgetExceeded",
    "ProbeAnswer",
    "capability_lines",
    "configured_model_roles",
    "includes_reasoning",
    "load_capabilities",
    "probe_model",
    "probe_summary_lines",
    "run_probe",
]
