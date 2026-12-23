"""Offline regressions for the 12-lane per-resident strategy dispatcher.

Each living resident owns one lane, so several agents may be thinking at the
same time. The provider/facade/bridge/service are the REAL offline seams from
``test_model_automatic``; only the synthetic provider is controlled here.
"""
from __future__ import annotations

import asyncio
import json
import math

import pytest

from silicon_agent.contracts.automatic import AutomaticModelConfig
from silicon_agent.contracts.model_runtime import ModelStepRequest

from test_model_automatic import eventually, harness, profile


def feed_everyone(h, *, food=0.5):
    """Fixture-only scarcity so every resident offers a legal physical option."""
    for actor in h.service._runner.world.agents.values():
        actor.food = food


def living_ids(h):
    return [item["id"] for item in h.service.snapshot["agents"] if item.get("alive") is not False]


async def finish_lanes(h, *, timeout=10.0):
    """Release and await the in-flight lanes, then let one tick collect them."""
    h.provider.release.set()
    tasks = h.automatic.pending_tasks()
    if tasks:
        await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), timeout)
    await h.automatic._tick()


def test_one_tick_dispatches_at_least_three_residents_simultaneously(monkeypatch):
    async def scenario():
        config = AutomaticModelConfig(enabled=True, max_steps_per_run=12, max_concurrency=12)
        async with harness(monkeypatch, config=config) as h:
            feed_everyone(h)
            h.provider.release.clear()
            await h.control("start")
            await h.automatic._tick()
            status = h.automatic.status()
            assert status["lanes_busy"] >= 3
            assert status["max_lanes"] == 12
            assert len(status["thinking_agent_ids"]) == status["lanes_busy"]
            # One lane per resident: never the same agent twice in flight.
            assert len(set(status["thinking_agent_ids"])) == status["lanes_busy"]
            assert set(status["thinking_agent_ids"]) <= set(living_ids(h))
            # Compatibility fields still point at the most recent lane.
            assert status["thinking_agent_id"] in status["thinking_agent_ids"]
            assert status["pending_request_id"] == status["last_request_id"]
            # The requests really are concurrent in the synthetic provider.
            await eventually(lambda: h.provider.active >= 3)
            assert h.provider.max_active >= 3
            assert status["dispatched_steps"] == status["lanes_busy"]
            assert h.automatic.status()["state"] == "pending"
            lanes = status["lanes_busy"]
            await finish_lanes(h)
            final = h.automatic.status()
            assert final["lanes_busy"] == 0 and final["thinking_agent_id"] is None
            assert final["completed_steps"] == final["dispatched_steps"] == lanes
            assert len(h.provider.calls) == lanes
    asyncio.run(scenario())


def test_configured_lane_count_caps_simultaneous_requests(monkeypatch):
    async def scenario():
        config = AutomaticModelConfig(enabled=True, max_steps_per_run=4, max_concurrency=2)
        async with harness(monkeypatch, config=config) as h:
            feed_everyone(h)
            h.provider.release.clear()
            await h.control("start")
            assert h.runtime.deliberating() is False  # nothing dispatched yet
            await h.automatic._tick()
            status = h.automatic.status()
            assert status["max_lanes"] == status["lanes_busy"] == 2
            # The deliberation window reads exactly this predicate.
            assert h.runtime.deliberating() is True
            await eventually(lambda: h.provider.active == 2)
            assert h.provider.max_active == 2
            await finish_lanes(h)
            # The council refills only after the next interval elapses.
            h.service._runner.world.tick_id += 600  # +30 simulated seconds
            h.service._publish()
            await h.automatic._tick()
            assert h.automatic.status()["lanes_busy"] == 2
            assert h.automatic.status()["dispatched_steps"] == 4
            assert h.provider.max_active == 2
            await finish_lanes(h)
            assert h.automatic.status()["completed_steps"] == 4
            assert len(h.provider.calls) == 4
    asyncio.run(scenario())


def test_excluded_agents_never_get_a_lane(monkeypatch):
    async def scenario():
        config = AutomaticModelConfig(enabled=True, max_steps_per_run=12, max_concurrency=12)
        async with harness(monkeypatch, config=config) as h:
            feed_everyone(h)
            victims = tuple(living_ids(h)[:3])
            h.automatic.config = AutomaticModelConfig(
                **{**config.model_dump(), "excluded_agents": victims})
            h.provider.release.clear()
            await h.control("start")
            await h.automatic._tick()
            status = h.automatic.status()
            assert status["excluded_agents"] == list(victims)
            assert set(status["thinking_agent_ids"]).isdisjoint(victims)
            assert status["lanes_busy"] >= 3
            await finish_lanes(h)
            await h.automatic._tick()
            assert set(h.automatic.status()["thinking_agent_ids"]).isdisjoint(victims)
            report = h.runtime.per_agent_status()
            assert {row["agent_id"] for row in report["agents"]}.isdisjoint(victims)
            assert all(row["agent_id"] not in victims for row in report["agents"])
            await finish_lanes(h)
    asyncio.run(scenario())


