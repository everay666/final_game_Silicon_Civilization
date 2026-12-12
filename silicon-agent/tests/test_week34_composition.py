"""Transactional composition/priority plus native-engine smoke; no model network."""
from copy import deepcopy
import sys
from pathlib import Path

import pytest

from silicon_agent.contracts.observation import AgentObservation
from silicon_agent.policies.week34 import Week34Policy


def view(data, tick=200, **own):
    data = deepcopy(data)
    data.update(tick_id=tick, sim_time=tick / 20.)
    data['self'].update(own)
    data['resources'][0]['position'] = [1., 0.]
    return AgentObservation.model_validate(data)


def allied(data, gov):
    data = deepcopy(data)
    data['governance'] = deepcopy(gov)
    data['self']['alliance_id'] = gov['alliance_id']
    return data


def test_losing_rest_preview_does_not_create_pending(source_data):
    policy = Week34Policy()
    first = policy.decide(view(source_data))
    assert first.channel == 'governance' and first.payload['action'] == 'apply'
    assert not policy._sessions[('run-1', 'a')].survival._states
    second = policy.decide(view(source_data, 210))
    assert second.channel == 'physical' and second.payload['type'] == 'REST'
    assert second.tick_id == 210


def test_urgent_refill_before_ordinary_governance(source_data):
    decision = Week34Policy().decide(view(source_data, food=1.))
    assert decision.payload['type'] == 'HARVEST'
    assert decision.reason == 'replenish_food'


def test_nonurgent_refill_waits_for_ordinary_governance(source_data):
    decision = Week34Policy().decide(view(source_data, food=2.))
    assert decision.channel == 'governance'


def test_deadline_vote_before_supply_and_pending_is_not_leaked(source_data, governance_data):
    data = allied(source_data, governance_data)
    data['governance']['alliance']['proposal']['deadline'] = 12.
    policy = Week34Policy(mode='negotiated')
    first = policy.decide(view(data, food=1.))
    assert first.channel == 'governance' and first.payload['action'] == 'vote'
    second = policy.decide(view(data, 210, food=1.))
    assert second.payload['type'] == 'HARVEST'


def test_low_rest_hysteresis_survives_losing_preview(source_data, governance_data):
    data = allied(source_data, governance_data)
    data['governance']['alliance']['proposal']['deadline'] = 12.
    policy = Week34Policy(mode='negotiated')
    assert policy.decide(view(data, stamina=11., food=1.)).payload['action'] == 'vote'
    second = policy.decide(view(data, 210, stamina=25., food=1.))
    assert second.payload['type'] == 'REST'
    assert policy._sessions[('run-1', 'a')].low_rest


def test_positive_quota_truncates_urgent_supply(source_data, governance_data):
    data = allied(source_data, governance_data)
    data['governance']['alliance']['proposal'] = None
    data['governance']['alliance']['remaining_quota']['food'] = .25
    decision = Week34Policy(mode='fixed').decide(view(data, food=1.))
    assert decision.payload['type'] == 'HARVEST'
    assert decision.payload['amount'] == .25
    assert decision.payload['violate_quota'] is False


def test_only_one_command_per_sample_and_no_input_mutation(source_data):
    observation = view(source_data)
    original = observation.model_dump()
    policy = Week34Policy()
    assert policy.decide(observation) is not None
    assert policy.decide(observation) is None
    assert observation.model_dump() == original
    with pytest.raises(ValueError, match='changed observation'):
        policy.decide(view(source_data, food=1.))
    policy.reset()
    assert policy.decide(observation) is not None


def test_busy_finite_can_ask_help_but_not_cancel_or_govern(source_data):
    data = deepcopy(source_data)
    data['resources'] = []
    observation = AgentObservation.model_validate({**data, 'self': {
        **data['self'], 'action': 'HARVEST', 'target_id': 'other', 'food': 1.}})
    result = Week34Policy().decide(observation)
    assert result.channel == 'message' and result.payload['text'] == 'SC3_HELP:food'


def test_threat_beats_urgent_vote_without_consuming_vote(source_data, governance_data):
    data = allied(source_data, governance_data)
    data['governance']['alliance']['proposal']['deadline'] = 12.
    data['animals'] = [dict(id='predator', kind='predator', position=[1., 0.], health_band='healthy')]
    policy = Week34Policy(mode='negotiated')
    result = policy.decide(view(data, food=1.))
    assert result.channel == 'physical' and result.payload['type'] == 'MOVE'
    assert policy._sessions[('run-1', 'a')].governance.ranked_candidates(view(data))


@pytest.mark.parametrize('mode', ['none', 'fixed', 'threshold', 'negotiated'])
def test_native_four_mode_smoke_and_feedback_is_own(mode):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'silicon-civilization-backend'))
    from backend.app.engine.full_runner import RunConfig
    from silicon_agent.integration.week34 import run_week34
    result = run_week34(RunConfig(seed=0, quota_mode=mode, reference_groups=False,
                                 predator=False, drought=False), end_tick=200)
    assert result.snapshot['tick_id'] == 200
    assert len(result.snapshot['agents']) == 12
    assert len(result.diagnostics['agents']) == 12
    assert all(abs(v['balance_error']) < 1e-7 for v in result.snapshot['ledger'].values())
    assert all(row['source'] == 'rule' for row in result.diagnostics['trace'])
