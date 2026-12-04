"""Step 03: the LLM gateway (cache, ledger, budget, retries, prompts) with FakeLLM; no network, no cost."""

from __future__ import annotations

import json
import shutil
import threading
from typing import Literal

import httpx
import pytest
from langchain_core.exceptions import ModelAuthenticationError

from papertrail import cli, config, llm
from papertrail.llm import (
    BudgetExceeded,
    LangChainBackend,
    LLMCallError,
    LLMConfigError,
    LLMGateway,
    LLMOutputTruncated,
    LLMRefusal,
    LLMSchemaError,
    ModelParams,
    PromptError,
    TokenUsage,
    cost_usd,
    load_prompt,
)
from papertrail.schemas import Brief, CallRecord, DraftModel, Text
from papertrail.store import RunStore, ledger_path, read_jsonl
from tests.fake_llm import FakeLLM

MINI = "openai:gpt-5.4-mini"
NANO = "openai:gpt-5.4-nano"
TEST_PRICES = {
    MINI: {"input": 1.0, "cached_input": 0.5, "output": 2.0, "checked_on": "2026-12-04"},
    NANO: {"input": 0.5, "cached_input": 0.25, "output": 1.0, "checked_on": "2026-12-04"},
}
CAPS = {
    "models": {
        MINI: {"available": "yes", "accepts_reasoning_effort": "yes", "accepts_temperature": "no"},
        NANO: {"available": "yes", "accepts_reasoning_effort": "yes", "accepts_temperature": "yes"},
    },
    "fallbacks": {},
}
SMALL = TokenUsage(input_tokens=10, cached_input_tokens=0, output_tokens=400, reasoning_tokens=100)


class Verdict(DraftModel):
    label: Literal["supported", "unsupported"]
    reason: Text  # rejects placeholders such as "N/A": a validator, not visible in the JSON schema


