"""Black-box Week2 invariants using only backend-authorized local observations.

Expected outcomes come from the approved rules, not from private policy state.
Feedback is explicit: emitting an intent is never treated as successful execution.
"""
from copy import deepcopy
from math import dist

import pytest
from pydantic import ValidationError

from silicon_agent.contracts.week2 import OwnFeedback, Week2Config
from silicon_agent.observation.builder import parse_observation
from silicon_agent.policies.personalities import PersonalityPolicy
from silicon_agent.policies.survival import SurvivalPolicy
from silicon_agent.policies.targeting import TargetSelector


def node(identifier, kind='plant', position=(1., 0.), amount=10.):
    return dict(id=identifier, kind=kind, position=list(position), amount=amount,
                capacity=100., regen_rate=.2)


@pytest.fixture
def view(source_data):
    def make(*, tick=200, resources=None, governance=None, **own):
        raw = deepcopy(source_data)
        raw.update(tick_id=tick, sim_time=tick / 20.)
        raw['self'].update(own)
        # Keep fixture peers consistent with the relocated/renamed local observer.
        raw['agents'] = [peer for peer in raw['agents']
                         if peer['id'] != raw['self']['id']
                         and dist(peer['position'], raw['self']['position']) <= 6.]
        if resources is not None:
            raw['resources'] = deepcopy(resources)
        if governance is not None:
            raw['governance'] = deepcopy(governance)
            raw['self']['alliance_id'] = governance['alliance_id']
        return parse_observation(raw)
    return make


def feedback(policy, intent, kind='action_started', *, tick=None, event_id=None, **fields):
    event = OwnFeedback(run_id=intent.run_id, agent_id=intent.agent_id,
                        tick_id=intent.tick_id if tick is None else tick,
                        event_id=event_id or f'{kind}-{intent.tick_id}', kind=kind,
                        action=intent.payload.type, **fields)
    policy.feedback(event)
    return event


def payload(intent):
    assert intent is not None, 'an executable action was required'
    return intent.payload.model_dump(mode='json')


@pytest.mark.parametrize('food,water,expected', [
    (2., 3., 'FETCH_WATER'),  # 40s food vs 37.5s water, despite more raw water.
    (1., 2., 'HARVEST'),     # 20s food vs 25s water.
    (2., 3.2, 'FETCH_WATER'),  # Exactly 40s each: water wins the tie.
    (.15, .24, 'FETCH_WATER'),  # Mathematically 3s each; binary float is not a tie-breaker.
    (.35, .56, 'FETCH_WATER'),  # Mathematically 7s each, with rounding on both divisions.
])
def test_urgency_is_seconds_and_water_wins_exact_ties(view, food, water, expected):
    obs = view(food=food, water=water,
               resources=[node('food'), node('water', 'water')])
    result = payload(SurvivalPolicy().decide(obs))
    assert result['type'] == expected
    assert result['violate_quota'] is False


@pytest.mark.parametrize('personality,reserve', [
    ('selfish', 95.), ('generous', 70.), ('fair', 70.), ('punisher', 70.),
])
@pytest.mark.parametrize('need,rate,action', [
    ('food', .05, 'HARVEST'), ('water', .08, 'FETCH_WATER'),
])
def test_personality_reserve_exact_boundary_and_deficit(view, personality, reserve, need, rate, action):
    supplies = dict(food=20., water=20., stamina=100., personality=personality)
    supplies[need] = reserve * rate
    resources = [node('supply', 'plant' if need == 'food' else 'water')]
    full = view(resources=resources, **supplies)
    assert PersonalityPolicy().reserve_seconds(full) == reserve
    assert SurvivalPolicy().decide(full) is None
    supplies[need] -= .25
    result = payload(SurvivalPolicy().decide(view(resources=resources, **supplies)))
    assert result == dict(type=action, target_id='supply', amount=pytest.approx(.25),
                          violate_quota=False)


@pytest.mark.parametrize('need,action,cap', [('food', 'HARVEST', 3.), ('water', 'FETCH_WATER', 4.)])
def test_collection_respects_per_action_cap_without_predicting_success(view, need, action, cap):
    supplies = dict(food=20., water=20.)
    supplies[need] = 0.
    policy = SurvivalPolicy()
    first = policy.decide(view(resources=[node('s', 'plant' if need == 'food' else 'water')], **supplies))
    assert payload(first) == dict(type=action, target_id='s', amount=cap, violate_quota=False)
    # Neither a later idle observation nor an ACK-less callback proves completion.
    assert policy.decide(view(tick=210, resources=[node('s')], **supplies)) is None


