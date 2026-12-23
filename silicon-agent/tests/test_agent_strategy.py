"""Offline per-agent LLM strategy tests: personality prompts, legal menus,
channel routing and the 5s/20-per-agent dispatch cadence.

Reuses the REAL facade/budget/Bridge/Service harness from the automatic
dispatcher regressions; the provider is synthetic and no SDK/network is used.
"""
from __future__ import annotations

import asyncio
import copy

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
    # v5: prompts describe the observation (resource nodes), disclose the conflict
    # candidates, the binding barter contract, and the animal ecology — otherwise a
    # resident cannot know that herbivores compete for food or what hunting yields.
    assert STRATEGY_PROMPT_VERSION == "strategy-choice-v5"
    assert "visible resource" in selfish
    for text in (selfish, fair, strategy_system_text("generous"), strategy_system_text("punisher")):
        assert "ATTACK" in text and "HUNT" in text and "PICKUP" in text
        assert "irreversible" in text
        assert "BINDING" in text  # barter contracts are settled, not small talk
        assert "graze" in text and "6 food" in text and "8 food" in text
        assert "herbivores are harmless" in text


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


def test_council_dispatches_the_whole_roster_then_waits_for_the_next_interval(monkeypatch):
    async def scenario():
        # One synchronized round per interval: every living resident deliberates
        # at once (the only automatic call path), then nothing until +interval.
        config = AutomaticModelConfig(enabled=True, max_steps_per_run=12, max_concurrency=12)
        async with harness(monkeypatch, config=config) as h:
            for actor in h.service._runner.world.agents:
                if actor not in (h.a, h.b):
                    h.service._runner.world.agents[actor].alive = False
            for actor in (h.a, h.b):
                h.service._runner.world.agents[actor].food = 0.5
            await h.control("start")
            await h.automatic._tick()
            tasks = h.automatic.pending_tasks()
            assert len(tasks) == 2
            results = await asyncio.gather(*tasks)
            await h.automatic._tick()
            assert {result["agent_id"] for result in results} == {h.a, h.b}
            assert h.automatic._council_rounds == 1
            assert h.automatic._per_agent[h.a] == h.automatic._per_agent[h.b] == 1
            # Before the next 30s boundary nothing else is dispatched.
            await h.automatic._tick()
            assert h.automatic.status()["state"] == "waiting_council"
            assert h.automatic.status()["dispatched_steps"] == 2
    asyncio.run(scenario())


def test_council_respects_the_per_agent_cap_and_waits_instead_of_over_serving(monkeypatch):
    async def scenario():
        config = AutomaticModelConfig(enabled=True, max_steps_per_run=12, max_concurrency=12,
                                      council_interval_sim_seconds=1.0)
        async with harness(monkeypatch, config=config) as h:
            monkeypatch.setattr(h.automatic, "PER_AGENT_MAX_DISPATCHES_PER_RUN", 2)
            for actor in h.service._runner.world.agents:
                if actor not in (h.a, h.b):
                    h.service._runner.world.agents[actor].alive = False
            for actor in (h.a, h.b):
                h.service._runner.world.agents[actor].food = 0.5
            await h.control("start")
            for _ in range(2):  # two council rounds
                await h.automatic._tick()
                await asyncio.gather(*h.automatic.pending_tasks())
                await h.automatic._tick()
                h.service._runner.world.tick_id += 20  # +1.0 sim second
                h.service._publish()
            assert h.automatic._per_agent[h.a] == h.automatic._per_agent[h.b] == 2
            assert h.automatic._council_rounds == 2
            assert h.automatic.status()["dispatched_steps"] == 4
            # A third round would exceed both caps, so the dispatcher fires it
            # empty and waits instead of over-serving either resident.
            h.service._runner.world.tick_id += 20
            h.service._publish()
            await h.automatic._tick()
            assert h.automatic._council_rounds == 3
            assert h.automatic.status()["dispatched_steps"] == 4
            assert h.automatic.status()["stop_reason"] is None
    asyncio.run(scenario())


def _probe_types(h, aid):
    probe = ModelStepRequest(run_id=h.service.snapshot["run_id"],
                             request_id="automatic_probe", agent_id=aid, profile="default")
    return [option.payload.get("type") for option in h.runtime._strategy_plan(probe)[2]]


def _probe_kinds(h, aid):
    probe = ModelStepRequest(run_id=h.service.snapshot["run_id"],
                             request_id="automatic_probe", agent_id=aid, profile="default")
    return [option.payload.get("kind") for option in h.runtime._strategy_plan(probe)[2]]


def _mark_injured(agent, source_id, sim_time):
    agent.memory = tuple(agent.memory) + (
        {"kind": "damage", "target_id": agent.id, "source_id": source_id,
         "sim_time": sim_time, "amount": 5.0},)