def test_per_agent_status_aggregates_each_residents_effects(monkeypatch):
    async def scenario():
        config = AutomaticModelConfig(enabled=True, max_steps_per_run=3, max_concurrency=3)
        async with harness(monkeypatch, config=config) as h:
            feed_everyone(h)
            await h.control("start")
            await h.automatic._tick()
            dispatched = tuple(h.automatic.status()["thinking_agent_ids"])
            assert len(dispatched) == 3
            report = h.runtime.per_agent_status()
            assert report["run_id"] == h.service.snapshot["run_id"]
            assert report["lanes"] == {"max": 3, "busy": 3}
            rows = {row["agent_id"]: row for row in report["agents"]}
            assert set(rows) == set(dispatched)
            await eventually(lambda: all(row["dispatches"] == 1 and row["thinking"] is True
                                         for row in h.runtime.per_agent_status()["agents"]))
            await finish_lanes(h)
            report = h.runtime.per_agent_status()
            assert report["lanes"] == {"max": 3, "busy": 0}
            rows = {row["agent_id"]: row for row in report["agents"]}
            assert set(rows) == set(dispatched)
            applied_total = 0
            for row in rows.values():
                assert row["dispatches"] == row["completed"] == 1
                assert row["thinking"] is False
                assert sum(row["source_counts"].values()) == 1
                assert row["source_counts"]["llm"] == 1
                assert row["last_source"] == "llm"
                assert isinstance(row["last_action"], str) and row["last_action"]
                assert row["last_channel"] in ("physical", "governance", "message")
                assert isinstance(row["last_latency_ms"], int) and row["last_latency_ms"] >= 0
                assert row["last_sim_time"] is not None
                assert row["applied"] + row["rejected"] + row["discarded"] <= 1
                assert row["llm_share"] == 1.0
                assert math.isclose(row["applied_rate"], float(row["applied"]))
                applied_total += row["applied"]
            assert applied_total >= 1  # At least one decision really reached the world.
            # The same sanitized structure is embedded in the runtime status.
            status = h.runtime.status()
            assert status["per_agent_effect"]["lanes"] == {"max": 3, "busy": 0}
            assert {row["agent_id"] for row in status["per_agent_effect"]["agents"]} == set(dispatched)
            # Sanitization: counts and enums only, never prompt/reply/credentials.
            blob = json.dumps(status)
            for secret in ("api_key", "prompt", "system_text", "candidate_index", "not-a-real-key"):
                assert secret not in blob
    asyncio.run(scenario())


def test_all_twelve_residents_think_in_the_same_tick(monkeypatch):
    async def scenario():
        config = AutomaticModelConfig(enabled=True, max_steps_per_run=12, max_concurrency=12)
        # The SDK semaphore is a separate knob; raise it so the lane claim is what
        # actually bounds the provider, exactly as a 12-lane deployment must.
        profiles = {"default": profile(max_concurrency=12), "second": profile(max_concurrency=12)}
        async with harness(monkeypatch, config=config, profiles=profiles) as h:
            feed_everyone(h)
            h.provider.release.clear()
            await h.control("start")
            await h.automatic._tick()
            status = h.automatic.status()
            assert status["max_lanes"] == 12
            assert status["lanes_busy"] == len(status["thinking_agent_ids"]) == 12
            assert set(status["thinking_agent_ids"]) == set(living_ids(h))
            await eventually(lambda: h.provider.active == 12)
            assert h.provider.max_active == 12
            lanes = status["lanes_busy"]
            await finish_lanes(h)
            final = h.automatic.status()
            assert final["lanes_busy"] == 0
            assert final["dispatched_steps"] == final["completed_steps"] == lanes
            assert len(h.provider.calls) == lanes
            assert h.runtime.per_agent_status()["lanes"] == {"max": 12, "busy": 0}
    asyncio.run(scenario())


