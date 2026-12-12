"""Late or unrelated same-agent events must not mutate a newer command's state."""
from copy import deepcopy
import pytest
from silicon_agent.contracts.week2 import OwnFeedback
from silicon_agent.observation.builder import parse_observation
from silicon_agent.policies.survival import SurvivalPolicy


def observation(source_data, tick, action='IDLE', distance=4.):
    raw = deepcopy(source_data)
    raw.update(tick_id=tick, sim_time=tick / 20.)
    raw['self'].update(food=0., water=20., action=action)
    raw['resources'] = [dict(id='goal', kind='plant', position=[distance, 0.],
                            amount=10., capacity=20., regen_rate=.1)]
    return parse_observation(raw)


def event(tick, identifier, kind='action_started', action='MOVE', **kwargs):
    return OwnFeedback(run_id='run-1', agent_id='a', tick_id=tick,
                       event_id=identifier, kind=kind, action=action, **kwargs)


@pytest.mark.parametrize('kind', ['action_started', 'action_completed', 'action_failed'])
def test_stale_same_kind_event_cannot_clear_current_move_ownership(source_data, kind):
    policy = SurvivalPolicy()
    assert policy.decide(observation(source_data, 200)).payload.type == 'MOVE'
    policy.feedback(event(200, 'first-start'))
    policy.feedback(event(201, 'first-done', 'action_completed'))
    assert policy.decide(observation(source_data, 210)).payload.type == 'MOVE'
    policy.feedback(event(210, 'second-start'))
    kwargs = {'reason': 'blocked_target'} if kind == 'action_failed' else {}
    policy.feedback(event(200, 'delayed-distinct-id', kind, **kwargs))
    assert policy.decide(observation(source_data, 250, 'MOVE')).payload.type == 'CANCEL'


@pytest.mark.parametrize('kind', ['action_completed', 'action_failed'])
def test_same_kind_other_target_failure_cannot_avoid_our_target(source_data, kind):
    policy = SurvivalPolicy()
    assert policy.decide(observation(source_data, 200, distance=1.)).payload.type == 'HARVEST'
    policy.feedback(event(200, 'own-start', action='HARVEST', target_id='goal'))
    kwargs = {'reason': 'blocked_target'} if kind == 'action_failed' else {}
    policy.feedback(event(201, 'not-ours', kind, action='HARVEST', target_id='other', **kwargs))
    intent = policy.decide(observation(source_data, 210, distance=1.))
    assert intent.payload.type == 'HARVEST'
    assert intent.payload.target_id == 'goal'


def test_newer_foreign_start_still_revokes_move_ownership(source_data):
    policy = SurvivalPolicy()
    policy.decide(observation(source_data, 200))
    policy.feedback(event(200, 'own-start'))
    policy.feedback(event(201, 'foreign-start'))
    assert policy.decide(observation(source_data, 250, 'MOVE')) is None
