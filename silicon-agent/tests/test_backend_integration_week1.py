"""Offline real-engine/service/bridge integration; no backend main import or file writes."""
import asyncio
from contextlib import suppress
from pathlib import Path
import sys
import pytest

BACKEND = Path(__file__).resolve().parents[2] / 'silicon-civilization-backend'
if not BACKEND.is_dir():
    pytest.skip('authoritative sibling backend is required for real integration', allow_module_level=True)
sys.dont_write_bytecode = True
sys.path.insert(0, str(BACKEND))
from backend.app.engine import simulation as sim
from backend.app.engine.full_runner import RunConfig, run_headless
from backend.app.service import Command, SimulationService
from backend.app.policy_bridge import PolicyBridge
from silicon_agent.contracts.mock import MockStep
from silicon_agent.integration.engine import EngineAdapter, BackendObservationReader
from silicon_agent.integration.api import build_decision_request
from silicon_agent.observation.builder import parse_observation, build_observation
from silicon_agent.policies.mock import MockPolicy


def adapter(world, agent, payload):
    return EngineAdapter(MockPolicy([MockStep(run_id=world.run_id, agent_id=agent, payload=payload)]))


@pytest.fixture
def world():
    w = sim.create_world('integration', seed=7, quota_mode='negotiated', drought=False)
    w.auto_agents = False; w.obstacles = []
    ids = list(w.agents)
    for i, a in enumerate(w.agents.values()): a.position = (30. + i, 30.)
    w.agents[ids[0]].position = (1., 1.); w.agents[ids[1]].position = (2., 1.)
    return w


def send(world, agent, payload):
    decisions = adapter(world, agent, payload).headless_policy(sim.observation(world, agent))
    assert len(decisions) == 1 and decisions[0][0] == 'governance'
    return world.governance.submit(world, agent, decisions[0][1])


def form(world):
    a, b = list(world.agents)[:2]
    app = send(world, a, {'action': 'apply', 'target_id': b})['application_id']
    send(world, b, {'action': 'accept', 'application_id': app})
    assert send(world, a, {'action': 'join', 'application_id': app})['pending']
    for _ in range(10): sim.step(world)
    assert world.governance.membership(a) == world.governance.membership(b) is not None
    return a, b


def test_native_actual_observation_and_formation(world):
    a, b = form(world)
    raw = sim.observation(world, a)
    reader = BackendObservationReader(lambda run, who: sim.observation(world, who), world.run_id)
    assert build_observation(reader, a).model_dump(mode='json', by_alias=True) == raw
    assert set(parse_observation(raw).governance.alliance.members) == {a, b}


def test_backend_los_and_exact_resource_amounts(world):
    a, b = list(world.agents)[:2]
    world.agents[b].position = (7., 1.)
    node = next(iter(world.plants.values())); node.position = (1., 2.); node.amount = 12.345
    raw = sim.observation(world, a)
    assert b in {item.id for item in parse_observation(raw).agents}
    assert next(item for item in parse_observation(raw).resources if item.id == node.id).amount == 12.345
    world.obstacles = [sim.Obstacle(3., .5, 1., 1.)]
    assert b not in {item.id for item in parse_observation(sim.observation(world, a)).agents}


def test_real_vote_result_and_strict_deadline(world):
    a, b = form(world)
    world.governance.submit(world, a, {'action': 'propose', 'kind': 'quota', 'resource': 'food', 'quota': 6})
    meeting = world.governance.snapshot()[0]['next_meeting_at']
    world.tick_id = round(meeting * 20); world.governance.advance(world)
    proposal = sim.observation(world, a)['governance']['alliance']['proposal']
    assert proposal['kind'] == 'quota'
    for agent in (a, b): send(world, agent, {'action': 'vote', 'proposal_id': proposal['id'], 'vote': 'yes'})
    world.tick_id = round(proposal['deadline'] * 20)
    late = {'action': 'vote', 'proposal_id': proposal['id'], 'vote': 'no'}
    assert adapter(world, a, late).headless_policy(sim.observation(world, a)) == ()
    with pytest.raises(ValueError): world.governance.submit(world, a, late)
    world.governance.advance(world)
    assert world.governance.snapshot()[0]['quotas']['food'] == 6


def test_default_empty_adapter_preserves_real_fallback():
    config = RunConfig(seed=3, drought=False, reference_groups=False)
    baseline = run_headless(config, end_tick=40)
    adapted = run_headless(config, end_tick=40, policy=EngineAdapter().headless_policy)
    # Run IDs and event IDs differ, but authoritative physical agent states must match.
    assert baseline['agents'] == adapted['agents']
    assert any(a['action'] != 'IDLE' for a in adapted['agents'] if a['alive'])


def test_existing_service_and_policy_bridge_accept_adapter():
    async def scenario():
        service = SimulationService(now_ns=lambda: 0, config=RunConfig(quota_mode='negotiated', drought=False, reference_groups=False))
        w = service._runner.world  # Fixture setup only; policy never receives this reference.
        a, b = list(w.agents)[:2]; w.obstacles = []
        w.agents[a].position = (1., 1.); w.agents[b].position = (2., 1.)
        owner = asyncio.create_task(service.run()); bridge = PolicyBridge(service)
        async def command(name, **kw):
            return await service.submit(Command(w.run_id, name, service.snapshot['control_version'], kw.pop('action'), **kw))
        try:
            await command('start', action='start')
            result = await bridge.schedule(a, adapter(w, a, {'action': 'apply', 'target_id': b}).governance_adapter)
            assert result['type'] == 'control_ack'
            app = service.observation(w.run_id, b)['governance']['applications'][0]
            obs = parse_observation(service.observation(w.run_id, b))
            intent = adapter(w, b, {'action': 'accept', 'application_id': app['id']}).policy.decide_social(obs)
            body = build_decision_request(intent, obs, command_id='accept', expected_version=service.snapshot['control_version'], expires_tick=200)
            cid = body.pop('command_id'); version = body.pop('expected_version')
            ack = await service.submit(Command(w.run_id, cid, version, 'decision', payload=body))
            assert ack['type'] == 'control_ack'
            assert service.observation(w.run_id, a)['governance']['applications'][0]['approved']
        finally:
            await bridge.close(); owner.cancel()
            with suppress(asyncio.CancelledError): await owner
            service.cancel_pending()
    asyncio.run(scenario())


def test_old_free_application_does_not_block_target_new_alliance(world):
    a, b, c = list(world.agents)[:3]
    world.agents[c].position = (2., 2.)
    first = send(world, a, {'action': 'apply', 'target_id': b})['application_id']
    app = send(world, b, {'action': 'apply', 'target_id': c})['application_id']
    send(world, c, {'action': 'accept', 'application_id': app})
    send(world, b, {'action': 'join', 'application_id': app})
    for _ in range(10): sim.step(world)
    assert world.governance.membership(b) is not None
    second = send(world, a, {'action': 'apply', 'target_id': b})['application_id']
    assert second != first


def test_none_mode_empty_quotas_parse_without_invented_defaults(world):
    world.governance.mode = 'none'
    a, _ = form(world)
    view = parse_observation(sim.observation(world, a))
    assert view.governance.alliance.quotas == {}
