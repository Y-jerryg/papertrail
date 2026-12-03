"""Step 03: capability probe, capabilities.json, doctor price/capability checks; FakeLLM only, no cost."""

from __future__ import annotations

import io
import json

import httpx
import openai
import pytest

from papertrail import config, llm, llm_probe
from papertrail.doctor import run_doctor
from papertrail.llm import LLMGateway, TokenUsage
from papertrail.llm_probe import PROBE_EXPECTED, includes_reasoning, run_probe
from papertrail.schemas import CallRecord
from papertrail.store import ledger_path, read_jsonl
from tests.fake_llm import FakeLLM

MINI = "openai:gpt-5.4-mini"
NANO = "openai:gpt-5.4-nano"
PRICES = {
    MINI: {"input": 1.0, "cached_input": 0.5, "output": 2.0, "checked_on": "2026-12-04"},
    NANO: {"input": 0.5, "cached_input": 0.25, "output": 1.0, "checked_on": "2026-12-04"},
}
# 64 reasoning tokens plus a 17-character visible reply ('{"result": 16233}') counted as 70 output tokens.
PROBE_USAGE = TokenUsage(input_tokens=40, cached_input_tokens=0, output_tokens=70, reasoning_tokens=64)
TRI = {"yes", "no", "unknown"}


@pytest.fixture
def probe_env(tmp_path, monkeypatch):
    prices = tmp_path / "prices.yaml"
    prices.write_text(json.dumps({"models": PRICES}), encoding="utf-8")
    monkeypatch.setattr(config, "PRICES_FILE", prices)
    config.load_prices.cache_clear()
    for role, spec in (("writer", MINI), ("agent", MINI), ("judge", NANO)):
        monkeypatch.setenv(config.MODEL_ENV_VARS[role], spec)
    monkeypatch.setenv("PAPERTRAIL_TOTAL_BUDGET_USD", "10")
    yield
    config.load_prices.cache_clear()


def _http_error(cls, status: int, message: str, *, param: str | None, code: str | None):
    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    body = {"message": message, "type": "invalid_request_error", "param": param, "code": code}
    return cls(message, response=httpx.Response(status, request=request), body=body)


def temperature_rejected():
    return _http_error(
        openai.BadRequestError,
        400,
        "Unsupported value: 'temperature' does not support 0.0 with this model. Only the default (1) value "
        "is supported.",
        param="temperature",
        code="unsupported_value",
    )


def effort_rejected():
    return _http_error(
        openai.BadRequestError,
        400,
        "Unsupported parameter: 'reasoning_effort' is not supported with this model.",
        param="reasoning_effort",
        code="unsupported_parameter",
    )


def not_found():
    return _http_error(
        openai.NotFoundError,
        404,
        "The model `gpt-5.4-nano` does not exist or you do not have access to it.",
        param=None,
        code="model_not_found",
    )


def answer_refusing_temperature(request):
    if request.params.temperature is not None:
        raise temperature_rejected()
    return {"result": PROBE_EXPECTED}


def make_gateway(fake: FakeLLM) -> LLMGateway:
    return LLMGateway(
        node="doctor", backend=fake, capabilities={"models": {}}, sleep=lambda _s: None, warn=lambda _m: None
    )


def ledger() -> list[CallRecord]:
    return read_jsonl(ledger_path(), CallRecord, missing_ok=True)


