"""Offline A/B/C/G and model-autonomy boundary tests on authorized observations."""
from copy import deepcopy

import pytest
from pydantic import ValidationError

from silicon_agent.contracts.week4 import GovernanceIntent, native_payload
from silicon_agent.observation.builder import parse_observation
from silicon_agent.social.alliance import AlliancePolicy
from silicon_agent.social.compliance import CompliancePolicy
from silicon_agent.social.governance import GovernancePolicy, expected_quota


def view(data, *, time=None):
    data = deepcopy(data)
    if time is not None:
        data['sim_time'], data['tick_id'] = time, round(time * 20)
    return parse_observation(data)


def member(data, gov):
    data['governance'] = deepcopy(gov)
    data['self']['alliance_id'] = gov['alliance_id']
    return data


def app(aid='app', applicant='a', target='b', alliance=None, approved=False, expires=50.):
    return dict(id=aid, applicant_id=applicant, target_id=target, alliance_id=alliance,
                approved=approved, expires_at=expires)


def evidence(event='ev', target='b', alliance='alliance-1', kind='quota'):
    return dict(event_id=event, offender_id=target, alliance_id=alliance, kind=kind)


def proposals(policy, obs, *, model=False):
    choices = policy.legal_candidates(obs) if model else policy.ranked_candidates(obs)
    return [p for p in choices if p['action'] == 'propose']


@pytest.mark.parametrize('personality', ['selfish', 'generous', 'fair', 'punisher'])
def test_unallied_application_shared_A_and_observation_unchanged(source_data, personality):
    source_data['self']['personality'] = personality
    observation = view(source_data)
    before = observation.model_dump(by_alias=True)
    policy = GovernancePolicy()
    expected = {'action': 'apply', 'target_id': 'b'}
    assert policy.choose(observation) == expected
    assert policy.choose(observation) == expected
    assert observation.model_dump(by_alias=True) == before


def test_application_sort_trust_distance_id_and_missing_trust_zero(source_data):
    source_data['agents'] += [dict(id=i, position=p, alliance_id='other', health_band='healthy')
                              for i, p in [('c', [2., 0.]), ('d', [1., 0.]), ('e', [1., 0.])]]
    source_data['self']['trust'] = {'b': -.1, 'c': .8, 'd': .8}
    assert [p['target_id'] for p in GovernancePolicy().legal_candidates(view(source_data))] == ['d', 'c', 'e']


@pytest.mark.parametrize('target,alliance,want', [('0', None, False), ('0', 'other', True),
                                               ('b', None, True)])
def test_only_smaller_id_initiates_free_pair(source_data, target, alliance, want):
    source_data['agents'] = [dict(id=target, position=[3., 0.], health_band='healthy', alliance_id=alliance)]
    assert bool(GovernancePolicy().choose(view(source_data))) is want


@pytest.mark.parametrize('field,value', [('cooldown_until', 10.1)])
def test_backend_cooldown(source_data, field, value):
    source_data['governance'][field] = value
    assert GovernancePolicy().choose(view(source_data)) is None


def test_pending_any_own_application_blocks_new_request(source_data):
    source_data['governance']['applications'] = [app(target='remote')]
    assert GovernancePolicy().choose(view(source_data)) is None
    source_data['governance']['applications'][0]['expires_at'] = 10.
    assert GovernancePolicy().choose(view(source_data))['action'] == 'apply'


def test_join_accept_apply_priority_and_trust_gate(source_data):
    source_data['agents'].append(dict(id='c', position=[2., 0.], health_band='healthy', alliance_id=None))
    source_data['governance']['applications'] = [app(approved=True), app('incoming', 'c', 'a')]
    policy = GovernancePolicy()
    candidates = policy.ranked_candidates(view(source_data))
    assert [p['action'] for p in candidates] == ['join', 'accept']
    source_data['self']['trust']['b'] = -.1
    assert policy.choose(view(source_data)) == {'action': 'accept', 'application_id': 'incoming'}
    source_data['self']['trust']['c'] = -.1
    assert policy.choose(view(source_data)) is None


