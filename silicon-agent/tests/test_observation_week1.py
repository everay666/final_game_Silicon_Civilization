"""Local wire, identity and detached nested data; LOS authority is tested on real backend."""
from copy import deepcopy
import pytest
from pydantic import ValidationError
from silicon_agent.contracts.observation import AgentObservation
from silicon_agent.observation.builder import build_observation, parse_observation
from silicon_agent.integration.engine import BackendObservationReader


def test_native_roundtrip_preserves_exact_authorized_data(source_data):
    before = deepcopy(source_data)
    obs = parse_observation(source_data, 'a')
    assert obs.model_dump(mode='json', by_alias=True) == before
    assert AgentObservation.model_validate_json(obs.model_dump_json(by_alias=True)) == obs
    assert obs.resources[0].amount == 12.5 and obs.agents[1].position == (6., 0.)
    assert obs.messages[0].text == '原文 <保留>'
    assert 'contract_version' not in obs.model_dump(by_alias=True)
    source_data['self']['memory'][0]['custom']['items'].append('source mutation')
    assert obs.self_state.memory[0]['custom']['items'] == [1, '原文']
    obs.self_state.memory[0]['custom']['items'].append('policy mutation')
    obs.self_state.trust['b'] = -1.
    assert source_data['self']['trust']['b'] == .5
    assert 'policy mutation' not in source_data['self']['memory'][0]['custom']['items']


@pytest.mark.parametrize('position', [[0.], [0., 1., 2.], [True, 0.], ['0', 1.], [float('inf'), 0.], [0., float('nan')], {'x': 0, 'z': 0}])
def test_bad_positions_fail(position, source_data):
    source_data['self']['position'] = position
    with pytest.raises(ValidationError): parse_observation(source_data)


@pytest.mark.parametrize('field,value', [('tick_id', True), ('tick_id', -1), ('sim_time', float('nan')), ('run_id', ' '), ('schema_version', '1.0'), ('obstacles', [])])
def test_invalid_and_global_shapes_fail(field, value, source_data):
    source_data[field] = value
    with pytest.raises(ValidationError): parse_observation(source_data)


@pytest.mark.parametrize('field', ['food', 'personality', 'memory'])
def test_peers_cannot_smuggle_private_fields(field, source_data):
    source_data['agents'][0][field] = 'private'
    with pytest.raises(ValidationError): parse_observation(source_data)


def test_reader_binding_single_read_and_detachment(source_data):
    calls = []
    def local(run, agent):
        calls.append((run, agent)); return source_data
    reader = BackendObservationReader(local, 'run-1')
    obs = build_observation(reader, 'a')
    assert calls == [('run-1', 'a')]
    assert obs.self_state.id == 'a'
    with pytest.raises(ValueError): build_observation(reader, 'other')
    with pytest.raises(ValueError): build_observation(BackendObservationReader(local, 'other-run'), 'a')
    with pytest.raises(TypeError): parse_observation(None)
