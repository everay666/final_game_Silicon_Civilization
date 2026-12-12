"""Week2 real-backend acceptance: six 600s engineering runs, no LLM or new animals."""
import importlib.util
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parent / 'silicon-civilization-backend'))
spec = importlib.util.spec_from_file_location('week2_verifier', ROOT / 'tools' / 'verify_week2.py')
verifier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verifier)


@pytest.fixture(scope='module')
def suite():
    report = verifier.verify_suite()
    verifier.save_report(report)
    return report


@pytest.mark.parametrize('drought,seed', [(d, s) for d in (False, True) for s in (0, 1, 2)])
def test_twelve_residents_full_duration_real_engine(suite, drought, seed):
    case = next(c for c in suite['cases'] if c['drought'] == drought and c['seed'] == seed)
    assert case['passed'], case
    assert case['final_tick'] == 12000 or case['survivors'] == 0
    assert len(case['decisions_per_agent']) == 12
    assert case['backend_event_counts']['resource_harvested'] > 0
    assert not set(case['decisions']) - {'MOVE', 'HARVEST', 'FETCH_WATER', 'REST', 'IDLE', 'CANCEL'}


def test_same_seed_has_same_events_and_snapshot_with_fresh_sessions():
    first = verifier.verify_case(0, False, end_tick=600)
    second = verifier.verify_case(0, False, end_tick=600)
    assert first == second  # Both backend runs use the SAME run_id='headless'.


def test_personalities_share_information_and_physical_capabilities(source_data):
    from silicon_agent.observation.builder import parse_observation
    from silicon_agent.policies.survival import SurvivalPolicy
    source_data['self'].update(food=0.0, water=0.0)
    source_data['resources'] = [dict(id='water', kind='water', position=[1., 0.],
                                    amount=30., capacity=100., regen_rate=.2)]
    choices = []
    for personality in ('selfish', 'generous', 'fair', 'punisher'):
        source_data['self']['personality'] = personality
        observation = parse_observation(source_data)
        before = observation.model_dump(by_alias=True)
        intent = SurvivalPolicy().decide(observation)
        choices.append(intent.payload.model_dump())
        assert observation.model_dump(by_alias=True) == before
        assert intent.payload.amount == 4.0
    assert all(choice == choices[0] for choice in choices)


def test_animal_behavior_is_original_backend_and_no_agent_policy():
    from backend.app.engine.full_runner import RunConfig, run_headless
    from backend.app.engine.simulation import snapshot
    from silicon_agent.animals.policy import AnimalPolicy
    config = RunConfig(seed=0, drought=False, reference_groups=False, quota_mode='none')
    initial = snapshot(config.create_world('headless', end_tick=40))
    final = run_headless(config, end_tick=40, auto_agents=False)
    assert final['animals'] != initial['animals']
    assert len(final['animals']) == len(initial['animals'])
    # Do not implement another animal authority just to remove a placeholder.
    with pytest.raises(NotImplementedError):
        AnimalPolicy().decide(None)