def test_low_stamina_rest_latches_until_45_even_with_urgent_supply(view):
    policy = SurvivalPolicy()
    resources = [node('food'), node('water', 'water')]
    first = policy.decide(view(stamina=11.99, food=0., water=0., resources=resources))
    assert payload(first) == {'type': 'REST'}
    feedback(policy, first)
    for tick, stamina in [(201, 12.), (210, 30.), (220, 44.99)]:
        assert policy.decide(view(tick=tick, action='REST', stamina=stamina,
                                  food=0., water=0., resources=resources)) is None
    assert payload(policy.decide(view(tick=221, action='REST', stamina=45., food=0.,
                                      water=0., resources=resources)))['type'] == 'FETCH_WATER'


def test_exactly_12_does_not_enter_low_rest_lock(view):
    assert payload(SurvivalPolicy().decide(view(stamina=12., food=0., water=20.,
                                               resources=[node('food')])))['type'] == 'HARVEST'


def test_low_rest_latch_survives_idle_observation(view):
    policy = SurvivalPolicy()
    rest = policy.decide(view(stamina=11., food=20., water=20.))
    feedback(policy, rest)
    feedback(policy, rest, 'action_completed', tick=201)
    assert payload(policy.decide(view(tick=210, stamina=44., food=0., water=20.,
                                      resources=[node('food')])))['type'] == 'REST'


def test_ordinary_rest_is_preempted_by_supply_not_locked_until_90(view):
    policy = SurvivalPolicy()
    rest = policy.decide(view(stamina=50., food=20., water=20.))
    assert payload(rest) == {'type': 'REST'}
    feedback(policy, rest)
    assert policy.decide(view(tick=201, action='REST', stamina=51., food=20., water=20.)) is None
    assert payload(policy.decide(view(tick=210, action='REST', stamina=52., food=0.,
                                      water=20., resources=[node('food')])))['type'] == 'HARVEST'


@pytest.mark.parametrize('stamina,expected', [(89.99, 'REST'), (90., None), (100., None)])
def test_ordinary_rest_boundary_when_supplies_are_sufficient(view, stamina, expected):
    result = SurvivalPolicy().decide(view(stamina=stamina, food=20., water=20.))
    assert (None if result is None else result.payload.type) == expected


def test_rest_at_90_switches_to_idle_without_redundant_idle_commands(view):
    assert payload(SurvivalPolicy().decide(view(action='REST', stamina=90., food=20., water=20.))) == {'type': 'IDLE'}


@pytest.mark.parametrize('food,water,resources,expected,target', [
    (0., .1, [node('water', 'water')], 'FETCH_WATER', 'water'),
    (.1, 0., [node('food')], 'HARVEST', 'food'),
])
def test_secondary_executable_need_precedes_exploration(view, food, water, resources, expected, target):
    result = payload(SurvivalPolicy().decide(view(food=food, water=water, resources=resources)))
    assert result['type'] == expected
    assert result['target_id'] == target


@pytest.mark.parametrize('position', [(0., 0.), (0., 24.), (24., 0.), (24., 24.), (12., 12.), (.2, 23.8)])
def test_no_visible_supply_exploration_is_bounded_nonzero_and_reproducible(view, position):
    obs = view(position=list(position), food=0., water=0., resources=[])
    first = payload(SurvivalPolicy().decide(obs))
    assert first == payload(SurvivalPolicy().decide(obs))
    assert first['type'] == 'MOVE'
    assert 0. < dist(position, first['target']) <= 2. + 1e-9
    assert all(0. <= coordinate <= 24. for coordinate in first['target'])


def test_target_is_current_visible_nonempty_right_kind_nearest_then_id(view):
    selector = TargetSelector()
    resources = [node('zero', position=(0., 0.), amount=0.),
                 node('wrong', 'water', (.1, 0.)), node('far', position=(3., 0.)),
                 node('b', position=(0., 1.)), node('a', position=(1., 0.))]
    assert selector.select(view(resources=resources), 'food') == 'a'
    assert selector.select(view(resources=list(reversed(resources))), 'food') == 'a'
    assert selector.select(view(resources=resources), 'food', frozenset({'a'})) == 'b'
    # A remembered/message-mentioned node is not a current visible candidate.
    assert selector.select(view(tick=210, resources=[node('current', position=(2., 0.))]), 'food') == 'current'
    assert selector.select(view(tick=220, resources=[]), 'food') is None
    with pytest.raises(ValueError):
        selector.select(view(), 'wood')


