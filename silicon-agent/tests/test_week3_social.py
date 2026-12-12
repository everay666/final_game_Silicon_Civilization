"""W3 T/S boundaries using authorized local DTOs, no network or global inputs."""
from copy import deepcopy
from math import dist, sqrt

import pytest
from pydantic import ValidationError

from silicon_agent.contracts.observation import AgentObservation
from silicon_agent.contracts.week2 import CancelPayload, MovePayload, OwnFeedback, RestPayload
from silicon_agent.contracts.week3 import DefendPayload, GivePayload, HelpPayload, Week3Intent
from silicon_agent.social.sharing import SharingPolicy
from silicon_agent.social.threat import ThreatPolicy
from silicon_agent.social.trust import TrustPolicy


@pytest.fixture
def view(source_data):
    def make(*, tick=200, time=None, predator=None, requests=(), agents=None,
             run='run-1', governance=None, **own):
        raw = deepcopy(source_data)
        raw.update(run_id=run, tick_id=tick, sim_time=tick / 20. if time is None else time)
        raw['self'].update(position=[12., 12.], food=10., water=10., memory=[], trust={})
        raw['self'].update(own)
        raw['animals'] = [] if predator is None else [dict(
            id='predator', kind='predator', position=predator, health_band='healthy')]
        raw['agents'] = agents if agents is not None else [dict(
            id='b', position=[13., 12.], health_band='healthy', alliance_id=None)]
        raw['messages'] = [dict(event_id=e, sender_id=sender, scope=scope,
                                text=text, sim_time=t) for e, sender, scope, text, t in requests]
        if governance is not None:
            raw['governance'] = governance
        return AgentObservation.model_validate(raw)
    return make


def feedback(intent, *, kind='action_started', tick=None, event_id='start', **kwargs):
    return OwnFeedback(run_id=intent.run_id, agent_id=intent.agent_id,
                       tick_id=intent.tick_id if tick is None else tick, event_id=event_id,
                       kind=kind, action=getattr(intent.payload, 'type', None),
                       target_id=getattr(intent.payload, 'target_id', None), **kwargs)


def help_request(*, event='help', sender='b', text='SC3_HELP:food', time=10., scope='local'):
    return (event, sender, scope, text, time)


def dense_predators(view, **kwargs):
    obs = view(**kwargs)
    directions = ((1., 0.), (sqrt(.5), sqrt(.5)), (0., 1.), (-sqrt(.5), sqrt(.5)),
                  (-1., 0.), (-sqrt(.5), -sqrt(.5)), (0., -1.), (sqrt(.5), -sqrt(.5)))
    data = obs.model_dump(by_alias=True)
    data['animals'] = [dict(id=f'p{i}', kind='predator', position=[12.+x, 12.+y],
                            health_band='healthy') for i, (x, y) in enumerate(directions)]
    return AgentObservation.model_validate(data)


@pytest.mark.parametrize('distance,expected', [(3., True), (3.001, False), (4., False)])
def test_trigger_range_and_nonconsuming_peek(view, distance, expected):
    p = ThreatPolicy()
    obs = view(predator=[12.+distance, 12.])
    p.observe(obs)
    first = p.peek(obs)
    assert p.is_active(obs) is expected
    assert (first is not None) is expected
    assert p.peek(obs) == first
    assert not p.owns_move(obs)
    if first:
        assert isinstance(first.payload, MovePayload)
        assert dist(obs.self_state.position, first.payload.target) <= 2. + 1e-9
        assert first.payload.target == (10., 12.)


def test_hold_four_metres_then_three_continuous_seconds(view):
    p = ThreatPolicy()
    assert p.is_active(view(predator=[15., 12.]))
    assert p.is_active(view(tick=210, predator=[16., 12.]))
    for tick in range(220, 280, 10):
        assert p.is_active(view(tick=tick, predator=[16.001, 12.]))
    assert not p.is_active(view(tick=280, predator=[16.001, 12.]))


@pytest.mark.parametrize('new_tick,new_time', [(280, 14.), (245, 12.), (240, 12.1)])
def test_observation_gap_resets_clear_timer(view, new_tick, new_time):
    p = ThreatPolicy()
    p.observe(view(predator=[13., 12.]))
    for tick in (210, 220, 230):
        assert p.is_active(view(tick=tick))
    # Tick gap >10 OR simulation gap >0.5 cannot establish continuous clear history.
    assert p.is_active(view(tick=new_tick, time=new_time))
    for i in range(1, 6):
        assert p.is_active(view(tick=new_tick + i*10, time=new_time+i*.5))
    assert not p.is_active(view(tick=new_tick+60, time=new_time+3.))