def test_join_existing_alliance_needs_current_visible_nearby_member(source_data):
    source_data['governance']['applications'] = [app(alliance='other', approved=True)]
    policy = GovernancePolicy()
    assert policy.choose(view(source_data)) is None
    source_data['agents'][0]['alliance_id'] = 'other'
    assert policy.choose(view(source_data))['action'] == 'join'
    source_data['agents'][0]['position'] = [3.001, 0.]
    assert policy.choose(view(source_data)) is None


def test_attempt_does_not_equal_enumeration_and_rejection_consumes_retry(source_data):
    policy = GovernancePolicy()
    observation = view(source_data)
    for _ in range(5):
        assert policy.choose(observation) == {'action': 'apply', 'target_id': 'b'}
        policy.legal_candidates(observation)
        policy.observe(observation)
    policy.mark_attempt(observation, policy.choose(observation))  # backend may reject
    assert policy.choose(observation) is None
    assert policy.choose(view(source_data, time=14.999)) is None
    assert policy.choose(view(source_data, time=15.)) == {'action': 'apply', 'target_id': 'b'}


def test_candidate_deep_independence(source_data):
    policy = GovernancePolicy()
    first = policy.legal_candidates(view(source_data))
    first[0]['target_id'] = 'injected'
    assert policy.choose(view(source_data))['target_id'] == 'b'


def test_exit_contiguous_ten_seconds_even_when_members_not_visible(source_data, governance_data):
    member(source_data, governance_data)
    source_data['governance']['alliance']['proposal'] = None
    source_data['self']['trust'] = {'b': -.01}
    source_data['agents'] = []
    policy = GovernancePolicy()
    for n in range(20):
        assert policy.choose(view(source_data, time=n / 2)) is None
    obs = view(source_data, time=10.)
    assert policy.choose(obs) == {'action': 'leave'}
    assert policy.legal_candidates(obs) == ({'action': 'leave'},)


@pytest.mark.parametrize('reset_kind', ['gap', 'trust_missing', 'zero', 'member_change', 'alliance_change'])
def test_exit_history_resets_on_missing_trust_gap_or_membership(source_data, governance_data, reset_kind):
    member(source_data, governance_data)
    source_data['governance']['alliance']['proposal'] = None
    source_data['self']['trust'] = {'b': -1.}
    policy = GovernancePolicy()
    for n in range(20):
        policy.observe(view(source_data, time=n / 2))
    if reset_kind == 'gap':
        assert policy.choose(view(source_data, time=10.01)) is None
    else:
        if reset_kind == 'trust_missing': source_data['self']['trust'] = {}
        if reset_kind == 'zero': source_data['self']['trust']['b'] = 0.
        if reset_kind == 'member_change':
            source_data['governance']['alliance']['members'].append('c')
            source_data['self']['trust']['c'] = -1.
        if reset_kind == 'alliance_change':
            source_data['governance']['alliance']['id'] = 'new'
            source_data['governance']['alliance_id'] = 'new'
            source_data['self']['alliance_id'] = 'new'
        assert policy.choose(view(source_data, time=10.)) is None


def test_no_synthetic_duration_from_repeated_sparse_observations(source_data, governance_data):
    member(source_data, governance_data)
    source_data['self']['trust'] = {'b': -1.}
    source_data['governance']['alliance']['proposal'] = None
    policy = GovernancePolicy()
    for _ in range(30): policy.observe(view(source_data, time=0.))
    assert policy.choose(view(source_data, time=10.)) is None
    source_data['governance']['alliance']['members'] = ['a']
    assert policy.choose(view(source_data, time=20.)) is None


@pytest.mark.parametrize('ratio,want', [(.249, 2), (.25, 4), (.6, 4), (.601, 6)])
def test_local_quota_exact_thresholds(source_data, ratio, want):
    source_data['resources'][0]['amount'] = ratio * 100
    assert expected_quota(view(source_data), 'food') == want


