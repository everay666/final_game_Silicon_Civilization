"""Week2 bridge tests: local-only feedback projection and exact physical wire.

No backend engine, global snapshot, online service, or Week1 implementation is used.
"""
from copy import deepcopy

import pytest

from silicon_agent.contracts.week2 import OwnFeedback
from silicon_agent.integration.week2 import Week2Adapter
from silicon_agent.policies.survival import SurvivalPolicy


@pytest.fixture
def raw_view(source_data):
    def make(*, tick=200, **own):
        raw = deepcopy(source_data)
        raw.update(tick_id=tick, sim_time=tick / 20.)
        raw['self'].update(food=0., water=20., stamina=80.)
        raw['self'].update(own)
        raw['agents'] = [peer for peer in raw['agents'] if peer['id'] != raw['self']['id']]
        raw['resources'] = [dict(id='food', kind='plant', position=[1., 0.],
                                 amount=10., capacity=100., regen_rate=.2)]
        return raw
    return make


def event(kind='action_started', *, tick=200, event_id='event-1', **fields):
    raw = dict(run_id='run-1', agent_id='a', tick_id=tick, event_id=event_id,
               kind=kind, action='HARVEST', target_id='food')
    raw.update(fields)
    return raw


class CapturePolicy:
    """Record only the public policy inputs; do not emulate policy internals."""
    def __init__(self):
        self.reset_calls = 0
        self.observations = []
        self.feedback_events = []

    def reset(self):
        self.reset_calls += 1
        self.observations.clear()
        self.feedback_events.clear()

    def decide(self, observation):
        self.observations.append(observation)
        return None

    def feedback(self, feedback):
        self.feedback_events.append(feedback)


def capture(raw_view):
    policy = CapturePolicy()
    adapter = Week2Adapter(policy)
    assert adapter.headless_policy(raw_view()) == ()
    return adapter, policy


def test_physical_wire_has_no_reason_context_or_global_fields(raw_view):
    adapter = Week2Adapter()
    raw = raw_view()
    before = deepcopy(raw)
    assert adapter.headless_policy(raw) == (
        ('physical', dict(type='HARVEST', target_id='food', amount=3., violate_quota=False)),)
    assert raw == before
    diagnostic = adapter.diagnostics()
    assert diagnostic['decisions'] == {'HARVEST': 1}
    assert diagnostic['agents'] == {'a': 1}
    assert diagnostic['reasons'] == {'replenish_food': 1}
    assert diagnostic['trace'][0]['reason'] == 'replenish_food'
    assert diagnostic['trace'][0]['tick_id'] == 200


def test_same_tick_emits_once_even_after_matching_feedback(raw_view):
    adapter = Week2Adapter()
    raw = raw_view()
    assert len(adapter.headless_policy(raw)) == 1
    assert adapter.headless_policy(raw) == ()
    adapter.on_step(201, [event()])
    assert adapter.headless_policy(raw) == ()
    assert adapter.diagnostics()['decisions'] == {'HARVEST': 1}
    assert adapter.headless_policy(raw_view(tick=210, action='HARVEST')) == ()


def test_callback_tick_one_after_event_does_not_break_move_ownership(raw_view):
    adapter = Week2Adapter()
    raw = raw_view()
    raw['resources'][0]['position'] = [4., 0.]
    assert adapter.headless_policy(raw) == (('physical', {'type': 'MOVE', 'target': [4., 0.]}),)
    adapter.on_step(201, [event(action='MOVE', target_id=None)])
    moving = deepcopy(raw)
    moving.update(tick_id=239, sim_time=11.95)
    moving['self']['action'] = 'MOVE'
    assert adapter.headless_policy(moving) == ()
    moving.update(tick_id=240, sim_time=12.)
    assert adapter.headless_policy(moving) == (('physical', {'type': 'CANCEL'}),)
    assert adapter.headless_policy(moving) == ()