GOOD = Verdict(label="supported", reason="The quoted sentence states the result.")


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Test prompts, test prices, default models and generous caps."""
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    shutil.copy(config.PROMPTS_DIR / "schema_retry.md", prompts / "schema_retry.md")
    (prompts / "judge_case.md").write_text(
        "---\nid: judge_case\nversion: v1\nrole: judge\noutput: Verdict\n---\nJudge the claim: {claim}\n",
        encoding="utf-8",
    )
    (prompts / "write_case.md").write_text(
        "---\nid: write_case\nversion: v1\nrole: writer\noutput: text\n---\n"
        "Write one sentence about {topic}.\n",
        encoding="utf-8",
    )
    prices = tmp_path / "prices.yaml"
    prices.write_text(json.dumps({"models": TEST_PRICES}), encoding="utf-8")  # JSON is valid YAML
    monkeypatch.setattr(config, "PROMPTS_DIR", prompts)
    monkeypatch.setattr(config, "PRICES_FILE", prices)
    config.load_prices.cache_clear()
    for role, spec in (("writer", MINI), ("agent", MINI), ("judge", NANO)):
        monkeypatch.setenv(config.MODEL_ENV_VARS[role], spec)
    monkeypatch.setenv("PAPERTRAIL_TOTAL_BUDGET_USD", "10")
    monkeypatch.setenv("PAPERTRAIL_RUN_BUDGET_USD", "1")
    yield prompts
    config.load_prices.cache_clear()


def make_gateway(fake: FakeLLM, *, store: RunStore | None = None, caps=CAPS, node: str = "test"):
    sleeps: list[float] = []
    warnings: list[str] = []
    gateway = LLMGateway(
        store=store,
        node=node,
        backend=fake,
        capabilities=caps,
        sleep=sleeps.append,
        warn=warnings.append,
    )
    return gateway, sleeps, warnings


def ledger() -> list[CallRecord]:
    return read_jsonl(ledger_path(), CallRecord, missing_ok=True)


def expected_cost(model: str, usage: TokenUsage) -> float:
    return cost_usd(TEST_PRICES[model], usage)


def new_store() -> RunStore:
    return RunStore.create(Brief(task_id="DEV-99", area="Gateway tests"))


# =========================================================================== cache
def test_second_identical_call_hits_the_cache_and_costs_nothing(env):
    fake = FakeLLM({"judge_case": GOOD})
    gateway, _, _ = make_gateway(fake)
    first, record1 = gateway.call_structured("judge", "judge_case", {"claim": "c1"}, Verdict)
    spent_after_first = llm.total_spent_usd()
    second, record2 = gateway.call_structured("judge", "judge_case", {"claim": "c1"}, Verdict)

    assert first == second == GOOD
    assert fake.calls == 1
    assert record1.cache_hit is False and record1.cost_usd == pytest.approx(expected_cost(NANO, fake.usage))
    assert record2.cache_hit is True and record2.cost_usd == 0.0
    assert record2.cache_key == record1.cache_key
    assert record2.input_tokens is None and record2.output_tokens is None  # nothing was sent
    assert llm.total_spent_usd() == spent_after_first
    lines = ledger()
    assert [line.cache_hit for line in lines] == [False, True]
    assert all(line.prompt_id == "judge_case@v1" and line.status == "ok" for line in lines)


def test_a_new_nonce_misses_the_cache(env):
    fake = FakeLLM({"judge_case": GOOD})
    gateway, _, _ = make_gateway(fake)
    _, r1 = gateway.call_structured("judge", "judge_case", {"claim": "c1"}, Verdict)
    _, r2 = gateway.call_structured("judge", "judge_case", {"claim": "c1"}, Verdict, nonce="again")
    _, r3 = gateway.call_structured("judge", "judge_case", {"claim": "c1"}, Verdict, nonce="again")
    assert fake.calls == 2
    assert r1.cache_key != r2.cache_key == r3.cache_key
    assert (r2.cache_hit, r3.cache_hit) == (False, True)


def test_cache_key_follows_variables_prompt_text_and_parameters(env):
    fake = FakeLLM({"judge_case": GOOD})
    gateway, _, _ = make_gateway(fake)
    _, base = gateway.call_structured("judge", "judge_case", {"claim": "c1"}, Verdict)
    _, other_vars = gateway.call_structured("judge", "judge_case", {"claim": "c2"}, Verdict)
    _, other_limit = gateway.call_structured(
        "judge", "judge_case", {"claim": "c1"}, Verdict, max_output_tokens=777
    )
    # Editing the prompt text without a version bump must not serve the old answer.
    path = env / "judge_case.md"
    path.write_text(path.read_text(encoding="utf-8").replace("Judge", "Assess"), encoding="utf-8")
    _, edited = gateway.call_structured("judge", "judge_case", {"claim": "c1"}, Verdict)
    keys = {base.cache_key, other_vars.cache_key, other_limit.cache_key, edited.cache_key}
    assert len(keys) == 4
    assert fake.calls == 4


def test_follow_up_messages_continue_the_conversation_and_have_their_own_cache_key(env):
    """Step 06: a node re-asks once with its own check's problems (D-050)."""
    fake = FakeLLM({"judge_case": GOOD})
    gateway, _, _ = make_gateway(fake)
    _, plain = gateway.call_structured("judge", "judge_case", {"claim": "c1"}, Verdict)
    followup = [("assistant", GOOD.model_dump_json()), ("user", "The reason cites a missing id; fix it.")]
    _, asked = gateway.call_structured("judge", "judge_case", {"claim": "c1"}, Verdict, followup=followup)
    _, again = gateway.call_structured("judge", "judge_case", {"claim": "c1"}, Verdict, followup=followup)
    assert fake.calls == 2 and again.cache_hit and again.cache_key == asked.cache_key != plain.cache_key
    sent = fake.requests[1].messages
    assert [role for role, _ in sent] == ["user", "assistant", "user"]
    assert sent[0][1] == "Judge the claim: c1" and sent[2][1] == "The reason cites a missing id; fix it."
    # Without follow-up messages the key is exactly what it was before follow-ups existed.
    prompt = load_prompt("judge_case")
    params = gateway.params_for("judge", NANO)
    old_key = llm.input_hash(
        cache_format=llm.CACHE_FORMAT,
        kind="structured",
        model=NANO,
        params=params.cache_part(),
        prompt=prompt.ref,
        prompt_sha256=prompt.sha256,
        variables={"claim": "c1"},
        schema=llm.schema_fingerprint(Verdict),
        nonce=None,
    )
    assert plain.cache_key == old_key
    with pytest.raises(ValueError, match="role 'system'"):
        gateway.call_structured("judge", "judge_case", {"claim": "c1"}, Verdict, followup=[("system", "x")])


def test_plain_text_calls_take_follow_up_messages_too(env):
    """Step 07: a section that breaks a rule that code checks (bullets, length) is re-asked once."""
    fake = FakeLLM({"write_case": "A sentence."})
    fake.set_output("write_case", "- a bullet", "A sentence.")
    gateway, _, _ = make_gateway(fake)
    first, plain = gateway.call_text("writer", "write_case", {"topic": "x"})
    followup = [("assistant", first), ("user", "No bullet lists; write plain prose.")]
    text, asked = gateway.call_text("writer", "write_case", {"topic": "x"}, followup=followup)
    _, again = gateway.call_text("writer", "write_case", {"topic": "x"}, followup=followup)
    assert (first, text) == ("- a bullet", "A sentence.")
    assert fake.calls == 2 and again.cache_hit and again.cache_key == asked.cache_key != plain.cache_key
    assert [role for role, _ in fake.requests[1].messages] == ["user", "assistant", "user"]
    assert fake.requests[1].messages[1][1] == "- a bullet"


