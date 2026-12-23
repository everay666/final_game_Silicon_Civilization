"""Offline opt-in dispatcher regressions over REAL facade/budget/Bridge/Service.

Provider, dispatcher timer/readiness and race/cancellation scheduling are the
controlled test seams. No SDK, socket, filesystem/temp fixture, private profile
or real credential is used.
Direct world positioning/tick changes below are TEST FIXTURE setup, not runtime
integration seams or claims about naturally occurring simulation trajectories.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from pydantic import ValidationError

BACKEND = Path(__file__).resolve().parents[2] / "silicon-civilization-backend"
sys.path.insert(0, str(BACKEND))
from backend.app.engine.full_runner import RunConfig
from backend.app.policy_bridge import PolicyBridge
from backend.app.service import Command, SimulationService
from silicon_agent.contracts.automatic import AutomaticModelConfig
from silicon_agent.contracts.config import LLMProfile
from silicon_agent.contracts.model_runtime import ModelStepRequest
from silicon_agent.integration import automatic_runtime as automatic_module
from silicon_agent.integration.backend_runtime import ManualRuntime, StepRequest, install
from silicon_agent.integration.model_runtime import ModelRuntime
from silicon_agent.llm.facade import LLMFacade
from silicon_agent.llm.provider import ProviderFailure, ProviderResult


class ControlledProvider:
    """One in-memory provider, including real facade attempt accounting/parser."""
    def __init__(self):
        self.environ = {"AUTOMATIC_SYNTHETIC_KEY": "offline-not-a-real-key"}
        self.calls = []
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.release.set()
        self.active = self.max_active = self.cancelled = 0
        self.null = False
        self.error = None

    async def generate(self, request):
        self.calls.append(request)
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        self.entered.set()
        try:
            await self.release.wait()
            if self.error:
                raise self.error
            context = request.context
            return ProviderResult(json.dumps({
                "run_id": context.run_id, "request_id": context.request_id,
                "agent_id": context.agent_id, "topic_id": context.topic_id,
                "candidate_index": None if self.null else 0,
            }), input_tokens=17, output_tokens=9)
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        finally:
            self.active -= 1


def profile(**overrides):
    return LLMProfile(**{"enabled": True, "provider": "offline", "model": "synthetic",
                         "env_key": "AUTOMATIC_SYNTHETIC_KEY", **overrides})


def arrange(service, *, neighbors=True):
    world = service._runner.world
    if world is None:  # The legacy demo runner has no full-world fixture seam.
        return tuple(actor["id"] for actor in service.snapshot["agents"][:2])
    world.auto_agents = False
    world.obstacles = []
    actors = sorted(world.agents)
    # All other pairs are far apart, avoiding accidental candidate clusters.
    for index, actor in enumerate(actors):
        world.agents[actor].position = (100.0 + index * 20.0, 100.0)
    a, b = actors[:2]
    world.agents[a].position = (1.0, 1.0)
    world.agents[b].position = (2.0, 1.0) if neighbors else (30.0, 1.0)
    return a, b


async def eventually(predicate, *, timeout=2.0):
    async with asyncio.timeout(timeout):
        while not predicate():
            await asyncio.sleep(0.005)


@asynccontextmanager
async def harness(monkeypatch, *, enabled=True, background=False, neighbors=True,
                  config=None, run_config=None, profiles=None):
    # Readiness is an explicit offline seam: no SDK discovery or env lookup.
    monkeypatch.setattr(automatic_module, "profile_status", lambda *args: {"ready": True, "reasons": []})
    service = SimulationService(now_ns=lambda: 0, config=RunConfig(**{
        "quota_mode": "negotiated", "drought": False, "reference_groups": False,
        **(run_config or {}),
    }))
    a, b = arrange(service, neighbors=neighbors)
    bridge = PolicyBridge(service)
    provider = ControlledProvider()
    def factory(selected, *, budget):
        return LLMFacade(selected, budget=budget, provider=provider)
    selected = config or AutomaticModelConfig(enabled=enabled, poll_interval_seconds=0.05)
    runtime = ModelRuntime(service, bridge, profiles=profiles or {"default": profile(), "second": profile()},
                           facade_factory=factory, automatic=selected)
    automatic = runtime.automatic_runtime
    if not background and enabled:
        # Keep the real lifecycle observer, but drive the dispatch timer directly
        # for deterministic gates/boundary tests (no scheduler-speed assumptions).
        monkeypatch.setattr(automatic, "start", lambda: None)
    worker = asyncio.create_task(service.run())
    runtime.start()
    sequence = 0
    async def control(action):
        nonlocal sequence
        sequence += 1
        state = service.snapshot
        return await service.submit(Command(state["run_id"], f"control_{sequence}",
                                             state["control_version"], action))
    h = SimpleNamespace(service=service, bridge=bridge, runtime=runtime, automatic=automatic,
                        provider=provider, a=a, b=b, control=control)
    try:
        yield h
    finally:
        await runtime.close()
        await bridge.close()
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker
        service.cancel_pending()


def body(h, actor=None, **values):
    return ModelStepRequest(**{
        "run_id": h.service.snapshot["run_id"], "agent_id": actor or h.a,
        "request_id": "manual_model", "mode": "submit", "confirm_network": True, **values,
    })


async def result_pending(h):
    """Await the (single, in single-lane tests) in-flight strategy lane."""
    tasks = h.automatic.pending_tasks()
    assert tasks
    return await asyncio.wait_for(asyncio.shield(tasks[0]), timeout=2)


def only_pending(h):
    tasks = h.automatic.pending_tasks()
    assert len(tasks) == 1, "this scenario is expected to own exactly one lane"
    return tasks[0]


def events(h):
    return h.service.events(h.service.snapshot["run_id"], limit=600)["events"]


@pytest.mark.parametrize("field,value", [
    ("enabled", "1"), ("enabled", 1), ("profile", "bad/profile"), ("profile", ""),
    ("profile", "x" * 65), ("max_steps_per_run", True), ("max_steps_per_run", 0),
    ("max_steps_per_run", 241), ("max_steps_per_run", 1.0),
    ("poll_interval_seconds", 0.049), ("poll_interval_seconds", 60.01),
    ("poll_interval_seconds", float("nan")), ("max_wall_seconds_per_run", 0.99),
    ("max_wall_seconds_per_run", 3600.01), ("max_wall_seconds_per_run", float("inf")),
    ("max_concurrency", 0), ("max_concurrency", 37), ("max_concurrency", "12"),
    ("max_concurrency", 12.0), ("excluded_agents", ["a01"]), ("excluded_agents", ("bad id",)),
    ("untrusted_extra", True),
])
def test_automatic_config_is_strict_bounded_and_not_an_http_override(field, value):
    with pytest.raises(ValidationError):
        AutomaticModelConfig(**{field: value})


def test_config_defaults_off_and_is_frozen():
    config = AutomaticModelConfig()
    assert config.model_dump() == {
        "enabled": False, "profile": "default", "poll_interval_seconds": 0.5,
        "max_steps_per_run": 3, "max_wall_seconds_per_run": 300.0,
        # Council cadence: one lane per resident so the whole roster deliberates
        # in a single synchronized round every interval.
        "max_concurrency": 12, "council_interval_sim_seconds": 30.0,
        "excluded_agents": (), "fallback_storm_threshold": 5,
    }
    with pytest.raises(ValidationError):
        config.enabled = True
    with pytest.raises(ValidationError):
        ModelStepRequest(run_id="r", agent_id="a", request_id="q", automatic={"enabled": True})


def test_default_off_preserves_explicit_model_and_manual_mock_authority(monkeypatch):
    async def scenario():
        async with harness(monkeypatch, enabled=False) as h:
            await h.control("start")
            assert h.automatic._task is None
            await asyncio.sleep(0.06)  # More than the test config's polling period.
            status = h.runtime.status()
            assert not status["automatic"] and status["mode"] == "explicit-single-shot"
            assert status["automatic_detail"]["state"] == "disabled"
            assert not h.provider.calls and not h.runtime._cache and h.bridge._issued == 0
            manual = await h.runtime.step(body(h))
            assert manual["result"]["decision_result"]["application_id"]
            mock = ManualRuntime(h.service, h.bridge)
            try:
                accepted = await mock.step(StepRequest(run_id=h.service.snapshot["run_id"],
                    agent_id=h.b, request_id="manual_mock_accept", payload={"action": "accept",
                    "application_id": manual["result"]["decision_result"]["application_id"]}))
                assert accepted["result"]["type"] == "control_ack"
            finally:
                await mock.close()
            assert len(h.provider.calls) == 1 and h.automatic.status()["dispatched_steps"] == 0
            assert h.bridge._issued == 2
    asyncio.run(scenario())


@pytest.mark.parametrize("phase", ["READY", "PAUSED", "FINISHED"])
def test_non_running_lifecycle_never_dispatches_new_work(monkeypatch, phase):
    async def scenario():
        async with harness(monkeypatch) as h:
            if phase != "READY":
                await h.control("start")
                await h.control("pause" if phase == "PAUSED" else "finish")
            await h.automatic._tick()
            assert h.service.snapshot["status"] == phase
            assert not h.provider.calls and not h.runtime._cache
            assert h.bridge._issued == 0 and h.automatic.status()["dispatched_steps"] == 0
            assert not h.automatic.pending_tasks()
    asyncio.run(scenario())


@pytest.mark.parametrize("run_config,reason", [
    ({"reference_groups": True}, "reference_groups_must_be_false"),
    ({"scenario": "demo"}, "requires_full_scenario"),
])
def test_ineligible_running_configuration_stays_action_free(monkeypatch, run_config, reason):
    async def scenario():
        async with harness(monkeypatch, run_config=run_config) as h:
            await h.control("start")
            await h.automatic._tick()
            assert h.automatic.status()["last_reason"] == reason
            assert not h.runtime._cache and not h.provider.calls and h.bridge._issued == 0
    asyncio.run(scenario())


def test_all_quota_modes_are_eligible_for_per_agent_strategy(monkeypatch):
    async def scenario():
        config = AutomaticModelConfig(enabled=True, max_steps_per_run=1)
        async with harness(monkeypatch, config=config, run_config={"quota_mode": "fixed"}) as h:
            # Fixture-only scarcity so the menu offers a physical move at tick 0.
            h.service._runner.world.agents[h.a].food = 0.5
            await h.control("start")
            probe = ModelStepRequest(run_id=h.service.snapshot["run_id"], request_id="automatic_probe",
                                     agent_id=h.a, profile="default")
            _, _, options, _, _, _, channels, _ = h.runtime._strategy_plan(probe)
            assert "physical" in channels and any(
                option.channel == "physical" and option.owner == "survival" for option in options)
            await h.automatic._tick()
            assert h.automatic.status()["state"] == "pending"
            result = await result_pending(h)
            assert result["mode"] == "submit"
            assert result["channel"] in ("physical", "governance", "message")
            assert len(h.provider.calls) == 1 and h.bridge._issued == 1
    asyncio.run(scenario())


def test_running_automatic_submit_reaches_original_service_and_step_limit(monkeypatch):
    async def scenario():
        config = AutomaticModelConfig(enabled=True, max_steps_per_run=1, poll_interval_seconds=0.05)
        async with harness(monkeypatch, config=config) as h:
            await h.control("start")
            await h.automatic._tick()
            result = await result_pending(h)
            await h.automatic._tick()
            assert result["mode"] == "submit" and result["source"] == "llm"
            assert result["payload"]["action"] == "apply"
            assert result["result"]["decision_result"]["application_id"]
            assert any(event.get("command_id") == result["result"]["command_id"]
                       and event["kind"] == "decision_applied" for event in events(h))
            assert h.bridge.service is h.service
            assert h.bridge._issued == len(h.provider.calls) == h.runtime.budget.attempts_for(result["run_id"]) == 1
            status = h.automatic.status()
            assert status["state"] == "stopped" and status["stop_reason"] == "step_limit"
            assert status["dispatched_steps"] == status["completed_steps"] == 1
            assert all(entry.body["mode"] == "submit" and entry.body["confirm_network"]
                       for entry in h.runtime._cache.values())
            assert all(row["accepted_at_sim_time"] == 0.0 for row in h.runtime.export()["records"])
            for _ in range(3):
                await h.automatic._tick()
            assert len(h.provider.calls) == 1
    asyncio.run(scenario())


def test_agent_detail_reports_thinking_and_last_llm_decision_per_resident(monkeypatch):
    async def scenario():
        config = AutomaticModelConfig(enabled=True, max_steps_per_run=1, poll_interval_seconds=0.05)
        async with harness(monkeypatch, config=config) as h:
            await h.control("start")
            await h.automatic._tick()
            status = h.automatic.status()
            assert status["thinking_agent_id"] == h.a
            entry = status["agent_detail"][h.a]
            assert entry["thinking"] is True and entry["dispatches"] == 1
            assert entry["last_request_id"] == status["pending_request_id"]
            assert entry["personality"] in ("selfish", "generous", "fair", "punisher")
            assert entry["last_sim_time"] == 0.0
            result = await result_pending(h)
            await h.automatic._tick()  # collect the finished step
            status = h.automatic.status()
            assert status["thinking_agent_id"] is None
            entry = status["agent_detail"][h.a]
            assert entry["thinking"] is False
            assert entry["dispatches"] == 1
            assert entry["last_channel"] == result["channel"]
            assert entry["last_channel"] in ("physical", "governance", "message")
            assert entry["last_source"] == "llm"
            assert entry["last_action"] == "apply"
            assert entry["last_payload"] == result["payload"]
            assert isinstance(entry["last_latency_wall_ms"], int) and entry["last_latency_wall_ms"] >= 0
            assert "agent_detail" in h.runtime.status()["automatic_detail"]
            assert isinstance(h.runtime.status()["budget_attempts"], int)
            # Sanitization: the observable detail never carries credentials.
            assert "api_key" not in json.dumps(status) and "api_key" not in json.dumps(result)
    asyncio.run(scenario())


def test_no_candidates_probe_does_not_allocate_preview_or_request_cache(monkeypatch):
    async def scenario():
        async with harness(monkeypatch, neighbors=False) as h:
            h.runtime.CACHE_LIMIT = 2
            await h.control("start")
            # Fixture-only: no living agent offers any legal option (survival at
            # IDLE/full inventory, no neighbors, no threats, no governance issue).
            for actor in h.service._runner.world.agents.values():
                actor.alive = False
            h.service._publish()
            for _ in range(8):
                await h.automatic._tick()
            status = h.automatic.status()
            assert status["state"] in ("waiting_candidates", "waiting_council")
            assert status["dispatched_steps"] == 0
            assert not h.provider.calls and not h.runtime._cache and not h.runtime.export()["stages"]
            assert h.runtime.budget.attempts_for(h.service.snapshot["run_id"]) == h.bridge._issued == 0
    asyncio.run(scenario())


def test_single_pending_and_identical_manual_retry_share_one_paid_attempt(monkeypatch):
    async def scenario():
        config = AutomaticModelConfig(enabled=True, max_steps_per_run=1)
        async with harness(monkeypatch, config=config) as h:
            h.provider.release.clear()
            await h.control("start")
            await h.automatic._tick()
            await asyncio.wait_for(h.provider.entered.wait(), 1)
            request_id = h.automatic.status()["pending_request_id"]
            cached_body = ModelStepRequest.model_validate(h.runtime._cache[request_id].body)
            duplicate = asyncio.create_task(h.runtime.step(cached_body))
            for _ in range(10):
                await h.automatic._tick()
            assert h.automatic.status()["dispatched_steps"] == 1
            assert h.provider.max_active == len(h.provider.calls) == h.bridge._issued == 1
            assert len(h.runtime._cache) == h.runtime.budget.active == 1
            with pytest.raises(HTTPException) as busy:
                await h.runtime.step(body(h, request_id="different_pending_request"))
            assert busy.value.detail["code"] == "agent_busy"
            h.provider.release.set()
            original = await result_pending(h)
            assert await duplicate == original
            assert h.runtime.budget.attempts_for(original["run_id"]) == 1
            await h.automatic._tick()
    asyncio.run(scenario())


def test_pause_holds_one_result_and_resume_reuses_payload_with_original_deadline(monkeypatch):
    async def scenario():
        config = AutomaticModelConfig(enabled=True, max_steps_per_run=1)
        async with harness(monkeypatch, config=config) as h:
            h.provider.release.clear()
            await h.control("start")
            await h.automatic._tick()
            await asyncio.wait_for(h.provider.entered.wait(), 1)
            await h.control("pause")
            await h.automatic._tick()
            assert h.automatic.status()["state"] == "waiting_run"
            assert h.provider.active == 1 and not only_pending(h).done()
            h.provider.release.set()
            await eventually(lambda: any(row["stage"] == "held_paused" for row in h.runtime.export()["stages"]))
            assert not only_pending(h).done()
            assert not any(event["kind"] == "decision_applied" for event in events(h))
            assert h.automatic.status()["dispatched_steps"] == len(h.provider.calls) == 1
            # Fixture-only paused-time advance; no food/life/engine dynamics.
            h.service._runner.world.tick_id = 40
            h.service._publish()
            await h.control("resume")
            result = await result_pending(h)
            assert result["expires_tick"] == 200 and result["bridge_attempts"] == 2
            assert result["result"]["decision_result"]["application_id"]
            assert h.bridge._issued == 2 and len(h.provider.calls) == 1
            assert h.runtime.budget.attempts_for(result["run_id"]) == 1
            await h.automatic._tick()
    asyncio.run(scenario())


@pytest.mark.parametrize("paused", [False, True])
def test_wall_limit_cancels_owned_billable_work_even_during_pause(monkeypatch, paused):
    async def scenario():
        clock = [100.0]
        set_execution_clock(monkeypatch, clock)
        config = AutomaticModelConfig(enabled=True, max_wall_seconds_per_run=1.0)
        async with harness(monkeypatch, config=config) as h:
            h.provider.release.clear()
            await h.control("start")
            await h.automatic._tick()
            await asyncio.wait_for(h.provider.entered.wait(), 1)
            if paused:
                await h.control("pause")
            clock[0] = 101.0
            await h.automatic._tick()
            await eventually(lambda: not h.runtime._owned_tasks and h.provider.active == 0)
            status = h.automatic.status()
            assert status["state"] == "stopped" and status["stop_reason"] == "wall_limit"
            assert not h.automatic.pending_tasks() and h.provider.cancelled == len(h.provider.calls)
            assert h.runtime.budget.active == 0 and len(h.provider.calls) >= 1
            assert not any(event["kind"] == "decision_applied" for event in events(h))
            assert h.runtime.export()["records"][0]["accepted_at_sim_time"] is None
    asyncio.run(scenario())


@pytest.mark.parametrize("transition", ["finish", "reset", "close"])
def test_owned_work_cancelled_on_terminal_lifecycle_and_collected(monkeypatch, transition):
    async def scenario():
        async with harness(monkeypatch) as h:
            h.provider.release.clear()
            await h.control("start")
            old_run = h.service.snapshot["run_id"]
            await h.automatic._tick()
            await asyncio.wait_for(h.provider.entered.wait(), 1)
            if transition == "close":
                await h.runtime.close()
            else:
                await h.control(transition)
                await h.automatic._tick()
            await eventually(lambda: not h.runtime._owned_tasks and h.provider.active == 0)
            assert not h.automatic.pending_tasks() and h.provider.cancelled == len(h.provider.calls) >= 1
            assert h.runtime.budget.active == 0 and not h.runtime._bridge_tasks
            assert len(h.provider.calls) == h.runtime.budget.attempts_for(old_run)
            assert all(row["accepted_at_sim_time"] is None for row in h.runtime.export(old_run)["records"])
            assert not any(event["kind"] == "decision_applied" for event in events(h))
            assert h.automatic.status()["state"] == ("closed" if transition == "close" else
                                                     "waiting_run" if transition == "reset" else "stopped")
    asyncio.run(scenario())


def test_new_run_resets_dispatch_limits_without_reusing_old_request_or_budget(monkeypatch):
    async def scenario():
        config = AutomaticModelConfig(enabled=True, max_steps_per_run=1)
        async with harness(monkeypatch, config=config) as h:
            await h.control("start")
            await h.automatic._tick()
            old = await result_pending(h)
            await h.automatic._tick()
            assert h.automatic.status()["stop_reason"] == "step_limit"
            await h.control("reset")
            await h.automatic._tick()
            assert h.automatic.status()["dispatched_steps"] == 0 and not h.runtime._cache
            h.a, h.b = arrange(h.service)
            await h.control("start")
            await h.automatic._tick()
            new = await result_pending(h)
            await h.automatic._tick()
            assert new["run_id"] != old["run_id"] and new["request_id"] != old["request_id"]
            assert h.runtime.budget.attempts_for(old["run_id"]) == h.runtime.budget.attempts_for(new["run_id"]) == 1
            assert list(h.runtime._cache) == [new["request_id"]]
            assert h.runtime.export(old["run_id"])["records"]
            assert h.automatic.status()["completed_steps"] == 1
    asyncio.run(scenario())


def test_explicit_calls_and_profiles_share_budget_that_stops_automatic_submission(monkeypatch):
    async def scenario():
        async with harness(monkeypatch) as h:
            h.runtime.budget.max_attempts_per_run = 1  # Fixture: tiny shared ceiling.
            assert h.runtime.facades["default"].budget is h.runtime.facades["second"].budget is h.runtime.budget
            h.provider.null = True
            await h.control("start")
            manual = await h.runtime.step(body(h, mode="suggest", profile="second"))
            assert manual["payload"] is None and len(h.provider.calls) == 1
            await h.automatic._tick()
            assert h.automatic.status()["stop_reason"] == "attempt_budget_exhausted"
            assert h.automatic.status()["dispatched_steps"] == 0
            assert len(h.provider.calls) == len(h.runtime._cache) == 1 and h.bridge._issued == 0
    asyncio.run(scenario())


def test_shared_logical_topic_dedup_prevents_paid_polling_after_cooldown(monkeypatch):
    async def scenario():
        async with harness(monkeypatch) as h:
            h.provider.null = True
            await h.control("start")
            reserved = []
            for index, actor in enumerate((h.a, h.b)):
                request = body(h, actor, mode="suggest", profile="second", request_id=f"reserve_issue_{index}")
                if not h.runtime._plan(request)[2]:
                    continue  # Governance need not offer both peers a legal issue.
                result = await h.runtime.step(request)
                assert result["payload"] is None
                reserved.append(result)
            assert reserved
            # Fixture-only >30s cooldown advance; null suggestions did not change
            # the legal issues, which must stay paid/deduped across profiles.
            h.service._runner.world.tick_id = 620
            h.service._publish()
            for result in reserved:
                assert h.runtime.budget.admit(result["run_id"], result["agent_id"], result["topic_id"], 31.0) == "topic_duplicate"
            # Fixture-only: no living agent offers a strategy option, so the
            # dispatcher must not re-enter any (already reserved) paid issue.
            for actor in h.service._runner.world.agents.values():
                actor.alive = False
            h.service._publish()
            for _ in range(5):
                await h.automatic._tick()
            assert h.automatic.status()["state"] in ("waiting_candidates", "waiting_council")
            assert h.automatic.status()["dispatched_steps"] == 0
            assert len(h.provider.calls) == len(h.runtime._cache) == len(reserved)
            assert h.runtime.budget.attempts_for(h.service.snapshot["run_id"]) == len(reserved)
            assert h.bridge._issued == 0
    asyncio.run(scenario())


@pytest.mark.parametrize("reason", ["missing_credentials", "missing_dependency"])
def test_not_ready_never_creates_requests_or_calls_provider(monkeypatch, reason):
    async def scenario():
        async with harness(monkeypatch) as h:
            monkeypatch.setattr(automatic_module, "profile_status", lambda *args: {"ready": False, "reasons": [reason]})
            await h.control("start")
            await h.automatic._tick()
            assert h.automatic.status()["state"] == "not_ready"
            assert h.automatic.status()["last_reason"] == reason
            assert not h.runtime._cache and not h.provider.calls and h.bridge._issued == 0
    asyncio.run(scenario())


def test_fatal_provider_configuration_error_stops_further_dispatch(monkeypatch):
    async def scenario():
        async with harness(monkeypatch) as h:
            h.provider.error = ProviderFailure("authentication")
            await h.control("start")
            await h.automatic._tick()
            result = await result_pending(h)
            await h.automatic._tick()
            assert result["source"] == "llm_fallback" and "authentication" in result["reasons"]
            assert h.automatic.status()["stop_reason"] == "model_configuration_error"
            # Drain the lanes dispatched before the fatal reason was collected,
            # then prove no further automatic request can be issued.
            await eventually(lambda: not h.automatic.pending_tasks())
            stopped_after = len(h.provider.calls)
            assert stopped_after >= 1
            for _ in range(3):
                await h.automatic._tick()
            assert len(h.provider.calls) == stopped_after
    asyncio.run(scenario())


def test_council_breaker_counts_whole_failed_rounds_not_individual_fallbacks(monkeypatch):
    async def scenario():
        config = AutomaticModelConfig(enabled=True, max_steps_per_run=12, max_concurrency=12,
                                      council_interval_sim_seconds=1.0, fallback_storm_threshold=2)
        async with harness(monkeypatch, config=config) as h:
            for actor in h.service._runner.world.agents:
                if actor not in (h.a, h.b):
                    h.service._runner.world.agents[actor].alive = False
            for actor in (h.a, h.b):
                h.service._runner.world.agents[actor].food = 0.5
            # A whole round of rate_limit fallbacks is ONE failed round: it must
            # not stop the dispatcher after the opening round (two residents both
            # fell back = two individual fallbacks).
            h.provider.error = ProviderFailure("rate_limit")
            await h.control("start")
            await h.automatic._tick()
            await asyncio.gather(*h.automatic.pending_tasks())
            await h.automatic._tick()
            assert h.automatic.status()["failed_rounds"] == 1
            assert h.automatic.status()["stop_reason"] is None
            assert h.automatic.status()["state"] != "stopped"
            # A second whole failed round trips threshold 2.
            h.service._runner.world.tick_id += 20
            h.service._publish()
            await h.automatic._tick()
            await asyncio.gather(*h.automatic.pending_tasks())
            await h.automatic._tick()
            assert h.automatic.status()["failed_rounds"] == 2
            assert h.automatic.status()["stop_reason"] == "fallback_storm"
            assert h.automatic.status()["state"] == "stopped"
    asyncio.run(scenario())


@pytest.mark.parametrize("configured", [{}, {"default": profile(enabled=False)}])
def test_enabled_automatic_requires_existing_enabled_trusted_profile(configured):
    app = FastAPI()
    with pytest.raises(ValueError, match="automatic_model_requires_enabled_profile"):
        install(app, profiles=configured, automatic=AutomaticModelConfig(enabled=True))
    assert not getattr(app.state, "agent_integration_installed", False)
    assert not any(route.path.startswith("/api/agent-integration/") for route in app.routes)


def test_reconfiguration_cannot_disable_a_profile_while_retaining_auto_opt_in():
    app = FastAPI()
    install(app, profiles={"default": profile()}, automatic=AutomaticModelConfig(enabled=True))
    with pytest.raises(ValueError, match="automatic_model_requires_enabled_profile"):
        install(app, profiles={"default": profile(enabled=False)})
    assert app.state.agent_model_profiles["default"].enabled
    assert app.state.agent_model_automatic.enabled


def test_real_install_lifespan_starts_dispatcher_and_rejects_late_configuration(monkeypatch):
    async def scenario():
        monkeypatch.setattr(automatic_module, "profile_status", lambda *args: {"ready": True, "reasons": []})
        provider = ControlledProvider()
        worker = None
        @asynccontextmanager
        async def original_lifespan(app):
            nonlocal worker
            service = app.state.service = SimulationService(now_ns=lambda: 0, config=RunConfig(
                quota_mode="negotiated", drought=False, reference_groups=False))
            arrange(service)
            bridge = app.state.policy_bridge = PolicyBridge(service)
            worker = asyncio.create_task(service.run())
            try:
                yield
            finally:
                await bridge.close()
                worker.cancel()
                with suppress(asyncio.CancelledError):
                    await worker
                service.cancel_pending()
        app = FastAPI(lifespan=original_lifespan)
        install(app, profiles={"default": profile()},
                automatic=AutomaticModelConfig(enabled=True, max_steps_per_run=1, poll_interval_seconds=0.05),
                facade_factory=lambda selected, *, budget: LLMFacade(selected, budget=budget, provider=provider))
        async with app.router.lifespan_context(app):
            runtime = app.state.agent_model_runtime
            assert runtime.service is app.state.service and runtime.bridge is app.state.policy_bridge
            assert runtime.automatic_runtime._task is not None
            with pytest.raises(RuntimeError, match="before startup"):
                install(app, automatic=AutomaticModelConfig(enabled=False))
            state = app.state.service.snapshot
            await app.state.service.submit(Command(state["run_id"], "start", state["control_version"], "start"))
            await eventually(lambda: runtime.automatic_runtime.status()["stop_reason"] == "step_limit")
            assert len(provider.calls) == app.state.policy_bridge._issued == 1
            assert any(event["kind"] == "decision_applied" for event in app.state.service.events(state["run_id"], limit=600)["events"])
            assert app.state.agent_integration_runtime.status()["mode"] == "week1-manual-mock"
        assert runtime._closed and runtime.automatic_runtime.status()["state"] == "closed"
        assert worker.done() and provider.active == 0
    asyncio.run(scenario())


def native_world_state(h):
    """Read-only fingerprint of native state, excluding Random object identity."""
    from copy import deepcopy

    world = h.service._runner.world
    state = {**vars(world), "governance": vars(world.governance)}
    for name in ("contention", "battle", "wildlife"):
        state[name] = getattr(world, name).getstate()
    return deepcopy(state)


def set_execution_clock(monkeypatch, clock):
    from silicon_agent.integration import model_runtime as model_module

    # Absolute deadlines and the dispatcher must use the SAME monotonic clock;
    # do not replace time.monotonic globally (the SDK/asyncio deadlines are real).
    monkeypatch.setattr(automatic_module, "monotonic", lambda: clock[0])
    monkeypatch.setattr(model_module, "monotonic", lambda: clock[0], raising=False)


@pytest.mark.parametrize("cancellation", ["wall_limit", "automatic_close"])
def test_cancellation_revokes_an_already_queued_service_decision_before_resume(monkeypatch, cancellation):
    async def scenario():
        clock = [100.0]
        set_execution_clock(monkeypatch, clock)
        # One lane: this regression revokes ONE already-queued service decision.
        config = AutomaticModelConfig(enabled=True, max_wall_seconds_per_run=1.0, max_concurrency=1)
        async with harness(monkeypatch, config=config) as h:
            await h.control("start")
            before = native_world_state(h)
            original_schedule = h.bridge.schedule

            def pause_between_adapter_and_service(agent_id, adapter, **kwargs):
                async def paused_return(observation):
                    payload = await adapter(observation)
                    assert payload is not None
                    # Reproduce the real race AFTER ModelRuntime's paused check
                    # but BEFORE the original Bridge reads the control version.
                    await h.control("pause")
                    return payload
                return original_schedule(agent_id, paused_return, **kwargs)

            monkeypatch.setattr(h.bridge, "schedule", pause_between_adapter_and_service)
            await h.automatic._tick()
            await eventually(lambda: len(h.service._deferred) == 1)
            queued = h.service._deferred[0]
            command_id = queued.command_id
            assert callable(queued.decision_guard)
            assert any(event["kind"] == "decision_queued" and event["command_id"] == command_id
                       for event in events(h))
            assert h.automatic.pending_tasks() and not only_pending(h).done()
            assert native_world_state(h) == before

            if cancellation == "automatic_close":
                # This clock is STILL BEFORE the deadline. Check revocation in
                # the cancel call stack, before task cancellation/finally can run
                # and before expiry can hide a missing synchronous revoke.
                request_id = h.automatic.status()["pending_request_id"]
                original_cancel = h.runtime.cancel_request
                cancellations = []

                def cancel_and_check_immediately(selected_id, *, run_id):
                    original_cancel(selected_id, run_id=run_id)
                    assert clock[0] == 100.0
                    assert queued.decision_guard() is False
                    cancellations.append((selected_id, run_id))

                monkeypatch.setattr(h.runtime, "cancel_request", cancel_and_check_immediately)
                await h.automatic.close()
                assert cancellations == [(request_id, queued.run_id)]
                assert h.automatic.status()["state"] == "closed"
            else:
                clock[0] = 101.0
                await h.automatic._tick()
                assert h.automatic.status()["stop_reason"] == "wall_limit"
            await eventually(lambda: not h.runtime._owned_tasks)
            assert not h.automatic.pending_tasks()
            await h.control("resume")
            await eventually(lambda: not h.service._deferred)

            outcomes = [event for event in events(h) if event.get("command_id") == command_id]
            assert not any(event["kind"] == "decision_applied" for event in outcomes)
            assert any(event["kind"] in ("decision_rejected", "decision_discarded") for event in outcomes)
            assert native_world_state(h) == before
            assert len(h.provider.calls) == h.runtime.budget.attempts_for(queued.run_id) == 1
            assert all(row["accepted_at_sim_time"] is None for row in h.runtime.export()["records"])
    asyncio.run(scenario())


@pytest.mark.parametrize("deadline_crossing", ["provider_return", "service_guard"])
def test_deadline_prevents_world_write_without_another_automatic_tick(monkeypatch, deadline_crossing):
    async def scenario():
        clock = [100.0]
        set_execution_clock(monkeypatch, clock)
        config = AutomaticModelConfig(enabled=True, max_wall_seconds_per_run=1.0,
                                      poll_interval_seconds=60.0, max_concurrency=1)
        async with harness(monkeypatch, config=config) as h:
            h.provider.release.clear()
            await h.control("start")
            before = native_world_state(h)
            if deadline_crossing == "service_guard":
                original_schedule = h.bridge.schedule

                def expire_after_adapter(agent_id, adapter, **kwargs):
                    async def late_return(observation):
                        payload = await adapter(observation)
                        assert payload is not None
                        # The adapter already validated while time was in budget;
                        # only the authoritative execution guard can stop this.
                        clock[0] = 101.0
                        return payload
                    return original_schedule(agent_id, late_return, **kwargs)

                monkeypatch.setattr(h.bridge, "schedule", expire_after_adapter)
            await h.automatic._tick()  # The ONLY dispatcher tick in this test.
            await asyncio.wait_for(h.provider.entered.wait(), 1)
            if deadline_crossing == "provider_return":
                clock[0] = 101.0
            h.provider.release.set()
            result = await result_pending(h)

            assert h.service.snapshot["status"] == "RUNNING"
            assert not any(event["kind"] == "decision_applied" for event in events(h))
            assert native_world_state(h) == before
            assert result["result"]["type"] in ("adapter_no_action", "decision_rejected", "decision_discarded")
            assert h.automatic.status()["dispatched_steps"] == len(h.provider.calls) == 1
            assert h.runtime.budget.active == 0
            assert all(row["accepted_at_sim_time"] is None for row in h.runtime.export()["records"])
    asyncio.run(scenario())


def test_dispatch_loop_clips_long_poll_to_remaining_wall_and_cancels_on_wakeup(monkeypatch):
    async def scenario():
        clock = [100.0]
        set_execution_clock(monkeypatch, clock)
        config = AutomaticModelConfig(enabled=True, max_wall_seconds_per_run=1.0,
                                      poll_interval_seconds=60.0, max_concurrency=1)
        async with harness(monkeypatch, config=config) as h:
            h.provider.release.clear()
            await h.control("start")
            before = native_world_state(h)
            sleeping = asyncio.Event()
            wake = asyncio.Event()
            parked = asyncio.Event()
            delays = []

            class DispatcherAsyncio:
                def __getattr__(self, name):
                    return getattr(asyncio, name)

                async def sleep(self, delay):
                    delays.append(delay)
                    if len(delays) == 1:
                        sleeping.set()
                        await wake.wait()
                    else:
                        await parked.wait()

            # Replace ONLY this module's asyncio reference, not asyncio.sleep
            # globally: Service, observer, provider and wait helpers stay real.
            monkeypatch.setattr(automatic_module, "asyncio", DispatcherAsyncio())
            h.automatic._task = asyncio.create_task(h.automatic._run())
            await asyncio.wait_for(sleeping.wait(), 1)
            await asyncio.wait_for(h.provider.entered.wait(), 1)
            assert 0.0 < delays[0] <= 1.0
            assert delays[0] == pytest.approx(1.0)
            assert h.provider.active == 1 and not only_pending(h).done()

            # Wake the REAL dispatcher loop at its requested deadline; the test
            # never calls _tick to trigger the cancellation after dispatch.
            clock[0] = 101.0
            wake.set()
            await eventually(lambda: h.automatic.status()["stop_reason"] == "wall_limit")
            await eventually(lambda: h.provider.active == 0 and not h.runtime._owned_tasks)
            assert h.automatic.status()["state"] == "stopped"
            assert not h.automatic.pending_tasks() and h.provider.cancelled == len(h.provider.calls)
            assert len(h.provider.calls) == 1 and h.runtime.budget.active == 0
            assert not any(event["kind"] == "decision_applied" for event in events(h))
            assert native_world_state(h) == before
    asyncio.run(scenario())


def test_cancel_before_execute_starts_releases_agent_and_old_cleanup_cannot_remove_new_owner(monkeypatch):
    async def scenario():
        from inspect import CORO_CREATED, getcoroutinestate

        async with harness(monkeypatch) as h:
            await h.control("start")
            before = native_world_state(h)
            original_result = h.runtime._result
            cancelled = []
            for index in range(3):
                cancelled_body = body(h, request_id=f"cancel_before_start_{index}")

                async def cancel_before_first_yield(task):
                    # step() has created/cached its owner, but has NOT yielded
                    # control to _execute. Cancel here rather than after sleep(0),
                    # which would accidentally exercise the normal finally path.
                    assert getcoroutinestate(task.get_coro()) == CORO_CREATED
                    h.runtime.cancel_request(cancelled_body.request_id, run_id=cancelled_body.run_id)
                    cancelled.append((cancelled_body, task))
                    return await original_result(task)

                monkeypatch.setattr(h.runtime, "_result", cancel_before_first_yield)
                with pytest.raises(HTTPException) as rejected:
                    await h.runtime.step(cancelled_body)
                assert rejected.value.detail["code"] == "step_cancelled"
                assert cancelled[-1][1].cancelled()
                assert h.a not in h.runtime._active
                assert not h.runtime._owned_tasks and not h.provider.calls
                assert h.runtime.budget.attempts_for(cancelled_body.run_id) == 0
                assert native_world_state(h) == before

            monkeypatch.setattr(h.runtime, "_result", original_result)
            preview = await h.runtime.step(body(h, request_id="preview_after_early_cancel", mode="preview", confirm_network=False))
            assert preview["source"] == "preview" and preview["candidates"]
            assert not h.provider.calls and h.a not in h.runtime._active

            h.provider.release.clear()
            submitted_body = body(h, request_id="submit_after_early_cancel")
            waiter = asyncio.create_task(h.runtime.step(submitted_body))
            try:
                await asyncio.wait_for(h.provider.entered.wait(), 1)
                owner = h.runtime._cache[submitted_body.request_id].task
                assert h.runtime._active[h.a] is owner
                # Replay a delayed old completion cleanup against a NEW owner
                # in the SAME run. Agent-only cleanup must not erase that owner.
                old_body, old_owner = cancelled[-1]
                h.runtime._release_agent(old_body, old_owner)
                assert h.runtime._active[h.a] is owner
                with pytest.raises(HTTPException) as busy:
                    await h.runtime.step(body(h, request_id="new_owner_must_stay_busy", mode="preview", confirm_network=False))
                assert busy.value.detail["code"] == "agent_busy"
                h.provider.release.set()
                result = await asyncio.wait_for(waiter, 2)
                assert result["result"]["decision_result"]["application_id"]
                assert len(h.provider.calls) == h.runtime.budget.attempts_for(submitted_body.run_id) == 1
                assert h.a not in h.runtime._active
                assert sum(event["kind"] == "decision_applied" for event in events(h)) == 1
            finally:
                if not waiter.done():
                    waiter.cancel()
                await asyncio.gather(waiter, return_exceptions=True)
    asyncio.run(scenario())
