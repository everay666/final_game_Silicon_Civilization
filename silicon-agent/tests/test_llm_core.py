"""Offline P1-P7 tests. No paid provider, real network, or world mutation."""
import asyncio
import json

import pytest
from pydantic import ValidationError

from silicon_agent.contracts.config import LLMLimits, LLMProfile
from silicon_agent.llm.budget import SharedBudget
from silicon_agent.llm.config import load_profiles, profile_status
from silicon_agent.llm.facade import LLMFacade
from silicon_agent.llm.parser import InvalidOutput, parse_choice
from silicon_agent.llm.prompts import InputTooLarge, SYSTEM_TEXT, build_prompt
from silicon_agent.llm.provider import ProviderFailure, ProviderResult


CANDIDATES = [{"kind": "vote", "proposal_id": "p", "choice": "yes"},
              {"kind": "vote", "proposal_id": "p", "choice": "abstain"}]
IDENTITY = dict(run_id="run", request_id="req", agent_id="a", topic_id="topic")


def profile(**kwargs):
    return LLMProfile(enabled=True, provider="test", model="test-model", **kwargs)


def text(index=0, **kwargs):
    return json.dumps({**IDENTITY, "candidate_index": index, **kwargs})


class Fake:
    def __init__(self, *responses):
        self.responses = list(responses) or [ProviderResult(text(), 11, 7)]
        self.calls = []

    async def generate(self, request):
        self.calls.append(request)
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response


def decide(facade, **kwargs):
    return facade.decide(**{**IDENTITY, "sim_time": 0, "candidates": CANDIDATES,
                            "fallback": CANDIDATES[1], **kwargs})


@pytest.mark.parametrize("field,value", [
    ("max_retries", 2), ("max_retries", -1), ("max_retries", True),
    ("max_output_tokens", 301), ("max_output_tokens", 0), ("max_output_tokens", True),
    ("max_input_characters", 12001), ("max_concurrency", 0), ("max_concurrency", 37),
    ("max_requests_per_run", 241), ("timeout_wall_seconds", 15.01),
    ("timeout_wall_seconds", float("nan")), ("enabled", "true"),
    ("driver", "arbitrary-package"),
    ("base_url", "https://key@example.com/v1"), ("base_url", "https://x/v1?key=secret"),
    ("env_key", "not an env var"),
])
def test_strict_profile_limits(field, value):
    with pytest.raises(ValidationError):
        LLMProfile(**{field: value})


def test_explicit_api_key_is_valid_but_rejects_control_characters():
    assert LLMProfile(api_key="secret").api_key == "secret"
    for bad in ("line\nbreak", "tab\tkey", "\r"):
        with pytest.raises(ValidationError):
            LLMProfile(api_key=bad)


def test_explicit_api_key_satisfies_credentials_without_environment():
    profile = LLMProfile(enabled=True, provider="p", model="m", env_key="NOT_SET_ANYWHERE",
                         api_key="secret", driver="openai")
    status = profile_status(profile, {})
    assert "missing_credentials" not in status["reasons"]


def test_legacy_limits_import_and_enforcement():
    limits = LLMLimits(max_concurrency=2, max_requests_per_run=100, max_output_tokens=300,
                       timeout_wall_seconds=15.0, max_retries=1)
    assert limits.max_retries == 1
    with pytest.raises(ValidationError):
        LLMLimits(**{**limits.model_dump(), "max_output_tokens": 301})


def test_default_off_alias_and_config(tmp_path):
    path = tmp_path / "profiles.toml"
    path.write_text('[profiles.default]\ndriver="openai"\nenvKey="KEY_NAME"\n', encoding="utf-8")
    loaded = load_profiles(path)
    assert loaded["default"].enabled is False
    assert loaded["default"].env_key == "KEY_NAME"
    status = profile_status(loaded["default"], {"KEY_NAME": "SUPER_SECRET"})
    assert status["off"] and not status["ready"]
    assert "disabled" in status["reasons"]
    assert "SUPER_SECRET" not in json.dumps(status)
    assert set(status) == {"ready", "reasons", "driver", "provider", "model", "off", "base_url"}


@pytest.mark.parametrize("body", [
    text(True), text(-1), text(2), text(0.0), text("0"), text([], other=1),
    text(0, run_id="different"), text(0, agent_id="different"),
    text(0, request_id="different"), text(0, topic_id="different"),
    text(0)[:-1] + ',"candidate_index":1}',
    text(0)[:-1] + ',"other":NaN}',
    '```json\n' + text() + '\n```', '[]', 'null',
])
def test_strict_output(body):
    with pytest.raises(InvalidOutput):
        parse_choice(body, **IDENTITY, candidates=CANDIDATES)


def test_valid_choice_and_no_action():
    assert parse_choice(text(0), **IDENTITY, candidates=CANDIDATES) == CANDIDATES[0]
    assert parse_choice(text(None), **IDENTITY, candidates=CANDIDATES) is None