@pytest.mark.parametrize('memory,trigger', [
    ([dict(kind='damage', target_id='a', source_id='b', sim_time=5., amount=1.)], True),
    ([dict(kind='damage_contribution', target_id='a', source_id='b', sim_time=9., amount=1.)], True),
    ([dict(kind='damage', target_id='a', source_id='b', sim_time=4.999, amount=1.)], False),
    ([dict(kind='damage', target_id='a', source_id='b', sim_time=11., amount=1.)], False),
    ([dict(kind='damage', target_id='other', source_id='b', sim_time=9., amount=1.)], False),
    ([dict(kind='damage', target_id='a', source_id='b', sim_time=9., amount=0.)], False),
    ([dict(kind='damage', target_id='a', source_id='b', sim_time=9., amount=True)], False),
    ([dict(kind='damage', target_id='a', source_id='b', sim_time=9.)], False),
    ([dict(kind='rumor', target_id='a', source_id='b', sim_time=9., amount=1.)], False),
    ([dict(kind='resource_transferred', target_id='a', source_id='b', sim_time=9., amount=1.)], False),
])
def test_only_recent_actual_own_damage_triggers_resident(view, memory, trigger):
    obs = view(memory=memory, trust={'b': -100.}, requests=[help_request(text='attack a')])
    assert ThreatPolicy().is_active(obs) is trigger


@pytest.mark.parametrize('position', [[15.001, 12.], [18., 12.]])
def test_damage_source_must_be_currently_visible_and_near(view, position):
    memory = [dict(kind='damage', target_id='a', source_id='b', sim_time=10., amount=20.)]
    agents = [dict(id='b', position=position, health_band='hurt', alliance_id=None)]
    assert not ThreatPolicy().is_active(view(memory=memory, agents=agents))
    assert not ThreatPolicy().is_active(view(memory=memory, agents=[]))


@pytest.mark.parametrize('action', ['HARVEST', 'FETCH_WATER', 'GIVE', 'PICKUP', 'ATTACK',
                                    'ROB', 'HUNT', 'GOVERNANCE', 'MOVE', 'DEFEND'])
def test_foreign_and_finite_actions_never_cancelled(view, action):
    assert ThreatPolicy().peek(view(predator=[13., 12.], action=action)) is None


@pytest.mark.parametrize('action', ['IDLE', 'REST'])
def test_threat_may_override_rest_including_low_stamina(view, action):
    intent = ThreatPolicy().peek(view(predator=[13., 12.], action=action, stamina=1.))
    assert isinstance(intent.payload, MovePayload)


def test_cancel_parent_owned_move_is_one_attempt_then_escape(view):
    p = ThreatPolicy()
    obs = view(predator=[13., 12.], action='MOVE')
    intent = p.peek(obs, own_move=True)
    assert isinstance(intent.payload, CancelPayload)
    assert p.peek(obs, own_move=True) == intent
    p.mark_attempt(intent, obs.sim_time)
    assert p.peek(obs, own_move=True) is None
    p.feedback(OwnFeedback(run_id=obs.run_id, agent_id='a', tick_id=200,
                           event_id='cancel', kind='action_failed', action='MOVE', reason='cancelled'))
    assert isinstance(p.peek(view(tick=210, predator=[13., 12.])).payload, MovePayload)


