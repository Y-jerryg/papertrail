"""Step 09D: the local base model behind the gateway (``papertrail.tools.base_model``).

No server is contacted: ``httpx.MockTransport`` answers the requests. The checks follow the Ollama API
documentation ("Generate a completion": ``raw``, ``stream``, ``options``; "Request (Raw Mode)")."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from papertrail import config
from papertrail.llm import LLMCallError, LLMGateway
from papertrail.schemas import CallRecord
from papertrail.store import ledger_path, read_jsonl
from papertrail.tools import base_model

PROMPT = "A title\n\nAnonymous Author(s)\n\n1 Introduction\n\nBitcoin prices are"


def gateway() -> LLMGateway:
    return LLMGateway(node="test", capabilities={"models": {}}, sleep=lambda _s: None, warn=lambda _m: None)


class Server:
    """Answers ``/api/generate`` like Ollama and keeps the request bodies."""

    def __init__(self, *, status: int = 200, done_reason: str = "stop") -> None:
        self.bodies: list[dict[str, Any]] = []
        self.status = status
        self.done_reason = done_reason

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.bodies.append(body)
        assert request.url.path == base_model.GENERATE_PATH
        if self.status != 200:
            return httpx.Response(self.status, json={"error": f"model '{body['model']}' not found"})
        seed = body["options"]["seed"]
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "created_at": "2026-12-08T00:00:00Z",
                "response": f" volatile (seed {seed}).",
                "done": True,
                "done_reason": self.done_reason,
                "prompt_eval_count": 12,
                "eval_count": 7,
            },
        )

    def client(self) -> base_model.OllamaClient:
        return base_model.OllamaClient("http://127.0.0.1:11434", transport=httpx.MockTransport(self))


def test_the_request_is_a_raw_continuation_with_the_sampling_settings_and_is_booked_at_zero_cost():
    server = Server()
    sampling = base_model.Sampling(seed=7, num_predict=50, stop=("\n\n",))
    with server.client() as client:
        completion = base_model.complete(gateway(), client, PROMPT, sampling, node="probe/test")
    (body,) = server.bodies
    assert body["model"] == "llama3:text" and body["prompt"] == PROMPT  # the provider prefix is not sent
    assert body["raw"] is True and body["stream"] is False  # no chat template, one answer object
    assert body["options"] == {
        "seed": 7,
        "num_predict": 50,
        "stop": ["\n\n"],
        "temperature": 1.0,
        "top_p": 0.95,
        "top_k": 0,
        "repeat_penalty": 1.0,
        "num_ctx": 4096,
    }
    assert completion.text == " volatile (seed 7)." and completion.done_reason == "stop"
    (line,) = read_jsonl(ledger_path(), CallRecord)
    assert (line.role, line.model, line.node) == ("base", "ollama:llama3:text", "probe/test")
    assert line.prompt_id == "base_frame@v1" and line.status == "ok"
    assert (line.input_tokens, line.output_tokens, line.cost_usd) == (12, 7, 0.0)


def test_the_same_request_is_answered_from_the_cache_and_another_seed_is_a_new_call():
    server = Server()
    gate = gateway()
    with server.client() as client:
        first = base_model.complete(gate, client, PROMPT, base_model.Sampling(seed=1, num_predict=50))
        again = base_model.complete(gate, client, PROMPT, base_model.Sampling(seed=1, num_predict=50))
        other = base_model.complete(gate, client, PROMPT, base_model.Sampling(seed=2, num_predict=50))
        fresh = base_model.complete(
            gate, client, PROMPT, base_model.Sampling(seed=1, num_predict=50), cache=False
        )
    assert first.text == again.text == fresh.text and other.text != first.text
    assert again.record.cache_hit and not first.record.cache_hit and not other.record.cache_hit
    assert [b["options"]["seed"] for b in server.bodies] == [1, 2, 1]


def test_a_continuation_that_stops_at_the_token_limit_is_returned_not_raised():
    server = Server(done_reason="length")
    with server.client() as client:
        completion = base_model.complete(
            gateway(), client, PROMPT, base_model.Sampling(seed=3, num_predict=5)
        )
    assert completion.done_reason == "length" and completion.record.status == "ok"


def test_a_model_that_is_not_pulled_is_a_failed_call_that_says_what_to_do():
    server = Server(status=404)
    with server.client() as client, pytest.raises(LLMCallError) as caught:
        base_model.complete(gateway(), client, PROMPT, base_model.Sampling(seed=3, num_predict=5))
    assert "HTTP 404" in str(caught.value) and "ollama pull llama3:text" in str(caught.value)
    (line,) = read_jsonl(ledger_path(), CallRecord)
    assert line.status == "error" and line.cost_usd == 0.0


def test_only_an_ollama_model_can_be_the_base_model(monkeypatch):
    monkeypatch.setenv(config.MODEL_ENV_VARS["base"], "openai:gpt-5.4-mini")
    with (
        Server().client() as client,
        pytest.raises(base_model.BaseModelError, match="only the provider 'ollama'"),
    ):
        base_model.complete(gateway(), client, PROMPT, base_model.Sampling(seed=3, num_predict=5))


def test_the_host_comes_from_the_environment(monkeypatch):
    assert config.ollama_host() == "http://127.0.0.1:11434"
    monkeypatch.setenv(config.OLLAMA_HOST_VAR, "localhost:11500/")
    assert config.ollama_host() == "http://localhost:11500"


def test_the_base_role_is_not_a_pipeline_role():
    assert "base" in config.PROBE_ROLES and "base" not in config.ROLES
    assert config.price_problems(config.DEFAULT_MODELS["base"]) == []  # a price of zero is on file
