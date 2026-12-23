"""Regressions from independent review: stale suggestions, pause race, stable issues."""
import asyncio
import json
from types import SimpleNamespace

import pytest

from test_model_runtime import setup, close, request
from silicon_agent.contracts.config import LLMProfile
from silicon_agent.integration.model_runtime import ModelRuntime
from silicon_agent.llm.facade import LLMFacade
from silicon_agent.llm.provider import ProviderResult


def mutate(kind, service, world, actor, target):
    if kind == 'trust':
        world.agents[actor].trust[target] = -10.
    elif kind == 'low_rest':
        # Stamina changes through physics ticks, unlike same-tick social commands.
        world.tick_id += 1
        world.agents[actor].stamina = 5.
    elif kind == 'menu':
        world.agents[target].position = (20., 20.)
    elif kind == 'death':
        world.agents[actor].alive = False
    elif kind == 'expiry':
        world.tick_id = 200
    else:
        raise AssertionError(kind)
    service._publish()  # fixture-only mutation, never integration production code


async def until(predicate):
    for _ in range(200):
        if predicate():
            return
        await asyncio.sleep(.005)
    raise AssertionError('bounded fixture wait timed out')


@pytest.mark.parametrize('kind', ['trust', 'low_rest', 'menu', 'death', 'expiry'])
def test_suggest_discards_stale_response_without_bridge_or_submission(kind):
    async def scenario():
        service, bridge, runtime, worker, world, actor, target, control = await setup()
        facade = runtime.facades['default']
        facade.release.clear()
        try:
            pending = asyncio.create_task(runtime.step(request(service, actor, mode='suggest')))
            await facade.started.wait()
            mutate(kind, service, world, actor, target)
            facade.release.set()
            response = await asyncio.wait_for(pending, 2)
            assert response['payload'] is None and response['reasons']
            assert bridge._issued == 0 and facade.calls == 1
            assert not runtime._last_submission
            assert runtime.export()['records'][0]['accepted_at_sim_time'] is None
            assert any(row['stage'] == 'discarded' for row in runtime.export()['stages'])
        finally:
            await close(runtime, bridge, worker, service)
    asyncio.run(scenario())


def test_suggest_pause_holds_one_cached_response_then_revalidates():
    async def scenario():
        service, bridge, runtime, worker, world, actor, target, control = await setup()
        facade = runtime.facades['default']
        facade.release.clear()
        try:
            pending = asyncio.create_task(runtime.step(request(service, actor, mode='suggest')))
            await facade.started.wait()
            await control('pause')
            facade.release.set()
            await until(lambda: any(row['stage'] == 'held_paused' for row in runtime.export()['stages']))
            assert not pending.done()
            mutate('trust', service, world, actor, target)
            await control('resume')
            result = await asyncio.wait_for(pending, 2)
            assert result['payload'] is None and 'candidate_changed' in result['reasons']
            assert facade.calls == 1 and bridge._issued == 0
        finally:
            await close(runtime, bridge, worker, service)
    asyncio.run(scenario())


def test_topic_drift_keeps_a_still_legal_choice_instead_of_discarding_it():
    """Menu fingerprints drift constantly; only lost legality may veto a choice."""
    async def scenario():
        service, bridge, runtime, worker, world, actor, target, control = await setup()
        try:
            original = runtime._strategy_plan
            body_ = request(service, actor, mode='suggest')
            observation, builder, options, candidates, fallback, topic, channels, _ = original(body_)
            assert candidates

            def drifted(body):
                fresh = original(body)
                return fresh[:5] + ('issue-drifted',) + fresh[6:]

            def removed(body):
                fresh = original(body)
                empty = tuple(option for option in fresh[2] if option.payload != candidates[0])
                return (fresh[0], fresh[1], empty, [], None,
                        runtime._strategy_topic(empty), (), fresh[7])

            runtime._strategy_plan = drifted
            valid, reason = runtime._safe(body_, candidates[0], channels[0], topic, 10 ** 6,
                                          runtime._strategy_reason, True)
            assert reason is None and valid
            assert any(row['stage'] == 'topic_drift' for row in runtime.export()['stages'])
            # One evidence row per request, not one per revalidation.
            runtime._safe(body_, candidates[0], channels[0], topic, 10 ** 6,
                          runtime._strategy_reason, True)
            assert sum(row['stage'] == 'topic_drift' for row in runtime.export()['stages']) == 1
            # A payload the fresh menu no longer offers is still vetoed.
            runtime._strategy_plan = removed
            runtime._topic_drift.discard(body_.request_id)
            valid, reason = runtime._safe(body_, candidates[0], channels[0], topic, 10 ** 6,
                                          runtime._strategy_reason, True)
            assert valid is None and reason == 'candidate_changed'
        finally:
            await close(runtime, bridge, worker, service)
    asyncio.run(scenario())