def test_precise_start_required_for_ownership_and_stuck_fallback(view):
    p = ThreatPolicy()
    obs = view(predator=[13., 12.])
    intent = p.peek(obs)
    p.mark_attempt(intent, obs.sim_time)
    p.feedback(feedback(intent))
    for tick in (210, 220, 230):
        moving = view(tick=tick, predator=[13., 12.], action='MOVE')
        assert p.owns_move(moving)
        assert p.peek(moving) is None
    moving = view(tick=240, predator=[13., 12.], action='MOVE')
    cancel = p.peek(moving)
    assert cancel.reason == 'threat_move_stuck'
    p.mark_attempt(cancel, moving.sim_time)
    p.feedback(OwnFeedback(run_id='run-1', agent_id='a', tick_id=240,
                           event_id='cancel', kind='action_failed', action='MOVE', reason='cancelled'))
    defense_obs = view(tick=250, predator=[13., 12.])
    defense = p.peek(defense_obs)
    assert isinstance(defense.payload, DefendPayload)
    p.mark_attempt(defense, defense_obs.sim_time)
    p.feedback(feedback(defense, event_id='defense'))
    assert p.peek(view(tick=260, predator=[13., 12.], action='DEFEND')) is None
    assert isinstance(p.peek(view(tick=270, predator=[13., 12.], action='DEFEND')).payload,
                      MovePayload)


def test_real_progress_including_detour_resets_stuck_timer(view):
    p = ThreatPolicy()
    obs = view(predator=[13., 12.])
    move = p.peek(obs)
    p.mark_attempt(move, 10.)
    p.feedback(feedback(move))
    for i in range(1, 8):
        assert p.peek(view(tick=200+i*10, action='MOVE', position=[12., 12.+i*.01],
                           predator=[13., 12.])) is None


@pytest.mark.parametrize('stamina,payload', [(0.1, DefendPayload), (0.099, RestPayload)])
def test_no_improving_candidate_defend_backend_minimum_or_rest(view, stamina, payload):
    p = ThreatPolicy()
    intent = p.peek(dense_predators(view, stamina=stamina))
    assert isinstance(intent.payload, payload)


def test_threat_defend_clears_to_rest_and_stale_feedback_does_not_reclaim_move(view):
    p = ThreatPolicy()
    obs = dense_predators(view)
    defense = p.peek(obs)
    p.mark_attempt(defense, 10.)
    p.feedback(feedback(defense))
    for tick in range(210, 270, 10):
        assert p.is_active(view(tick=tick, action='DEFEND'))
    clear = view(tick=270, action='DEFEND')
    assert not p.is_active(clear)
    assert p.peek(clear).reason == 'threat_cleared'
    p.feedback(OwnFeedback(run_id='run-1', agent_id='a', tick_id=199,
                           event_id='old', kind='action_started', action='MOVE'))
    assert p.peek(clear).reason == 'threat_cleared'


def test_unmatched_or_foreign_start_does_not_grant_move(view):
    p = ThreatPolicy()
    obs = view(predator=[13., 12.])
    move = p.peek(obs)
    p.mark_attempt(move, 10.)
    p.feedback(feedback(move, tick=201))
    assert not p.owns_move(view(tick=210, predator=[13., 12.], action='MOVE'))
    q = ThreatPolicy()
    q.observe(obs)
    q.feedback(feedback(move))
    assert not q.owns_move(view(tick=210, predator=[13., 12.], action='MOVE'))


def test_death_reset_run_and_observation_regression(view):
    p = ThreatPolicy()
    p.observe(view(predator=[13., 12.]))
    assert not p.is_active(view(run='other'))
    assert not p.is_active(view(tick=210, alive=False, action='DEAD'))
    with pytest.raises(ValueError, match='regressed'):
        p.observe(view())
    p.reset()
    assert not p.is_active(view())
    with pytest.raises(ValueError, match='changed'):
        p.observe(view(food=11.))


def test_unknown_failure_not_silently_demoted(view):
    p = ThreatPolicy()
    move = p.peek(view(predator=[13., 12.]))
    p.mark_attempt(move, 10.)
    with pytest.raises(RuntimeError, match='unexpected'):
        p.feedback(feedback(move, kind='decision_rejected', reason='program_bug'))


@pytest.mark.parametrize('food,water,executable,expected', [
    (1., 1.6, frozenset(), 'SC3_HELP:water'),
    (1., 1.6, frozenset({'water'}), 'SC3_HELP:food'),
    (1., 1.6, frozenset({'food', 'water'}), None),
    (1.5, 2.4, frozenset(), None),
    (1.49, 10., frozenset(), 'SC3_HELP:food'),
])
def test_help_urgency_water_tie_and_resource_specific_supply(view, food, water, executable, expected):
    p = SharingPolicy()
    obs = view(food=food, water=water)
    intent = p.peek_help(obs, executable)
    assert (intent.payload.text if intent else None) == expected
    assert p.peek_help(obs, executable) == intent


