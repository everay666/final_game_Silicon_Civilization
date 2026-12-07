"""Native local fixtures; never write caches into the teammate backend."""
import sys
import pytest
sys.dont_write_bytecode = True


@pytest.fixture
def source_data():
    return dict(run_id='run-1', tick_id=200, sim_time=10., self=dict(
        id='a', position=[0., 0.], personality='fair', alive=True, hp=100., stamina=80.,
        food=6., water=7., alliance_id=None, action='IDLE', target_id=None, action_progress=None,
        memory=[{'kind': 'authorized', 'custom': {'items': [1, '原文']}}], trust={'b': .5}),
        governance=dict(alliance_id=None, alliance=None, applications=[], evidence=[], cooldown_until=0.),
        messages=[dict(event_id='m-1', sender_id='remote', scope='alliance', text='原文 <保留>', sim_time=9.)],
        agents=[dict(id='b', position=[1., 0.], health_band='healthy', alliance_id=None),
                dict(id='boundary', position=[6., 0.], health_band='hurt', alliance_id=None)],
        resources=[dict(id='plant', kind='plant', position=[0., 6.], amount=12.5, capacity=100., regen_rate=.2)],
        animals=[], loot=[])


@pytest.fixture
def governance_data():
    return dict(alliance_id='alliance-1', applications=[], evidence=[], cooldown_until=0., alliance=dict(
        id='alliance-1', members=['a', 'b'], quotas={'food': 4, 'water': 4}, founded_at=0.,
        next_meeting_at=60., no_attack=True, no_rob=True, remaining_quota={'food': 4., 'water': 3.},
        proposal=dict(id='proposal-1', kind='quota', proposer_id='a', deadline=15., target_id=None,
                      resource='food', quota=6, eligible=['a', 'b'], votes_cast=0)))


@pytest.fixture
def observation(source_data):
    from silicon_agent.observation.builder import parse_observation
    return parse_observation(source_data)
