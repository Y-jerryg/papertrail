"""LLM gateway (SPEC section 6): every model call goes through :class:`LLMGateway`.

For each call the gateway

1. loads the prompt file ``src/papertrail/prompts/<id>.md`` (header with ``id`` and ``version``) and fills
   in its ``{variables}``;
2. answers from the disk cache when the very same request was answered before. A cache hit costs
   nothing and does not count against the budget, but it is still written to the ledger
   (``cache_hit=true``). Pass a new ``nonce`` to ask again;
3. checks both spending caps (per run and total) against an upper bound for the call: the prompt's
   estimated input tokens plus the role's maximum output tokens, at the model's price;
4. calls the model through a backend. The real backend creates LangChain chat models with
   ``init_chat_model``; tests inject ``tests/fake_llm.FakeLLM`` instead;
5. retries rate limits, server errors, timeouts and connection errors with exponential backoff (the SDK's
   own retries are switched off). A structured reply that is not valid JSON or fails the Pydantic schema
   is re-asked once with the error text; after that the gateway raises. It never returns invented
   defaults;
6. writes one :class:`~papertrail.schemas.CallRecord` per attempt to ``runs/<run_id>/calls.jsonl`` (when
   bound to a run) and to the global ``ledger/calls.jsonl``. The ledger holds ids and hashes only: never
   the prompt text, never a key.

Structured output is requested with LangChain's ``with_structured_output(<strict JSON schema>,
method="json_schema", include_raw=True)`` and validated here with the Pydantic class. Passing the Pydantic
class itself would make the OpenAI SDK validate inside the call, and a failed validation would then lose
the usage of a call that was already paid for (DECISIONS D-027).

Threads: one gateway may be used from several threads at once (nodes run up to 3 calls in parallel).
Budget checks, reservations and ledger appends happen under one process-wide lock.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any, Literal, Protocol

import yaml
from pydantic import BaseModel

from papertrail import config
from papertrail.schemas import CallRecord, utc_now
from papertrail.store import (
    CALLS_FILE,
    ArchiveError,
    RunStore,
    append_failure,
    append_jsonl,
    atomic_write_bytes,
    input_hash,
    ledger_path,
    read_jsonl,
)

#: Bump when the layout of cache entries changes; old entries then simply stop matching.
CACHE_FORMAT = 1
#: Prompt used for the one re-ask after a reply that failed the schema.
SCHEMA_RETRY_PROMPT_ID = "schema_retry"

# Ledger statuses. "ok" and "usage_missing" are successful calls; the rest are failed attempts.
STATUS_OK = "ok"
STATUS_USAGE_MISSING = "usage_missing"
STATUS_SCHEMA_INVALID = "schema_invalid"
STATUS_TRUNCATED = "truncated"
STATUS_REFUSED = "refused"
STATUS_EMPTY = "empty_output"
SUCCESS_STATUSES = frozenset({STATUS_OK, STATUS_USAGE_MISSING})

_MAX_ERROR_CHARS = 500
_MAX_REASK_ERROR_CHARS = 2000


# =========================================================================== errors
class LLMError(RuntimeError):
    """Base class of every error raised by the gateway."""


class LLMConfigError(LLMError):
    """The call cannot be made as configured (missing key, price, prompt file, unknown provider ...)."""


class PromptError(LLMConfigError):
    """A prompt file is missing or malformed, or the variables do not fit it."""


class BudgetExceeded(LLMError):
    """A call would push spending over a cap. Raised before the call; nothing is spent or written."""

    def __init__(self, scope: str, *, spent: float, reserved: float, estimate: float, cap: float, hint: str):
        self.scope = scope
        self.spent = spent
        self.reserved = reserved
        self.estimate = estimate
        self.cap = cap
        in_flight = f" plus ${reserved:.4f} reserved by calls in flight" if reserved else ""
        super().__init__(
            f"{scope} budget exceeded: ${spent:.4f} spent{in_flight}; this call could cost up to "
            f"${estimate:.4f}, which would pass the cap of ${cap:.2f}. {hint}"
        )


class LLMCallError(LLMError):
    """A model call failed for good (after any retries). ``record`` is its last ledger line."""

    def __init__(
        self,
        message: str,
        *,
        status: str,
        record: CallRecord | None = None,
        code: str | None = None,
        param: str | None = None,
        retryable: bool = False,
    ):
        super().__init__(message)
        self.status = status
        self.record = record
        self.code = code
        self.param = param
        self.retryable = retryable


class LLMSchemaError(LLMCallError):
    """The structured reply failed the schema, and so did the reply to the one re-ask."""


class LLMOutputTruncated(LLMCallError):
    """The reply hit the maximum output tokens (visible plus reasoning) before it was complete."""


class LLMRefusal(LLMCallError):
    """The model refused, or the provider's content filter stopped the reply."""


# =========================================================================== request and reply
@dataclass(frozen=True)
class ModelParams:
    """Provider parameters of one call. ``None`` means "do not send; use the provider's default"."""

    max_output_tokens: int
    timeout_s: float
    reasoning_effort: str | None = None
    temperature: float | None = None
    use_responses_api: bool = False

    def cache_part(self) -> dict[str, Any]:
        """The parameters that can change the answer (the timeout cannot, so it is not part of the key)."""
        return {
            "api": "responses" if self.use_responses_api else "chat_completions",
            "max_output_tokens": self.max_output_tokens,
            "reasoning_effort": self.reasoning_effort,
            "temperature": self.temperature,
        }


@dataclass(frozen=True)
class TokenUsage:
    """Token counts as reported by the provider; a count it did not report is None (never estimated)."""

    input_tokens: int | None = None
    cached_input_tokens: int | None = None
    output_tokens: int | None = None
    reasoning_tokens: int | None = None


@dataclass(frozen=True)
class BackendRequest:
    """What the gateway asks a backend to send. ``messages`` are ``(role, text)`` pairs with role
    ``system``, ``user`` or ``assistant``. ``response_format`` is ``{"name", "schema", "strict"}`` for a
    structured call and None for plain text. ``prompt_id`` lets test doubles pick an answer; it is never
    sent to the provider."""

    model: str
    messages: tuple[tuple[str, str], ...]
    params: ModelParams
    response_format: dict[str, Any] | None
    prompt_id: str


@dataclass(frozen=True)
class BackendReply:
    """The provider's answer: visible text, usage and why generation stopped."""

    text: str
    usage: TokenUsage
    finish_reason: str | None = None  # "stop", "length", "content_filter", ...
    refusal: str | None = None
    provider_model: str | None = None


class ChatBackend(Protocol):
    """Anything that can answer a :class:`BackendRequest`: the real LangChain backend or FakeLLM."""

    def complete(self, request: BackendRequest) -> BackendReply: ...


@dataclass(frozen=True)
class ExternalReply:
    """What a model call made outside the gateway returned, e.g. one model turn of a LangChain agent.

    ``output`` is JSON-ready data (for an agent turn: the reply messages as dicts); it is what the disk
    cache stores and what :meth:`LLMGateway.call_external` returns, fresh or cached. ``usage`` is read
    from the provider's reply (counts it did not report stay None)."""

    output: Any
    usage: TokenUsage
    finish_reason: str | None = None
    refusal: str | None = None
    provider_model: str | None = None


# =========================================================================== prompts
PROMPT_ID_RE = re.compile(r"[a-z][a-z0-9_]*")
PROMPT_VERSION_RE = re.compile(r"v[1-9]\d*")
_PLACEHOLDER_RE = re.compile(r"\{\{|\}\}|\{([A-Za-z_][A-Za-z0-9_]*)\}")
_HEADER_KEYS = frozenset({"id", "version", "role", "output", "description"})