@pytest.mark.parametrize('distance,expected', [(1.5, 'HARVEST'), (1.51, 'MOVE')])
def test_resource_reach_boundary(view, distance, expected):
    result = payload(SurvivalPolicy().decide(view(food=0., water=20.,
                                                 resources=[node('food', position=(distance, 0.))])))
    assert result['type'] == expected
    if expected == 'MOVE':
        assert result['target'] == [distance, 0.]


@pytest.mark.parametrize('action', ['MOVE', 'HARVEST', 'FETCH_WATER', 'GIVE', 'PICKUP',
                                    'DEFEND', 'ROB', 'ATTACK', 'HUNT', 'GOVERNANCE'])
def test_busy_external_action_never_duplicates_or_cancels(view, action):
    policy = SurvivalPolicy()
    assert policy.decide(view(action=action, stamina=0., food=0., water=0., resources=[])) is None
    assert policy.decide(view(tick=300, action=action, stamina=0., food=0., water=0., resources=[])) is None


def begin_move(view):
    policy = SurvivalPolicy()
    resources = [node('goal', position=(4., 0.))]
    intent = policy.decide(view(food=0., water=20., resources=resources))
    assert payload(intent)['type'] == 'MOVE'
    return policy, intent, resources


@pytest.mark.parametrize('confirmation', ['none', 'wrong_tick', 'wrong_action', 'other_agent', 'other_run'])
def test_move_requires_matching_pending_and_started_before_it_can_be_cancelled(view, confirmation):
    policy, intent, resources = begin_move(view)
    if confirmation != 'none':
        event = OwnFeedback(run_id='elsewhere' if confirmation == 'other_run' else intent.run_id,
                            agent_id='other' if confirmation == 'other_agent' else intent.agent_id,
                            tick_id=intent.tick_id + (1 if confirmation == 'wrong_tick' else 0),
                            event_id='foreign-start', kind='action_started',
                            action='HARVEST' if confirmation == 'wrong_action' else 'MOVE')
        policy.feedback(event)
    assert policy.decide(view(tick=300, action='MOVE', food=0., water=20., resources=resources)) is None


def test_unsolicited_started_move_cannot_create_cancel_ownership(view):
    policy = SurvivalPolicy()
    assert policy.decide(view(action='MOVE')) is None
    policy.feedback(OwnFeedback(run_id='run-1', agent_id='a', tick_id=200,
                                event_id='external', kind='action_started', action='MOVE'))
    assert policy.decide(view(tick=300, action='MOVE', resources=[])) is None


def test_owned_move_cancels_only_at_two_stationary_seconds_and_once(view):
    policy, intent, resources = begin_move(view)
    feedback(policy, intent)
    assert policy.decide(view(tick=239, action='MOVE', stamina=0., food=0., water=0., resources=resources)) is None
    stuck = view(tick=240, action='MOVE', food=0., water=20., resources=resources)
    cancel = policy.decide(stuck)
    assert payload(cancel) == {'type': 'CANCEL'}
    assert cancel.reason == 'move_stuck'
    assert policy.decide(stuck) is None
    assert policy.decide(view(tick=250, action='MOVE', resources=resources)) is None


@pytest.mark.parametrize('resources', [[], [node('goal', position=(4., 0.), amount=0.)]])
def test_owned_move_can_cancel_immediately_when_resource_disappears_or_empties(view, resources):
    policy, intent, _ = begin_move(view)
    feedback(policy, intent)
    result = policy.decide(view(tick=201, action='MOVE', food=0., water=20., resources=resources))
    assert payload(result) == {'type': 'CANCEL'}
    assert result.reason == 'move_target_invalid'


def test_detour_away_from_goal_is_actual_progress_and_resets_stuck_timer(view):
    policy, intent, resources = begin_move(view)
    feedback(policy, intent)
    # Distance to goal increases; progress is movement, not decreasing straight-line distance.
    assert policy.decide(view(tick=240, action='MOVE', position=[0., 1.], resources=resources)) is None
    assert policy.decide(view(tick=279, action='MOVE', position=[0., 1.], resources=resources)) is None
    assert payload(policy.decide(view(tick=280, action='MOVE', position=[0., 1.], resources=resources))) == {'type': 'CANCEL'}