def test_conflict_gated_by_personality(monkeypatch):
    """Violence is a personality lever: selfish robs when needy, punisher attacks
    offenders, and neither generous nor fair ever sees a harmful option."""
    async def scenario():
        async with harness(monkeypatch) as h:
            world = h.service._runner.world
            punisher = next(aid for aid, agent in world.agents.items()
                            if agent.personality == "punisher")
            await h.control("start")

            # selfish: injured + starving -> ROB appears, ATTACK never does.
            world.agents[h.a].position = (1.0, 1.0)
            world.agents[h.b].position = (2.0, 1.0)
            ag = world.agents[h.a]
            ag.food, ag.water = 0.5, 0.5
            _mark_injured(ag, h.b, world.sim_time)
            types = _probe_types(h, h.a)
            assert "ROB" in types and "ATTACK" not in types

            # punisher: injured -> ATTACK appears, ROB never does.
            world.agents[punisher].position = (1.0, 1.0)
            world.agents[h.a].position = (2.0, 1.0)
            pg = world.agents[punisher]
            pg.food, pg.water = 5.0, 5.0  # not starving: no robbery excuse
            _mark_injured(pg, h.a, world.sim_time)
            types = _probe_types(h, punisher)
            assert "ATTACK" in types and "ROB" not in types

            # generous: injured and starving -> still no harmful option.
            world.agents[h.b].position = (1.0, 1.0)
            world.agents[h.a].position = (2.0, 1.0)
            gg = world.agents[h.b]
            gg.food, gg.water = 0.5, 0.5
            _mark_injured(gg, h.a, world.sim_time)
            types = _probe_types(h, h.b)
            assert "ROB" not in types and "ATTACK" not in types
    asyncio.run(scenario())


def test_barter_margin_by_personality(monkeypatch):
    """Offer/accept margins encode the persona: selfish demands profit, fair trades
    even, generous can give more, and punisher refuses a known violator."""
    async def scenario():
        async with harness(monkeypatch) as h:
            world = h.service._runner.world
            punisher = next(aid for aid, agent in world.agents.items()
                            if agent.personality == "punisher")
            await h.control("start")

            def offers(aid):
                return [option.payload for option in h.runtime._strategy_plan(
                    ModelStepRequest(run_id=h.service.snapshot["run_id"],
                                     request_id="automatic_probe", agent_id=aid,
                                     profile="default"))[2]
                        if option.payload.get("kind") == "offer"]

            # rich in food, poor in water -> each persona proposes a swap.
            for aid in (h.a, h.b, punisher):
                world.agents[aid].position = (1.0, 1.0)
                world.agents[aid].food, world.agents[aid].water = 8.0, 0.5
            world.agents[h.b].position = (2.0, 1.0)
            s = offers(h.a)
            if s:
                self_offer = s[0]
                # selfish: water received (seconds) must exceed food given (seconds)
                give = self_offer["give_amount"] / 0.05
                want = self_offer["want_amount"] / 0.08
                assert want > give

            # generous offers at most even, often below even.
            g = offers(h.b)
            if g:
                gen_offer = g[0]
                give = gen_offer["give_amount"] / 0.05
                want = gen_offer["want_amount"] / 0.08
                assert want <= give

            # punisher refuses a violator's offer outright.
            violator = h.a
            world.message_inboxes.setdefault(punisher, []).append(dict(
                event_id="e-off", sender_id=violator, scope="local", text="OFFER",
                sim_time=world.sim_time,
                offer=dict(offer_id="offer-1", proposer_id=violator, target_id=punisher,
                           give_resource="food", give_amount=1.0, want_resource="water",
                           want_amount=1.0, expires_at=world.sim_time + 60.0, status="open")))
            world.agents[punisher].trust[violator] = -1.0
            world.agents[punisher].water = 6.0
            assert "accept" not in _probe_kinds(h, punisher)
    asyncio.run(scenario())


def test_hunt_and_pickup_appear_when_the_target_is_in_reach(monkeypatch):
    async def scenario():
        async with harness(monkeypatch) as h:
            world = h.service._runner.world
            await h.control("start")
            probe = ModelStepRequest(run_id=h.service.snapshot["run_id"],
                                     request_id="automatic_probe", agent_id=h.a,
                                     profile="default")

            def types():
                return [option.payload.get("type") for option in h.runtime._strategy_plan(probe)[2]]

            assert "HUNT" not in types() and "PICKUP" not in types()

            # Put a grazer and a loot cache right on top of the resident.
            animal = next(iter(world.animals.values()), None)
            if animal is not None:
                animal.position = tuple(world.agents[h.a].position)
                assert "HUNT" in types()
            loot = next(iter(world.loot.values()), None)
            template = animal
            if template is not None:
                from copy import copy as _copy
                item = _copy(template)
                item.id = "l99"
                item.position = tuple(world.agents[h.a].position)
                item.food, item.water = 2.0, 1.5
                item.expires_tick = world.tick_id + 2400
                world.loot["l99"] = item
                kinds = types()
                assert "PICKUP" in kinds
    asyncio.run(scenario())