@dataclass(frozen=True)
class Prompt:
    """One prompt file: header fields plus the template body."""

    id: str
    version: str
    template: str
    sha256: str  # of the template body, so an edit without a version bump still changes the cache key
    path: Path
    role: str | None = None
    output: str | None = None  # "text" or the name of the output schema, when the header declares it

    @property
    def ref(self) -> str:
        """``<id>@<version>``, the form used in the ledger."""
        return f"{self.id}@{self.version}"

    @property
    def variables(self) -> frozenset[str]:
        return frozenset(m.group(1) for m in _PLACEHOLDER_RE.finditer(self.template) if m.group(1))

    def render(self, variables: Mapping[str, Any]) -> str:
        """Fill in ``{name}`` placeholders (``{{`` and ``}}`` are literal braces). Every placeholder needs a
        value and every value needs a placeholder; values are inserted verbatim (braces in values are kept).
        ``None`` renders as an empty string; lists and dicts must be formatted by the caller."""
        names = self.variables
        missing = sorted(names - set(variables))
        unused = sorted(set(variables) - names)
        if missing or unused:
            parts = []
            if missing:
                parts.append(f"missing values for {missing}")
            if unused:
                parts.append(f"values given for unknown placeholders {unused}")
            raise PromptError(f"prompt {self.ref} ({self.path.name}): {'; '.join(parts)}")
        rendered: dict[str, str] = {}
        for name, value in variables.items():
            if value is None:
                rendered[name] = ""
            elif isinstance(value, str):
                rendered[name] = value
            elif isinstance(value, int | float) and not isinstance(value, bool):
                rendered[name] = str(value)
            else:
                raise PromptError(
                    f"prompt {self.ref}: variable {name!r} is a {type(value).__name__}; "
                    "format it as text first"
                )

        def substitute(match: re.Match[str]) -> str:
            token = match.group(0)
            if token == "{{":
                return "{"
            if token == "}}":
                return "}"
            return rendered[match.group(1)]

        return _PLACEHOLDER_RE.sub(substitute, self.template)


def _parse_prompt(path: Path, prompt_id: str) -> Prompt:
    text = path.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    if not text.startswith("---\n"):
        raise PromptError(f"{path}: a prompt file must start with a '---' header holding id and version")
    end = text.find("\n---\n", 4)
    if end < 0:
        raise PromptError(f"{path}: the header is not closed by a '---' line")
    try:
        header = yaml.safe_load(text[4:end]) or {}
    except yaml.YAMLError as exc:
        raise PromptError(f"{path}: the header is not valid YAML: {exc}") from exc
    if not isinstance(header, dict):
        raise PromptError(f"{path}: the header must be a mapping")
    unknown = sorted(set(header) - _HEADER_KEYS)
    if unknown:
        raise PromptError(f"{path}: unknown header keys {unknown}; allowed: {sorted(_HEADER_KEYS)}")
    header_id = header.get("id")
    if header_id != prompt_id:
        raise PromptError(f"{path}: header id {header_id!r} must equal the file name {prompt_id!r}")
    version = str(header.get("version", "")).strip()
    if not PROMPT_VERSION_RE.fullmatch(version):
        raise PromptError(f"{path}: header version {version!r} must look like v1, v2, ...")
    role = header.get("role")
    if role is not None and role not in config.ALL_ROLES:
        raise PromptError(f"{path}: header role {role!r} must be one of {config.ALL_ROLES}")
    template = text[end + 5 :].strip("\n")
    if not template.strip():
        raise PromptError(f"{path}: the prompt body is empty")
    output = header.get("output")
    return Prompt(
        id=prompt_id,
        version=version,
        template=template,
        sha256=hashlib.sha256(template.encode("utf-8")).hexdigest(),
        path=path,
        role=role,
        output=str(output) if output is not None else None,
    )


@cache
def _load_prompt_cached(path: Path, prompt_id: str, mtime_ns: int, size: int) -> Prompt:
    return _parse_prompt(path, prompt_id)


def load_prompt(prompt_id: str, *, prompts_dir: Path | None = None) -> Prompt:
    """Load ``<prompts_dir>/<prompt_id>.md`` (default: ``src/papertrail/prompts``)."""
    if not PROMPT_ID_RE.fullmatch(prompt_id):
        raise PromptError(f"{prompt_id!r} is not a prompt id (lower-case letters, digits and '_')")
    path = (prompts_dir or config.PROMPTS_DIR) / f"{prompt_id}.md"
    try:
        stat = path.stat()
    except FileNotFoundError as exc:
        raise PromptError(f"prompt {prompt_id!r} not found: {path} does not exist") from exc
    return _load_prompt_cached(path, prompt_id, stat.st_mtime_ns, stat.st_size)


# =========================================================================== schemas
@cache
def _strict_schema_json(schema: type[BaseModel]) -> str:
    from openai.lib._pydantic import to_strict_json_schema  # the conversion the OpenAI SDK itself uses

    return json.dumps(to_strict_json_schema(schema), sort_keys=True, ensure_ascii=False)


def response_format_for(schema: type[BaseModel]) -> dict[str, Any]:
    """``{"name", "schema", "strict"}`` for OpenAI strict structured output (a fresh copy each time)."""
    if not (isinstance(schema, type) and issubclass(schema, BaseModel)):
        raise TypeError(f"schema must be a Pydantic model class, not {schema!r}")
    return {"name": schema.__name__, "schema": json.loads(_strict_schema_json(schema)), "strict": True}


def schema_fingerprint(schema: type[BaseModel]) -> str:
    """Hash of the schema's class path and strict JSON schema (part of the cache key)."""
    payload = f"{schema.__module__}.{schema.__qualname__}\n{_strict_schema_json(schema)}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


FOLLOWUP_ROLES = frozenset({"assistant", "user"})


def _followup_messages(followup: Sequence[tuple[str, str]] | None) -> tuple[tuple[str, str], ...]:
    """Validated follow-up messages of a call (see ``LLMGateway.call_structured``)."""
    if not followup:
        return ()
    messages: list[tuple[str, str]] = []
    for item in followup:
        role, text = item
        if role not in FOLLOWUP_ROLES:
            raise ValueError(f"a follow-up message has role {role!r}; allowed: {sorted(FOLLOWUP_ROLES)}")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("a follow-up message needs a non-empty text")
        messages.append((role, text))
    return tuple(messages)


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """``object_pairs_hook`` of :func:`parse_structured`: a key given twice in one JSON object is an error.
    ``json.loads`` alone keeps the last value without a word, which would drop data unseen, e.g. one of two
    ``related_work`` plans (D-097)."""
    data: dict[str, Any] = {}
    for key, value in pairs:
        if key in data:
            raise ValueError(f"the reply gives the key {key!r} twice in one JSON object")
        data[key] = value
    return data


def parse_structured(text: str, schema: type[BaseModel]) -> BaseModel:
    """Strict JSON parse plus Pydantic validation; raises ValueError (incl. ValidationError) on failure.
    A key repeated within one JSON object is a failure too (D-097)."""
    try:
        data = json.loads(text, object_pairs_hook=_reject_duplicate_keys)
    except json.JSONDecodeError as exc:
        raise ValueError(f"the reply is not valid JSON ({exc})") from exc
    if not isinstance(data, dict):
        raise ValueError(f"the reply must be one JSON object, got {type(data).__name__}")
    return schema.model_validate(data)


# =========================================================================== secrets and costs
_KEY_LIKE_RE = re.compile(r"\b(?:sk|rk|pk)-[A-Za-z0-9_\-\*\.]{6,}")


def redact(text: str) -> str:
    """Remove secret values (any configured key) and key-like tokens such as ``sk-...`` from a text."""
    for var in config.SECRET_ENV_VARS:
        value = os.environ.get(var, "").strip()
        if len(value) >= 8:
            text = text.replace(value, f"[{var} redacted]")
    return _KEY_LIKE_RE.sub("[key redacted]", text)


def _short_error(exc: BaseException | str) -> str:
    text = exc if isinstance(exc, str) else f"{type(exc).__name__}: {exc}"
    text = redact(" ".join(text.split()))
    return text if len(text) <= _MAX_ERROR_CHARS else text[: _MAX_ERROR_CHARS - 3] + "..."