def test_successful_cancel_releases_pending_and_honors_retry_before_reselection(view):
    policy, intent, resources = begin_move(view)
    feedback(policy, intent)
    cancel = policy.decide(view(tick=240, action='MOVE', food=0., water=20., resources=resources))
    assert payload(cancel) == {'type': 'CANCEL'}
    # The backend reports failure of the interrupted MOVE, not action_started(CANCEL).
    feedback(policy, intent, 'action_failed', tick=240, reason='cancelled')
    assert policy.decide(view(tick=249, food=0., water=20., resources=resources)) is None
    result = payload(policy.decide(view(tick=250, food=0., water=20., resources=resources)))
    assert result['type'] == 'MOVE'
    assert result['target'] != [4., 0.], 'the just-cancelled goal remains temporarily avoided'


def test_other_action_started_revokes_move_cancel_permission(view):
    policy, intent, resources = begin_move(view)
    feedback(policy, intent)
    policy.feedback(OwnFeedback(run_id='run-1', agent_id='a', tick_id=210,
                                event_id='outside', kind='action_started', action='MOVE'))
    assert policy.decide(view(tick=300, action='MOVE', resources=resources)) is None


@pytest.mark.parametrize('kind', ['decision_rejected', 'action_failed'])
@pytest.mark.parametrize('tick,expected', [(209, None), (210, 'HARVEST')])
def test_failure_retry_is_half_a_second_not_ack_as_success(view, kind, tick, expected):
    policy = SurvivalPolicy()
    resources = [node('food')]
    first = policy.decide(view(food=0., water=20., resources=resources))
    if kind == 'action_failed':
        feedback(policy, first)
    feedback(policy, first, kind, reason='insufficient_stamina')
    result = policy.decide(view(tick=tick, food=0., water=20., resources=resources))
    assert (None if result is None else result.payload.type) == expected


@pytest.mark.parametrize('reason', ['no_path', 'blocked_target', 'invalid_target', 'target_dead',
                                    'out_of_reach', 'resource_empty'])
@pytest.mark.parametrize('tick,expected', [(210, 'b'), (299, 'b'), (300, 'a')])
def test_failed_candidate_is_avoided_for_exactly_five_seconds(view, reason, tick, expected):
    policy = SurvivalPolicy()
    resources = [node('b', position=(0., 1.)), node('a', position=(1., 0.))]
    first = policy.decide(view(food=0., water=20., resources=resources))
    assert payload(first)['target_id'] == 'a'
    feedback(policy, first, 'decision_rejected', reason=reason)
    assert payload(policy.decide(view(tick=tick, food=0., water=20., resources=resources)))['target_id'] == expected


def test_failed_approach_avoids_the_node_not_just_its_exact_coordinate(view):
    policy, first, _ = begin_move(view)
    feedback(policy, first)
    feedback(policy, first, 'action_failed', tick=201, reason='no_path')
    # The same failed node changing coordinates must not bypass its ID cooldown.
    resources = [node('goal', position=(3., 0.)), node('alternative', position=(0., 5.))]
    result = payload(policy.decide(view(tick=211, food=0., water=20., resources=resources)))
    assert result == {'type': 'MOVE', 'target': [0., 5.]}


def test_failed_exploration_point_is_not_immediately_retried(view):
    policy = SurvivalPolicy()
    first = policy.decide(view(position=[12., 12.], food=0., water=0., resources=[]))
    feedback(policy, first, 'decision_rejected', reason='no_path')
    second = policy.decide(view(tick=210, position=[12., 12.], food=0., water=0., resources=[]))
    assert payload(second)['type'] == 'MOVE'
    assert second.payload.target != first.payload.target
    assert 0. < dist((12., 12.), second.payload.target) <= 2. + 1e-9


@pytest.mark.parametrize('remaining,expected', [({}, 'HARVEST'), ({'food': 0.}, None), ({'food': 1.}, 'HARVEST')])
def test_quota_missing_key_is_unrestricted_but_explicit_zero_is_not(view, governance_data, remaining, expected):
    governance_data['alliance']['remaining_quota'] = remaining
    obs = view(food=0., water=20., stamina=100., resources=[node('food')], governance=governance_data)
    assert TargetSelector().select(obs, 'food') == ('food' if expected else None)
    result = SurvivalPolicy().decide(obs)
    assert (None if result is None else result.payload.type) == expected


