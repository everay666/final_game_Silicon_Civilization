"""Offline real-backend Week4 rule/Mock acceptance, not paid LLM experiments.

Private world access below is isolated fixture arrangement/assertion only. Policies
receive exclusively native parsed local observations. No production world edits.
"""
from pathlib import Path
import sys

import pytest

BACKEND = Path(__file__).resolve().parents[3] / 'silicon-civilization-backend'
if not BACKEND.is_dir():
    pytest.skip('authoritative sibling backend required', allow_module_level=True)
sys.dont_write_bytecode = True
sys.path.insert(0, str(BACKEND))
from backend.app.engine import simulation as sim
from silicon_agent.observation.builder import parse_observation
from silicon_agent.social.governance import GovernancePolicy
from silicon_agent.social.compliance import CompliancePolicy


def local(world, who):
    return parse_observation(sim.observation(world, who))


def submit(world, who, policy, selected=None):
    obs = local(world, who)
    payload = policy.choose(obs) if selected is None else selected
    assert payload is not None
    assert payload in policy.legal_candidates(obs)
    policy.mark_attempt(obs, payload)  # rejection must not refund selected attempts
    return world.governance.submit(world, who, payload)


def advance_to(world, time):
    # Isolated deterministic governance boundary fixture, not autonomous polling.
    world.tick_id = round(time * 20)
    world.governance.advance(world)


def scene(mode='negotiated'):
    world = sim.create_world('week4-acceptance', seed=7, quota_mode=mode, drought=False)
    world.auto_agents = False
    world.obstacles = []
    for i, agent in enumerate(world.agents.values()):
        agent.position = (21. + (i % 2), 21.)
    world.agents['a01'].position = (1., 1.)
    world.agents['a02'].position = (2., 1.)
    world.agents['a01'].personality = 'punisher'
    world.waters['w1'].position = (1., 1.)
    return world, {who: GovernancePolicy(mode=mode) for who in ('a01', 'a02', 'a03')}


def form(world, policies):
    submit(world, 'a01', policies['a01'])
    submit(world, 'a02', policies['a02'])
    for _ in range(10): sim.step(world)
    result = submit(world, 'a01', policies['a01'])
    assert result['pending']
    assert world.governance.membership('a01') is None  # ACK is not completion
    for _ in range(10): sim.step(world)
    assert world.governance.membership('a01') == world.governance.membership('a02') is not None


@pytest.mark.parametrize('mode', ['none', 'fixed', 'threshold', 'negotiated'])
def test_alliance_intents_do_not_write_authoritative_membership(mode):
    world, policies = scene(mode)
    before = world.governance.snapshot()
    candidate = policies['a01'].choose(local(world, 'a01'))
    assert candidate == {'action': 'apply', 'target_id': 'a02'}
    assert world.governance.snapshot() == before
    form(world, policies)
    alliance = local(world, 'a01').governance.alliance
    assert set(alliance.members) == {'a01', 'a02'}
    if mode == 'none':
        assert alliance.quotas == alliance.remaining_quota == {}
        assert CompliancePolicy.allowed_amount(local(world, 'a01'), 'water', 4.) == 4.


def quota_mock_flow(world, policies):
    """Deterministic Mock chooses a safe alternative, not the rule recommendation."""
    alliance = local(world, 'a01').governance.alliance
    meeting = alliance.next_meeting_at
    advance_to(world, meeting - 10)
    obs = local(world, 'a01')
    selected = {'action': 'propose', 'kind': 'quota', 'resource': 'water', 'quota': 2}
    assert selected in policies['a01'].legal_candidates(obs)
    assert policies['a01'].choose(obs)['quota'] == 8  # high local water ratio
    submit(world, 'a01', policies['a01'], selected)
    assert local(world, 'a01').governance.alliance.quotas['water'] == 4
    assert not [p for p in policies['a01'].legal_candidates(local(world, 'a01')) if p['action'] == 'propose']
    advance_to(world, meeting)
    proposal = local(world, 'a01').governance.alliance.proposal
    for who in ('a01', 'a02'):
        obs = local(world, who)
        assert policies[who].choose(obs)['vote'] == 'no'
        selected = {'action': 'vote', 'proposal_id': proposal.id, 'vote': 'yes'}
        submit(world, who, policies[who], selected)
    assert local(world, 'a01').governance.alliance.quotas['water'] == 4
    advance_to(world, proposal.deadline)
    assert local(world, 'a01').governance.alliance.quotas['water'] == 2
    return proposal