def test_cache_false_neither_reads_nor_writes(env):
    fake = FakeLLM({"write_case": "A sentence."})
    gateway, _, _ = make_gateway(fake)
    gateway.call_text("writer", "write_case", {"topic": "x"}, cache=False)
    gateway.call_text("writer", "write_case", {"topic": "x"}, cache=False)
    assert fake.calls == 2
    assert not config.llm_cache_dir().exists() or not any(config.llm_cache_dir().rglob("*.json"))


def test_text_calls_are_cached_and_stripped(env):
    fake = FakeLLM({"write_case": "  Prices drift.  \n"})
    gateway, _, _ = make_gateway(fake)
    text, record = gateway.call_text("writer", "write_case", {"topic": "prices"})
    again, hit = gateway.call_text("writer", "write_case", {"topic": "prices"})
    assert text == again == "Prices drift."
    assert (record.cache_hit, hit.cache_hit) == (False, True)
    assert record.model == MINI and record.role == "writer"


def test_a_cache_entry_that_no_longer_validates_is_asked_again(env):
    fake = FakeLLM({"judge_case": GOOD})
    gateway, _, warnings = make_gateway(fake)
    _, record = gateway.call_structured("judge", "judge_case", {"claim": "c1"}, Verdict)
    entry_path = config.llm_cache_dir() / record.cache_key[:2] / f"{record.cache_key}.json"
    entry = json.loads(entry_path.read_text(encoding="utf-8"))
    entry["output"]["reason"] = "N/A"
    entry_path.write_text(json.dumps(entry), encoding="utf-8")
    _, again = gateway.call_structured("judge", "judge_case", {"claim": "c1"}, Verdict)
    assert again.cache_hit is False and fake.calls == 2
    assert any("Ignoring cache entry" in w for w in warnings)


# =========================================================================== budget
def test_exceeding_the_cumulative_cap_raises_and_leaves_the_ledger_intact(env, monkeypatch):
    monkeypatch.setenv("PAPERTRAIL_TOTAL_BUDGET_USD", "0.003")
    fake = FakeLLM({"write_case": "Fine."}, usage=SMALL)
    gateway, _, _ = make_gateway(fake)
    per_call = expected_cost(MINI, SMALL)  # 0.00081; the upper bound with 500 output tokens is ~0.00103
    for n in range(3):
        gateway.call_text("writer", "write_case", {"topic": f"t{n}"}, max_output_tokens=500)
    with pytest.raises(BudgetExceeded) as excinfo:
        gateway.call_text("writer", "write_case", {"topic": "t3"}, max_output_tokens=500)
    assert excinfo.value.scope == "total"
    assert "PAPERTRAIL_TOTAL_BUDGET_USD" in str(excinfo.value)
    assert fake.calls == 3  # refused before the call
    lines = ledger()  # every line still parses as a CallRecord
    assert len(lines) == 3
    assert sum(line.cost_usd for line in lines) == pytest.approx(3 * per_call)
    # A cached answer costs nothing, so it is still served after the cap is reached.
    text, hit = gateway.call_text("writer", "write_case", {"topic": "t0"}, max_output_tokens=500)
    assert text == "Fine." and hit.cache_hit
    assert fake.calls == 3


def test_the_run_cap_applies_to_a_bound_run_and_updates_the_manifest(env, monkeypatch):
    monkeypatch.setenv("PAPERTRAIL_RUN_BUDGET_USD", "0.0015")
    store = new_store()
    fake = FakeLLM({"write_case": "Fine."}, usage=SMALL)
    gateway, _, _ = make_gateway(fake, store=store, node="draft")
    gateway.call_text("writer", "write_case", {"topic": "a"}, max_output_tokens=500)
    with pytest.raises(BudgetExceeded) as excinfo:
        gateway.call_text("writer", "write_case", {"topic": "b"}, max_output_tokens=500)
    assert excinfo.value.scope == f"run {store.run_id}"
    run_lines = store.read_jsonl("calls.jsonl", CallRecord)
    assert [line.run_id for line in run_lines] == [store.run_id]
    assert run_lines[0].node == "draft"
    assert store.read_manifest().cost_usd == pytest.approx(run_lines[0].cost_usd)
    # Outside the run the total cap (10 USD) still allows the call.
    gateway.bind(store=None).call_text("writer", "write_case", {"topic": "b"}, max_output_tokens=500)
    assert len(ledger()) == 2