def test_callback_tick_one_after_rejection_uses_event_time_for_retry(raw_view):
    adapter = Week2Adapter()
    adapter.headless_policy(raw_view())
    adapter.on_step(201, [event('decision_rejected', channel='physical', reason='busy_or_cooldown')])
    assert adapter.headless_policy(raw_view(tick=209)) == ()
    assert adapter.headless_policy(raw_view(tick=210))[0][1]['type'] == 'HARVEST'


@pytest.mark.parametrize('overrides', [
    {'agent_id': 'unregistered-agent'}, {'run_id': 'other-run'},
    {'kind': 'resource_regenerated'}, {'kind': 'governance_action_started'},
    {'kind': 'agent_died'}, {'kind': 'resource_transferred'},
    {'kind': 'message_sent'}, {'kind': 'new_unknown_event'},
])
def test_nonown_nonrun_and_nonwhitelist_events_are_discarded_before_validation(raw_view, overrides):
    adapter, policy = capture(raw_view)
    raw = event(**overrides)
    # Rejected events may be globally shaped or malformed; they must not reach the policy.
    raw.update(tick_id='private-invalid-tick', event_id=None, global_snapshot={'agents': 'secret'})
    adapter.on_step(201, [raw])
    assert policy.feedback_events == []
    assert adapter.diagnostics()['events'] == {}


def test_events_before_any_local_observation_cannot_seed_policy_state():
    policy = CapturePolicy()
    adapter = Week2Adapter(policy)
    adapter.on_step(1, [event(tick=0)])
    assert policy.feedback_events == []
    assert adapter.diagnostics()['events'] == {}


@pytest.mark.parametrize('channel', [None, 'governance', 'message', 'PHYSICAL', 'other'])
def test_only_physical_decision_rejections_reach_week2_policy(raw_view, channel):
    adapter, policy = capture(raw_view)
    raw = event('decision_rejected', channel=channel, reason='private_governance_error')
    adapter.on_step(201, [raw])
    assert policy.feedback_events == []
    assert adapter.diagnostics()['rejections'] == {}


@pytest.mark.parametrize('kind', ['action_started', 'action_completed', 'action_failed',
                                  'decision_rejected', 'resource_harvested'])
def test_whitelist_event_projection_drops_all_global_and_kind_inappropriate_fields(raw_view, kind):
    adapter, policy = capture(raw_view)
    raw = event(kind, channel='physical', reason='busy_or_cooldown', amount=1.25,
                resource='food', messages=[{'text': 'secret'}],
                remote_state={'inventory': 20.}, position=[19., 19.],
                source_id='remote-source', source={'contributions': ['hidden']},
                contribution_ids=['secret'], global_totals={'food': 999.},
                snapshot={'agents': 'secret'}, unexpected_extension='secret')
    before = deepcopy(raw)
    adapter.on_step(201, [raw])
    assert raw == before
    assert len(policy.feedback_events) == 1
    result = policy.feedback_events[0]
    assert isinstance(result, OwnFeedback)
    assert result.model_dump() == dict(
        run_id='run-1', agent_id='a', tick_id=200, event_id='event-1', kind=kind,
        action=None if kind == 'decision_rejected' else 'HARVEST',
        target_id=None if kind == 'decision_rejected' else 'food',
        reason='busy_or_cooldown' if kind in ('decision_rejected', 'action_failed') else None,
        amount=1.25 if kind == 'resource_harvested' else None,
    )
    assert adapter.diagnostics()['events'] == {kind: 1}


def test_each_registered_agent_only_receives_its_own_feedback_identity(raw_view):
    adapter, policy = capture(raw_view)
    adapter.headless_policy(raw_view(id='b'))
    adapter.on_step(201, [event(event_id='a-event'), event(agent_id='b', event_id='b-event'),
                          event(agent_id='c', event_id='c-event')])
    assert [(item.agent_id, item.event_id) for item in policy.feedback_events] == [('a', 'a-event'), ('b', 'b-event')]