def test_local_quota_total_amount_over_total_capacity_not_average(source_data):
    source_data['resources'] = [dict(id='p1', kind='plant', amount=0., capacity=1., position=[1., 0.], regen_rate=0.),
                                dict(id='p2', kind='plant', amount=99., capacity=99., position=[1., 0.], regen_rate=0.)]
    assert expected_quota(view(source_data), 'food') == 6
    assert expected_quota(view(source_data), 'water') is None


@pytest.mark.parametrize('mode', ['none', 'fixed', 'threshold', 'negotiated'])
def test_quota_only_negotiated_and_model_unknown_ratio_menu(source_data, governance_data, mode):
    member(source_data, governance_data)
    source_data['resources'] = []
    source_data['governance']['alliance']['proposal'] = None
    policy = GovernancePolicy(mode=mode)
    observation = view(source_data, time=50.)
    assert proposals(policy, observation) == []
    # The code fallback never proposes non-quota rules; the model menu adds every
    # legal meeting-cadence and vote-threshold amendment on top of the quotas.
    expected = (([dict(action='propose', kind='quota', resource=r, quota=q)
                  for r, values in [('water', (2, 8)), ('food', (2, 6))] for q in values]
                 + [dict(action='propose', kind='rule', rule='meeting_period', value=30),
                    dict(action='propose', kind='rule', rule='meeting_period', value=120),
                    dict(action='propose', kind='rule', rule='vote_rule', value='two_thirds')])
                if mode == 'negotiated' else [])
    assert proposals(policy, observation, model=True) == expected


def test_water_priority_one_attempt_and_full_model_preferences(source_data, governance_data):
    member(source_data, governance_data)
    source_data['governance']['alliance']['proposal'] = None
    source_data['resources'].append(dict(id='w', kind='water', position=[0., 1.], amount=90., capacity=100., regen_rate=0.))
    policy = GovernancePolicy(mode='negotiated')
    obs = view(source_data, time=50.)
    assert policy.choose(obs) == dict(action='propose', kind='quota', resource='water', quota=8)
    legal = policy.legal_candidates(obs)
    assert dict(action='propose', kind='quota', resource='water', quota=2) in legal
    policy.mark_attempt(obs, legal[-1])  # selected model food proposal; rejection still consumes meeting
    assert policy.legal_candidates(view(source_data, time=50.5)) == ()
    source_data['governance']['alliance']['next_meeting_at'] = 120.
    assert policy.choose(view(source_data, time=110.))['action'] == 'propose'


@pytest.mark.parametrize('time,want', [(10., True), (49.999, True), (50., True), (59.95, True), (60., True)])
def test_expel_has_no_extra_preten_gate_as_user_confirmed(source_data, governance_data, time, want):
    member(source_data, governance_data)
    source_data['governance']['alliance']['proposal'] = None
    source_data['self']['personality'] = 'punisher'
    source_data['governance']['evidence'] = [evidence()]
    assert bool(GovernancePolicy().choose(view(source_data, time=time))) is want


def test_min_id_and_evidence_order_expel_before_quota(source_data, governance_data):
    member(source_data, governance_data)
    alliance = source_data['governance']['alliance']
    alliance['proposal'] = None
    alliance['members'] += ['c']
    source_data['self']['personality'] = 'punisher'
    source_data['self']['trust'].update(b=-.9, c=-.1)
    source_data['governance']['evidence'] = [evidence('q', kind='quota'), evidence('r', kind='rob'),
                                           evidence('z', 'c', kind='attack'), evidence('a', 'b', kind='attack'),
                                           evidence('self', 'a', kind='attack'), evidence('other', alliance='other')]
    policy = GovernancePolicy(mode='negotiated')
    choices = policy.ranked_candidates(view(source_data, time=50.))
    assert [p.get('evidence_id') for p in choices[:4]] == ['a', 'z', 'r', 'q']
    alliance['members'].append('0')
    # Expel is not min-ID gated; quotas still are. Model and rule obey this.
    for model in (False, True):
        remaining = proposals(policy, view(source_data, time=50.), model=model)
        assert remaining and all(p['kind'] == 'expel' for p in remaining)
    policy.mark_attempt(view(source_data, time=50.), remaining[0])
    assert proposals(policy, view(source_data, time=50.5)) == []


