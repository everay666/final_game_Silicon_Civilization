"""Offline W3 acceptance against the authoritative sibling engine.

Fixtures construct isolated worlds only; no running user world is changed and no
network/model is used. Policies receive local observations + projected own events,
not World, snapshots or global event lists. Composition is tested separately.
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
from backend.app.engine.messages import send_message
from silicon_agent.contracts.week2 import MovePayload, OwnFeedback
from silicon_agent.contracts.week3 import GivePayload, HelpPayload
from silicon_agent.observation.builder import parse_observation
from silicon_agent.social.sharing import SharingPolicy
from silicon_agent.social.threat import ThreatPolicy
from silicon_agent.social.trust import TrustPolicy


@pytest.fixture
def world():
    w = sim.create_world('w3-isolated', seed=7, quota_mode='none', drought=False)
    w.auto_agents = False
    w.obstacles = ()
    w.animals = {}
    for agent in w.agents.values():
        agent.position = (23., 23.)
    a, b = list(w.agents.values())[:2]
    a.position, b.position = (1., 1.), (2., 1.)
    a.food = a.water = 10.
    a.personality = 'fair'
    b.food, b.water = .5, 2.
    return w, a, b


def local(world, agent):
    return parse_observation(sim.observation(world, agent.id))


def project_own(policy, intent, events):
    # Tests alone inspect engine events; this is the same minimal own DTO as Week2.
    for event in events:
        if event.get('agent_id') != intent.agent_id or event['kind'] not in (
                'action_started', 'action_completed', 'action_failed'):
            continue
        policy.feedback(OwnFeedback(run_id=intent.run_id, agent_id=intent.agent_id,
                                    tick_id=event['tick_id'], event_id=event['event_id'],
                                    kind=event['kind'], action=event.get('action'),
                                    target_id=event.get('target_id'), reason=event.get('reason')))


def test_actual_local_help_give_transfer_and_read_only_trust(world):
    w, donor, recipient = world
    requests, giving = SharingPolicy(), SharingPolicy()
    before_recipient = local(w, recipient)
    help_intent = requests.peek_help(before_recipient)
    assert isinstance(help_intent.payload, HelpPayload)
    assert help_intent.payload.text == 'SC3_HELP:food'
    requests.mark_attempt(help_intent, w.sim_time)
    send_message(w, recipient.id, help_intent.payload.model_dump())
    obs = local(w, donor)
    give = giving.peek_give(obs)
    assert isinstance(give.payload, GivePayload)
    assert give.payload.target_id == recipient.id
    assert give.request_event_id == obs.messages[-1].event_id
    assert giving.peek_give(obs) == give  # Suggestions do not transfer/deduplicate.
    donor_before, recipient_before = donor.food, recipient.food
    giving.mark_attempt(give, w.sim_time)
    sim.submit_action(w, donor.id, give.payload.model_dump())
    project_own(giving, give, w._pending)
    assert donor.food == donor_before and recipient.food == recipient_before
    for _ in range(10):
        events = sim.step(w)
        project_own(giving, give, events)
    assert donor.food == pytest.approx(donor_before - .05*.5 - 1.)
    assert recipient.food == pytest.approx(recipient_before - .05*.5 + 1.)
    assert donor.food >= 70.*.05 and donor.water >= 70.*.08
    recipient_obs = local(w, recipient)
    authoritative_score = recipient.trust[donor.id]
    assert authoritative_score == 5.
    assert TrustPolicy.score(recipient_obs, donor.id) == authoritative_score
    assert TrustPolicy.score(recipient_obs, 'unknown') == 0.
    assert recipient.trust[donor.id] == authoritative_score
    assert any(e['kind'] == 'resource_transferred' for e in recipient_obs.self_state.memory)
    assert giving.peek_give(local(w, donor)) is None


def test_give_target_invalidated_after_plan_backend_rejects_and_attempt_consumes(world):
    w, donor, recipient = world
    send_message(w, recipient.id, {'scope': 'local', 'text': 'SC3_HELP:water'})
    policy = SharingPolicy()
    intent = policy.peek_give(local(w, donor))
    assert intent is not None
    policy.mark_attempt(intent, w.sim_time)
    recipient.position = (5., 1.)
    with pytest.raises(ValueError, match='out_of_reach'):
        sim.submit_action(w, donor.id, intent.payload.model_dump())
    policy.feedback(OwnFeedback(run_id=w.run_id, agent_id=donor.id, tick_id=w.tick_id,
                               event_id='own-rejection', kind='decision_rejected',
                               reason='out_of_reach'))
    for _ in range(10):
        sim.step(w)
    recipient.position = (2., 1.)
    assert policy.peek_give(local(w, donor)) is None
    assert donor.food == pytest.approx(10. - .05*.5)
    assert donor.water == pytest.approx(10. - .08*.5)


def test_actual_predator_escape_and_three_second_local_clear_history(world):
    w, actor, _ = world
    actor.position = (12., 12.)
    w.animals['p'] = sim.Animal('p', 'predator', (14., 12.), 50.)
    policy = ThreatPolicy()
    obs = local(w, actor)
    intent = policy.peek(obs)
    assert isinstance(intent.payload, MovePayload)
    assert intent.payload.target == (10., 12.)
    policy.mark_attempt(intent, w.sim_time)
    sim.submit_action(w, actor.id, intent.payload.model_dump())
    project_own(policy, intent, w._pending)
    # Controlled threat disappearance; strategy never receives this World change.
    w.animals.pop('p')
    for tick in range(1, 71):
        project_own(policy, intent, sim.step(w))
        if tick % 10 == 0:
            current = local(w, actor)
            assert policy.is_active(current) is (tick < 70)
            if tick == 10:
                assert policy.owns_move(current)
    assert actor.position == (10., 12.)
    assert not policy.owns_move(current)
    assert policy.peek(current) is None  # Fresh survival selection belongs to composition.


def test_actual_damage_authorized_memory_not_witness_or_message_trust(world):
    w, victim, attacker = world
    witness = list(w.agents.values())[2]
    witness.position = (1., 2.)
    # Controlled real engine settlement, not an autonomous attack policy.
    sim._settle_damage(w, {victim.id: [(attacker.id, 20., 'attack')]})
    victim_obs = local(w, victim)
    assert victim.hp == 80.
    assert any(m['kind'] == 'damage' and m.get('amount') == 20.
               for m in victim_obs.self_state.memory)
    assert ThreatPolicy().is_active(victim_obs)
    witness_obs = local(w, witness)
    assert witness_obs.self_state.trust[attacker.id] < 0
    assert not ThreatPolicy().is_active(witness_obs)
    assert all('amount' not in m for m in witness_obs.self_state.memory)