def test_proposal_vote_and_effective_rule_flow_with_mock():
    world, policies = scene()
    form(world, policies)
    proposal = quota_mock_flow(world, policies)
    late = {'action': 'vote', 'proposal_id': proposal.id, 'vote': 'yes'}
    assert late not in GovernancePolicy(mode='negotiated').legal_candidates(local(world, 'a01'))
    with pytest.raises(ValueError): world.governance.submit(world, 'a01', late)


def test_native_admission_vote_then_approved_join_rule_flow():
    world, policies = scene()
    form(world, policies)
    world.agents['a03'].position = (1., 2.)  # isolated scenario setup only
    submit(world, 'a03', policies['a03'])
    assert world.governance.membership('a03') is None
    meeting = local(world, 'a01').governance.alliance.next_meeting_at
    advance_to(world, meeting)
    proposal = local(world, 'a01').governance.alliance.proposal
    assert proposal.kind == 'admit'
    for who in ('a01', 'a02'):
        assert policies[who].choose(local(world, who))['vote'] == 'yes'
        submit(world, who, policies[who])
    advance_to(world, proposal.deadline)
    assert policies['a03'].choose(local(world, 'a03'))['action'] == 'join'
    submit(world, 'a03', policies['a03'])
    assert world.governance.membership('a03') is None
    for _ in range(10): sim.step(world)
    assert set(local(world, 'a03').governance.alliance.members) == {'a01', 'a02', 'a03'}


def test_quota_is_not_a_physical_barrier_and_evidence_is_real():
    world, policies = scene()
    form(world, policies)
    quota_mock_flow(world, policies)
    # Controlled native violation is a TEST ONLY, never an autonomous choice.
    world.agents['a02'].position = world.waters['w1'].position
    world.agents['a02'].water = 0.
    action = {'type': 'FETCH_WATER', 'target_id': 'w1', 'amount': 4.}
    guarded = CompliancePolicy().constrain_payload(local(world, 'a02'), action)
    assert guarded['amount'] == 2. and guarded['violate_quota'] is False
    sim.submit_action(world, 'a02', guarded)
    events = [event for _ in range(30) for event in sim.step(world)]
    assert any(e['kind'] == 'resource_harvested' and e['amount'] == 2. for e in events)
    assert CompliancePolicy().constrain_payload(local(world, 'a02'), action) is None
    sim.submit_action(world, 'a02', dict(action, violate_quota=True))
    events = [event for _ in range(30) for event in sim.step(world)]
    violations = [e for e in events if e['kind'] == 'quota_violation']
    assert violations
    authorized = local(world, 'a01').governance.evidence
    assert any(e.event_id == violations[0]['event_id'] and e.offender_id == 'a02' for e in authorized)
    with pytest.raises(ValueError):
        world.governance.submit(world, 'a01', dict(action='propose', kind='expel',
                                                 target_id='a02', evidence_id='invented'))
    meeting = local(world, 'a01').governance.alliance.next_meeting_at
    advance_to(world, meeting - 10)
    selected = policies['a01'].choose(local(world, 'a01'))
    assert selected['kind'] == 'expel' and selected['evidence_id'] in {e.event_id for e in authorized}
    submit(world, 'a01', policies['a01'])
    advance_to(world, meeting)
    proposal = local(world, 'a01').governance.alliance.proposal
    assert proposal.kind == 'expel' and 'a02' not in proposal.eligible
    assert policies['a01'].choose(local(world, 'a01'))['vote'] == 'yes'
    submit(world, 'a01', policies['a01'])
    advance_to(world, proposal.deadline)
    assert world.governance.membership('a02') is None
    # This is controlled mechanics validation, not autonomous violation/effect evidence.