def test_probe_answers_every_capability_and_writes_capabilities_json(probe_env):
    fake = FakeLLM({"probe_capabilities": answer_refusing_temperature}, usage=PROBE_USAGE)
    data = run_probe(make_gateway(fake))

    on_disk = json.loads(config.capabilities_file().read_text(encoding="utf-8"))
    assert on_disk["models"].keys() == {MINI, NANO}
    for model in (MINI, NANO):
        entry = on_disk["models"][model]
        assert entry["available"] == "yes"
        assert entry["structured_output"] == "yes"
        assert entry["accepts_temperature"] == "no"
        assert entry["accepts_reasoning_effort"] == "yes"
        assert entry["responses_api"] == "yes"
        assert entry["usage_reports_cached_input_tokens"] == "yes"
        assert entry["usage_reports_reasoning_tokens"] == "yes"
        assert entry["output_tokens_include_reasoning"] == "yes"
        assert entry["answer_correct"] is True
        for name, value in entry.items():
            if name.startswith(("accepts_", "usage_reports_", "available", "responses_api", "output_tokens")):
                assert value in TRI, (name, value)
        steps = [step["step"] for step in entry["steps"]]
        assert steps == ["chat_completions_effort_temperature", "chat_completions_effort", "responses_api"]
    assert on_disk["models"][MINI]["roles"] == ["writer", "agent"]
    assert on_disk["fallbacks"] == {}
    assert fake.calls == 6
    assert data["probe_calls"]["billable"] == 4  # the two rejections are not billed
    sent = [
        (r.model, r.params.temperature, r.params.reasoning_effort, r.params.use_responses_api)
        for r in fake.requests[:3]
    ]
    assert sent == [(MINI, 0.0, "low", False), (MINI, None, "low", False), (MINI, None, "low", True)]
    # Rejections are in the ledger too, with no cost and the parameter named in the error.
    lines = ledger()
    assert [line.status for line in lines].count("invalid_request") == 2
    assert all(line.node == "doctor" and line.run_id is None for line in lines)


def test_a_second_probe_is_answered_from_the_cache_and_costs_nothing(probe_env):
    fake = FakeLLM({"probe_capabilities": answer_refusing_temperature}, usage=PROBE_USAGE)
    first = run_probe(make_gateway(fake))
    calls, spent, lines_before = fake.calls, llm.total_spent_usd(), len(ledger())

    second = run_probe(make_gateway(fake))

    assert fake.calls == calls  # nothing was sent, not even the rejected parameter tests
    assert llm.total_spent_usd() == spent
    new_lines = ledger()[lines_before:]
    assert len(new_lines) == 6 and all(line.cache_hit and line.cost_usd == 0.0 for line in new_lines)
    assert second["probe_calls"] == {"total": 6, "from_cache": 6, "billable": 0, "cost_usd": 0.0}
    for model in (MINI, NANO):
        keep = {k: v for k, v in first["models"][model].items() if k != "steps"}
        assert {k: v for k, v in second["models"][model].items() if k != "steps"} == keep


def test_rejected_reasoning_effort_is_tested_without_it(probe_env):
    def answer(request):
        if request.params.reasoning_effort is not None:
            raise effort_rejected()
        return {"result": PROBE_EXPECTED}

    fake = FakeLLM({"probe_capabilities": answer}, usage=PROBE_USAGE)
    data = run_probe(make_gateway(fake))
    entry = data["models"][MINI]
    assert entry["accepts_reasoning_effort"] == "no"
    assert entry["accepts_temperature"] == "yes"
    assert [step["step"] for step in entry["steps"]] == [
        "chat_completions_effort_temperature",
        "chat_completions_temperature",
        "responses_api",
    ]
    gateway = LLMGateway(capabilities=data, warn=lambda _m: None)
    judge = gateway.params_for("judge", NANO)
    assert judge.reasoning_effort is None and judge.temperature == 0.0


def test_an_unavailable_judge_model_falls_back_to_the_writer_model(probe_env):
    def answer(request):
        if request.model == NANO:
            raise not_found()
        return answer_refusing_temperature(request)

    fake = FakeLLM({"probe_capabilities": answer}, usage=PROBE_USAGE)
    data = run_probe(make_gateway(fake))
    assert data["models"][NANO]["available"] == "no"
    assert len(data["models"][NANO]["steps"]) == 1  # no point testing parameters of a missing model
    assert data["fallbacks"] == {"judge": MINI}
    assert LLMGateway(capabilities=data, warn=lambda _m: None).model_for("judge") == MINI
    statuses = {name: status for status, name, _ in llm_probe.probe_summary_lines(data)}
    assert statuses[f"probe {NANO}"] == "WARN" and statuses[f"probe {MINI}"] == "PASS"
    messages = [
        m for s, n, m in llm_probe.capability_lines(data) if n == f"capabilities {NANO}" and s == "WARN"
    ]
    assert messages and "falls back" in messages[0]


