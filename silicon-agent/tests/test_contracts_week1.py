"""Native payload shapes and explicit context validation."""
import pytest
from pydantic import ValidationError
from silicon_agent.contracts.decisions import SocialIntent, validate_week1_intent, Week1IntentError
from silicon_agent.contracts.mock import MockStep
from silicon_agent.policies.mock import MockPolicy


@pytest.mark.parametrize('payload', [
    {'action': 'apply', 'target_id': 'b'}, {'action': 'accept', 'application_id': 'app'},
    {'action': 'join', 'application_id': 'app'},
    *[{'action': 'vote', 'proposal_id': 'p', 'vote': vote} for vote in ('yes', 'no', 'abstain')]])
def test_native_step_roundtrip(payload):
    step = MockStep(run_id='run-1', agent_id='a', payload=payload)
    assert step.payload.model_dump() == payload
    assert MockStep.model_validate_json(step.model_dump_json()) == step


@pytest.mark.parametrize('payload', [
    {'action': 'create_alliance', 'target_id': 'b'}, {'action': 'apply', 'target_id': ' '},
    {'action': 'apply', 'target_id': True}, {'action': 'apply', 'target_id': 'b', 'alliance_id': 'fake'},
    {'action': 'join'}, {'action': 'vote', 'proposal_id': 'p', 'vote': True},
    {'action': 'vote', 'proposal_id': 'p', 'vote': 'YES'}])
def test_bad_scripts_fail_not_fake_no_action(payload):
    with pytest.raises(ValidationError): MockStep(run_id='run-1', agent_id='a', payload=payload)


@pytest.mark.parametrize('changes', [{'run_id': 'other'}, {'agent_id': 'b'}, {'tick_id': 199}])
def test_context_binding(changes, observation):
    intent = SocialIntent(run_id='run-1', agent_id='a', tick_id=200, payload={'action': 'apply', 'target_id': 'b'})
    with pytest.raises(Week1IntentError): validate_week1_intent(intent.model_copy(update=changes), observation)


def test_revalidates_model_copy_type_bypass(observation):
    intent = MockPolicy().decide(observation)
    with pytest.raises(ValidationError): validate_week1_intent(intent.model_copy(update={'tick_id': True}), observation)
    with pytest.raises(ValidationError): validate_week1_intent(intent.model_copy(update={'payload': {'type': 'DEAD'}}), observation)
    with pytest.raises(TypeError): validate_week1_intent({}, observation)


@pytest.mark.parametrize('field,value', [('tick_id', True), ('sim_time', float('nan')), ('sim_time', None),
                                        ('alive', 'false'), ('hp', 'bad'), ('hp', None)])
@pytest.mark.parametrize('construction', ['copy', 'construct'])
def test_public_validation_and_body_builder_recheck_observation(field, value, construction, observation):
    from silicon_agent.integration.api import build_decision_request
    if field in ('alive', 'hp'):
        own = observation.self_state.model_copy(update={field: value})
        changes = {'self_state': own}
    else: changes = {field: value}
    if construction == 'copy': bad = observation.model_copy(update=changes)
    else:
        values = {name: getattr(observation, name) for name in type(observation).model_fields}
        values.update(changes); bad = type(observation).model_construct(**values)
    intent = SocialIntent(run_id='run-1', agent_id='a', tick_id=200, payload={'action': 'apply', 'target_id': 'b'})
    with pytest.raises(ValidationError): validate_week1_intent(intent, bad)
    with pytest.raises(ValidationError): build_decision_request(intent, bad, command_id='cmd', expected_version=0, expires_tick=300)