def test_help_selfish_can_request_during_finite_action_but_needs_visible_peer(view):
    p = SharingPolicy()
    assert p.peek_help(view(food=0., personality='selfish', action='HARVEST')) is not None
    assert SharingPolicy().peek_help(view(food=0., agents=[])) is None
    assert SharingPolicy().peek_help(view(food=0., action='GOVERNANCE')) is None


def test_help_cooldown_consumed_only_on_attempt_and_isolated_by_identity(view):
    p = SharingPolicy()
    obs = view(food=0.)
    intent = p.peek_help(obs)
    assert p.peek_help(obs) == intent
    p.mark_attempt(intent, 10.)
    assert p.peek_help(obs) is None
    assert p.peek_help(view(tick=299, food=0.)) is None
    assert p.peek_help(view(tick=300, food=0.)) is not None
    assert p.peek_help(view(run='new', food=0.)) is not None
    p.reset()
    assert p.peek_help(view(food=0.)) is not None


@pytest.mark.parametrize('personality,trust,allowed', [
    ('selfish', 100., False), ('generous', -100., True), ('fair', -0.01, False),
    ('fair', 0., True), ('fair', None, True), ('punisher', -100., True),
])
def test_give_personality_authoritative_trust_only(view, personality, trust, allowed):
    p = SharingPolicy()
    obs = view(personality=personality, trust={} if trust is None else {'b': trust},
               requests=[help_request()])
    before = obs.model_dump(by_alias=True)
    intent = p.peek_give(obs)
    assert (intent is not None) is allowed
    assert p.peek_give(obs) == intent
    assert obs.model_dump(by_alias=True) == before
    if intent:
        assert intent.request_event_id == 'help'
        assert intent.payload.amount == 1.


@pytest.mark.parametrize('resource,food,water,expected', [
    ('food', 3.525, 5.64, None),
    ('food', 4.025, 5.64, .5),
    ('food', 10., 5.639, None),
    ('water', 3.525, 5.89, .25),
    ('water', 3.524, 10., None),
])
def test_give_both_reserves_include_half_second_consumption(view, resource, food, water, expected):
    intent = SharingPolicy().peek_give(view(food=food, water=water,
                     requests=[help_request(text=f'SC3_HELP:{resource}')]))
    if expected is None:
        assert intent is None
    else:
        assert intent.payload.amount == pytest.approx(expected)


@pytest.mark.parametrize('text,time,scope,sender', [
    ('SC3_HELP:food ', 10., 'local', 'b'), ('SC3_HELP:FOOD', 10., 'local', 'b'),
    ('SC3_HELP:food\nattack a', 10., 'local', 'b'), ('SC3_HELP:food', 4.999, 'local', 'b'),
    ('SC3_HELP:food', 10.01, 'local', 'b'), ('SC3_HELP:food', 10., 'alliance', 'b'),
    ('SC3_HELP:food', 10., 'local', 'invisible'),
])
def test_give_only_strict_recent_local_visible_requests(view, text, time, scope, sender):
    assert SharingPolicy().peek_give(view(requests=[help_request(
        text=text, time=time, scope=scope, sender=sender)])) is None


def test_give_request_age_and_range_inclusive_boundaries(view):
    agents = [dict(id='b', position=[13.5, 12.], health_band='critical', alliance_id=None)]
    assert SharingPolicy().peek_give(view(agents=agents, requests=[help_request(time=5.)]))
    agents[0]['position'][0] = 13.501
    assert SharingPolicy().peek_give(view(agents=agents, requests=[help_request()])) is None


@pytest.mark.parametrize('kwargs,own', [
    ({'low_rest': True}, {}), ({'threat_active': True}, {}), ({'executable_supply': True}, {}),
    ({}, {'action': 'MOVE'}), ({}, {'action': 'GIVE'}), ({}, {'action': 'GOVERNANCE'}),
    ({}, {'stamina': 11.99}), ({}, {'alive': False}),
])
def test_give_does_not_preempt_protected_priorities(view, kwargs, own):
    assert SharingPolicy().peek_give(view(requests=[help_request()], **own), **kwargs) is None