def test_limits_default_to_six_lanes_and_cap_at_thirty_six():
    from pydantic import ValidationError

    from silicon_agent.contracts.config import LLMLimits, LLMProfile
    from silicon_agent.llm.budget import SharedBudget

    # 6 in flight matches the automatic lane default: a wider semaphore than the
    # lane count cannot help, and a narrower one queues paid requests past their TTL.
    assert LLMProfile().max_concurrency == 6
    assert LLMProfile(max_concurrency=36).max_concurrency == 36
    limits = LLMLimits(max_concurrency=36, max_requests_per_run=240, max_output_tokens=300,
                       timeout_wall_seconds=15.0, max_retries=1)
    assert limits.max_concurrency == 36
    for bad in (0, 37):
        with pytest.raises(ValidationError):
            LLMProfile(max_concurrency=bad)
        with pytest.raises(ValidationError):
            LLMLimits(max_concurrency=bad, max_requests_per_run=240, max_output_tokens=300,
                      timeout_wall_seconds=15.0, max_retries=1)
    assert SharedBudget().max_concurrency == 36
    for bad in (0, 37):
        with pytest.raises(ValueError):
            SharedBudget(max_concurrency=bad)


def test_shared_budget_admits_a_full_twelve_lane_roster():
    async def scenario():
        from silicon_agent.llm.budget import SharedBudget
        from silicon_agent.llm.facade import LLMFacade
        from silicon_agent.llm.provider import ProviderResult

        from test_llm_core import IDENTITY, decide, profile

        budget = SharedBudget()
        entered = asyncio.Event()
        release = asyncio.Event()
        active = 0
        peak = 0

        class Blocking:
            async def generate(self, request):
                nonlocal active, peak
                active += 1
                peak = max(peak, active)
                if active == 12:
                    entered.set()
                try:
                    await release.wait()
                    body = json.loads(request.prompt.user_text)
                    return ProviderResult(json.dumps({k: body[k] for k in IDENTITY}
                                                     | {"candidate_index": 0}))
                finally:
                    active -= 1

        facade = LLMFacade(profile(max_concurrency=12), budget, Blocking())
        tasks = [asyncio.create_task(decide(facade, agent_id=f"a{index}", request_id=f"req{index}"))
                 for index in range(12)]
        await asyncio.wait_for(entered.wait(), 2)
        assert budget.active == peak == 12
        release.set()
        results = await asyncio.gather(*tasks)
        assert all(result.source == "llm" for result in results)
        assert budget.active == 0 and peak == 12 and budget.attempts_for("run") == 12
    asyncio.run(scenario())


def test_per_agent_effect_is_exposed_over_the_read_only_http_projection():
    from pathlib import Path
    import sys

    from fastapi.testclient import TestClient

    BACKEND = Path(__file__).resolve().parents[2] / "silicon-civilization-backend"
    sys.path.insert(0, str(BACKEND))
    from backend.app.engine.full_runner import RunConfig
    from backend.app.main import create_app

    app = create_app(now_ns=lambda: 0, starting_config=RunConfig(
        quota_mode="negotiated", drought=False, reference_groups=False))
    with TestClient(app) as client:
        snapshot = client.get("/api/runs/current").json()
        response = client.get("/api/agent-integration/model-per-agent")
        assert response.status_code == 200
        report = response.json()
        assert set(report) == {"run_id", "lanes", "agents"}
        assert report["run_id"] == snapshot["run_id"]
        assert report["lanes"] == {"max": 12, "busy": 0}
        assert isinstance(report["agents"], list)
        for secret in ("api_key", "env_key", "prompt", "not-a-real-key"):
            assert secret not in response.text


def test_manual_explicit_step_and_automatic_lane_never_share_one_agent(monkeypatch):
    async def scenario():
        config = AutomaticModelConfig(enabled=True, max_steps_per_run=12, max_concurrency=12)
        async with harness(monkeypatch, config=config) as h:
            feed_everyone(h)
            h.provider.release.clear()
            await h.control("start")
            await h.automatic._tick()
            busy = h.automatic.status()["thinking_agent_ids"]
            assert busy
            with pytest.raises(Exception) as rejected:
                await h.runtime.step(ModelStepRequest(
                    run_id=h.service.snapshot["run_id"], agent_id=busy[0],
                    request_id="manual_while_thinking", mode="submit", confirm_network=True))
            assert getattr(rejected.value, "detail", {}).get("code") == "agent_busy"
            assert len(h.automatic.status()["thinking_agent_ids"]) == len(busy)
            await finish_lanes(h)
    asyncio.run(scenario())
