"""Additional actual SDK facade, queue evidence, cancellation and priority checks."""
import asyncio
import json
from types import SimpleNamespace

from fastapi import HTTPException
import pytest

from test_model_runtime import setup, close, request
from silicon_agent.contracts.config import LLMProfile
from silicon_agent.contracts.model_runtime import ModelStepRequest
from silicon_agent.integration.model_runtime import ModelRuntime
from silicon_agent.llm.facade import LLMFacade
from silicon_agent.llm.provider import NativeUsageDetails, ProviderResult


class ChoiceProvider:
    def __init__(self, *, stall=False):
        self.calls = 0
        self.started = asyncio.Event()
        self.stall = stall
    async def generate(self, body):
        self.calls += 1
        self.started.set()
        if self.stall:
            await asyncio.Event().wait()
        content = json.loads(body.prompt.user_text)
        assert "snapshot" not in content["context"]
        assert all(set(agent) == {"id", "position", "health_band", "alliance_id"}
                   for agent in content["context"]["agents"])
        # Scarcity must be visible: without the node views a model cannot tell a
        # drought from abundance, and the run's governance mode was invisible too.
        assert content["context"]["resources"]
        assert set(content["context"]["resources"][0]) == {
            "id", "kind", "position", "amount", "capacity", "regen_rate"}
        assert "animals" in content["context"] and "loot" in content["context"]
        assert content["context"]["quota_mode"] == "negotiated"
        return ProviderResult(json.dumps({key: content[key] for key in (
            "run_id", "request_id", "agent_id", "topic_id")} | {"candidate_index": 0}),
            input_tokens=27, output_tokens=13,
            usage_details=NativeUsageDetails(cache_read_input_tokens=4, thoughts_tokens=2))


def test_real_facade_provider_to_service_and_independent_native_usage():
    async def scenario():
        service, bridge, runtime, worker, w, a, b, control = await setup()
        profile = LLMProfile(enabled=True, provider="offline", model="fake", env_key="UNUSED")
        provider = ChoiceProvider()
        runtime.facades["default"] = LLMFacade(profile, budget=runtime.budget, provider=provider)
        try:
            result = await runtime.step(request(service, a))
            assert result["source"] == "llm"
            assert result["result"]["decision_result"]["application_id"]
            assert provider.calls == runtime.budget.attempts_for(w.run_id) == bridge._issued == 1
            record = runtime.export()["records"][0]
            assert len(record) == 15 and record["input_tokens"] == 27 and record["output_tokens"] == 13
            assert record["accepted_at_sim_time"] == 0.
            native = runtime.export()["native_usage"][0]
            assert native["schema_version"] == "model-native-usage-v2"
            assert native["cache_read_input_tokens"] == 4 and native["thoughts_tokens"] == 2
            assert native["total_tokens"] is None
            assert len(runtime.export()["records"]) == len(runtime.export()["native_usage"]) == 1
        finally:
            await close(runtime, bridge, worker, service)
    asyncio.run(scenario())


def test_service_queue_is_not_acceptance_until_actual_applied_event():
    async def scenario():
        service, bridge, runtime, worker, w, a, b, control = await setup()
        original = bridge.schedule
        def pause_race(agent_id, adapter, *, ttl_ticks, decision_guard=None):
            async def wrapper(raw):
                payload = await adapter(raw)
                if payload is not None:
                    await control("pause")
                return payload
            return original(agent_id, wrapper, ttl_ticks=ttl_ticks, decision_guard=decision_guard)
        bridge.schedule = pause_race
        try:
            pending = asyncio.create_task(runtime.step(request(service, a)))
            for _ in range(100):
                if service._deferred:
                    break
                await asyncio.sleep(.005)
            assert service._deferred and not pending.done()
            assert runtime.export()["records"][0]["accepted_at_sim_time"] is None
            assert not any(row["stage"] == "decision_applied" for row in runtime.export()["stages"])
            await control("resume")
            response = await asyncio.wait_for(pending, 2)
            assert response["result"]["type"] == "decision_queued"
            assert runtime.export()["records"][0]["accepted_at_sim_time"] == 0.
            last = runtime.export()["stages"][-1]
            assert last["stage"] == "decision_applied"
            assert last["command_id"] == response["result"]["command_id"]
            assert last["provider_request_id"] is None
            assert runtime.facades["default"].calls == bridge._issued == 1
        finally:
            await close(runtime, bridge, worker, service)
    asyncio.run(scenario())


@pytest.mark.parametrize("ending", ["reset", "finish", "bridge_timeout"])
def test_actual_facade_cancelled_attempt_is_retained_without_acceptance(ending):
    async def scenario():
        service, bridge, runtime, worker, w, a, b, control = await setup()
        profile = LLMProfile(enabled=True, provider="offline", model="fake", env_key="UNUSED")
        provider = ChoiceProvider(stall=True)
        runtime.facades["default"] = LLMFacade(profile, budget=runtime.budget, provider=provider)
        original_run = w.run_id
        if ending == "bridge_timeout":
            bridge.timeout = .05
        try:
            pending = asyncio.create_task(runtime.step(request(service, a)))
            await provider.started.wait()
            if ending != "bridge_timeout":
                await control(ending)
            try:
                response = await asyncio.wait_for(pending, 2)
                assert ending == "bridge_timeout" and response["result"]["type"] == "adapter_timeout"
            except HTTPException as exc:
                assert exc.detail["code"] == "step_cancelled"
            records = runtime.export(original_run)["records"]
            assert len(records) == 1 and len(records[0]) == 15
            assert records[0]["error_code"] == "cancelled"
            assert records[0]["received_at_wall_time"] is None
            assert records[0]["input_tokens"] is records[0]["output_tokens"] is None
            assert records[0]["accepted_at_sim_time"] is None
            assert provider.calls == runtime.budget.attempts_for(original_run) == 1
            assert not any(e.get("kind") == "decision_applied" for e in service.events(original_run)["events"])
        finally:
            await close(runtime, bridge, worker, service)
    asyncio.run(scenario())


def test_urgent_vote_menu_and_trim_ready_local_context(source_data, governance_data):
    source_data["self"]["alliance_id"] = governance_data["alliance_id"]
    source_data["governance"] = governance_data
    source_data["sim_time"] = 13.; source_data["tick_id"] = 260
    service = SimpleNamespace(snapshot={"run_id": "run-1"}, observation=lambda run, agent: source_data)
    runtime = ModelRuntime(service, None)
    body = ModelStepRequest(run_id="run-1", agent_id="a", request_id="vote")
    obs, _, menu, fallback, _ = runtime._plan(body)
    assert menu and all(item["action"] == "vote" for item in menu)
    assert fallback in menu
    context = runtime._context(obs)
    assert context["memory"] and context["messages"]
    assert "memory" not in context["self"]
    assert "snapshot" not in context and "agents" in context