def test_give_order_health_then_age_then_distance_then_id(view):
    peers = [dict(id=id, position=pos, health_band=health, alliance_id=None) for id, pos, health in (
        ('b', [13., 12.], 'healthy'), ('c', [13.4, 12.], 'critical'),
        ('d', [12., 13.4], 'critical'))]
    requests = [help_request(sender='b', event='b', time=5.),
                help_request(sender='c', event='c', time=8.),
                help_request(sender='d', event='d', time=8.)]
    intent = SharingPolicy().peek_give(view(agents=peers, requests=requests))
    assert intent.payload.target_id == 'c'
    requests[-1] = help_request(sender='d', event='d', time=7.)
    assert SharingPolicy().peek_give(view(agents=peers, requests=requests)).payload.target_id == 'd'


def test_give_attempt_cooldown_dedup_even_after_rejection(view):
    p = SharingPolicy()
    obs = view(requests=[help_request()])
    intent = p.peek_give(obs)
    assert p.peek_give(obs) == intent
    p.mark_attempt(intent, 10.)
    assert p.peek_give(obs) is None
    p.feedback(feedback(intent, kind='decision_rejected', reason='inventory_full'))
    assert p.peek_give(view(tick=299, requests=[help_request(event='new', time=14.)])) is None
    # Age exactly five seconds would otherwise be eligible; same event is consumed.
    assert p.peek_give(view(tick=300, requests=[help_request()])) is None
    assert p.peek_give(view(tick=310, requests=[help_request(event='new', time=15.5)]))


def test_give_unknown_failure_raises_and_old_feedback_cannot_clear_pending(view):
    p = SharingPolicy()
    obs = view(requests=[help_request()])
    intent = p.peek_give(obs)
    p.mark_attempt(intent, 10.)
    p.feedback(feedback(intent, kind='decision_rejected', tick=199, reason='inventory_full'))
    assert p.peek_give(view(tick=300, requests=[help_request(event='new', time=15.)])) is None
    with pytest.raises(RuntimeError, match='unexpected'):
        p.feedback(feedback(intent, kind='decision_rejected', reason='bug', event_id='bug'))


def test_punisher_only_uses_current_alliance_authorized_member_evidence(view, governance_data):
    gov = deepcopy(governance_data)
    gov['evidence'] = [dict(event_id='e', alliance_id='alliance-1', offender_id='b', kind='quota')]
    obs = view(personality='punisher', alliance_id='alliance-1', governance=gov,
               requests=[help_request()])
    assert TrustPolicy.has_violation(obs, 'b')
    assert SharingPolicy().peek_give(obs) is None
    other_alliance = deepcopy(gov)
    other_alliance['evidence'][0]['alliance_id'] = 'other'
    allowed = view(personality='punisher', alliance_id='alliance-1', governance=other_alliance,
                   requests=[help_request()])
    assert SharingPolicy().peek_give(allowed) is not None
    # Leaving does not erase genuine evidence in the donor's still-current alliance.
    former_member = deepcopy(gov)
    former_member['alliance']['members'] = ['a', 'c']
    denied = view(personality='punisher', alliance_id='alliance-1', governance=former_member,
                  requests=[help_request()])
    assert SharingPolicy().peek_give(denied) is None


@pytest.mark.parametrize('amount', [0., -1., 1.01, float('nan'), float('inf'), True, '1'])
def test_give_contract_strict_unit_limit(amount):
    with pytest.raises(ValidationError):
        GivePayload(target_id='b', resource='food', amount=amount)


@pytest.mark.parametrize('text', ['help', 'SC3_HELP:food ', 'SC3_HELP:wood'])
def test_help_contract_literal_local_only(text):
    with pytest.raises(ValidationError):
        HelpPayload(text=text)
    with pytest.raises(ValidationError):
        HelpPayload(text='SC3_HELP:food', scope='alliance')


def test_contract_roundtrip_no_world_or_unsafe_actions():
    intent = Week3Intent(run_id='r', agent_id='a', tick_id=0,
                         payload=HelpPayload(text='SC3_HELP:water'), reason='help_water')
    assert Week3Intent.model_validate_json(intent.model_dump_json()) == intent
    assert intent.payload.model_dump() == {'scope': 'local', 'text': 'SC3_HELP:water'}
    raw = intent.model_dump()
    raw['payload'] = {'type': 'ATTACK', 'target_id': 'b'}
    with pytest.raises(ValidationError):
        Week3Intent.model_validate(raw)
