"""The only Week2 backend extension: optional resident fallback, default-compatible."""
from pathlib import Path
import sys
import pytest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'silicon-civilization-backend'))
from backend.app.engine.full_runner import RunConfig, run_headless
from backend.app.engine.simulation import snapshot


def test_default_matches_explicit_true_and_false_keeps_physics():
    config = RunConfig(seed=0, drought=False, reference_groups=False, quota_mode='none')
    default = run_headless(config, end_tick=40)
    assert default == run_headless(config, end_tick=40, auto_agents=True)
    initial = snapshot(config.create_world('headless', end_tick=40))
    disabled = run_headless(config, end_tick=40, auto_agents=False)
    assert disabled['tick_id'] == 40 and disabled['finished']
    assert disabled['agents'] != default['agents']
    assert [a['position'] for a in disabled['agents']] == [a['position'] for a in initial['agents']]
    assert all(a['action'] == 'IDLE' for a in disabled['agents'])
    assert all(a['food'] < 6 and a['water'] < 6 for a in disabled['agents'])
    assert disabled['animals'] != initial['animals']  # Backend wildlife still progresses.
    assert disabled['resources'] != initial['resources']
    assert all(abs(row['balance_error']) < 1e-7 for row in disabled['ledger'].values())


@pytest.mark.parametrize('bad', [0, 1, None, 'false', [], {}])
def test_switch_requires_actual_bool(bad):
    with pytest.raises(ValueError, match='auto_agents must be a boolean'):
        run_headless(RunConfig(), end_tick=1, auto_agents=bad)