@pytest.mark.parametrize(
    ("usage", "chars", "verdict"),
    [
        ({"output_tokens": 70, "reasoning_tokens": 64}, 17, "yes"),
        ({"output_tokens": 6, "reasoning_tokens": 64}, 17, "no"),
        ({"output_tokens": 20, "reasoning_tokens": 0}, 17, "unknown"),
        ({"output_tokens": 20, "reasoning_tokens": None}, 17, "unknown"),
        ({"output_tokens": 30, "reasoning_tokens": 10}, 17, "unknown"),
    ],
)
def test_output_includes_reasoning_judgement(usage, chars, verdict):
    assert includes_reasoning({"usage": usage, "reply_chars": chars}) == verdict


def test_capability_lines_fail_when_the_cost_setting_contradicts_the_probe(probe_env, monkeypatch):
    fake = FakeLLM({"probe_capabilities": answer_refusing_temperature}, usage=PROBE_USAGE)
    data = run_probe(make_gateway(fake))
    data["models"][MINI]["output_tokens_include_reasoning"] = "no"
    monkeypatch.setattr(config, "OUTPUT_TOKENS_INCLUDE_REASONING", True)
    fails = [m for s, n, m in llm_probe.capability_lines(data) if s == "FAIL"]
    assert fails and "underestimated" in fails[0]


# =========================================================================== doctor
def test_doctor_fails_when_a_model_has_no_price(probe_env, monkeypatch):
    monkeypatch.setenv("PAPERTRAIL_JUDGE_MODEL", "openai:gpt-unpriced")
    out = io.StringIO()
    code = run_doctor(online=False, out=out)
    text = out.getvalue()
    assert code == 1
    assert "[FAIL] price openai:gpt-unpriced" in text and "To fix:" in text and "prices.yaml" in text
    assert f"[PASS] price {MINI}" in text


def test_doctor_without_capabilities_warns_how_to_probe(probe_env):
    out = io.StringIO()
    assert run_doctor(online=False, out=out) == 0
    assert "--probe-llm" in out.getvalue() and "[WARN] capabilities" in out.getvalue()


def test_doctor_summarises_capabilities_json(probe_env):
    fake = FakeLLM({"probe_capabilities": answer_refusing_temperature}, usage=PROBE_USAGE)
    run_probe(make_gateway(fake))
    out = io.StringIO()
    assert run_doctor(online=False, out=out) == 0
    text = out.getvalue()
    assert f"[INFO] capabilities {MINI}" in text and "temperature=0.0 no" in text
    assert "[INFO] role judge" in text and "reasoning_effort=low" in text


def test_doctor_probe_with_a_fake_backend(probe_env, monkeypatch):
    fake = FakeLLM({"probe_capabilities": answer_refusing_temperature}, usage=PROBE_USAGE)
    real = llm_probe.run_probe
    monkeypatch.setattr(llm_probe, "run_probe", lambda: real(make_gateway(fake)))
    out = io.StringIO()
    assert run_doctor(online=False, out=out, probe_llm=True) == 0
    text = out.getvalue()
    assert f"[PASS] probe {MINI}" in text and "[INFO] probe cost" in text
    out2 = io.StringIO()
    assert run_doctor(online=False, out=out2, probe_llm=True) == 0
    assert "0 billable calls, 6 of 6 answered from the cache" in out2.getvalue()


def test_doctor_probe_without_a_key_fails_cleanly(probe_env):
    out = io.StringIO()
    assert run_doctor(online=False, out=out, probe_llm=True) == 1
    text = out.getvalue()
    assert "[FAIL] probe" in text and "OPENAI_API_KEY is not set" in text
    assert ledger() == []
