"""Offline fake facade -> original PolicyBridge -> actual SimulationService.
Private world access is fixture setup only, never an integration authority seam.
"""
import asyncio
from contextlib import suppress
from pathlib import Path
import sys

import pytest
from fastapi import HTTPException

BACKEND = Path(__file__).resolve().parents[2] / "silicon-civilization-backend"
sys.path.insert(0, str(BACKEND))
from backend.app.engine.full_runner import RunConfig
from backend.app.policy_bridge import PolicyBridge
from backend.app.service import Command, SimulationService
from silicon_agent.contracts.model_runtime import ModelStepRequest
from silicon_agent.integration.model_runtime import ModelRuntime


class FakeFacade:
    def __init__(self, profile, *, budget):
        self.budget = budget
        self.calls = 0
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.release.set()
        self.source = "llm"

    async def decide(self, **kw):
        self.calls += 1
        self.started.set()
        await self.release.wait()
        return {"payload": kw["fallback"], "source": self.source, "reasons": [],
                "call_records": [dict(run_id=kw["run_id"], request_id=kw["request_id"],
                    agent_id=kw["agent_id"], provider="fake", model="fake",
                    submitted_at_sim_time=kw["sim_time"], accepted_at_sim_time=999.,
                    submitted_at_wall_time=1., received_at_wall_time=2., attempt=1,
                    input_tokens=None, output_tokens=None, error_code=None,
                    fallback_reason=None if self.source == "llm" else "timeout", prompt_version="test")]}


async def setup():
    service = SimulationService(now_ns=lambda: 0, config=RunConfig(
        quota_mode="negotiated", drought=False, reference_groups=False))
    w = service._runner.world
    w.auto_agents = False; w.obstacles = []
    a, b = sorted(w.agents)[:2]
    for i, agent in enumerate(w.agents.values()):
        agent.position = (30. + i, 30.)
    w.agents[a].position = (1., 1.); w.agents[b].position = (2., 1.)
    bridge = PolicyBridge(service)
    runtime = ModelRuntime(service, bridge, profiles={"default": object(), "second": object()}, facade_factory=FakeFacade)
    worker = asyncio.create_task(service.run())
    runtime.start()
    async def control(action):
        state = service.snapshot
        return await service.submit(Command(state["run_id"], action + str(state["control_version"]),
                                             state["control_version"], action))
    await control("start")
    return service, bridge, runtime, worker, w, a, b, control


async def close(runtime, bridge, worker, service):
    await runtime.close(); await bridge.close(); worker.cancel()
    with suppress(asyncio.CancelledError):
        await worker
    service.cancel_pending()


def request(service, a, **kw):
    raw = dict(run_id=service.snapshot["run_id"], agent_id=a, request_id="q",
               mode="submit", confirm_network=True)
    raw.update(kw)
    return ModelStepRequest(**raw)


def test_model_actual_authority_idempotency_and_one_shared_budget():
    async def scenario():
        service, bridge, runtime, worker, w, a, b, control = await setup()
        try:
            assert runtime.facades["default"].budget is runtime.facades["second"].budget is runtime.budget
            body = request(service, a)
            first, duplicate = await asyncio.gather(runtime.step(body), runtime.step(body))
            assert first == duplicate
            assert first["payload"] == {"action": "apply", "target_id": b}
            assert first["result"]["type"] == "control_ack"
            assert first["result"]["decision_result"]["application_id"]
            assert bridge._issued == runtime.facades["default"].calls == 1
            calls = runtime.export()["records"]
            assert calls[0]["accepted_at_sim_time"] == service.snapshot["sim_time"]
            assert runtime.export()["stages"][-1]["command_id"] == first["result"]["command_id"]
            await control("pause")
            assert await runtime.step(body) == first
            with pytest.raises(HTTPException) as conflict:
                await runtime.step(request(service, a, profile="second"))
            assert conflict.value.detail["code"] == "request_id_reused"
        finally:
            await close(runtime, bridge, worker, service)
    asyncio.run(scenario())