def test_budget_warnings_at_50_and_75_percent(env, monkeypatch):
    monkeypatch.setenv("PAPERTRAIL_TOTAL_BUDGET_USD", "0.004")
    fake = FakeLLM({"write_case": "Fine."}, usage=SMALL)
    gateway, _, warnings = make_gateway(fake)
    for n in range(4):  # 0.00081 each: 20%, 41%, 61%, 81%
        gateway.call_text("writer", "write_case", {"topic": f"t{n}"}, max_output_tokens=500)
    assert len(warnings) == 2
    assert "warning level 50%" in warnings[0] and "warning level 75%" in warnings[1]
    with pytest.raises(BudgetExceeded):
        gateway.call_text("writer", "write_case", {"topic": "t4"}, max_output_tokens=500)


def test_upper_bound_uses_the_roles_max_output(env, monkeypatch):
    monkeypatch.setenv("PAPERTRAIL_TOTAL_BUDGET_USD", "0.01")
    fake = FakeLLM({"write_case": "Fine."}, usage=SMALL)
    gateway, _, _ = make_gateway(fake)
    # writer: 6000 output tokens x 2 USD/M = 0.012 > 0.01, so even the first call is refused.
    with pytest.raises(BudgetExceeded):
        gateway.call_text("writer", "write_case", {"topic": "x"})
    assert fake.calls == 0 and ledger() == []


def test_usage_that_cannot_be_read_is_none_and_charged_at_the_upper_bound(env):
    fake = FakeLLM({"write_case": "Fine."}, usage=TokenUsage())
    gateway, _, _ = make_gateway(fake)
    _, record = gateway.call_text("writer", "write_case", {"topic": "x"}, max_output_tokens=500)
    assert record.status == "usage_missing"
    assert record.input_tokens is None and record.output_tokens is None and record.cached_input_tokens is None
    assert record.cost_usd >= 500 * 2.0 / 1_000_000


def test_cost_formula():
    price = {"input": 1.0, "cached_input": 0.5, "output": 2.0}
    usage = TokenUsage(input_tokens=1000, cached_input_tokens=200, output_tokens=300, reasoning_tokens=100)
    assert cost_usd(price, usage) == pytest.approx((800 * 1.0 + 200 * 0.5 + 300 * 2.0) / 1e6)
    # Unknown cached tokens are charged at the full input price (an overestimate, never a guess).
    unknown_cache = TokenUsage(input_tokens=1000, cached_input_tokens=None, output_tokens=300)
    assert cost_usd(price, unknown_cache) == pytest.approx((1000 * 1.0 + 300 * 2.0) / 1e6)
    assert cost_usd(price, TokenUsage(input_tokens=None, output_tokens=5)) is None


def test_reasoning_is_added_when_output_tokens_exclude_it(monkeypatch):
    monkeypatch.setattr(config, "OUTPUT_TOKENS_INCLUDE_REASONING", False)
    price = {"input": 0.0, "cached_input": 0.0, "output": 1.0}
    usage = TokenUsage(input_tokens=0, cached_input_tokens=0, output_tokens=10, reasoning_tokens=90)
    assert cost_usd(price, usage) == pytest.approx(100 / 1e6)


def test_a_model_without_a_price_is_refused(env, monkeypatch):
    monkeypatch.setenv("PAPERTRAIL_WRITER_MODEL", "openai:gpt-unpriced")
    fake = FakeLLM({"write_case": "Fine."})
    gateway, _, _ = make_gateway(fake, caps={"models": {}})
    with pytest.raises(LLMConfigError, match="prices.yaml"):
        gateway.call_text("writer", "write_case", {"topic": "x"})
    assert fake.calls == 0


# =========================================================================== retries
def test_rate_limit_backs_off_then_succeeds(env):
    fake = FakeLLM({"judge_case": GOOD}).fail_on_call(1)
    gateway, sleeps, _ = make_gateway(fake)
    parsed, record = gateway.call_structured("judge", "judge_case", {"claim": "c"}, Verdict)
    assert parsed == GOOD and record.status == "ok"
    assert fake.calls == 2 and sleeps == [config.RETRY_BACKOFF_S[0]]
    statuses = [(line.status, line.cost_usd) for line in ledger()]
    assert statuses[0] == ("rate_limited", 0.0) and statuses[1][0] == "ok"
    assert ledger()[0].error and "Rate limit" in ledger()[0].error


def test_retries_stop_after_three(env):
    fake = FakeLLM({"judge_case": GOOD})
    for n in range(1, 5):
        fake.fail_on_call(n)
    gateway, sleeps, _ = make_gateway(fake)
    with pytest.raises(LLMCallError) as excinfo:
        gateway.call_structured("judge", "judge_case", {"claim": "c"}, Verdict)
    assert excinfo.value.status == "rate_limited" and excinfo.value.retryable
    assert fake.calls == 1 + config.MAX_TRANSIENT_RETRIES
    assert sleeps == list(config.RETRY_BACKOFF_S)
    assert [line.status for line in ledger()] == ["rate_limited"] * 4


