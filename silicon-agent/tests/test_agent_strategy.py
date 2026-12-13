"""Offline per-agent LLM strategy tests: personality prompts, legal menus,
channel routing and the 5s/20-per-agent dispatch cadence.

Reuses the REAL facade/budget/Bridge/Service harness from the automatic
dispatcher regressions; the provider is synthetic and no SDK/network is used.
"""
from __future__ import annotations

import asyncio

import pytest

from silicon_agent.contracts.automatic import AutomaticModelConfig
from silicon_agent.contracts.model_runtime import ModelStepRequest
from silicon_agent.llm.strategy_prompts import STRATEGY_PROMPT_VERSION, strategy_system_text

from test_model_automatic import body, harness, result_pending

CHANNELS = ("physical", "governance", "message")


def test_strategy_prompt_variants_share_the_strict_contract():
    selfish = strategy_system_text("selfish")
    fair = strategy_system_text("fair")
    assert selfish != fair
    assert "maximize your OWN" in selfish
    assert "fairness" in fair
    assert "candidate_index" in selfish and "candidate_index" in fair
    assert "Never invent an action" in selfish
    assert strategy_system_text("unknown-label") != selfish
    assert STRATEGY_PROMPT_VERSION == "strategy-choice-v1"


def test_strategy_menu_is_legal_and_governance_first_when_present(monkeypatch):
    async def scenario():
        async with harness(monkeypatch) as h:
            await h.control("start")
            probe = ModelStepRequest(run_id=h.service.snapshot["run_id"], request_id="automatic_probe",
                                     agent_id=h.a, profile="default")
            plan = h.runtime._strategy_plan(probe)
            observation, builder, options, candidates, fallback, topic, channels, personality = plan
            assert channels == tuple(option.channel for option in options)
            assert set(channels) <= set(CHANNELS)
            assert candidates == [option.payload for option in options]
            if options:
                assert options[0].channel == "governance"
                assert fallback == candidates[0]
                assert topic is not None
            # Menu enumeration is idempotent for the same observation tick.
            again = h.runtime._strategy_plan(probe)
            assert [option.payload for option in again[2]] == candidates
    asyncio.run(scenario())


def test_dispatch_uses_the_agents_own_personality_prompt(monkeypatch):
    async def scenario():
        config = AutomaticModelConfig(enabled=True, max_steps_per_run=1)
        async with harness(monkeypatch, config=config) as h:
            h.service._runner.world.agents[h.a].personality = "selfish"
            h.service._runner.world.agents[h.a].food = 0.5
            await h.control("start")
            await h.automatic._tick()
            await result_pending(h)
            assert h.provider.calls
            request = h.provider.calls[0]
            assert "maximize your OWN" in request.prompt.system_text
            assert request.prompt.system_text != strategy_system_text("fair")
    asyncio.run(scenario())


def test_per_agent_five_second_cadence_rotates_round_robin(monkeypatch):
    async def scenario():
        config = AutomaticModelConfig(enabled=True, max_steps_per_run=2)
        async with harness(monkeypatch, config=config) as h:
            # Freeze the cooldown clock: the worker keeps advancing sim_time
            # during awaits, which would otherwise mask the per-agent gate.
            monkeypatch.setattr(h.automatic, "PER_AGENT_COOLDOWN_SIM_SECONDS", 1e9)
            for actor in h.service._runner.world.agents:
                if actor not in (h.a, h.b):
                    h.service._runner.world.agents[actor].alive = False
            # Both agents get a physical option so neither probe comes up empty.
            for actor in (h.a, h.b):
                h.service._runner.world.agents[actor].food = 0.5
            await h.control("start")
            await h.automatic._tick()
            first = await result_pending(h)
            await h.automatic._tick()
            second = await result_pending(h)
            # The cooldown must skip the first agent, so the second dispatch
            # rotates to the other living resident.
            assert second["agent_id"] != first["agent_id"]
            assert {first["agent_id"], second["agent_id"]} == {h.a, h.b}
            assert h.automatic._per_agent[first["agent_id"]] == 1
            assert h.automatic._per_agent[second["agent_id"]] == 1
            await h.automatic._tick()
            assert h.automatic.status()["state"] == "stopped"
            assert h.automatic.status()["stop_reason"] == "step_limit"
    asyncio.run(scenario())


def test_per_agent_dispatch_cap_keeps_other_residents_served(monkeypatch):
    async def scenario():
        config = AutomaticModelConfig(enabled=True, max_steps_per_run=6)
        async with harness(monkeypatch, config=config) as h:
            # No cooldown, cap 2 per agent, only two living residents: they take
            # turns twice, then both hit their cap and the dispatcher waits
            # instead of stopping the run or exceeding either cap.
            monkeypatch.setattr(h.automatic, "PER_AGENT_COOLDOWN_SIM_SECONDS", 0.0)
            monkeypatch.setattr(h.automatic, "PER_AGENT_MAX_DISPATCHES_PER_RUN", 2)
            for actor in h.service._runner.world.agents:
                if actor not in (h.a, h.b):
                    h.service._runner.world.agents[actor].alive = False
            for actor in (h.a, h.b):
                h.service._runner.world.agents[actor].food = 0.5
            await h.control("start")
            dispatched = []
            for _ in range(4):
                await h.automatic._tick()
                dispatched.append((await result_pending(h))["agent_id"])
            await h.automatic._tick()
            assert h.automatic.status()["state"] == "waiting_candidates"
            assert sorted(dispatched) == sorted([h.a, h.b, h.a, h.b])
            assert h.automatic._per_agent[h.a] == h.automatic._per_agent[h.b] == 2
            assert h.automatic.status()["dispatched_steps"] == 4
            assert h.automatic.status()["stop_reason"] is None
    asyncio.run(scenario())