def test_preview_and_suggest_do_not_consume_attempt_or_bridge():
    async def scenario():
        service, bridge, runtime, worker, w, a, b, control = await setup()
        try:
            preview = await runtime.step(request(service, a, mode="preview", confirm_network=False))
            suggest = await runtime.step(request(service, a, request_id="s", mode="suggest"))
            assert preview["payload"] == suggest["payload"]
            assert bridge._issued == 0
            assert runtime.facades["default"].calls == 1
            assert runtime._last_submission == {}
            assert all(row["accepted_at_sim_time"] is None for row in runtime.export()["records"])
            assert runtime._policies[a].choose(runtime._plan(request(service, a))[0]) == preview["payload"]
        finally:
            await close(runtime, bridge, worker, service)
    asyncio.run(scenario())


def test_paused_completion_reschedules_cached_same_bridge_and_fixed_ttl():
    async def scenario():
        service, bridge, runtime, worker, w, a, b, control = await setup()
        facade = runtime.facades["default"]; facade.release.clear()
        try:
            pending = asyncio.create_task(runtime.step(request(service, a)))
            await facade.started.wait()
            await control("pause")
            facade.release.set()
            for _ in range(20):
                if any(row["stage"] == "held_paused" for row in runtime.export()["stages"]):
                    break
                await asyncio.sleep(.005)
            assert not pending.done()
            assert not service._deferred
            assert runtime._last_submission == {}
            assert runtime.export()["records"][0]["accepted_at_sim_time"] is None
            # Fixture advances paused snapshot tick without advancing life/food.
            w.tick_id = 40; service._publish()
            await control("resume")
            result = await asyncio.wait_for(pending, 2)
            assert result["bridge_attempts"] == bridge._issued == 2
            assert result["expires_tick"] == 200 and facade.calls == 1
            event = next(e for e in service.events(w.run_id, limit=600)["events"] if e.get("kind") == "decision_applied")
            assert event["expires_tick"] == 200
            assert result["result"]["decision_result"]["application_id"]
        finally:
            await close(runtime, bridge, worker, service)
    asyncio.run(scenario())


@pytest.mark.parametrize("change", ["death", "ttl", "topic", "reset", "finish"])
def test_late_results_discard_lifecycle_changes_without_second_sdk(change):
    async def scenario():
        service, bridge, runtime, worker, w, a, b, control = await setup()
        facade = runtime.facades["default"]; facade.release.clear()
        try:
            pending = asyncio.create_task(runtime.step(request(service, a)))
            await facade.started.wait()
            await control("pause")
            facade.release.set()
            for _ in range(20):
                if any(row["stage"] == "held_paused" for row in runtime.export()["stages"]):
                    break
                await asyncio.sleep(.005)
            if change == "death":
                w.agents[a].alive = False
            elif change == "ttl":
                w.tick_id = 200; service._publish()
            elif change == "topic":
                w.agents[b].position = (80., 80.)
            if change in ("reset", "finish"):
                await control(change)
                await asyncio.sleep(.03)
            else:
                await control("resume")
            try:
                result = await asyncio.wait_for(pending, 2)
                assert result["result"]["type"] == "adapter_no_action"
                assert result["reasons"]
            except HTTPException as exc:
                assert exc.detail["code"] in ("step_cancelled", "agent_dead", "stale_run")
            assert facade.calls == bridge._issued == 1
            assert not any(e.get("kind") == "decision_applied" for e in service.events(w.run_id, limit=600)["events"])
        finally:
            await close(runtime, bridge, worker, service)
    asyncio.run(scenario())


def test_completed_cache_is_not_evicted_and_fallback_is_not_model_accepted():
    async def scenario():
        service, bridge, runtime, worker, w, a, b, control = await setup()
        runtime.CACHE_LIMIT = 1
        runtime.facades["default"].source = "llm_fallback"
        try:
            original = request(service, a)
            first = await runtime.step(original)
            assert first["result"]["type"] == "control_ack"
            assert runtime.export()["records"][0]["accepted_at_sim_time"] is None
            assert runtime.export()["stages"][-1]["model_accepted_at"] is None
            with pytest.raises(HTTPException) as full:
                await runtime.step(request(service, a, request_id="new"))
            assert full.value.detail["code"] == "request_cache_full"
            assert await runtime.step(original) == first
            assert runtime.facades["default"].calls == 1
        finally:
            await close(runtime, bridge, worker, service)
    asyncio.run(scenario())
