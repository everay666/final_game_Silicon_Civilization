"""Fixed script eligibility, no success cursor and strict voting deadline."""
import pytest
from pydantic import ValidationError
from silicon_agent.contracts.mock import MockStep
from silicon_agent.contracts.decisions import Week1IntentError
from silicon_agent.observation.builder import parse_observation
from silicon_agent.policies.mock import MockPolicy


def policy(payload):
    return MockPolicy([MockStep(run_id='run-1', agent_id='a', payload=payload)])


def test_stateless_first_valid_and_copied_script(observation):
    steps = [MockStep(run_id='other', agent_id='a', payload={'action': 'apply', 'target_id': 'b'}),
             MockStep(run_id='run-1', agent_id='a', payload={'action': 'apply', 'target_id': 'boundary'}),
             MockStep(run_id='run-1', agent_id='a', payload={'action': 'apply', 'target_id': 'b'})]
    p = MockPolicy(steps); steps.clear()
    assert p.decide_social(observation) == p.decide_social(observation)
    assert p.decide_social(observation).payload.target_id == 'b'
    assert MockPolicy().decide_social(observation) is None
    assert p.decide(observation).payload.type == 'IDLE'


@pytest.mark.parametrize('distance,allowed', [(3., True), (3.00000001, False), (6., False)])
def test_execution_range_not_visibility_range(distance, allowed, source_data):
    source_data['agents'][0]['position'] = [distance, 0.]
    assert bool(policy({'action': 'apply', 'target_id': 'b'}).decide_social(parse_observation(source_data))) is allowed


@pytest.mark.parametrize('stage,approved,actor,allowed', [
    ('accept', False, 'b', True), ('accept', True, 'b', False),
    ('join', True, 'a', True), ('join', False, 'a', False), ('join', True, 'b', False)])
def test_application_roles_and_approval(stage, approved, actor, allowed, source_data):
    source_data['governance']['applications'] = [dict(id='app', applicant_id=actor, target_id='a' if actor == 'b' else 'b',
                                                    alliance_id=None, approved=approved, expires_at=30.)]
    assert bool(policy({'action': stage, 'application_id': 'app'}).decide_social(parse_observation(source_data))) is allowed


@pytest.mark.parametrize('state', ['cooldown', 'pending', 'busy', 'expired'])
def test_application_revalidation(state, source_data):
    stage = 'join' if state == 'busy' else 'apply'
    payload = {'action': stage, **({'application_id': 'app'} if stage == 'join' else {'target_id': 'b'})}
    if state == 'cooldown': source_data['governance']['cooldown_until'] = 11.
    if state in ('pending', 'busy'):
        source_data['governance']['applications'] = [dict(id='app', applicant_id='a', target_id='b', alliance_id=None, approved=True, expires_at=30.)]
    if state == 'busy': source_data['self']['action'] = 'MOVE'
    if state == 'expired':
        payload = {'action': 'join', 'application_id': 'app'}
        source_data['governance']['applications'] = [dict(id='app', applicant_id='a', target_id='b', alliance_id=None, approved=True, expires_at=10.)]
    assert policy(payload).decide_social(parse_observation(source_data)) is None


@pytest.mark.parametrize('time,allowed', [(14.999, True), (15., False), (15.001, False)])
@pytest.mark.parametrize('vote', ['yes', 'no', 'abstain'])
def test_vote_strictly_before_deadline(time, allowed, vote, source_data, governance_data):
    source_data['sim_time'] = time
    source_data['self']['alliance_id'] = 'alliance-1'; source_data['governance'] = governance_data
    assert bool(policy({'action': 'vote', 'proposal_id': 'proposal-1', 'vote': vote}).decide_social(parse_observation(source_data))) is allowed


def test_dead_and_malformed_are_not_silently_swallowed(source_data):
    source_data['self']['alive'] = False
    with pytest.raises(Week1IntentError): policy({'action': 'apply', 'target_id': 'b'}).decide_social(parse_observation(source_data))
    source_data['self']['alive'] = True
    obs = parse_observation(source_data).model_copy(update={'tick_id': True})
    with pytest.raises(ValidationError): MockPolicy().decide_social(obs)


@pytest.mark.parametrize('old_alliance,target_alliance,old_target,allowed', [
    (None, 'new-alliance', 'b', True), ('new-alliance', 'new-alliance', 'other-member', False),
    (None, None, 'b', False), (None, None, 'other-free', True)])
def test_apply_duplicate_uses_current_target_state(old_alliance, target_alliance, old_target, allowed, source_data):
    source_data['agents'][0]['alliance_id'] = target_alliance
    source_data['governance']['applications'] = [dict(id='old', applicant_id='a', target_id=old_target,
                                                    alliance_id=old_alliance, approved=False, expires_at=30.)]
    assert bool(policy({'action': 'apply', 'target_id': 'b'}).decide_social(parse_observation(source_data))) is allowed
