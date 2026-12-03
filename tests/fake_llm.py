"""FakeLLM: a stand-in for the real model backend of the LLM gateway. Test code only (CLAUDE.md red line 3).

It answers ``BackendRequest``s without any network access:

- preset answers by prompt id (a Pydantic object, a dict, a JSON/text string, or a callable that receives
  the request and returns one of those or raises); several answers for one prompt id are used in order and
  the last one repeats;
- ``fail_on_call(n)`` raises an error on the n-th call (a rate-limit error by default);
- ``reply_on_call(n, text)`` returns raw text on the n-th call, e.g. content that fails the schema;
- every call reports the configured token usage, so costs are predictable.

All calls are recorded in ``requests`` (thread-safe), which lets tests check what the gateway sent.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from typing import Any

from langchain_core.exceptions import ModelRateLimitError
from pydantic import BaseModel

from papertrail.llm import BackendReply, BackendRequest, TokenUsage

DEFAULT_USAGE = TokenUsage(
    input_tokens=1000, cached_input_tokens=200, output_tokens=300, reasoning_tokens=100
)


def rate_limit_error() -> ModelRateLimitError:
    """The provider-neutral LangChain error that real integrations raise for HTTP 429."""
    return ModelRateLimitError("Rate limit reached for requests (fake)")


class FakeLLM:
    """Backend test double; see the module docstring."""

    def __init__(
        self,
        outputs: dict[str, Any] | None = None,
        *,
        usage: TokenUsage = DEFAULT_USAGE,
        finish_reason: str = "stop",
    ) -> None:
        self._lock = threading.Lock()
        self._outputs: dict[str, list[Any]] = {}
        self._used: dict[str, int] = {}
        self._errors: dict[int, BaseException] = {}
        self._raw: dict[int, BackendReply] = {}
        self.usage = usage
        self.finish_reason = finish_reason
        self.requests: list[BackendRequest] = []
        for prompt_id, value in (outputs or {}).items():
            self.set_output(prompt_id, value)

    # ------------------------------------------------------------------ configuration
    def set_output(self, prompt_id: str, *values: Any) -> FakeLLM:
        """Answers for a prompt id, used in order; the last one repeats."""
        if not values:
            raise ValueError("give at least one answer")
        with self._lock:
            self._outputs[prompt_id] = list(values)
            self._used[prompt_id] = 0
        return self

    def fail_on_call(self, n: int, error: BaseException | None = None) -> FakeLLM:
        """Raise ``error`` (default: a rate-limit error) on the n-th call (1-based, counting all prompts)."""
        self._errors[n] = error or rate_limit_error()
        return self

    def reply_on_call(
        self,
        n: int,
        text: str,
        *,
        finish_reason: str = "stop",
        usage: TokenUsage | None = None,
        refusal: str | None = None,
    ) -> FakeLLM:
        """Return this raw text on the n-th call, e.g. JSON that does not fit the schema."""
        self._raw[n] = BackendReply(
            text=text, usage=usage or self.usage, finish_reason=finish_reason, refusal=refusal
        )
        return self

    @property
    def calls(self) -> int:
        with self._lock:
            return len(self.requests)

    # ------------------------------------------------------------------ the backend interface
    def complete(self, request: BackendRequest) -> BackendReply:
        with self._lock:
            self.requests.append(request)
            number = len(self.requests)
            error = self._errors.get(number)
            raw = self._raw.get(number)
            value = None
            if error is None and raw is None:
                answers = self._outputs.get(request.prompt_id)
                if not answers:
                    raise AssertionError(f"FakeLLM has no answer for prompt {request.prompt_id!r}")
                index = min(self._used[request.prompt_id], len(answers) - 1)
                self._used[request.prompt_id] += 1
                value = answers[index]
        if error is not None:
            raise error
        if raw is not None:
            return raw
        if callable(value) and not isinstance(value, BaseModel):
            value = value(request)
        return BackendReply(
            text=_as_text(value),
            usage=self.usage,
            finish_reason=self.finish_reason,
            provider_model=request.model.partition(":")[2],
        )


def _as_text(value: Any) -> str:
    if isinstance(value, BaseModel):
        return value.model_dump_json()
    if isinstance(value, dict | list):
        return json.dumps(value)
    if isinstance(value, str):
        return value
    raise TypeError(f"FakeLLM cannot turn a {type(value).__name__} into a reply")


Answer = Callable[[BackendRequest], Any]
