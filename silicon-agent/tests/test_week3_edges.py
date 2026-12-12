"""Additional W3 ownership, observed continuity, and attempt-only edge tests."""
from copy import deepcopy
from math import dist

import pytest

from silicon_agent.contracts.observation import AgentObservation
from silicon_agent.contracts.week2 import MovePayload, OwnFeedback
from silicon_agent.social.sharing import SharingPolicy
from silicon_agent.social.threat import ThreatPolicy


@pytest.fixture
def local(source_data):
    def make(tick=200, *, run='run-1', predator=True, **own):
        raw = deepcopy(source_data)
        raw.update(run_id=run, tick_id=tick, sim_time=tick/20.)
        raw['self'].update(position=[12., 12.], memory=[], food=10., water=10., trust={})
        raw['self'].update(own)
        raw['agents'] = [dict(id='b', position=[13., 12.], health_band='healthy', alliance_id=None)]
        raw['animals'] = ([dict(id='p', kind='predator', position=[13., 12.],
                                health_band='healthy')] if predator else [])
        raw['messages'] = [dict(event_id='request', sender_id='b', scope='local',
                                text='SC3_HELP:food', sim_time=tick/20.)]
        return AgentObservation.model_validate(raw)
    return make


def event(intent, kind, *, id='event', tick=None, action=None, **extra):
    return OwnFeedback(run_id=intent.run_id, agent_id=intent.agent_id,
                       tick_id=intent.tick_id if tick is None else tick,
                       event_id=id, kind=kind, action=action or intent.payload.type,
                       target_id=getattr(intent.payload, 'target_id', None), **extra)


def test_failed_waypoint_avoided_without_consuming_peek(local):
    policy = ThreatPolicy()
    obs = local()
    move = policy.peek(obs)
    assert move.payload.target == (10., 12.)
    assert policy.peek(obs) == move
    policy.mark_attempt(move, 10.)
    policy.feedback(event(move, 'decision_rejected', reason='no_path'))
    replacement = policy.peek(local(210))
    assert isinstance(replacement.payload, MovePayload)
    assert replacement.payload.target != move.payload.target
    # Five-second avoidance uses only the actual failed point, never global obstacles.
    assert dist(replacement.payload.target, obs.self_state.position) <= 2.+1e-9


def test_gap_cannot_manufacture_two_second_stuck_claim(local):
    policy = ThreatPolicy()
    move = policy.peek(local())
    policy.mark_attempt(move, 10.)
    policy.feedback(event(move, 'action_started'))
    moving = local(240, action='MOVE')
    assert policy.owns_move(moving)
    assert policy.peek(moving) is None  # No continuous position samples for this gap.


def test_foreign_new_start_revokes_existing_ownership(local):
    policy = ThreatPolicy()
    move = policy.peek(local())
    policy.mark_attempt(move, 10.)
    policy.feedback(event(move, 'action_started'))
    assert policy.owns_move(local(210, action='MOVE'))
    policy.feedback(event(move, 'action_started', id='foreign', tick=211))
    assert not policy.owns_move(local(220, action='MOVE'))
    assert policy.peek(local(220, action='MOVE')) is None


def test_stale_foreign_start_cannot_revoke_newer_ownership(local):
    policy = ThreatPolicy()
    move = policy.peek(local())
    policy.mark_attempt(move, 10.)
    policy.feedback(event(move, 'action_started'))
    policy.feedback(event(move, 'action_started', id='stale', tick=199))
    assert policy.owns_move(local(210, action='MOVE'))


@pytest.mark.parametrize('which', ['threat', 'sharing'])
def test_wrong_time_or_run_cannot_mark_attempt(local, which):
    policy = ThreatPolicy() if which == 'threat' else SharingPolicy()
    intent = policy.peek(local()) if which == 'threat' else policy.peek_give(local())
    with pytest.raises(ValueError, match='current authorized'):
        policy.mark_attempt(intent, 10.1)
    wrong = intent.model_copy(update={'run_id': 'foreign'})
    with pytest.raises(ValueError, match='current authorized'):
        policy.mark_attempt(wrong, 10.)


def test_sharing_different_agent_same_run_has_independent_cooldown(local):
    policy = SharingPolicy()
    first = local(food=0.)
    request = policy.peek_help(first)
    policy.mark_attempt(request, 10.)
    other = local(id='c', food=0.)
    assert policy.peek_help(other) is not None
    assert policy.peek_help(first) is None


def test_sharing_late_wrong_target_completion_does_not_release_pending(local):
    policy = SharingPolicy()
    give = policy.peek_give(local())
    policy.mark_attempt(give, 10.)
    wrong = event(give, 'action_completed', id='foreign', tick=210).model_copy(
        update={'target_id': 'other'})
    policy.feedback(wrong)
    assert policy.peek_give(local(300)) is None


def test_sharing_success_feedback_does_not_count_new_attempt_or_erase_dedup(local):
    policy = SharingPolicy()
    give = policy.peek_give(local())
    policy.mark_attempt(give, 10.)
    policy.feedback(event(give, 'action_started', id='started'))
    policy.feedback(event(give, 'action_completed', tick=210, id='done'))
    assert policy.peek_give(local(300)) is None  # Same event ID, even at new message time.
    policy.reset()
    assert policy.peek_give(local()) is not None


def test_escape_scoring_includes_visible_threat_outside_trigger_radius(local):
    obs = local()
    data = obs.model_dump(by_alias=True)
    data['animals'][0]['position'] = [13.5, 12.]
    data['animals'] += (dict(id='second', kind='predator', position=[8.5, 12.],
                              health_band='healthy'),)
    obs = AgentObservation.model_validate(data)
    move = ThreatPolicy().peek(obs)
    before = min(dist(obs.self_state.position, a.position) for a in obs.animals)
    after = min(dist(move.payload.target, a.position) for a in obs.animals)
    assert after > before + 1e-9
    assert move.payload.target != (10., 12.)  # Blindly away from only the 1.5m threat.


def test_unknown_threat_error_is_not_swallowed_as_normal_failure(local):
    policy = ThreatPolicy()
    move = policy.peek(local())
    policy.mark_attempt(move, 10.)
    policy.feedback(event(move, 'action_started'))
    with pytest.raises(RuntimeError, match='unexpected backend'):
        policy.feedback(event(move, 'action_failed', id='error', tick=210, reason='unknown_bug'))