def test_barter_offers_are_binding_candidates(monkeypatch):
    """An open offer the resident can honour becomes an accept candidate."""
    async def scenario():
        async with harness(monkeypatch) as h:
            world = h.service._runner.world
            me, other = h.a, h.b
            world.agents[me].position = (1.0, 1.0)
            world.agents[other].position = (2.0, 1.0)
            world.agents[me].food, world.agents[me].water = 6.0, 6.0
            await h.control("start")

            # Someone offers us food for water and we can pay it.
            world.message_inboxes.setdefault(me, []).append(dict(
                event_id="e-offer", sender_id=other, scope="local",
                text="OFFER:food>water", sim_time=world.sim_time,
                offer=dict(offer_id="offer-9", proposer_id=other, target_id=me,
                           give_resource="food", give_amount=1.0,
                           want_resource="water", want_amount=1.0,
                           expires_at=world.sim_time + 60.0, status="open")))
            probe = ModelStepRequest(run_id=h.service.snapshot["run_id"],
                                     request_id="automatic_probe", agent_id=me, profile="default")

            def kinds():
                return [option.payload.get("kind") for option in
                        h.runtime._strategy_plan(probe)[2]]

            assert "accept" in kinds()

            # Unable to honour it? Then it must not be offered at all.
            world.agents[me].water = 0.2
            assert "accept" not in kinds()

            # With a surplus we propose our own swap to a neighbour in reach.
            world.agents[me].food, world.agents[me].water = 8.0, 0.5
            assert "offer" in kinds()
    asyncio.run(scenario())


def test_strategy_menu_enumerates_multiple_legal_destinations(monkeypatch):
    """L1 breadth: a hungry resident must see more than one legal destination.

    Before L1 the rule chain contributed exactly one physical suggestion, so the
    model could only accept or ignore it. The menu now enumerates the other
    in-sight nodes/neighbours as well, while every option stays a payload the
    engine itself re-validates.
    """
    async def scenario():
        async with harness(monkeypatch) as h:
            world = h.service._runner.world
            hungry = world.agents[h.a]
            hungry.food, hungry.water = 0.5, 0.5
            hungry.position = (1.0, 1.0)
            # The compact fixture ships a single plant; add a second one INSIDE
            # the 6.0 sight radius so the menu has a real alternative.
            template = next(iter(world.plants.values()))
            extra = copy.copy(template)
            extra.id = "p99"
            extra.position = (1.0, 5.0)
            world.plants["p99"] = extra
            await h.control("start")
            probe = ModelStepRequest(run_id=h.service.snapshot["run_id"],
                                     request_id="automatic_probe", agent_id=h.a, profile="default")
            options = h.runtime._strategy_plan(probe)[2]
            physical = [option for option in options if option.channel == "physical"]
            assert len(physical) >= 2, [option.payload for option in physical]
            # Options stay unique and payload-shaped: the model still answers
            # with an index, never with a hand-written action.
            keys = [option.key for option in options]
            assert len(keys) == len(set(keys))
            assert all(isinstance(option.payload, dict) for option in options)
    asyncio.run(scenario())


def test_alliance_cooperation_gated_by_personality(monkeypatch):
    """Cooperation is a personality lever: selfish allies only when safe and
    stocked; a punisher refuses to court or admit a known violator."""
    async def scenario():
        async with harness(monkeypatch) as h:
            world = h.service._runner.world
            punisher = next(aid for aid, agent in world.agents.items()
                            if agent.personality == "punisher")
            await h.control("start")

            def actions(aid):
                probe = ModelStepRequest(run_id=h.service.snapshot["run_id"],
                                         request_id="automatic_probe", agent_id=aid,
                                         profile="default")
                return [option.payload.get("action") for option in
                        h.runtime._strategy_plan(probe)[2]]

            # selfish (h.a) next to generous (h.b), both free of an alliance.
            world.agents[h.a].position = (1.0, 1.0)
            world.agents[h.b].position = (2.0, 1.0)
            # injured and destitute -> no application
            world.agents[h.a].hp = 30.0
            world.agents[h.a].food, world.agents[h.a].water = 2.0, 2.0
            assert "apply" not in actions(h.a)
            # safe and stocked -> application appears
            world.agents[h.a].hp = 90.0
            world.agents[h.a].food, world.agents[h.a].water = 6.0, 6.0
            assert "apply" in actions(h.a)

            # punisher refuses to court a violator (trust < 0), then courts a
            # clean neighbour with a higher id (apply requires own.id < target.id).
            target = "a05"
            world.agents[punisher].position = (1.0, 1.0)
            world.agents[target].position = (2.0, 1.0)
            world.agents[target].alliance_id = None
            world.agents[punisher].food, world.agents[punisher].water = 6.0, 6.0
            world.agents[punisher].trust[target] = -1.0
            assert "apply" not in actions(punisher)
            world.agents[punisher].trust[target] = 0.0
            assert "apply" in actions(punisher)
    asyncio.run(scenario())