def _price(model: str) -> dict[str, Any]:
    problems = config.price_problems(model)
    if problems:
        raise LLMConfigError(
            f"cannot budget calls to {model}: {'; '.join(problems)}. To fix: {config.price_fix_hint(model)}"
        )
    return config.price_for(model)  # type: ignore[return-value]


def cost_usd(price: Mapping[str, Any], usage: TokenUsage) -> float | None:
    """(input - cached) x input + cached x cached_input + output x output, prices per 1M tokens.

    Unknown cached tokens count as uncached (the higher price). Reasoning tokens are billed as output: when
    the provider's output count does not include them (``config.OUTPUT_TOKENS_INCLUDE_REASONING``) they
    are added. Returns None when the input or output count is unknown.
    """
    if usage.input_tokens is None or usage.output_tokens is None:
        return None
    cached = min(usage.cached_input_tokens or 0, usage.input_tokens)
    output = usage.output_tokens
    if not config.OUTPUT_TOKENS_INCLUDE_REASONING and usage.reasoning_tokens:
        output += usage.reasoning_tokens
    total = (
        (usage.input_tokens - cached) * float(price["input"])
        + cached * float(price["cached_input"])
        + output * float(price["output"])
    ) / 1_000_000
    return round(total, 10)


def estimate_upper_bound(
    price: Mapping[str, Any], messages: tuple[tuple[str, str], ...], extra_chars: int, max_output_tokens: int
) -> float:
    """Pre-call worst case: estimated input tokens at the full input price plus every allowed output token."""
    chars = sum(len(text) for _, text in messages) + extra_chars
    input_tokens = math.ceil(chars / config.ESTIMATE_CHARS_PER_TOKEN) + 16 * len(messages)
    total = (input_tokens * float(price["input"]) + max_output_tokens * float(price["output"])) / 1_000_000
    return round(total, 10)


# =========================================================================== error classification
def classify_error(exc: BaseException) -> tuple[str, bool]:
    """Ledger status of a failed backend call and whether retrying it may help."""
    import openai
    from langchain_core.exceptions import (
        ContextOverflowError,
        ModelAPIError,
        ModelAuthenticationError,
        ModelConnectionError,
        ModelError,
        ModelInvalidRequestError,
        ModelNotFoundError,
        ModelPermissionDeniedError,
        ModelRateLimitError,
        ModelTimeoutError,
    )

    if isinstance(exc, ModelRateLimitError | openai.RateLimitError):
        return "rate_limited", True
    if isinstance(exc, ModelTimeoutError | openai.APITimeoutError):
        return "timeout", True
    if isinstance(exc, ModelConnectionError | openai.APIConnectionError):
        return "connection_error", True
    if isinstance(exc, ModelAPIError | openai.InternalServerError):
        return "server_error", True
    if isinstance(
        exc,
        ModelAuthenticationError
        | ModelPermissionDeniedError
        | openai.AuthenticationError
        | openai.PermissionDeniedError,
    ):
        return "auth_error", False
    if isinstance(exc, ModelNotFoundError | openai.NotFoundError):
        return "not_found", False
    if isinstance(exc, ContextOverflowError):
        return "context_overflow", False
    if isinstance(exc, ModelInvalidRequestError | openai.BadRequestError | openai.UnprocessableEntityError):
        return "invalid_request", False
    if isinstance(exc, openai.APIStatusError) and exc.status_code >= 500:
        return "server_error", True
    if isinstance(exc, ModelError) and exc.is_retryable:
        return "provider_error", True
    return "error", False


# =========================================================================== budget book-keeping
_BUDGET_LOCK = threading.RLock()


class _SpendFile:
    """Running total of ``cost_usd`` in one JSONL ledger, read incrementally.

    Only complete lines are consumed, so a line another process is still appending is read next time.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self.offset = 0
        self.total = 0.0

    def refresh(self) -> float:
        try:
            size = self.path.stat().st_size
        except FileNotFoundError:
            self.offset, self.total = 0, 0.0
            return 0.0
        if size < self.offset:  # the file was replaced or truncated: start over
            self.offset, self.total = 0, 0.0
        if size == self.offset:
            return self.total
        with self.path.open("rb") as fh:
            fh.seek(self.offset)
            chunk = fh.read()
        complete = chunk[: chunk.rfind(b"\n") + 1]
        for number, line in enumerate(complete.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                self.total += float(json.loads(line.decode("utf-8-sig"))["cost_usd"])
            except (ValueError, KeyError, TypeError) as exc:
                raise ArchiveError(
                    f"{self.path}: unreadable ledger line after byte {self.offset} (+{number}): {exc}"
                ) from exc
        self.offset += len(complete)
        return self.total


_SPEND_FILES: dict[Path, _SpendFile] = {}
_RESERVED: dict[Path, float] = {}
_WARNED_LEVEL: dict[Path, float] = {}


def _spent(path: Path) -> float:
    with _BUDGET_LOCK:
        key = path.resolve()
        tracker = _SPEND_FILES.get(key)
        if tracker is None:
            tracker = _SPEND_FILES[key] = _SpendFile(key)
        return tracker.refresh()


def total_spent_usd() -> float:
    """Cumulative spending recorded in the global ledger (all runs and out-of-run calls)."""
    return _spent(ledger_path())


@dataclass
class _Reservation:
    amounts: dict[Path, float] = field(default_factory=dict)


# =========================================================================== the real backend
def _usage_from_message(message: Any) -> TokenUsage:
    """Read LangChain's standard ``usage_metadata`` (plus the raw OpenAI usage dict where present, to tell a
    missing count from a zero). Counts the provider did not report stay None."""
    usage = getattr(message, "usage_metadata", None)
    if not usage:
        return TokenUsage()
    input_tokens = usage.get("input_tokens")
    output_tokens = usage.get("output_tokens")
    raw = (getattr(message, "response_metadata", None) or {}).get("token_usage")
    if isinstance(
        raw, dict
    ):  # Chat Completions: LangChain turns a missing count into 0, the raw dict does not
        if raw.get("prompt_tokens") is None:
            input_tokens = None
        if raw.get("completion_tokens") is None:
            output_tokens = None
    input_details = usage.get("input_token_details") or {}
    output_details = usage.get("output_token_details") or {}
    return TokenUsage(
        input_tokens=input_tokens,
        cached_input_tokens=input_details.get("cache_read"),
        output_tokens=output_tokens,
        reasoning_tokens=output_details.get("reasoning"),
    )


def usage_from_message(message: Any) -> TokenUsage:
    """Token usage of a LangChain ``AIMessage`` (public form of the reader the real backend uses; agent
    middleware books agent turns with it)."""
    return _usage_from_message(message)


def _usage_from_openai_completion(completion: Any) -> TokenUsage:
    """Usage of an OpenAI ``ChatCompletion`` carried by the SDK's finish-reason exceptions."""
    usage = getattr(completion, "usage", None)
    if usage is None:
        return TokenUsage()
    prompt_details = getattr(usage, "prompt_tokens_details", None)
    completion_details = getattr(usage, "completion_tokens_details", None)
    return TokenUsage(
        input_tokens=getattr(usage, "prompt_tokens", None),
        cached_input_tokens=getattr(prompt_details, "cached_tokens", None) if prompt_details else None,
        output_tokens=getattr(usage, "completion_tokens", None),
        reasoning_tokens=getattr(completion_details, "reasoning_tokens", None)
        if completion_details
        else None,
    )