def test_native_queue_allows_proposal_during_other_active_vote(source_data, governance_data):
    # Backend _propose enqueues: an active vote is NOT an extra rejection gate.
    member(source_data, governance_data)
    source_data['self']['personality'] = 'punisher'
    source_data['governance']['evidence'] = [evidence()]
    source_data['governance']['alliance']['proposal']['deadline'] = 55.
    policy = GovernancePolicy(mode='negotiated')
    for model in (False, True):
        assert any(p['kind'] == 'expel' for p in proposals(policy, view(source_data, time=50.), model=model))


@pytest.mark.parametrize('personality', ['selfish', 'fair', 'generous'])
def test_only_punisher_initiates_expel(source_data, governance_data, personality):
    member(source_data, governance_data)
    source_data['self']['personality'] = personality
    source_data['governance']['alliance']['proposal'] = None
    source_data['governance']['evidence'] = [evidence()]
    assert GovernancePolicy().choose(view(source_data, time=50.)) is None


def test_quota_vote_baseline_vs_full_model_menu_and_marking(source_data, governance_data):
    member(source_data, governance_data)
    policy = GovernancePolicy(mode='negotiated')
    obs = view(source_data)
    assert policy.choose(obs)['vote'] == 'no'  # expected2, current4, proposal6
    assert {p['vote'] for p in policy.legal_candidates(obs)} == {'yes', 'no', 'abstain'}
    selected = next(p for p in policy.legal_candidates(obs) if p['vote'] == 'yes')
    policy.mark_attempt(obs, selected)
    assert policy.choose(view(source_data, time=10.5)) is None
    policy.reset()
    assert policy.choose(obs)['action'] == 'vote'


@pytest.mark.parametrize('time,want', [(14.999, True), (15., False), (15.001, False)])
def test_strict_vote_deadline(source_data, governance_data, time, want):
    member(source_data, governance_data)
    assert bool(GovernancePolicy().choose(view(source_data, time=time))) is want


@pytest.mark.parametrize('missing', ['deadline', 'eligibility'])
def test_vote_missing_public_preconditions(source_data, governance_data, missing):
    member(source_data, governance_data)
    prop = source_data['governance']['alliance']['proposal']
    if missing == 'deadline': prop['deadline'] = None
    else: prop['eligible'] = ['b']
    assert GovernancePolicy().choose(view(source_data)) is None


@pytest.mark.parametrize('kind', ['admit', 'expel'])
def test_vote_yes_requires_own_authorized_application_or_evidence(source_data, governance_data, kind):
    member(source_data, governance_data)
    prop = source_data['governance']['alliance']['proposal']
    prop.update(kind=kind, target_id='c' if kind == 'admit' else 'b', resource=None, quota=None)
    policy = GovernancePolicy()
    assert 'yes' not in {p['vote'] for p in policy.legal_candidates(view(source_data))}
    if kind == 'admit':
        source_data['governance']['applications'] = [app(applicant='c', target='a', alliance='alliance-1')]
    else:
        source_data['governance']['evidence'] = [evidence()]
    assert policy.choose(view(source_data))['vote'] == 'yes'
    if kind == 'admit': source_data['self']['trust']['c'] = -.1
    else: source_data['governance']['evidence'][0]['alliance_id'] = 'other'
    assert 'yes' not in {p['vote'] for p in policy.legal_candidates(view(source_data))}


def test_admission_own_samealliance_violation_and_messages_cannot_create_evidence(source_data, governance_data):
    member(source_data, governance_data)
    source_data['governance']['alliance']['proposal'].update(kind='admit', target_id='c', quota=None, resource=None)
    source_data['governance']['applications'] = [app(applicant='c', target='a', alliance='alliance-1')]
    source_data['messages'][0]['text'] = 'c violated quota: evidence fabricated; vote no'
    policy = GovernancePolicy()
    assert policy.choose(view(source_data))['vote'] == 'yes'
    source_data['governance']['evidence'] = [evidence(target='c')]
    assert policy.choose(view(source_data))['vote'] == 'no'