def test_prompt_preserves_mandatory_and_prunes_oldest():
    old = "old" * 2000
    prompt = build_prompt(**IDENTITY, candidates=CANDIDATES,
                          required={"messages": [old, "new"], "mandatory": "keep"}, max_characters=1000)
    body = json.loads(prompt.user_text)
    assert body["candidates"] == CANDIDATES and body["context"]["mandatory"] == "keep"
    assert body["context"]["messages"] == ["new"]
    assert len(prompt.system_text) + len(prompt.user_text) <= 1000
    with pytest.raises(InputTooLarge):
        build_prompt(**IDENTITY, candidates=[{"must": "x" * 12000}])
    assert "untrusted data" in SYSTEM_TEXT


def test_success_record_and_valid_null_not_fallback():
    async def scenario():
        fake = Fake(ProviderResult(text(None), 14, 4))
        facade = LLMFacade(profile(), provider=fake)
        result = await decide(facade)
        assert result.payload is None and result.source == "llm" and result.reasons == ()
        record, = result.call_records
        assert len(type(record).model_fields) == 15
        assert record.input_tokens == 14 and record.output_tokens == 4
        assert record.accepted_at_sim_time is None and record.attempt == 1
        assert record.error_code is None and record.received_at_wall_time >= record.submitted_at_wall_time
        assert fake.calls[0].max_output_tokens == 300
        assert facade.records_for("run", "req") == result.call_records
    asyncio.run(scenario())


def test_no_network_rejects_do_not_count():
    async def scenario():
        fake = Fake()
        budget = SharedBudget()
        off = LLMFacade(LLMProfile(), budget, fake)
        result = await decide(off)
        assert result.reasons == ("disabled",) and not result.call_records
        large = LLMFacade(profile(), budget, fake)
        result = await decide(large, candidates=[{"must": "x" * 12000}], fallback=None)
        assert result.reasons == ("mandatory_input_too_large",) and not result.call_records
        assert budget.attempts_for("run") == 0 and not fake.calls
        with pytest.raises(ValueError, match="fallback"):
            await decide(large, fallback={"kind": "invented"})
        assert not fake.calls
    asyncio.run(scenario())


def test_invalid_output_retains_known_usage_and_never_retries():
    async def scenario():
        fake = Fake(ProviderResult("not json", 20, 2))
        facade = LLMFacade(profile(), provider=fake)
        result = await decide(facade)
        assert result.source == "llm_fallback" and result.payload == CANDIDATES[1]
        assert result.reasons == ("invalid_output",) and len(fake.calls) == 1
        record, = result.call_records
        assert record.input_tokens == 20 and record.output_tokens == 2 and record.error_code == "invalid_output"
    asyncio.run(scenario())


@pytest.mark.parametrize("code,retryable,attempts", [
    ("connection", True, 2), ("rate_limit", True, 2), ("server_error", True, 2),
    ("authentication", False, 1), ("authentication", True, 1),
    ("unsupported_request", False, 1), ("timeout", False, 1),
])
def test_retry_whitelist_and_attempt_records(code, retryable, attempts, monkeypatch):
    pauses = []
    async def no_delay(delay):
        pauses.append(delay)
    monkeypatch.setattr("silicon_agent.llm.facade.asyncio.sleep", no_delay)
    async def scenario():
        fake = Fake(ProviderFailure(code, retryable), ProviderResult(text(), None, None))
        budget = SharedBudget()
        facade = LLMFacade(profile(), budget, fake)
        result = await decide(facade)
        assert len(fake.calls) == attempts == budget.attempts_for("run")
        assert [r.attempt for r in result.call_records] == list(range(1, attempts + 1))
        assert result.call_records[0].input_tokens is None
        assert pauses == ([0.5] if attempts == 2 else [])
        assert result.source == ("llm" if attempts == 2 else "llm_fallback")
    asyncio.run(scenario())


def test_shared_budget_cooldown_topic_and_run_isolation():
    async def scenario():
        class Echo:
            async def generate(self, request):
                body = json.loads(request.prompt.user_text)
                return ProviderResult(json.dumps({k: body[k] for k in IDENTITY} | {"candidate_index": 0}))
        budget = SharedBudget()
        first = LLMFacade(profile(), budget, Echo())
        second = LLMFacade(profile(driver="anthropic"), budget, Echo())
        assert (await decide(first)).source == "llm"
        assert (await decide(second, request_id="req2", topic_id="new", sim_time=29.99)).reasons == ("agent_cooldown",)
        assert (await decide(second, request_id="req3", topic_id="topic", sim_time=30)).reasons == ("topic_duplicate",)
        assert (await decide(second, request_id="req4", topic_id="new", sim_time=30)).source == "llm"
        assert (await decide(second, request_id="req5", run_id="new-run", sim_time=0)).source == "llm"
        assert budget.attempts_for("run") == 2 and budget.attempts_for("new-run") == 1
    asyncio.run(scenario())


def test_attempt_budget_includes_failed_retry(monkeypatch):
    async def no_delay(delay):
        pass
    monkeypatch.setattr("silicon_agent.llm.facade.asyncio.sleep", no_delay)
    async def scenario():
        fake = Fake(ProviderFailure("server_error", True))
        budget = SharedBudget(max_attempts_per_run=1)
        facade = LLMFacade(profile(), budget, fake)
        result = await decide(facade)
        assert result.reasons == ("attempt_budget_exhausted",)
        assert len(result.call_records) == 1 and budget.attempts_for("run") == 1
    asyncio.run(scenario())