def test_non_retryable_errors_are_raised_at_once(env):
    fake = FakeLLM({"judge_case": GOOD}).fail_on_call(1, ModelAuthenticationError("bad key"))
    gateway, sleeps, _ = make_gateway(fake)
    with pytest.raises(LLMCallError) as excinfo:
        gateway.call_structured("judge", "judge_case", {"claim": "c"}, Verdict)
    assert excinfo.value.status == "auth_error"
    assert fake.calls == 1 and sleeps == []


def test_schema_failure_is_asked_again_exactly_once_with_the_error(env):
    fake = FakeLLM({"judge_case": GOOD}).reply_on_call(1, '{"label": "supported", "reason": "N/A"}')
    gateway, _, _ = make_gateway(fake)
    parsed, record = gateway.call_structured("judge", "judge_case", {"claim": "c"}, Verdict)
    assert parsed == GOOD and record.status == "ok"
    assert fake.calls == 2
    retry = fake.requests[1].messages
    assert [role for role, _ in retry] == ["user", "assistant", "user"]
    assert retry[1][1] == '{"label": "supported", "reason": "N/A"}'
    assert "placeholder" in retry[2][1] and "Verdict" in retry[2][1]
    lines = ledger()
    assert [line.status for line in lines] == ["schema_invalid", "ok"]
    assert lines[0].cost_usd > 0  # the rejected reply was still paid for


def test_a_key_repeated_in_one_json_object_fails_the_parse_instead_of_keeping_the_last(env):
    """D-097: json.loads alone keeps the last of two equal keys without a word; the gateway's parse refuses it
    (also inside nested objects), so the reply is asked again instead of losing data unseen."""
    with pytest.raises(ValueError, match="the reply gives the key 'label' twice in one JSON object"):
        llm.parse_structured('{"label": "supported", "label": "refuted", "reason": "x"}', Verdict)
    assert json.loads('{"a": {"b": 1, "b": 2}}') == {"a": {"b": 2}}  # what plain json.loads would do
    with pytest.raises(ValueError, match="'b' twice"):
        llm.parse_structured('{"label": "supported", "reason": "x", "extra": {"b": 1, "b": 2}}', Verdict)
    assert llm.parse_structured('{"label": "supported", "reason": "x"}', Verdict).label == "supported"
    fake = FakeLLM({"judge_case": GOOD}).reply_on_call(
        1, '{"label": "supported", "label": "x", "reason": "y"}'
    )
    gateway, _, _ = make_gateway(fake)
    parsed, _ = gateway.call_structured("judge", "judge_case", {"claim": "c"}, Verdict)
    assert parsed == GOOD and fake.calls == 2
    assert "'label' twice" in fake.requests[1].messages[2][1]


def test_invalid_json_counts_as_a_schema_failure(env):
    fake = FakeLLM({"judge_case": GOOD}).reply_on_call(1, '{"label": "supported", "reason": "Trunc')
    gateway, _, _ = make_gateway(fake)
    parsed, _ = gateway.call_structured("judge", "judge_case", {"claim": "c"}, Verdict)
    assert parsed == GOOD
    assert "not valid JSON" in fake.requests[1].messages[2][1]


def test_two_schema_failures_raise_and_are_logged_as_a_failure_case(env):
    store = new_store()
    bad = '{"label": "maybe", "reason": "x"}'
    fake = FakeLLM({"judge_case": GOOD}).reply_on_call(1, bad).reply_on_call(2, bad)
    gateway, _, _ = make_gateway(fake, store=store, node="verify")
    with pytest.raises(LLMSchemaError):
        gateway.call_structured("judge", "judge_case", {"claim": "c"}, Verdict)
    assert fake.calls == 2  # one re-ask, no more
    assert [line.status for line in ledger()] == ["schema_invalid", "schema_invalid"]
    cache_dir = config.llm_cache_dir()
    assert not cache_dir.exists() or not any(cache_dir.rglob("*.json"))  # failures are never cached
    failures = read_jsonl(config.failures_file())
    assert len(failures) == 1
    assert failures[0]["run_id"] == store.run_id and failures[0]["task_id"] == "DEV-99"
    assert failures[0]["stage"] == "verify" and failures[0]["detected_by"] == "runtime"
    evidence = failures[0]["evidence_path"].split(f"runs/{store.run_id}/", 1)[1]
    assert json.loads(store.read_text(evidence))["last_reply"] == bad


def test_truncated_output_raises_and_is_charged(env):
    fake = FakeLLM({"write_case": "Half a sen"}, finish_reason="length")
    gateway, _, _ = make_gateway(fake)
    with pytest.raises(LLMOutputTruncated, match="max_output_tokens"):
        gateway.call_text("writer", "write_case", {"topic": "x"})
    (line,) = ledger()
    assert line.status == "truncated" and line.cost_usd > 0
    assert fake.calls == 1


