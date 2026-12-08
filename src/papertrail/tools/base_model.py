"""A base (not instruction-tuned) language model that continues a text, served by Ollama on this machine
(build step 09D, ``docs/build/STEP_09D_detector_probe.md``).

``POST <host>/api/generate`` with ``raw: true`` (no prompt template is applied: the model sees the text as it
is), ``stream: false`` and the sampling settings under ``options`` (Ollama API documentation, "Generate a
completion": parameters ``raw``, ``options``, ``stream``; "Request (Raw Mode)"; "Request (Reproducible
outputs)" for ``seed``). The answer's ``response`` is the continuation, ``done_reason`` says why it ended
(``stop`` or ``length``), ``prompt_eval_count`` and ``eval_count`` are the token counts.

Every call is booked through :meth:`papertrail.llm.LLMGateway.call_external` with role ``base``: a ledger
line (cost zero, the model is local) and the disk cache keyed by the whole request including the seed. A
server that cannot be reached or that answers with an error is a failed call (``LLMCallError``, one ledger
line with the reason); it is not retried. The model name comes from ``config.model_for("base")`` and the
host from ``config.ollama_host()``; neither is written here.

A continuation that stops at the token limit is normal for a base model and is returned with
``done_reason == "length"``; it is not the gateway's "truncated" error, which is for answers that must be
complete.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import httpx

from papertrail import config
from papertrail.llm import ExternalReply, LLMGateway, TokenUsage
from papertrail.schemas import CallRecord

ROLE = "base"
GENERATE_PATH = "/api/generate"


class BaseModelError(RuntimeError):
    """The local base model cannot be used as asked (the message says why and what to do)."""


@dataclass(frozen=True)
class Sampling:
    """Sampling settings of one continuation. ``stop`` are strings that end the continuation (not part of
    the returned text); ``num_predict`` is the token limit."""

    seed: int
    num_predict: int
    stop: tuple[str, ...] = ()
    temperature: float = float(config.BASE_SAMPLING["temperature"])
    top_p: float = float(config.BASE_SAMPLING["top_p"])
    top_k: int = int(config.BASE_SAMPLING["top_k"])
    repeat_penalty: float = float(config.BASE_SAMPLING["repeat_penalty"])
    num_ctx: int = int(config.BASE_SAMPLING["num_ctx"])

    def options(self) -> dict[str, Any]:
        """The ``options`` object of the request."""
        return {
            "seed": self.seed,
            "num_predict": self.num_predict,
            "stop": list(self.stop),
            "temperature": self.temperature,
            "top_p": self.top_p,
            "top_k": self.top_k,
            "repeat_penalty": self.repeat_penalty,
            "num_ctx": self.num_ctx,
        }


@dataclass(frozen=True)
class Completion:
    """One continuation: the text after the prompt, why it ended, and its ledger line."""

    text: str
    done_reason: str | None
    record: CallRecord


def model_name(spec: str) -> str:
    """The Ollama model of a ``provider:model`` value; raises when the provider is not ``ollama``."""
    provider, name = config.split_model(spec)
    if provider != "ollama":
        raise BaseModelError(
            f"the base model is {spec!r}; only the provider 'ollama' is supported "
            f"(set {config.MODEL_ENV_VARS[ROLE]}=ollama:<model>, e.g. ollama:llama3:text)"
        )
    return name


def request_body(model: str, prompt: str, sampling: Sampling) -> dict[str, Any]:
    """The JSON body of one raw-mode request."""
    return {"model": model, "prompt": prompt, "raw": True, "stream": False, "options": sampling.options()}


class OllamaClient:
    """The HTTP side: one ``/api/generate`` request per call. ``transport`` replaces the network in tests."""

    def __init__(
        self,
        host: str | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout_s: float | None = None,
    ) -> None:
        self.host = (host or config.ollama_host()).rstrip("/")
        self._client = httpx.Client(
            timeout=timeout_s or config.ROLE_PARAMS[ROLE].timeout_s, transport=transport, trust_env=False
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> OllamaClient:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def generate(self, body: Mapping[str, Any]) -> dict[str, Any]:
        """The parsed answer of one request. Connection errors and timeouts propagate (the gateway retries
        them); an HTTP error or an answer without ``response`` raises :class:`BaseModelError`."""
        response = self._client.post(self.host + GENERATE_PATH, json=dict(body))
        if response.status_code != 200:
            excerpt = " ".join(response.text.split())[:300]
            hint = (
                f" Pull the model first: `ollama pull {body.get('model')}`."
                if response.status_code == 404
                else ""
            )
            raise BaseModelError(
                f"Ollama at {self.host} answered HTTP {response.status_code} for model "
                f"{body.get('model')!r}: {excerpt}.{hint}"
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise BaseModelError(f"Ollama at {self.host} did not answer with JSON ({exc})") from exc
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("response"), str)
            or data.get("done") is not True
        ):
            raise BaseModelError(
                f"unexpected answer from Ollama at {self.host}: "
                f"keys {sorted(data) if isinstance(data, dict) else data!r}"
            )
        return data


def _count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def complete(
    gateway: LLMGateway,
    client: OllamaClient,
    prompt: str,
    sampling: Sampling,
    *,
    prompt_id: str = config.BASE_FRAME_PROMPT_ID,
    node: str | None = None,
    cache: bool = True,
) -> Completion:
    """Continue ``prompt`` with the configured base model. ``prompt_id`` names the prompt file the text was
    rendered from (the ledger records it); the request itself, seed included, is the cache key, so the same
    request is answered from the disk cache and a new seed is a new call."""
    model = model_name(gateway.model_for(ROLE))
    body = request_body(model, prompt, sampling)

    def send() -> ExternalReply:
        data = client.generate(body)
        return ExternalReply(
            output={
                "response": data["response"],
                "done_reason": data.get("done_reason"),
                "model": data.get("model"),
                "created_at": data.get("created_at"),
                "eval_count": _count(data.get("eval_count")),
                "prompt_eval_count": _count(data.get("prompt_eval_count")),
            },
            usage=TokenUsage(
                input_tokens=_count(data.get("prompt_eval_count")),
                output_tokens=_count(data.get("eval_count")),
            ),
            finish_reason=None,  # "length" is an ordinary end of a continuation (module docstring)
            provider_model=str(data.get("model")) if data.get("model") else None,
        )

    output, record = gateway.call_external(
        role=ROLE,
        prompt_id=prompt_id,
        request={"endpoint": GENERATE_PATH, **body},
        send=send,
        input_chars=len(prompt),
        cache=cache,
        node=node,
    )
    return Completion(text=str(output["response"]), done_reason=output.get("done_reason"), record=record)


__all__ = [
    "GENERATE_PATH",
    "ROLE",
    "BaseModelError",
    "Completion",
    "OllamaClient",
    "Sampling",
    "complete",
    "model_name",
    "request_body",
]