class LangChainBackend:
    """Calls real models through LangChain (``init_chat_model``), configured from ``ModelParams``.

    - The SDK's own retries are off (``max_retries=0``); the gateway retries.
    - Chat Completions: ``reasoning_effort`` goes into the constructor. ``temperature`` is passed at call
      time, because langchain-openai 1.6.0 silently drops a constructor temperature for gpt-5 models.
    - Responses API (``use_responses_api``): ``reasoning={"effort": ...}`` and ``store=False``; LangChain
      drops ``temperature`` on this path for gpt-5 models, so the gateway never sets one here.
    - Only the ``openai`` provider is wired up; others raise :class:`LLMConfigError`.

    ``model_kwargs`` are extra keyword arguments for every model (tests pass an offline HTTP client).
    """

    SUPPORTED_PROVIDERS = frozenset({"openai"})

    def __init__(self, model_kwargs: Mapping[str, Any] | None = None) -> None:
        self._model_kwargs = dict(model_kwargs or {})
        self._lock = threading.Lock()
        self._models: dict[tuple[str, ModelParams], Any] = {}

    def chat_model(self, model: str, params: ModelParams) -> Any:
        """The LangChain chat model for ``provider:model`` with these parameters (created once, reused).

        Also the hook for agents (``create_agent``) whose calls must be booked through the gateway.
        """
        provider, _ = config.split_model(model)
        if provider not in self.SUPPORTED_PROVIDERS:
            raise LLMConfigError(
                f"provider {provider!r} ({model}) is not wired into the LLM gateway yet; "
                f"supported: {sorted(self.SUPPORTED_PROVIDERS)}"
            )
        key_var = config.PROVIDER_KEY_VARS.get(provider)
        if "api_key" not in self._model_kwargs and key_var and not os.environ.get(key_var, "").strip():
            raise LLMConfigError(
                f"{key_var} is not set: add it to .env (see .env.example) to call {model}; "
                "`uv run papertrail doctor` shows whether it is set"
            )
        cache_key = (model, params)
        with self._lock:
            chat = self._models.get(cache_key)
            if chat is None:
                from langchain.chat_models import init_chat_model

                kwargs: dict[str, Any] = {
                    "max_retries": 0,
                    "timeout": params.timeout_s,
                    "max_tokens": params.max_output_tokens,
                    "use_responses_api": params.use_responses_api,
                }
                if params.use_responses_api:
                    kwargs["store"] = False
                    if params.reasoning_effort is not None:
                        kwargs["reasoning"] = {"effort": params.reasoning_effort}
                elif params.reasoning_effort is not None:
                    kwargs["reasoning_effort"] = params.reasoning_effort
                kwargs.update(self._model_kwargs)
                chat = init_chat_model(model, **kwargs)
                self._models[cache_key] = chat
        return chat

    def complete(self, request: BackendRequest) -> BackendReply:
        import openai
        from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

        chat = self.chat_model(request.model, request.params)
        kinds = {"system": SystemMessage, "user": HumanMessage, "assistant": AIMessage}
        messages = [kinds[role](content=text) for role, text in request.messages]
        call_kwargs: dict[str, Any] = {}
        if request.params.temperature is not None and not request.params.use_responses_api:
            call_kwargs["temperature"] = request.params.temperature
        try:
            if request.response_format is not None:
                runnable = chat.with_structured_output(
                    request.response_format, method="json_schema", include_raw=True, **call_kwargs
                )
                message = runnable.invoke(messages)["raw"]
            else:
                message = chat.invoke(messages, **call_kwargs)
        except openai.LengthFinishReasonError as exc:  # raised by the SDK's parse path for Chat Completions
            return self._reply_from_completion(exc.completion, "length")
        except openai.ContentFilterFinishReasonError as exc:
            return self._reply_from_completion(exc.completion, "content_filter")
        metadata = message.response_metadata or {}
        finish = metadata.get("finish_reason")
        if finish is None and metadata.get("status") == "incomplete":  # Responses API
            reason = (metadata.get("incomplete_details") or {}).get("reason")
            finish = "length" if reason == "max_output_tokens" else (reason or "incomplete")
        elif finish is None and metadata.get("status") == "completed":
            finish = "stop"
        refusal = message.additional_kwargs.get("refusal") if message.additional_kwargs else None
        return BackendReply(
            text=str(message.text),
            usage=_usage_from_message(message),
            finish_reason=finish,
            refusal=refusal or None,
            provider_model=metadata.get("model_name"),
        )

    @staticmethod
    def _reply_from_completion(completion: Any, finish: str) -> BackendReply:
        text = ""
        choices = getattr(completion, "choices", None) or []
        if choices and getattr(choices[0], "message", None) is not None:
            text = choices[0].message.content or ""
        return BackendReply(
            text=text,
            usage=_usage_from_openai_completion(completion),
            finish_reason=finish,
            provider_model=getattr(completion, "model", None),
        )


# =========================================================================== capabilities
Tri = Literal["yes", "no", "unknown"]


def load_capabilities_data(path: Path | None = None) -> dict[str, Any] | None:
    """``capabilities.json`` as plain data, or None when the probe has not been run."""
    path = path or config.capabilities_file()
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_bytes().decode("utf-8-sig"))
    except ValueError as exc:
        raise LLMConfigError(
            f"{path} is not valid JSON ({exc}); delete it and run "
            "`uv run papertrail doctor --online --probe-llm`"
        ) from exc
    if not isinstance(data, dict) or not isinstance(data.get("models"), dict):
        raise LLMConfigError(
            f"{path} has no 'models' mapping; run `uv run papertrail doctor --online --probe-llm`"
        )
    return data


# =========================================================================== the gateway
def _default_warn(message: str) -> None:
    print(message, file=sys.stderr)


class _Shared:
    """State shared by a gateway and the views made with :meth:`LLMGateway.bind`."""

    def __init__(
        self,
        backend: ChatBackend | None,
        capabilities: Mapping[str, Any] | None,
        sleep: Callable[[float], None],
        warn: Callable[[str], None],
    ) -> None:
        self.backend = backend
        self.capabilities = capabilities
        self.capabilities_loaded = capabilities is not None
        self.sleep = sleep
        self.warn = warn
        self.lock = threading.Lock()
        self.missing_capabilities_warned = False
        self.warnings: list[str] = []