@pytest.mark.parametrize('kind', ['trust', 'low_rest', 'menu', 'death', 'expiry'])
def test_pause_after_adapter_cannot_bypass_safe_menu_at_service_execution(kind):
    async def scenario():
        service, bridge, runtime, worker, world, actor, target, control = await setup()
        original = bridge.schedule
        def pause_race(agent_id, adapter, *, ttl_ticks, decision_guard=None):
            async def wrapper(raw):
                payload = await adapter(raw)
                if payload is not None:
                    await control('pause')
                return payload
            return original(agent_id, wrapper, ttl_ticks=ttl_ticks, decision_guard=decision_guard)
        bridge.schedule = pause_race
        try:
            pending = asyncio.create_task(runtime.step(request(service, actor)))
            await until(lambda: bool(service._deferred))
            assert not runtime._last_submission  # no attempt commit until actual guarded execution
            mutate(kind, service, world, actor, target)
            await control('resume')
            response = await asyncio.wait_for(pending, 2)
            assert response['result']['type'] == 'decision_queued'
            assert response['payload'] is None and response['reasons']
            assert runtime.facades['default'].calls == bridge._issued == 1
            assert not runtime._last_submission
            assert runtime.export()['records'][0]['accepted_at_sim_time'] is None
            events = service.events(world.run_id, limit=600)['events']
            assert not any(row.get('kind') == 'decision_applied' for row in events)
            assert any(row.get('kind') == 'decision_rejected' and row.get('reason') == 'decision_guard_rejected'
                       for row in events)
            assert runtime.export()['stages'][-1]['stage'] == 'decision_rejected'
        finally:
            await close(runtime, bridge, worker, service)
    asyncio.run(scenario())


class NullProvider:
    def __init__(self):
        self.calls = 0
    async def generate(self, request):
        self.calls += 1
        body = json.loads(request.prompt.user_text)
        return ProviderResult(json.dumps({key: body[key] for key in (
            'run_id', 'request_id', 'agent_id', 'topic_id')} | {'candidate_index': None}))


def test_same_meeting_sdk_dedup_is_stable_across_menu_change_and_profiles(source_data, governance_data):
    async def scenario():
        source_data['self'].update(personality='punisher', alliance_id='alliance-1')
        source_data['agents'][0]['alliance_id'] = 'alliance-1'
        governance_data['alliance']['proposal'] = None
        governance_data['evidence'] = [dict(event_id='ev', offender_id='b', alliance_id='alliance-1', kind='quota')]
        source_data['governance'] = governance_data
        state = dict(run_id='run-1', tick_id=200, sim_time=10., end_tick=12000, status='RUNNING',
                     scenario='full', quota_mode='negotiated', reference_groups=False)
        service = SimpleNamespace(snapshot=state, observation=lambda run, agent: source_data)
        provider = NullProvider()
        profile = LLMProfile(enabled=True, provider='offline', model='fake')
        runtime = ModelRuntime(service, None, profiles={'default': profile, 'second': profile.model_copy(
            update={'driver': 'anthropic'})}, facade_factory=lambda p, budget: LLMFacade(p, budget, provider))
        try:
            first_body = request(service, 'a', request_id='first', mode='suggest')
            first = await runtime.step(first_body)
            assert first['source'] == 'llm' and first['payload'] is None
            assert len(first['candidates']) == 1 and first['candidates'][0]['kind'] == 'expel'
            source_data.update(sim_time=50., tick_id=1000)
            state.update(sim_time=50., tick_id=1000)
            second = await runtime.step(request(service, 'a', request_id='second', mode='suggest', profile='second'))
            assert len(second['candidates']) > 1 and second['topic_id'] != first['topic_id']
            assert second['source'] == 'llm_fallback' and 'topic_duplicate' in second['reasons']
            assert provider.calls == runtime.budget.attempts_for('run-1') == 1
            assert len(runtime.export()['records']) == 1
            # A genuinely new meeting can call again; not a perpetual agent ban.
            governance_data['alliance']['next_meeting_at'] = 120.
            source_data.update(sim_time=80., tick_id=1600)
            state.update(sim_time=80., tick_id=1600)
            third = await runtime.step(request(service, 'a', request_id='third', mode='suggest'))
            assert third['source'] == 'llm' and third['payload'] is None
            assert provider.calls == runtime.budget.attempts_for('run-1') == 2
        finally:
            await runtime.close()
    asyncio.run(scenario())
