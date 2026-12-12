"""User-approved minimal Bridge/Service execution guard; entirely offline."""
import asyncio
import json
from uuid import uuid4

import pytest

from test_model_runtime import setup, close
from backend.app.service import Command, ControlError


def command(service, agent, target, guard=None):
    state = service.snapshot
    return Command(state['run_id'], uuid4().hex, state['control_version'], 'decision',
        payload={'agent_id': agent, 'channel': 'governance',
                 'payload': {'action': 'apply', 'target_id': target}, 'expires_tick': 200},
        decision_guard=guard)


@pytest.mark.parametrize('kind', ['default', 'true', 'false', 'exception', 'async', 'truthy'])
def test_immediate_guard_is_sync_strict_fail_closed_and_idempotent(kind):
    async def scenario():
        service, bridge, runtime, worker, world, actor, target, control = await setup()
        calls = []
        async def asynchronous():
            return True
        def guard():
            calls.append(True)
            if kind == 'exception':
                raise ValueError('TOP_SECRET_GUARD')
            if kind == 'async':
                return asynchronous()
            if kind == 'truthy':
                return 1
            return kind == 'true'
        try:
            item = command(service, actor, target, None if kind == 'default' else guard)
            if kind in ('default', 'true'):
                result = await service.submit(item)
                assert result['decision_result']['application_id']
                assert await service.submit(item) == result
            else:
                with pytest.raises(ControlError) as rejected:
                    await service.submit(item)
                assert rejected.value.code == 'decision_guard_rejected'
            events = service.events(world.run_id, limit=600)['events']
            assert sum(event.get('kind') == 'decision_applied' for event in events) == int(kind in ('default', 'true'))
            assert len(calls) == int(kind != 'default')
            assert 'TOP_SECRET_GUARD' not in json.dumps(events)
        finally:
            await close(runtime, bridge, worker, service)
    asyncio.run(scenario())


@pytest.mark.parametrize('allow', [False, True])
def test_pause_inbox_checks_guard_only_at_actual_resume_execution(allow):
    async def scenario():
        service, bridge, runtime, worker, world, actor, target, control = await setup()
        calls = []
        permission = [True]
        def guard():
            calls.append(service.snapshot['status'])
            return permission[0]
        try:
            await control('pause')
            item = command(service, actor, target, guard)
            assert (await service.submit(item))['type'] == 'decision_queued'
            assert calls == []
            permission[0] = allow
            await control('resume')
            events = service.events(world.run_id, limit=600)['events']
            outcome = [event for event in events if event.get('command_id') == item.command_id and
                       event.get('kind') in ('decision_applied', 'decision_rejected')]
            assert len(outcome) == 1
            assert outcome[0]['kind'] == ('decision_applied' if allow else 'decision_rejected')
            if not allow:
                assert outcome[0]['reason'] == 'decision_guard_rejected'
            assert calls == ['RUNNING']
        finally:
            await close(runtime, bridge, worker, service)
    asyncio.run(scenario())


def test_finish_discards_paused_guard_without_invoking_it():
    async def scenario():
        service, bridge, runtime, worker, world, actor, target, control = await setup()
        calls = []
        try:
            await control('pause')
            item = command(service, actor, target, lambda: calls.append(True) or True)
            await service.submit(item)
            await control('finish')
            assert not calls
            assert any(event.get('command_id') == item.command_id and event.get('kind') == 'decision_discarded'
                       for event in service.events(world.run_id, limit=600)['events'])
        finally:
            await close(runtime, bridge, worker, service)
    asyncio.run(scenario())


def test_original_bridge_carries_guard_without_new_bridge_or_http_field():
    async def scenario():
        service, bridge, runtime, worker, world, actor, target, control = await setup()
        calls = []
        async def adapter(observation):
            return {'action': 'apply', 'target_id': target}
        def guard():
            calls.append(True)
            return False
        try:
            result = await bridge.schedule(actor, adapter, decision_guard=guard)
            assert result['type'] == 'decision_rejected'
            assert result['reason'] == 'decision_guard_rejected'
            assert calls == [True]
            assert not any(event.get('kind') == 'decision_applied'
                           for event in service.events(world.run_id, limit=600)['events'])
        finally:
            await close(runtime, bridge, worker, service)
    asyncio.run(scenario())
