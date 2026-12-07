"""Week1 thin adapter acceptance; actual backend has separate integration tests."""
import asyncio
import pytest
from silicon_agent.contracts.mock import MockStep
from silicon_agent.integration.engine import EngineAdapter
from silicon_agent.integration.api import build_decision_request
from silicon_agent.policies.mock import MockPolicy


def test_empty_policy_never_submits_physical_idle(source_data):
    adapter = EngineAdapter()
    assert adapter.headless_policy(source_data) == ()
    assert asyncio.run(adapter.governance_adapter(source_data)) is None


def test_native_governance_and_decisions_body(source_data, observation):
    adapter = EngineAdapter(MockPolicy([MockStep(run_id='run-1', agent_id='a', payload={'action': 'apply', 'target_id': 'b'})]))
    assert adapter.headless_policy(source_data) == (('governance', {'action': 'apply', 'target_id': 'b'}),)
    assert asyncio.run(adapter.governance_adapter(source_data)) == {'action': 'apply', 'target_id': 'b'}
    intent = adapter.policy.decide_social(observation)
    assert build_decision_request(intent, observation, command_id='cmd_1', expected_version=2, expires_tick=300) == dict(
        command_id='cmd_1', expected_version=2, agent_id='a', channel='governance', expires_tick=300,
        payload={'action': 'apply', 'target_id': 'b'})


@pytest.mark.parametrize('changes', [{'expires_tick': 200}, {'expires_tick': 12001}, {'expires_tick': True},
                                    {'expected_version': True}, {'command_id': 'bad id'}])
def test_decisions_body_rejects_invalid_context(changes, observation):
    p = MockPolicy([MockStep(run_id='run-1', agent_id='a', payload={'action': 'apply', 'target_id': 'b'})])
    kwargs = dict(command_id='cmd', expected_version=0, expires_tick=300); kwargs.update(changes)
    with pytest.raises(ValueError): build_decision_request(p.decide_social(observation), observation, **kwargs)