def test_refusal_raises(env):
    fake = FakeLLM({"judge_case": GOOD}).reply_on_call(1, "", refusal="I cannot help with that.")
    gateway, _, _ = make_gateway(fake)
    with pytest.raises(LLMRefusal):
        gateway.call_structured("judge", "judge_case", {"claim": "c"}, Verdict)
    assert ledger()[0].status == "refused"


def test_empty_text_is_an_error_not_an_empty_answer(env):
    fake = FakeLLM({"write_case": "   "})
    gateway, _, _ = make_gateway(fake)
    with pytest.raises(LLMCallError) as excinfo:
        gateway.call_text("writer", "write_case", {"topic": "x"})
    assert excinfo.value.status == "empty_output"


# =========================================================================== ledger
def test_concurrent_calls_lose_no_ledger_lines(env):
    store = new_store()
    fake = FakeLLM({"judge_case": GOOD})
    gateway, _, _ = make_gateway(fake, store=store, node="read")
    errors: list[BaseException] = []

    def worker(n: int) -> None:
        try:
            for i in range(15):
                gateway.call_structured("judge", "judge_case", {"claim": f"{n}-{i}"}, Verdict)
        except BaseException as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    global_lines = ledger()
    run_lines = store.read_jsonl("calls.jsonl", CallRecord)
    assert len(global_lines) == len(run_lines) == 90 == fake.calls
    assert len({line.cache_key for line in run_lines}) == 90
    assert store.read_manifest().cost_usd == pytest.approx(sum(line.cost_usd for line in run_lines))
    assert all(amount == 0.0 for amount in llm._RESERVED.values())


def test_ledger_and_cache_hold_no_prompt_text_and_no_key(env, monkeypatch):
    secret = "sk-proj-THISISNOTAREALKEY0123456789"
    monkeypatch.setenv("OPENAI_API_KEY", secret)
    marker = "ZEBRA-MARKER-IN-THE-PROMPT-91827"
    fake = FakeLLM({"judge_case": GOOD}).fail_on_call(
        1, ModelAuthenticationError(f"Incorrect API key provided: {secret}")
    )
    gateway, _, _ = make_gateway(fake)
    with pytest.raises(LLMCallError) as excinfo:
        gateway.call_structured("judge", "judge_case", {"claim": marker}, Verdict)
    assert secret not in str(excinfo.value)
    gateway.call_structured("judge", "judge_case", {"claim": marker + "-2"}, Verdict)
    texts = [ledger_path().read_text(encoding="utf-8")]
    texts += [p.read_text(encoding="utf-8") for p in config.llm_cache_dir().rglob("*.json")]
    for text in texts:
        assert secret not in text and "THISISNOTAREALKEY" not in text
        assert marker not in text and "Judge the claim" not in text
    assert "redacted" in ledger()[0].error


def test_bind_shares_the_backend_but_changes_run_and_node(env):
    store = new_store()
    fake = FakeLLM({"write_case": "Fine."})
    base, _, _ = make_gateway(fake, node="intake")
    bound = base.bind(store=store, node="draft")
    _, record = bound.call_text("writer", "write_case", {"topic": "x"})
    assert (record.run_id, record.node) == (store.run_id, "draft")
    _, record2 = base.call_text("writer", "write_case", {"topic": "y"})
    assert (record2.run_id, record2.node) == (None, "intake")
    assert bound.backend is base.backend


# =========================================================================== capabilities and parameters
def test_parameters_follow_the_probe_results(env):
    gateway, _, warnings = make_gateway(FakeLLM())
    writer = gateway.params_for("writer", MINI)
    judge = gateway.params_for("judge", NANO)
    assert (writer.reasoning_effort, writer.temperature) == ("low", None)  # mini refused temperature
    assert (judge.reasoning_effort, judge.temperature) == ("low", 0.0)  # nano accepted it
    assert writer.max_output_tokens == config.ROLE_PARAMS["writer"].max_output_tokens
    assert writer.use_responses_api is config.USE_RESPONSES_API
    assert warnings == []


def test_without_probe_results_neither_temperature_nor_effort_is_sent(env):
    fake = FakeLLM({"judge_case": GOOD})
    gateway, _, warnings = make_gateway(fake, caps={"models": {}})
    gateway.call_structured("judge", "judge_case", {"claim": "c"}, Verdict)
    gateway.call_structured("judge", "judge_case", {"claim": "d"}, Verdict)
    sent = fake.requests[0].params
    assert sent.reasoning_effort is None and sent.temperature is None
    assert len(warnings) == 1 and "probe-llm" in warnings[0]


def test_missing_capabilities_file_means_conservative_defaults(env):
    gateway = LLMGateway(backend=FakeLLM(), warn=lambda _m: None)
    assert gateway.capabilities() is None
    params = gateway.params_for("writer", MINI)
    assert params.reasoning_effort is None and params.temperature is None