@pytest.mark.parametrize('change', ['none', 'remaining', 'quota', 'alliance', 'leave'])
def test_own_quota_exhaustion_blocks_retries_until_authorized_quota_view_changes(view, governance_data, change):
    policy = SurvivalPolicy()
    kwargs = dict(food=0., water=20., stamina=100., resources=[node('food')], governance=governance_data)
    first = policy.decide(view(**kwargs))
    feedback(policy, first)
    feedback(policy, first, 'action_failed', tick=201, reason='quota_exhausted')
    updated = deepcopy(governance_data)
    if change == 'remaining':
        updated['alliance']['remaining_quota']['food'] = 3.
    elif change == 'quota':
        updated['alliance']['quotas']['food'] = 5.
    elif change == 'alliance':
        updated['alliance_id'] = updated['alliance']['id'] = 'new-alliance'
    elif change == 'leave':
        updated['alliance_id'] = updated['alliance'] = None
    kwargs['governance'] = updated
    result = policy.decide(view(tick=220, **kwargs))
    assert (None if result is None else result.payload.type) == (None if change == 'none' else 'HARVEST')


@pytest.mark.parametrize('kind', ['decision_rejected', 'action_failed'])
def test_unknown_backend_failure_is_explicit_not_a_normal_retry(view, kind):
    policy = SurvivalPolicy()
    first = policy.decide(view(food=0., water=20., resources=[node('food')]))
    if kind == 'action_failed':
        feedback(policy, first)
    with pytest.raises(RuntimeError, match='unexpected backend failure.*novel_backend_bug'):
        feedback(policy, first, kind, reason='novel_backend_bug')


def test_duplicate_feedback_does_not_extend_the_retry_window(view):
    policy = SurvivalPolicy()
    resources = [node('food')]
    first = policy.decide(view(food=0., water=20., resources=resources))
    event = feedback(policy, first, 'decision_rejected', reason='busy_or_cooldown')
    policy.feedback(event)
    assert payload(policy.decide(view(tick=210, food=0., water=20., resources=resources)))['type'] == 'HARVEST'


def test_same_tick_never_emits_twice_even_after_acceptance(view):
    policy = SurvivalPolicy()
    obs = view(food=0., water=20., resources=[node('food')])
    first = policy.decide(obs)
    assert policy.decide(obs) is None
    feedback(policy, first)
    assert policy.decide(obs) is None
    changed = view(food=1., water=20., resources=[node('food')])
    with pytest.raises(ValueError, match='same tick'):
        policy.decide(changed)


def test_agent_state_is_isolated_inside_the_same_run(view):
    policy = SurvivalPolicy()
    assert payload(policy.decide(view(id='a', food=0., water=20., resources=[node('food')])))['type'] == 'HARVEST'
    assert payload(policy.decide(view(id='b', food=0., water=20., resources=[node('food')])))['type'] == 'HARVEST'


def test_reset_clears_all_same_id_headless_session_state(view, governance_data):
    policy = SurvivalPolicy()
    resources = [node('food')]
    old = policy.decide(view(tick=400, stamina=11., food=0., water=20., resources=resources))
    feedback(policy, old)
    feedback(policy, old, 'action_completed', tick=401)
    with pytest.raises(ValueError, match='regressed'):
        policy.decide(view(tick=0, stamina=30., food=0., water=20., resources=resources))
    policy.reset()
    fresh = view(tick=0, stamina=30., food=0., water=20., resources=resources)
    assert payload(policy.decide(fresh)) == payload(SurvivalPolicy().decide(fresh))
    assert policy.decide(fresh) is None


def test_reset_clears_failed_candidates_quota_blocks_and_pending(view, governance_data):
    policy = SurvivalPolicy()
    kwargs = dict(food=0., water=20., stamina=100., resources=[node('food')], governance=governance_data)
    first = policy.decide(view(**kwargs))
    feedback(policy, first, 'decision_rejected', reason='quota_exhausted')
    assert policy.decide(view(tick=210, **kwargs)) is None
    policy.reset()
    again = policy.decide(view(tick=0, **kwargs))
    assert payload(again)['type'] == 'HARVEST'
    feedback(policy, again, 'decision_rejected', reason='no_path')
    policy.reset()
    assert payload(policy.decide(view(tick=0, **kwargs)))['target_id'] == 'food'


@pytest.mark.parametrize('field,value', [('rest_below', 45.), ('rest_until', 10.),
                                        ('idle_rest_until', 101.), ('exploration_metres', 2.01),
                                        ('retry_seconds', 0.), ('avoid_seconds', float('nan'))])
def test_invalid_thresholds_fail_instead_of_silently_changing_rules(field, value):
    with pytest.raises(ValidationError):
        Week2Config(**{field: value})