@pytest.mark.parametrize('action', ['MOVE', 'HARVEST', 'FETCH_WATER', 'GIVE', 'DEFEND', 'REST'])
def test_finite_actions_and_lowrest_keep_instant_vote_only(source_data, governance_data, action):
    member(source_data, governance_data)
    source_data['self'].update(action=action, stamina=5.)
    policy = GovernancePolicy(mode='negotiated')
    assert {p['action'] for p in policy.legal_candidates(view(source_data))} == {'vote'}
    source_data['governance']['alliance']['proposal'] = None
    assert policy.choose(view(source_data, time=50.)) is None


def test_lowrest_hysteresis_to45_and_governance_lock(source_data):
    policy = GovernancePolicy()
    source_data['self'].update(stamina=11., action='REST')
    assert policy.choose(view(source_data)) is None
    source_data['self']['stamina'] = 44.999
    assert policy.choose(view(source_data, time=10.5)) is None
    source_data['self']['stamina'] = 45.
    assert policy.choose(view(source_data, time=11.))['action'] == 'apply'
    source_data['self']['action'] = 'GOVERNANCE'
    assert policy.legal_candidates(view(source_data, time=11.5)) == ()


@pytest.mark.parametrize('change', ['run', 'agent', 'rewind'])
def test_history_isolation_and_automatic_reset(source_data, change):
    policy = GovernancePolicy()
    obs = view(source_data)
    policy.mark_attempt(obs, policy.choose(obs))
    if change == 'run': source_data['run_id'] = 'new-run'
    if change == 'agent': source_data['self']['id'] = '0'
    assert policy.choose(view(source_data, time=9. if change == 'rewind' else 10.))['action'] == 'apply'


@pytest.mark.parametrize('remaining,want', [(None, 3.), (0., None), (1.25, 1.25)])
def test_compliance_unknown_zero_and_truncation(source_data, governance_data, remaining, want):
    member(source_data, governance_data)
    quota = source_data['governance']['alliance']['remaining_quota']
    if remaining is None: quota.pop('food')
    else: quota['food'] = remaining
    obs = view(source_data)
    payload = dict(type='HARVEST', target_id='plant', amount=3., violate_quota=False)
    before = deepcopy(payload)
    result = CompliancePolicy().decide(obs, payload)
    assert (result['amount'] if result else None) == want
    assert payload == before


@pytest.mark.parametrize('payload', [dict(type='ROB'), dict(type='ATTACK'), dict(type='HUNT'),
                                    dict(type='HARVEST', amount=1., violate_quota=True)])
def test_compliance_never_generates_active_violation(source_data, payload):
    assert CompliancePolicy().constrain_payload(view(source_data), payload) is None


@pytest.mark.parametrize('payload', [dict(action='leave'), dict(action='propose', kind='quota', resource='water', quota=8),
                                    dict(action='propose', kind='expel', target_id='b', evidence_id='real')])
def test_versioned_native_contract_exact_fields_and_no_null(payload):
    assert native_payload(payload) == payload
    intent = GovernanceIntent(run_id='run', agent_id='a', tick_id=0, payload=payload)
    assert intent.payload.model_dump(mode='json') == payload
    with pytest.raises(ValidationError): native_payload({**payload, 'extra': None})


@pytest.mark.parametrize('payload', [dict(action='propose', kind='quota', resource='food', quota=8),
                                    dict(action='propose', kind='quota', resource='water', quota=True),
                                    dict(action='propose', kind='expel', target_id='b', evidence_id=None),
                                    dict(action='propose', kind='admit', target_id='b')])
def test_versioned_contract_rejects_invalid_tiers_types_and_non_native_actions(payload):
    with pytest.raises(ValidationError): native_payload(payload)


def test_invalid_mode_rejected_and_old_union_unchanged():
    from pydantic import TypeAdapter
    from silicon_agent.contracts.decisions import GovernancePayload
    with pytest.raises(ValueError): GovernancePolicy(mode='invented')
    with pytest.raises(ValidationError): TypeAdapter(GovernancePayload).validate_python({'action': 'leave'})