def test_judge_falls_back_to_the_writer_model_when_nano_is_unavailable(env):
    caps = {
        "models": {MINI: CAPS["models"][MINI], NANO: {"available": "no"}},
        "fallbacks": {"judge": MINI},
    }
    fake = FakeLLM({"judge_case": GOOD})
    gateway, _, _ = make_gateway(fake, caps=caps)
    _, record = gateway.call_structured("judge", "judge_case", {"claim": "c"}, Verdict)
    assert record.model == MINI and fake.requests[0].model == MINI
    assert gateway.model_for("writer") == MINI


# =========================================================================== prompts
def test_prompt_header_and_rendering(env):
    prompt = load_prompt("judge_case")
    assert (prompt.id, prompt.version, prompt.ref, prompt.role) == (
        "judge_case",
        "v1",
        "judge_case@v1",
        "judge",
    )
    assert prompt.render({"claim": "a {not a placeholder}"}) == "Judge the claim: a {not a placeholder}"
    with pytest.raises(PromptError, match="missing values"):
        prompt.render({})
    with pytest.raises(PromptError, match="unknown placeholders"):
        prompt.render({"claim": "x", "extra": "y"})
    with pytest.raises(PromptError, match="format it as text"):
        prompt.render({"claim": ["a", "b"]})


def test_literal_braces_and_none_values(env):
    (env / "braces.md").write_text(
        '---\nid: braces\nversion: v2\n---\nReturn {{"a": {value}}} {maybe}\n', encoding="utf-8"
    )
    prompt = load_prompt("braces")
    assert prompt.variables == {"value", "maybe"}
    assert prompt.render({"value": 3, "maybe": None}) == 'Return {"a": 3} '


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("no header\n", "must start with"),
        ("---\nid: bad\nversion: v1\n", "not closed"),
        ("---\nid: other\nversion: v1\n---\nx\n", "must equal the file name"),
        ("---\nid: bad\nversion: 1\n---\nx\n", "v1, v2"),
        ("---\nid: bad\nversion: v1\nverison: v2\n---\nx\n", "unknown header keys"),
        ("---\nid: bad\nversion: v1\nrole: boss\n---\nx\n", "role"),
        ("---\nid: bad\nversion: v1\n---\n\n", "empty"),
    ],
)
def test_malformed_prompt_files_are_rejected(env, text, problem):
    (env / "bad.md").write_text(text, encoding="utf-8")
    with pytest.raises(PromptError, match=problem):
        load_prompt("bad")


def test_unknown_prompt_and_unsafe_ids(env):
    with pytest.raises(PromptError, match="not found"):
        load_prompt("does_not_exist")
    with pytest.raises(PromptError, match="not a prompt id"):
        load_prompt("../secrets")


def test_prompt_role_and_output_must_match_the_call(env):
    gateway, _, _ = make_gateway(FakeLLM({"judge_case": GOOD, "write_case": "x"}))
    with pytest.raises(PromptError, match="role"):
        gateway.call_structured("writer", "judge_case", {"claim": "c"}, Verdict)
    with pytest.raises(PromptError, match="output"):
        gateway.call_text("judge", "judge_case", {"claim": "c"})


def test_repository_prompts_load():
    for path in sorted(config.PROMPTS_DIR.glob("*.md")):
        prompt = load_prompt(path.stem)
        assert prompt.ref.startswith(path.stem + "@v")


# =========================================================================== the real backend, offline
def _chat_completion(content: str, *, finish: str = "stop", usage: dict | None = None) -> dict:
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "created": 1,
        "model": "gpt-5.4-mini-test",
        "choices": [
            {
                "index": 0,
                "finish_reason": finish,
                "message": {"role": "assistant", "content": content, "refusal": None},
            }
        ],
        "usage": usage
        or {
            "prompt_tokens": 50,
            "completion_tokens": 80,
            "total_tokens": 130,
            "prompt_tokens_details": {"cached_tokens": 0},
            "completion_tokens_details": {"reasoning_tokens": 64},
        },
    }


def _offline_backend(responses: list[tuple[int, dict]]):
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content.decode("utf-8")))
        status, body = responses.pop(0)
        return httpx.Response(status, json=body)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    backend = LangChainBackend(model_kwargs={"api_key": "sk-offline-test-0000", "http_client": client})
    return backend, sent