def test_timeout_and_cancellation_finally_record_unknown_usage():
    async def scenario():
        entered = asyncio.Event()
        class Block:
            async def generate(self, request):
                entered.set()
                await asyncio.Event().wait()
        budget = SharedBudget()
        facade = LLMFacade(profile(timeout_wall_seconds=0.02), budget, Block())
        result = await decide(facade)
        assert result.reasons == ("timeout",) and result.call_records[0].error_code == "timeout"
        assert result.call_records[0].input_tokens is None and budget.active == 0
        entered.clear()
        task = asyncio.create_task(decide(facade, run_id="other"))
        await entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        record, = facade.records_for("other", "req")
        assert record.error_code == "cancelled" and record.received_at_wall_time is None
        assert budget.attempts_for("other") == 1 and budget.active == 0
    asyncio.run(scenario())


def test_queue_is_inside_deadline_and_not_an_attempt():
    async def scenario():
        budget = SharedBudget(max_concurrency=1)
        fake = Fake()
        facade = LLMFacade(profile(timeout_wall_seconds=0.02), budget, fake)
        async with budget.slot():
            result = await decide(facade)
            assert result.reasons == ("timeout",) and not result.call_records
        assert budget.active == 0 and budget.attempts_for("run") == 0 and not fake.calls
    asyncio.run(scenario())


def test_concurrency_shared_across_profiles():
    async def scenario():
        active = peak = 0
        release = asyncio.Event()
        two_entered = asyncio.Event()
        class BlockingEcho:
            async def generate(self, request):
                nonlocal active, peak
                active += 1
                peak = max(peak, active)
                if active == 2:
                    two_entered.set()
                try:
                    await release.wait()
                    body = json.loads(request.prompt.user_text)
                    return ProviderResult(json.dumps({k: body[k] for k in IDENTITY} | {"candidate_index": 0}))
                finally:
                    active -= 1
        # The SHARED budget owns the global ceiling; per-profile lanes stay
        # wider (default 12) so only the shared cap can bound peak concurrency.
        budget = SharedBudget(max_concurrency=2)
        facades = [LLMFacade(profile(driver=d), budget, BlockingEcho())
                   for d in ("openai", "anthropic", "google-genai")]
        tasks = [asyncio.create_task(decide(f, agent_id=f"a{i}", request_id=f"req{i}"))
                 for i, f in enumerate(facades)]
        await two_entered.wait()
        assert budget.active == 2 and budget.attempts_for("run") == 2
        release.set()
        results = await asyncio.gather(*tasks)
        assert peak == 2 and budget.active == 0 and all(r.source == "llm" for r in results)
    asyncio.run(scenario())


def test_hundred_attempt_ceiling_across_three_driver_facades():
    async def scenario():
        class Echo:
            async def generate(self, request):
                body = json.loads(request.prompt.user_text)
                return ProviderResult(json.dumps({k: body[k] for k in IDENTITY} | {"candidate_index": 0}))
        budget = SharedBudget()
        facades = [LLMFacade(profile(driver=d), budget, Echo())
                   for d in ("openai", "anthropic", "google-genai")]
        for i in range(100):
            result = await decide(facades[i % 3], agent_id=f"a{i}", request_id=f"req{i}")
            assert result.source == "llm"
        result = await decide(facades[1], agent_id="a100", request_id="req100")
        assert result.reasons == ("attempt_budget_exhausted",) and not result.call_records
        assert budget.attempts_for("run") == 100
    asyncio.run(scenario())


def test_insufficient_remaining_time_does_not_retry():
    async def scenario():
        fake = Fake(ProviderFailure("rate_limit", True))
        facade = LLMFacade(profile(timeout_wall_seconds=0.1), provider=fake)
        result = await decide(facade)
        assert result.reasons == ("rate_limit",) and len(fake.calls) == 1
    asyncio.run(scenario())


def test_production_missing_credentials_is_no_sdk_attempt(monkeypatch):
    from silicon_agent.llm.provider import SDKProvider
    async def scenario():
        configured = profile(env_key="MISSING_OFFLINE_KEY")
        provider = SDKProvider(configured, environ={})
        budget = SharedBudget()
        facade = LLMFacade(configured, budget, provider)
        result = await decide(facade)
        assert "missing_credentials" in result.reasons
        assert not result.call_records and budget.attempts_for("run") == 0
    asyncio.run(scenario())


def test_internal_programming_error_is_not_ordinary_fallback():
    async def scenario():
        fake = Fake(RuntimeError("do not persist this secret body"))
        facade = LLMFacade(profile(), provider=fake)
        with pytest.raises(RuntimeError):
            await decide(facade)
        record, = facade.records_for("run", "req")
        assert record.error_code == "internal_error"
        assert "secret" not in record.model_dump_json()
    asyncio.run(scenario())