def test_harvest_diagnostics_use_actual_resource_event_not_started_or_completed_amount(raw_view):
    adapter, policy = capture(raw_view)
    adapter.on_step(201, [event('action_started', event_id='start', amount=3., resource='food'),
                          event('action_completed', event_id='done', amount=3., resource='food')])
    assert adapter.diagnostics()['harvested'] == {}
    adapter.on_step(202, [event('resource_harvested', tick=202, event_id='food', amount=1.25, resource='food'),
                          event('resource_harvested', tick=202, event_id='water', action='FETCH_WATER',
                                amount=.75, resource='water')])
    assert adapter.diagnostics()['harvested'] == {'food': 1.25, 'water': .75}
    assert [item.amount for item in policy.feedback_events] == [None, None, 1.25, .75]


@pytest.mark.parametrize('resource', ['wood', '', None])
def test_unknown_harvested_resource_is_an_explicit_error(raw_view, resource):
    adapter, _ = capture(raw_view)
    with pytest.raises(ValueError, match='unexpected harvested resource'):
        adapter.on_step(201, [event('resource_harvested', amount=1., resource=resource)])


@pytest.mark.parametrize('kind', ['decision_rejected', 'action_failed'])
def test_unknown_own_failure_propagates_instead_of_being_hidden_by_adapter(raw_view, kind):
    adapter = Week2Adapter()
    adapter.headless_policy(raw_view())
    if kind == 'action_failed':
        adapter.on_step(201, [event()])
    with pytest.raises(RuntimeError, match='unexpected backend failure.*unknown_engine_fault'):
        adapter.on_step(202, [event(kind, tick=200, event_id='failure', channel='physical',
                                   reason='unknown_engine_fault')])


@pytest.mark.parametrize('callback_tick', [201, 200, True, 201.0])
def test_callback_tick_must_be_strict_integer_and_increasing(callback_tick):
    adapter = Week2Adapter()
    adapter.on_step(201, [])
    with pytest.raises(ValueError, match='callback regressed'):
        adapter.on_step(callback_tick, [])


def test_adapter_requires_reset_on_new_run(raw_view):
    adapter = Week2Adapter()
    adapter.headless_policy(raw_view())
    raw = raw_view(tick=210)
    raw['run_id'] = 'different-run'
    with pytest.raises(ValueError, match='call reset'):
        adapter.headless_policy(raw)
    adapter.reset()
    assert adapter.headless_policy(raw)[0][1]['type'] == 'HARVEST'


def test_reset_clears_same_headless_run_id_pending_tick_counters_and_event_identity(raw_view):
    adapter = Week2Adapter(SurvivalPolicy())
    first_raw = raw_view(tick=400)
    assert adapter.headless_policy(first_raw)[0][1]['type'] == 'HARVEST'
    adapter.on_step(401, [event('decision_rejected', tick=400, channel='physical', reason='no_path')])
    assert adapter.diagnostics()['rejections'] == {'no_path': 1}
    adapter.reset()
    assert adapter.diagnostics() == dict(decisions={}, agents={}, reasons={}, events={},
                                         rejections={}, failures={}, harvested={}, trace=[])
    fresh = raw_view(tick=0)
    assert adapter.headless_policy(fresh) == Week2Adapter().headless_policy(fresh)
    # Reused event ID in a new headless session must not be mistaken for an old duplicate.
    adapter.on_step(1, [event('decision_rejected', tick=0, channel='physical', reason='busy_or_cooldown')])
    assert adapter.diagnostics()['rejections'] == {'busy_or_cooldown': 1}
    assert adapter.headless_policy(raw_view(tick=10))[0][1]['type'] == 'HARVEST'


def test_adapter_reset_forgets_old_agent_registration(raw_view):
    adapter, policy = capture(raw_view)
    adapter.on_step(201, [event()])
    assert len(policy.feedback_events) == 1
    adapter.reset()
    assert policy.reset_calls == 2
    adapter.headless_policy(raw_view(tick=0, id='b'))
    adapter.on_step(1, [event(tick=0, event_id='a-old-session'),
                        event(tick=0, agent_id='b', event_id='b-new-session')])
    assert [item.agent_id for item in policy.feedback_events] == ['b']