def test_langchain_backend_end_to_end_offline(env):
    backend, sent = _offline_backend([(200, _chat_completion(GOOD.model_dump_json()))])
    gateway = LLMGateway(backend=backend, capabilities=CAPS, warn=lambda _m: None)
    parsed, record = gateway.call_structured("judge", "judge_case", {"claim": "c"}, Verdict)
    assert parsed == GOOD
    body = sent[0]
    assert body["model"] == "gpt-5.4-nano"
    assert body["reasoning_effort"] == "low" and body["temperature"] == 0.0  # nano accepted temperature
    assert body["max_completion_tokens"] == config.ROLE_PARAMS["judge"].max_output_tokens
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["response_format"]["json_schema"]["schema"]["additionalProperties"] is False
    assert (
        record.input_tokens,
        record.cached_input_tokens,
        record.output_tokens,
        record.reasoning_tokens,
    ) == (
        50,
        0,
        80,
        64,
    )
    assert record.cost_usd == pytest.approx((50 * 0.5 + 80 * 1.0) / 1e6)


def test_langchain_backend_sends_no_temperature_when_not_accepted(env):
    backend, sent = _offline_backend([(200, _chat_completion("Fine."))])
    gateway = LLMGateway(backend=backend, capabilities=CAPS, warn=lambda _m: None)
    gateway.call_text("writer", "write_case", {"topic": "x"})
    assert "temperature" not in sent[0] and sent[0]["reasoning_effort"] == "low"
    assert "response_format" not in sent[0]


def test_langchain_backend_makes_one_request_per_attempt(env):
    rate_limited = {
        "error": {"message": "Rate limit reached", "type": "requests", "param": None, "code": None}
    }
    backend, sent = _offline_backend([(429, rate_limited), (200, _chat_completion("Fine."))])
    sleeps: list[float] = []
    gateway = LLMGateway(backend=backend, capabilities=CAPS, sleep=sleeps.append, warn=lambda _m: None)
    text, _ = gateway.call_text("writer", "write_case", {"topic": "x"})
    assert text == "Fine."
    assert len(sent) == 2 and sleeps == [config.RETRY_BACKOFF_S[0]]  # the SDK did not retry on its own
    assert [line.status for line in ledger()] == ["rate_limited", "ok"]


def test_langchain_backend_reports_a_length_stop_with_its_usage(env):
    usage = {"prompt_tokens": 40, "completion_tokens": 2048, "total_tokens": 2088}
    backend, _ = _offline_backend([(200, _chat_completion("", finish="length", usage=usage))])
    request = llm.BackendRequest(
        model=MINI,
        messages=(("user", "hi"),),
        params=ModelParams(max_output_tokens=2048, timeout_s=5),
        response_format=llm.response_format_for(Verdict),
        prompt_id="judge_case",
    )
    reply = backend.complete(request)
    assert reply.finish_reason == "length"
    assert (reply.usage.input_tokens, reply.usage.output_tokens, reply.usage.cached_input_tokens) == (
        40,
        2048,
        None,
    )


def test_langchain_backend_classifies_a_rejected_parameter(env):
    error = {
        "error": {
            "message": "Unsupported value: 'temperature' does not support 0.0 with this model.",
            "type": "invalid_request_error",
            "param": "temperature",
            "code": "unsupported_value",
        }
    }
    backend, sent = _offline_backend([(400, error)])
    gateway = LLMGateway(backend=backend, capabilities=CAPS, warn=lambda _m: None)
    with pytest.raises(LLMCallError) as excinfo:
        gateway.call_structured("judge", "judge_case", {"claim": "c"}, Verdict)
    assert (excinfo.value.status, excinfo.value.param, excinfo.value.code) == (
        "invalid_request",
        "temperature",
        "unsupported_value",
    )
    assert len(sent) == 1


def test_langchain_backend_needs_the_key(env):
    gateway = LLMGateway(backend=LangChainBackend(), capabilities=CAPS, warn=lambda _m: None)
    with pytest.raises(LLMConfigError, match="OPENAI_API_KEY"):
        gateway.call_text("writer", "write_case", {"topic": "x"})
    assert ledger() == []


# =========================================================================== `papertrail budget`
def test_budget_command_reports_totals_nodes_models_and_cache_hits(env, capsys):
    fake = FakeLLM({"judge_case": GOOD, "write_case": "Fine."})
    gateway, _, _ = make_gateway(fake, node="read")
    gateway.call_structured("judge", "judge_case", {"claim": "c"}, Verdict)
    gateway.call_structured("judge", "judge_case", {"claim": "c"}, Verdict)
    gateway.bind(node="draft").call_text("writer", "write_case", {"topic": "x"})
    assert cli.main(["budget"]) == 0
    out = capsys.readouterr().out
    total = sum(line.cost_usd for line in ledger())
    assert f"${total:.6f} of the $10.00 total cap" in out
    assert "cache-hit rate 33.3%" in out
    assert "read" in out and "draft" in out and MINI in out and NANO in out


def test_budget_command_with_an_empty_ledger(env, capsys):
    assert cli.main(["budget"]) == 0
    out = capsys.readouterr().out
    assert "$0.000000 of the $10.00 total cap" in out and "no calls yet" in out