class LLMGateway:
    """The one place where model calls happen (SPEC section 6).

    ``store`` binds calls to a run (``runs/<run_id>/calls.jsonl``, the run cap and ``manifest.cost_usd``);
    ``node`` names the pipeline node that the ledger attributes calls to. :meth:`bind` gives a view with
    another run or node that shares the backend and settings. ``backend`` defaults to
    :class:`LangChainBackend`; tests pass ``tests/fake_llm.FakeLLM``. ``capabilities`` defaults to the
    content of ``capabilities.json``; ``sleep`` and ``warn`` are injectable for tests.
    """

    def __init__(
        self,
        *,
        store: RunStore | None = None,
        node: str = "adhoc",
        backend: ChatBackend | None = None,
        capabilities: Mapping[str, Any] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        warn: Callable[[str], None] = _default_warn,
        _shared: _Shared | None = None,
    ) -> None:
        self.store = store
        self.node = node
        self._shared = _shared or _Shared(backend, capabilities, sleep, warn)

    def bind(self, *, store: RunStore | None | Literal[False] = False, node: str | None = None) -> LLMGateway:
        """A view of this gateway for another run and/or node (``store=None`` unbinds the run)."""
        return LLMGateway(
            store=self.store if store is False else store,
            node=node or self.node,
            _shared=self._shared,
        )

    # ------------------------------------------------------------------ settings
    @property
    def backend(self) -> ChatBackend:
        shared = self._shared
        with shared.lock:
            if shared.backend is None:
                shared.backend = LangChainBackend()
            return shared.backend

    @property
    def warnings(self) -> list[str]:
        """Budget and configuration warnings printed so far by this gateway (newest last)."""
        return list(self._shared.warnings)

    def _warn(self, message: str) -> None:
        self._shared.warnings.append(message)
        self._shared.warn(message)

    def capabilities(self) -> Mapping[str, Any] | None:
        shared = self._shared
        with shared.lock:
            if not shared.capabilities_loaded:
                shared.capabilities = load_capabilities_data()
                shared.capabilities_loaded = True
            return shared.capabilities

    def _model_caps(self, model: str) -> Mapping[str, Any] | None:
        caps = self.capabilities()
        if caps is None:
            return None
        entry = caps.get("models", {}).get(model)
        return entry if isinstance(entry, Mapping) else None

    def model_for(self, role: str) -> str:
        """The ``provider:model`` used for ``role``: the configured one, or the probe's fallback when the
        probe found the configured model unavailable (e.g. judge -> the writer's model)."""
        configured = config.model_for(role)
        config.split_model(configured)
        caps = self.capabilities()
        fallback = (caps or {}).get("fallbacks", {}).get(role) if caps else None
        entry = self._model_caps(configured)
        if fallback and entry is not None and entry.get("available") == "no":
            return str(fallback)
        return configured

    def params_for(self, role: str, model: str, *, max_output_tokens: int | None = None) -> ModelParams:
        """Request parameters for ``role`` on ``model``, limited to what the probe found accepted."""
        if role not in config.ROLE_PARAMS:
            raise LLMConfigError(f"unknown role {role!r}; expected one of {config.ROLES}")
        role_params = config.ROLE_PARAMS[role]
        entry = self._model_caps(model)
        local = config.split_model(model)[0] in config.LOCAL_PROVIDERS  # no probe exists for a local model
        if entry is None and not local:
            with self._shared.lock:
                first = not self._shared.missing_capabilities_warned
                self._shared.missing_capabilities_warned = True
            if first:
                self._warn(
                    f"No capability probe result for {model}: sending neither temperature nor reasoning "
                    "effort (conservative default). Run `uv run papertrail doctor --online --probe-llm`."
                )
        accepts_effort = entry is not None and entry.get("accepts_reasoning_effort") == "yes"
        accepts_temperature = entry is not None and entry.get("accepts_temperature") == "yes"
        use_responses = config.USE_RESPONSES_API
        return ModelParams(
            max_output_tokens=max_output_tokens or role_params.max_output_tokens,
            timeout_s=role_params.timeout_s,
            reasoning_effort=role_params.reasoning_effort if accepts_effort else None,
            temperature=(role_params.temperature if accepts_temperature and not use_responses else None),
            use_responses_api=use_responses,
        )

    # ------------------------------------------------------------------ public calls
    def call_structured(
        self,
        role: str,
        prompt_id: str,
        variables: Mapping[str, Any],
        schema: type[BaseModel],
        *,
        cache: bool = True,
        nonce: str | None = None,
        node: str | None = None,
        max_output_tokens: int | None = None,
        followup: Sequence[tuple[str, str]] | None = None,
    ) -> tuple[BaseModel, CallRecord]:
        """Ask for an instance of ``schema``. Returns ``(parsed, record)``; ``record`` is the ledger line of
        the answering attempt (earlier failed attempts have their own lines).

        ``followup`` continues the conversation after the rendered prompt with ``(role, text)`` messages,
        roles ``assistant`` and ``user``: a node that checks a reply with rules of its own (e.g. "every
        cited evidence id exists") re-asks once by passing its previous reply and the problems it found.
        The messages are part of the cache key; without ``followup`` the key is the same as before."""
        model = self.model_for(role)
        params = self.params_for(role, model, max_output_tokens=max_output_tokens)
        return self.invoke(
            role=role,
            model=model,
            params=params,
            prompt_id=prompt_id,
            variables=variables,
            schema=schema,
            cache=cache,
            nonce=nonce,
            node=node,
            followup=followup,
        )

    def call_text(
        self,
        role: str,
        prompt_id: str,
        variables: Mapping[str, Any],
        *,
        cache: bool = True,
        nonce: str | None = None,
        node: str | None = None,
        max_output_tokens: int | None = None,
        followup: Sequence[tuple[str, str]] | None = None,
    ) -> tuple[str, CallRecord]:
        """Ask for plain text (stripped). Returns ``(text, record)``.

        ``followup`` works as in :meth:`call_structured`: a node that checks a text with rules of its own
        (e.g. "no bullet lists", "within the word budget") re-asks once by passing its previous reply and the
        problems it found (step 07). Without ``followup`` the cache key is the same as before."""
        model = self.model_for(role)
        params = self.params_for(role, model, max_output_tokens=max_output_tokens)
        text, record = self.invoke(
            role=role,
            model=model,
            params=params,
            prompt_id=prompt_id,
            variables=variables,
            schema=None,
            cache=cache,
            nonce=nonce,
            node=node,
            followup=followup,
        )
        return str(text), record

    # ------------------------------------------------------------------ agents
    def agent_chat_model(self, role: str = "agent") -> Any:
        """The LangChain chat model of ``role`` (configured model, probe-limited parameters, SDK retries
        off), for ``create_agent``, which needs the model object itself. Every call the agent makes with it
        must be booked with :meth:`call_external`; ``papertrail.agents.booking.GatewayBookingMiddleware``
        does that for each model turn."""
        model = self.model_for(role)
        params = self.params_for(role, model)
        build = getattr(self.backend, "chat_model", None)
        if build is None:
            raise LLMConfigError(
                f"the {type(self.backend).__name__} backend cannot build chat models for agents"
            )
        return build(model, params)

    def call_external(
        self,
        *,
        role: str,
        prompt_id: str,
        request: Mapping[str, Any],
        send: Callable[[], ExternalReply],
        input_chars: int,
        cache: bool = True,
        node: str | None = None,
    ) -> tuple[Any, CallRecord]:
        """Book one model call that other code makes, e.g. one model turn of a LangChain agent loop, exactly
        like the gateway's own calls (ledger, both spending caps, disk cache, retries). The probe roles
        (``config.PROBE_ROLES``, e.g. the local base model of build step 09D) are booked here too.

        - ``request`` is a JSON-ready description of everything sent (messages, tool schemas, settings).
          With the role's model and parameters and the prompt's id, version and text hash it forms the cache
          key. ``prompt_id`` names the prompt that governs the call (an agent's system prompt); the ledger
          records it as ``<id>@<version>``.
        - A cache hit returns the stored output without calling ``send``: a ledger line with
          ``cache_hit=true`` and no cost.
        - Otherwise both caps are checked against an upper bound (``input_chars`` at the input price plus
          the role's maximum output tokens) before ``send`` runs; :class:`BudgetExceeded` means nothing was
          sent or booked.
        - Rate limits, server errors, timeouts and connection errors raised by ``send`` are retried with
          backoff; any other error raises :class:`LLMCallError`. Every attempt is one ledger line.
        - A reply that stopped at the output limit raises :class:`LLMOutputTruncated`, a refusal
          :class:`LLMRefusal`; both are booked first and never cached.

        Returns ``(output, record)``: the reply's ``output`` and its ledger line.
        """
        if role not in config.ALL_ROLES:
            raise LLMConfigError(f"unknown role {role!r}; expected one of {config.ALL_ROLES}")
        node = node or self.node
        prompt = load_prompt(prompt_id)
        if prompt.role is not None and prompt.role != role:
            raise PromptError(f"prompt {prompt.ref} is written for role {prompt.role!r}, not {role!r}")
        model = self.model_for(role)
        params = self.params_for(role, model)
        key = input_hash(
            cache_format=CACHE_FORMAT,
            kind="external",
            model=model,
            params=params.cache_part(),
            prompt=prompt.ref,
            prompt_sha256=prompt.sha256,
            request=dict(request),
        )
        meta = _CallMeta(role=role, model=model, prompt=prompt, node=node, key=key)
        if cache:
            hit = self._external_from_cache(meta)
            if hit is not None:
                return hit
        price = _price(model)
        retries = 0
        while True:
            estimate = estimate_upper_bound(price, (), input_chars, params.max_output_tokens)
            reservation = self._reserve(estimate, model=model)
            started = time.monotonic()
            try:
                reply = send()
            except LLMError:
                self._release(reservation)
                raise
            except Exception as exc:  # classify, book the failed attempt, maybe retry
                status, retryable = classify_error(exc)
                record = self._record(
                    meta,
                    TokenUsage(),
                    0.0,
                    time.monotonic() - started,
                    status=status,
                    error=_short_error(exc),
                )
                self._settle(reservation, record)
                if retryable and retries < config.MAX_TRANSIENT_RETRIES:
                    delay = config.RETRY_BACKOFF_S[min(retries, len(config.RETRY_BACKOFF_S) - 1)]
                    retries += 1
                    self._shared.sleep(delay)
                    continue
                attempts = f" after {retries} retries" if retries else ""
                raise LLMCallError(
                    f"{model} call for {prompt.ref} failed{attempts}: {record.error}",
                    status=status,
                    record=record,
                    code=_str_or_none(getattr(exc, "code", None)),
                    param=_str_or_none(getattr(exc, "param", None)),
                    retryable=retryable,
                ) from exc
            except BaseException:  # e.g. KeyboardInterrupt: free the reservation, book nothing
                self._release(reservation)
                raise
            latency = time.monotonic() - started
            cost = cost_usd(price, reply.usage)
            usage_status = STATUS_OK
            if cost is None:  # usage not reported: charge the pre-call upper bound so the cap still holds
                cost, usage_status = estimate, STATUS_USAGE_MISSING
            if reply.finish_reason == "length":
                record = self._record(
                    meta,
                    reply.usage,
                    cost,
                    latency,
                    status=STATUS_TRUNCATED,
                    error=f"output stopped at max_output_tokens={params.max_output_tokens}",
                )
                self._settle(reservation, record)
                raise LLMOutputTruncated(
                    f"{model} reply for {prompt.ref} hit the limit of {params.max_output_tokens} output "
                    "tokens (visible plus reasoning) before it was complete",
                    status=STATUS_TRUNCATED,
                    record=record,
                )
            if reply.refusal or reply.finish_reason == "content_filter":
                why = reply.refusal or "stopped by the provider's content filter"
                record = self._record(
                    meta,
                    reply.usage,
                    cost,
                    latency,
                    status=STATUS_REFUSED,
                    error=_short_error(f"refusal: {why}"),
                )
                self._settle(reservation, record)
                raise LLMRefusal(f"{model} refused {prompt.ref}: {why}", status=STATUS_REFUSED, record=record)
            record = self._record(meta, reply.usage, cost, latency, status=usage_status)
            self._settle(reservation, record)
            if cache:
                text = json.dumps(reply.output, ensure_ascii=False, sort_keys=True)
                backend_reply = BackendReply(
                    text=text,
                    usage=reply.usage,
                    finish_reason=reply.finish_reason,
                    provider_model=reply.provider_model,
                )
                self._write_cache(meta, reply.output, backend_reply, cost)
            return reply.output, record

    def _external_from_cache(self, meta: _CallMeta) -> tuple[Any, CallRecord] | None:
        started = time.monotonic()
        path = self._cache_path(meta.key)
        if not path.is_file():
            return None
        try:
            output = json.loads(path.read_bytes().decode("utf-8"))["output"]
        except (ValueError, KeyError, TypeError) as exc:  # unreadable: ask again
            self._warn(f"Ignoring cache entry {path.name} for {meta.prompt.ref}: {_short_error(exc)}")
            return None
        record = self._record(
            meta, TokenUsage(), 0.0, time.monotonic() - started, status=STATUS_OK, cache_hit=True
        )
        self._settle(None, record)
        return output, record

    # ------------------------------------------------------------------ the call itself
    def invoke(
        self,
        *,
        role: str,
        model: str,
        params: ModelParams,
        prompt_id: str,
        variables: Mapping[str, Any],
        schema: type[BaseModel] | None = None,
        cache: bool = True,
        nonce: str | None = None,
        node: str | None = None,
        cache_rejections: bool = False,
        followup: Sequence[tuple[str, str]] | None = None,
    ) -> tuple[Any, CallRecord]:
        """Lower-level call with an explicit model and parameters (used by the capability probe).

        ``cache_rejections`` also caches a request the provider rejected as invalid (HTTP 400), so that
        asking again replays the rejection instead of sending it; the probe uses this for parameter tests.
        ``followup``: see :meth:`call_structured`.
        """
        if role not in config.ROLES:
            raise LLMConfigError(f"unknown role {role!r}; expected one of {config.ROLES}")
        node = node or self.node
        prompt = load_prompt(prompt_id)
        expected_output = "text" if schema is None else schema.__name__
        if prompt.role is not None and prompt.role != role:
            raise PromptError(f"prompt {prompt.ref} is written for role {prompt.role!r}, not {role!r}")
        if prompt.output is not None and prompt.output != expected_output:
            raise PromptError(
                f"prompt {prompt.ref} declares output {prompt.output!r}, not {expected_output!r}"
            )
        rendered = prompt.render(variables)
        extra = _followup_messages(followup)
        response_format = response_format_for(schema) if schema is not None else None
        key_parts: dict[str, Any] = {
            "cache_format": CACHE_FORMAT,
            "kind": "structured" if schema is not None else "text",
            "model": model,
            "params": params.cache_part(),
            "prompt": prompt.ref,
            "prompt_sha256": prompt.sha256,
            "variables": dict(variables),
            "schema": schema_fingerprint(schema) if schema is not None else None,
            "nonce": nonce,
        }
        if extra:  # only then: every key of a call without follow-up messages stays what it was
            key_parts["followup"] = [list(message) for message in extra]
        key = input_hash(**key_parts)
        meta = _CallMeta(role=role, model=model, prompt=prompt, node=node, key=key)

        if cache:
            hit = self._from_cache(meta, schema, cache_rejections)
            if hit is not None:
                return hit
        price = _price(model)
        messages: tuple[tuple[str, str], ...] = (("user", rendered), *extra)
        schema_chars = len(json.dumps(response_format)) if response_format else 0
        retries = 0
        reasks = 0
        while True:
            estimate = estimate_upper_bound(price, messages, schema_chars, params.max_output_tokens)
            reservation = self._reserve(estimate, model=model)
            request = BackendRequest(
                model=model,
                messages=messages,
                params=params,
                response_format=response_format,
                prompt_id=prompt.id,
            )
            started = time.monotonic()
            try:
                reply = self.backend.complete(request)
            except LLMConfigError:
                self._release(reservation)
                raise
            except Exception as exc:  # classify, book the failed attempt, maybe retry
                latency = time.monotonic() - started
                status, retryable = classify_error(exc)
                record = self._record(
                    meta, TokenUsage(), 0.0, latency, status=status, error=_short_error(exc)
                )
                self._settle(reservation, record)
                code, param = getattr(exc, "code", None), getattr(exc, "param", None)
                if retryable and retries < config.MAX_TRANSIENT_RETRIES:
                    delay = config.RETRY_BACKOFF_S[min(retries, len(config.RETRY_BACKOFF_S) - 1)]
                    retries += 1
                    self._shared.sleep(delay)
                    continue
                if cache and cache_rejections and status == "invalid_request":
                    self._cache_rejection(key, status, code, param, record.error)
                attempts = f" after {retries} retries" if retries else ""
                raise LLMCallError(
                    f"{model} call for {prompt.ref} failed{attempts}: {record.error}",
                    status=status,
                    record=record,
                    code=_str_or_none(code),
                    param=_str_or_none(param),
                    retryable=retryable,
                ) from exc
            except BaseException:  # e.g. KeyboardInterrupt: free the reservation, book nothing
                self._release(reservation)
                raise
            latency = time.monotonic() - started

            cost = cost_usd(price, reply.usage)
            usage_status = STATUS_OK
            if cost is None:  # usage not reported: charge the pre-call upper bound so the cap still holds
                cost, usage_status = estimate, STATUS_USAGE_MISSING

            if reply.finish_reason == "length":
                record = self._record(
                    meta,
                    reply.usage,
                    cost,
                    latency,
                    status=STATUS_TRUNCATED,
                    error=f"output stopped at max_output_tokens={params.max_output_tokens}",
                )
                self._settle(reservation, record)
                raise LLMOutputTruncated(
                    f"{model} reply for {prompt.ref} hit the limit of {params.max_output_tokens} output "
                    "tokens (visible plus reasoning) before it was complete; raise max_output_tokens for "
                    "this role in "
                    "config.ROLE_PARAMS or lower its reasoning effort",
                    status=STATUS_TRUNCATED,
                    record=record,
                )
            if reply.refusal or reply.finish_reason == "content_filter":
                why = reply.refusal or "stopped by the provider's content filter"
                record = self._record(
                    meta,
                    reply.usage,
                    cost,
                    latency,
                    status=STATUS_REFUSED,
                    error=_short_error(f"refusal: {why}"),
                )
                self._settle(reservation, record)
                raise LLMRefusal(f"{model} refused {prompt.ref}: {why}", status=STATUS_REFUSED, record=record)

            if schema is None:
                text = reply.text.strip()
                if not text:
                    record = self._record(
                        meta,
                        reply.usage,
                        cost,
                        latency,
                        status=STATUS_EMPTY,
                        error="the reply has no visible text",
                    )
                    self._settle(reservation, record)
                    raise LLMCallError(
                        f"{model} returned no text for {prompt.ref}", status=STATUS_EMPTY, record=record
                    )
                record = self._record(meta, reply.usage, cost, latency, status=usage_status)
                self._settle(reservation, record)
                if cache:
                    self._write_cache(meta, text, reply, cost)
                return text, record

            try:
                parsed = parse_structured(reply.text, schema)
            except ValueError as exc:  # json errors and pydantic.ValidationError
                problem = str(exc)
                record = self._record(
                    meta,
                    reply.usage,
                    cost,
                    latency,
                    status=STATUS_SCHEMA_INVALID,
                    error=_short_error(f"{type(exc).__name__}: {problem}"),
                )
                self._settle(reservation, record)
                if reasks < config.MAX_SCHEMA_REASKS:
                    reasks += 1
                    retry_prompt = load_prompt(SCHEMA_RETRY_PROMPT_ID)
                    error_text = (
                        problem
                        if len(problem) <= _MAX_REASK_ERROR_CHARS
                        else (problem[: _MAX_REASK_ERROR_CHARS - 3] + "...")
                    )
                    messages = (
                        *messages,
                        ("assistant", reply.text),
                        ("user", retry_prompt.render({"error": error_text, "schema_name": schema.__name__})),
                    )
                    continue
                self._log_schema_failure(meta, reply.text, problem)
                raise LLMSchemaError(
                    f"{model} reply for {prompt.ref} failed the {schema.__name__} schema twice "
                    f"(asked again once with the error): {_short_error(problem)}",
                    status=STATUS_SCHEMA_INVALID,
                    record=record,
                ) from exc
            record = self._record(meta, reply.usage, cost, latency, status=usage_status)
            self._settle(reservation, record)
            if cache:
                self._write_cache(meta, parsed.model_dump(mode="json"), reply, cost)
            return parsed, record

    # ------------------------------------------------------------------ ledger
    def _record(
        self,
        meta: _CallMeta,
        usage: TokenUsage,
        cost: float,
        latency: float,
        *,
        status: str,
        cache_hit: bool = False,
        error: str | None = None,
    ) -> CallRecord:
        return CallRecord(
            ts=utc_now(),
            run_id=self.store.run_id if self.store is not None else None,
            node=meta.node,
            role=meta.role,
            model=meta.model,
            prompt_id=meta.prompt.ref,
            cache_key=meta.key,
            input_tokens=usage.input_tokens,
            cached_input_tokens=usage.cached_input_tokens,
            output_tokens=usage.output_tokens,
            reasoning_tokens=usage.reasoning_tokens,
            cost_usd=round(cost, 10),
            latency_s=round(max(latency, 0.0), 3),
            cache_hit=cache_hit,
            status=status,
            error=error,
        )

    def _write_ledger(self, record: CallRecord) -> None:
        append_jsonl(ledger_path(), record)
        if self.store is not None:
            self.store.append_jsonl(CALLS_FILE, record)

    # ------------------------------------------------------------------ budget
    def _scopes(self) -> list[tuple[str, Path, float, str]]:
        scopes = [
            (
                "total",
                ledger_path(),
                config.total_budget_usd(),
                "Raise PAPERTRAIL_TOTAL_BUDGET_USD in .env only if you accept the extra spending.",
            )
        ]
        if self.store is not None:
            scopes.append(
                (
                    f"run {self.store.run_id}",
                    self.store.path(CALLS_FILE),
                    config.run_budget_usd(),
                    "The run stops here; raise PAPERTRAIL_RUN_BUDGET_USD in .env to allow longer runs.",
                )
            )
        return scopes

    def _reserve(self, estimate: float, *, model: str) -> _Reservation:
        """Refuse the call if spent + reserved + estimate would pass a cap; otherwise reserve the estimate."""
        with _BUDGET_LOCK:
            reservation = _Reservation()
            for scope, path, cap, hint in self._scopes():
                key = path.resolve()
                spent = _spent(path)
                reserved = _RESERVED.get(key, 0.0)
                if spent + reserved + estimate > cap + 1e-12:
                    raise BudgetExceeded(
                        scope, spent=spent, reserved=reserved, estimate=estimate, cap=cap, hint=hint
                    )
                reservation.amounts[key] = estimate
            for key, amount in reservation.amounts.items():
                _RESERVED[key] = _RESERVED.get(key, 0.0) + amount
            return reservation

    def _release(self, reservation: _Reservation) -> None:
        with _BUDGET_LOCK:
            for key, amount in reservation.amounts.items():
                left = _RESERVED.get(key, 0.0) - amount
                _RESERVED[key] = left if left > 1e-12 else 0.0
            reservation.amounts.clear()

    def _settle(self, reservation: _Reservation | None, record: CallRecord) -> None:
        """Book one attempt: ledger line(s), release its reservation, run cost in the manifest, warnings."""
        with _BUDGET_LOCK:
            try:
                self._write_ledger(record)
            finally:
                if reservation is not None:
                    self._release(reservation)
            if record.cost_usd > 0:
                if self.store is not None:
                    run_total = _spent(self.store.path(CALLS_FILE))
                    self.store.update_manifest(cost_usd=round(run_total, 10))
                self._check_warning_levels()

    def _check_warning_levels(self) -> None:
        cap = config.total_budget_usd()
        if cap <= 0:
            return
        path = ledger_path().resolve()
        spent = _spent(path)
        share = spent / cap
        crossed = [level for level in config.BUDGET_WARNING_LEVELS if share >= level]
        if not crossed:
            return
        level = max(crossed)
        if _WARNED_LEVEL.get(path, 0.0) >= level:
            return
        _WARNED_LEVEL[path] = level
        self._warn(
            f"Budget warning: cumulative spending is ${spent:.4f}, {share:.0%} of the total cap "
            f"${cap:.2f} (warning level {level:.0%})."
        )

    # ------------------------------------------------------------------ disk cache
    @staticmethod
    def _cache_path(key: str, suffix: str = ".json") -> Path:
        return config.llm_cache_dir() / key[:2] / f"{key}{suffix}"

    def _from_cache(
        self, meta: _CallMeta, schema: type[BaseModel] | None, cache_rejections: bool
    ) -> tuple[Any, CallRecord] | None:
        started = time.monotonic()
        path = self._cache_path(meta.key)
        if path.is_file():
            try:
                entry = json.loads(path.read_bytes().decode("utf-8"))
                output = entry["output"]
                value: Any = schema.model_validate(output) if schema is not None else str(output)
            except (ValueError, KeyError, TypeError) as exc:  # unreadable or no longer valid: ask again
                self._warn(f"Ignoring cache entry {path.name} for {meta.prompt.ref}: {_short_error(exc)}")
                return None
            record = self._record(
                meta, TokenUsage(), 0.0, time.monotonic() - started, status=STATUS_OK, cache_hit=True
            )
            self._settle(None, record)
            return value, record
        if cache_rejections:
            rejected = self._cache_path(meta.key, ".rejected.json")
            if rejected.is_file():
                entry = json.loads(rejected.read_bytes().decode("utf-8"))
                record = self._record(
                    meta,
                    TokenUsage(),
                    0.0,
                    time.monotonic() - started,
                    status=str(entry["status"]),
                    cache_hit=True,
                    error=entry.get("error"),
                )
                self._settle(None, record)
                raise LLMCallError(
                    f"{meta.model} call for {meta.prompt.ref} was rejected before (replayed from the cache): "
                    f"{entry.get('error')}",
                    status=str(entry["status"]),
                    record=record,
                    code=entry.get("code"),
                    param=entry.get("param"),
                )
        return None

    def cache_entry(self, key: str) -> dict[str, Any] | None:
        """The disk-cache entry of a request (its output, plus the usage, cost and reply length of the call
        that produced it), or None. ``key`` is ``CallRecord.cache_key``."""
        path = self._cache_path(key)
        if not path.is_file():
            return None
        return json.loads(path.read_bytes().decode("utf-8"))

    def _write_cache(self, meta: _CallMeta, output: Any, reply: BackendReply, cost: float) -> None:
        usage = reply.usage
        entry = {
            "key": meta.key,
            "created_at": utc_now().isoformat().replace("+00:00", "Z"),
            "model": meta.model,
            "provider_model": reply.provider_model,
            "prompt": meta.prompt.ref,
            "output": output,
            "reply_chars": len(reply.text),
            "usage": {
                "input_tokens": usage.input_tokens,
                "cached_input_tokens": usage.cached_input_tokens,
                "output_tokens": usage.output_tokens,
                "reasoning_tokens": usage.reasoning_tokens,
            },
            "cost_usd": cost,
        }
        payload = json.dumps(entry, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        atomic_write_bytes(self._cache_path(meta.key), payload.encode("utf-8"))

    def _cache_rejection(self, key: str, status: str, code: Any, param: Any, error: str | None) -> None:
        entry = {
            "key": key,
            "recorded_at": utc_now().isoformat().replace("+00:00", "Z"),
            "status": status,
            "code": _str_or_none(code),
            "param": _str_or_none(param),
            "error": error,
        }
        payload = json.dumps(entry, ensure_ascii=False, indent=2) + "\n"
        atomic_write_bytes(self._cache_path(key, ".rejected.json"), payload.encode("utf-8"))

    # ------------------------------------------------------------------ failure log
    def _log_schema_failure(self, meta: _CallMeta, last_reply: str, problem: str) -> None:
        """A structured call failed twice in a run: keep the evidence, add a line to eval/failures.jsonl."""
        if self.store is None:
            return
        stamp = utc_now()
        relpath = f"llm_failures/{meta.prompt.id}-{meta.key[:12]}-{stamp:%Y%m%dT%H%M%S}.json"
        self.store.write_json(
            relpath,
            {
                "prompt": meta.prompt.ref,
                "model": meta.model,
                "node": meta.node,
                "cache_key": meta.key,
                "last_reply": last_reply,
                "error": problem,
            },
        )
        try:
            task_id = self.store.read_manifest().brief.task_id
        except (ArchiveError, OSError):
            task_id = None
        append_failure(
            run_id=self.store.run_id,
            task_id=task_id,
            stage=meta.node,
            type="other",
            severity=2,
            summary=_short_error(
                f"structured output for {meta.prompt.ref} ({meta.model}) failed its schema twice: {problem}"
            ),
            evidence_path=f"runs/{self.store.run_id}/{relpath}",
            detected_by="runtime",
            now=stamp,
        )


@dataclass(frozen=True)
class _CallMeta:
    role: str
    model: str
    prompt: Prompt
    node: str
    key: str


def _str_or_none(value: Any) -> str | None:
    return None if value is None else str(value)


# =========================================================================== ledger report (`budget`)
@dataclass
class _Bucket:
    calls: int = 0
    cache_hits: int = 0
    cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0

    def add(self, record: CallRecord) -> None:
        self.calls += 1
        self.cache_hits += int(record.cache_hit)
        self.cost_usd += record.cost_usd
        self.input_tokens += record.input_tokens or 0
        self.output_tokens += record.output_tokens or 0
        self.reasoning_tokens += record.reasoning_tokens or 0


@dataclass
class LedgerReport:
    """Totals of the global ledger, as shown by ``papertrail budget``."""

    path: Path
    total: _Bucket = field(default_factory=_Bucket)
    by_node: dict[str, _Bucket] = field(default_factory=dict)
    by_model: dict[str, _Bucket] = field(default_factory=dict)
    by_status: dict[str, int] = field(default_factory=dict)
    runs: set[str] = field(default_factory=set)

    @property
    def cache_hit_rate(self) -> float | None:
        return self.total.cache_hits / self.total.calls if self.total.calls else None


def ledger_report(path: Path | None = None) -> LedgerReport:
    """Read and validate every ledger line; totals by node, model and status."""
    path = path or ledger_path()
    report = LedgerReport(path=path)
    for record in read_jsonl(path, CallRecord, missing_ok=True):
        report.total.add(record)
        report.by_node.setdefault(record.node, _Bucket()).add(record)
        report.by_model.setdefault(record.model, _Bucket()).add(record)
        report.by_status[record.status] = report.by_status.get(record.status, 0) + 1
        if record.run_id:
            report.runs.add(record.run_id)
    return report


def format_budget_report(report: LedgerReport) -> str:
    total_cap = config.total_budget_usd()
    spent = report.total.cost_usd
    share = f"{spent / total_cap:.2%}" if total_cap > 0 else "n/a"
    lines = [
        f"PaperTrail budget (ledger: {report.path})",
        f"Total spent:     ${spent:.6f} of the ${total_cap:.2f} total cap ({share})",
        f"Remaining:       ${max(total_cap - spent, 0.0):.6f}",
        f"Run cap:         ${config.run_budget_usd():.2f} per run ({len(report.runs)} runs in the ledger)",
    ]
    rate = report.cache_hit_rate
    rate_text = f"{rate:.1%}" if rate is not None else "n/a (no calls yet)"
    lines.append(
        f"Calls:           {report.total.calls} ledger lines, {report.total.cache_hits} served from the "
        f"cache (cache-hit rate {rate_text})"
    )
    if report.by_status:
        statuses = ", ".join(f"{status} {count}" for status, count in sorted(report.by_status.items()))
        lines.append(f"By status:       {statuses}")

    def table(title: str, buckets: dict[str, _Bucket]) -> None:
        if not buckets:
            return
        width = max(len(title), *(len(name) for name in buckets))
        lines.append("")
        lines.append(
            f"{title.ljust(width)}  {'calls':>5}  {'cached':>6}  {'input tok':>9}  {'output tok':>10}  "
            f"{'reasoning':>9}  {'cost USD':>10}  {'share':>6}"
        )
        for name, bucket in sorted(buckets.items(), key=lambda item: (-item[1].cost_usd, item[0])):
            part = f"{bucket.cost_usd / spent:.1%}" if spent > 0 else "-"
            lines.append(
                f"{name.ljust(width)}  {bucket.calls:>5}  {bucket.cache_hits:>6}  {bucket.input_tokens:>9}  "
                f"{bucket.output_tokens:>10}  {bucket.reasoning_tokens:>9}  "
                f"{bucket.cost_usd:>10.6f}  {part:>6}"
            )

    table("node", report.by_node)
    table("model", report.by_model)
    return "\n".join(lines)


def describe_params(params: ModelParams) -> str:
    """Short human-readable form of request parameters (for doctor output)."""
    parts = ["Responses API" if params.use_responses_api else "Chat Completions"]
    if params.reasoning_effort is not None:
        parts.append(f"reasoning_effort={params.reasoning_effort}")
    if params.temperature is not None:
        parts.append(f"temperature={params.temperature}")
    return ", ".join(parts)


__all__ = [
    "BackendReply",
    "BackendRequest",
    "BudgetExceeded",
    "ChatBackend",
    "ExternalReply",
    "LLMCallError",
    "LLMConfigError",
    "LLMError",
    "LLMGateway",
    "LLMOutputTruncated",
    "LLMRefusal",
    "LLMSchemaError",
    "LangChainBackend",
    "ModelParams",
    "Prompt",
    "PromptError",
    "TokenUsage",
    "cost_usd",
    "describe_params",
    "format_budget_report",
    "ledger_report",
    "load_prompt",
    "redact",
    "total_spent_usd",
    "usage_from_message",
]
