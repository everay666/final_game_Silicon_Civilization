import unittest
from dataclasses import dataclass
from types import SimpleNamespace

from backend.app.engine.governance import Governance


@dataclass
class Agent:
    id: str
    position: tuple[float, float] = (0.0, 0.0)
    alive: bool = True
    food: float = 6
    water: float = 6
    action: object = None


class World:
    run_id = 'fixture'

    def __init__(self, mode):
        self.g = Governance(mode)
        self.agents = {c: Agent(c) for c in 'abcdefgh'}
        self.tick_id = 0
        self.events = []
        self.waters = {'water1': SimpleNamespace(amount=4, capacity=40)}
        self.plants = {'plant1': SimpleNamespace(amount=90, capacity=100)}
        self.locks = {}

    @property
    def sim_time(self):
        return self.tick_id / 20

    def at(self, time):
        tick = round(time * 20)
        assert tick >= self.tick_id
        for self.tick_id in range(self.tick_id + 1, tick + 1):
            self.g.advance(self)

    def emit(self, kind, **data):
        event = dict(data, kind=kind, event_id=f'evt-{len(self.events) + 1}',
                     tick_id=self.tick_id, sim_time=self.sim_time, run_id=self.run_id)
        self.events.append(event)
        return event

    def lock_governance_action(self, agent_id, end_tick):
        if self.agents[agent_id].action not in (None, 'IDLE', 'REST'):
            raise ValueError('agent_busy')
        self.locks[agent_id] = end_tick

    def send(self, agent_id, action, **fields):
        return self.g.submit(self, agent_id, dict(fields, action=action))

    def create(self, a='a', b='b'):
        app = self.send(a, 'apply', target_id=b)['application_id']
        self.send(b, 'accept', application_id=app)
        self.send(a, 'join', application_id=app)
        self.at(self.sim_time + 0.5)
        return self.g.membership(a)

    def begin_meeting(self):
        self.at(self.g.snapshot()[0]['next_meeting_at'])
        return self.g.snapshot()[0]['proposal']

    def approve_admission(self, app_ids):
        # Simultaneous admissions are not bundled: only one item per meeting.
        assert len(app_ids) == 1
        prop = self.begin_meeting()
        for voter in prop['eligible']:
            self.send(voter, 'vote', proposal_id=prop['id'], vote='yes')
        self.at(prop['deadline'])

    def admit(self, entrant):
        app = self.send(entrant, 'apply', target_id='a')['application_id']
        self.approve_admission([app])
        self.send(entrant, 'join', application_id=app)
        self.at(self.sim_time + 0.5)


class GovernanceTest(unittest.TestCase):
    def test_formation_range_action_lock_and_final_revalidation(self):
        w = World('fixed')
        w.agents['b'].position = (3.01, 0)
        with self.assertRaises(ValueError):
            w.send('a', 'apply', target_id='b')
        w.agents['b'].position = (3, 0)
        app = w.send('a', 'apply', target_id='b')['application_id']
        with self.assertRaises(ValueError):
            w.send('c', 'accept', application_id=app)
        w.send('b', 'accept', application_id=app)
        w.agents['a'].action = 'MOVE'
        with self.assertRaises(ValueError):
            w.send('a', 'join', application_id=app)
        w.agents['a'].action = None
        w.send('a', 'join', application_id=app)
        self.assertEqual(w.locks['a'], 10)
        w.at(0.45)
        self.assertIsNone(w.g.membership('a'))
        w.agents['b'].position = (4, 0)
        w.at(0.5)
        # Formation proximity is enforced when the application is FILED; the final
        # join is not re-gated on distance, otherwise an approved pair fails the
        # moment either side walks off to forage.
        self.assertEqual(w.events[-1]['kind'], 'alliance_created')
        self.assertEqual(w.g.snapshot()[0]['members'], ['a', 'b'])

    def test_concurrent_confirmations_single_membership_and_leave_dissolves(self):
        w = World('fixed')
        a = w.send('a', 'apply', target_id='b')['application_id']
        c = w.send('c', 'apply', target_id='b')['application_id']
        for app in [a, c]:
            w.send('b', 'accept', application_id=app)
        w.send('a', 'join', application_id=a)
        w.send('c', 'join', application_id=c)
        w.at(0.5)
        self.assertEqual(w.g.snapshot()[0]['members'], ['a', 'b'])
        self.assertIsNone(w.g.membership('c'))
        w.send('b', 'leave')
        w.at(0.95)
        self.assertIsNotNone(w.g.membership('b'))
        w.at(1.0)
        self.assertEqual(w.g.snapshot(), [])
        with self.assertRaises(ValueError):
            w.send('b', 'apply', target_id='c')
        w.send('a', 'apply', target_id='c')
        w.at(21)
        w.send('b', 'apply', target_id='c')

    def test_application_deadline_and_admission_cap(self):
        w = World('fixed')
        old = w.send('a', 'apply', target_id='b')['application_id']
        # The formation window is three council periods (90 s): a 30 s window was
        # exactly one period and expired before the recipient could ever accept.
        w.at(90)
        with self.assertRaises(ValueError):
            w.send('b', 'accept', application_id=old)
        alliance = w.create()
        for entrant in 'cdef':
            w.admit(entrant)
            self.assertEqual(w.g.membership(entrant), alliance)
        self.assertEqual(w.g.snapshot()[0]['members'], list('abcdef'))
        with self.assertRaises(ValueError):
            w.send('g', 'apply', target_id='a')

    def test_soft_quota_actual_overshoot_reset_and_local_evidence(self):
        w = World('fixed')
        w.create()
        limit = lambda requested, violate=False: w.g.harvest_limit(w, 'a', 'water', requested, violate)
        record = lambda amount, violate=False: w.g.record_harvest(w, 'a', 'water', amount, violate)
        record(3)
        self.assertEqual(limit(3), 1)
        self.assertEqual(limit(3, True), 3)
        record(0.5, True)  # Requested overshoot is not actual overshoot.
        self.assertNotIn('quota_violation', [event['kind'] for event in w.events])
        record(2, True)
        event = w.events[-1]
        self.assertEqual((event['kind'], event['excess'], event['witness_ids']), ('quota_violation', 1.5, ['b']))
        self.assertEqual(w.g.observation(w, 'b')['evidence'][0]['event_id'], event['event_id'])
        self.assertEqual(w.g.observation(w, 'c')['evidence'], [])
        self.assertEqual(limit(3), 0)
        w.at(10.45)
        self.assertEqual(limit(3), 0)
        w.at(10.5)
        self.assertEqual(limit(3), 3)
        with self.assertRaises(ValueError):
            limit(float('nan'))

    def test_vote_strict_majority_and_one_proposal_per_window(self):
        w = World('negotiated')
        w.create()
        p1 = w.send('a', 'propose', kind='quota', resource='water', quota=2)['proposal_id']
        p2 = w.send('b', 'propose', kind='quota', resource='food', quota=6)['proposal_id']
        prop = w.begin_meeting()
        self.assertEqual(prop['id'], p1)
        w.send('a', 'vote', proposal_id=p1, vote='yes')
        with self.assertRaises(ValueError):
            w.send('a', 'vote', proposal_id=p1, vote='yes')
        w.at(prop['deadline'])
        self.assertEqual(w.g.snapshot()[0]['quotas'], {'food': 4, 'water': 4})
        self.assertIn(p2, [e['proposal_id'] for e in w.events if e['kind'] == 'governance_proposal_expired'])
        w.send('a', 'propose', kind='quota', resource='water', quota=2)
        prop = w.begin_meeting()
        for voter in ['a', 'b']:
            w.send(voter, 'vote', proposal_id=prop['id'], vote='yes')
        self.assertEqual(w.g.snapshot()[0]['quotas']['water'], 4)
        w.at(prop['deadline'])
        self.assertEqual(w.g.snapshot()[0]['quotas']['water'], 2)
        self.assertEqual(w.events[-1]['effective_sim_time'], prop['deadline'])

    def test_real_evidence_expulsion_and_target_cannot_vote(self):
        w = World('fixed')
        w.create()
        w.admit('c')
        w.agents['c'].position = (7, 0)
        hostility = w.emit('attack_resolved', agent_id='a', target_id='b')['event_id']
        w.g.record_hostility(w, 'a', 'b', hostility, 'attack')
        with self.assertRaises(ValueError):
            w.send('b', 'propose', kind='expel', target_id='a', evidence_id='fake')
        with self.assertRaises(ValueError):
            w.send('c', 'propose', kind='expel', target_id='a', evidence_id=hostility)
        w.send('b', 'propose', kind='expel', target_id='a', evidence_id=hostility)
        prop = w.begin_meeting()
        with self.assertRaises(ValueError):
            w.send('a', 'vote', proposal_id=prop['id'], vote='no')
        for voter in ['b', 'c']:
            w.send(voter, 'vote', proposal_id=prop['id'], vote='yes')
        w.at(prop['deadline'])
        self.assertEqual(w.g.snapshot()[0]['members'], ['b', 'c'])
        self.assertEqual(w.g.observation(w, 'a')['cooldown_until'], prop['deadline'] + 20)

    def test_death_removes_vote_and_eligible_member(self):
        w = World('negotiated')
        w.create()
        w.admit('c')
        w.send('a', 'propose', kind='quota', resource='food', quota=6)
        prop = w.begin_meeting()
        for voter in ['a', 'c']:
            w.send(voter, 'vote', proposal_id=prop['id'], vote='yes')
        w.agents['c'].alive = False
        w.g.member_removed('c', w)
        w.at(prop['deadline'])
        closed = [e for e in w.events if e['kind'] == 'governance_vote_closed'][-1]
        self.assertEqual((closed['eligible'], closed['yes'], closed['passed']), (['a', 'b'], 1, False))

    def test_none_and_threshold_modes(self):
        w = World('none')
        w.create()
        self.assertEqual(w.g.snapshot()[0]['quotas'], {})
        self.assertEqual(w.g.harvest_limit(w, 'a', 'food', 8, False), 8)
        w = World('threshold')
        w.create()
        with self.assertRaises(ValueError):
            w.send('a', 'propose', kind='quota', resource='food', quota=6)
        w.begin_meeting()
        self.assertEqual(w.g.snapshot()[0]['quotas'], {'food': 6, 'water': 2})
        self.assertEqual([e['source'] for e in w.events if e['kind'] == 'alliance_quota_changed'], ['threshold', 'threshold'])

    def test_rule_amendment_updates_rules_and_emits_an_event(self):
        w = World('negotiated')
        w.create()
        self.assertEqual(w.g.snapshot()[0]['rules']['meeting_period'], 60)
        w.send('a', 'propose', kind='rule', rule='meeting_period', value=30)
        prop = w.begin_meeting()
        for voter in prop['eligible']:
            w.send(voter, 'vote', proposal_id=prop['id'], vote='yes')
        w.at(prop['deadline'])
        self.assertEqual(w.g.snapshot()[0]['rules']['meeting_period'], 30)
        changed = [e for e in w.events if e['kind'] == 'alliance_rule_changed']
        self.assertEqual((changed[-1]['rule'], changed[-1]['new_value']), ('meeting_period', 30))

    def test_rule_quota_synonym_moves_the_authoritative_quota(self):
        w = World('negotiated')
        w.create()
        w.send('a', 'propose', kind='rule', rule='water_quota', value=8)
        prop = w.begin_meeting()
        for voter in prop['eligible']:
            w.send(voter, 'vote', proposal_id=prop['id'], vote='yes')
        w.at(prop['deadline'])
        self.assertEqual(w.g.snapshot()[0]['quotas']['water'], 8)
        self.assertEqual(w.g.snapshot()[0]['rules']['water_quota'], 8)
        self.assertTrue(any(e['kind'] == 'alliance_quota_changed' for e in w.events))

    def test_rule_proposal_rejects_unknown_or_unchanged_values(self):
        w = World('negotiated')
        w.create()
        with self.assertRaises(ValueError):
            w.send('a', 'propose', kind='rule', rule='meeting_period', value=45)
        with self.assertRaises(ValueError):
            w.send('a', 'propose', kind='rule', rule='meeting_period', value=60)  # unchanged
        with self.assertRaises(ValueError):
            w.send('a', 'propose', kind='rule', rule='unknown_rule', value=1)

    def test_two_thirds_rule_requires_a_supermajority(self):
        w = World('negotiated')
        w.create()
        w.admit('c')
        # First, change the vote rule itself (still under simple majority).
        w.send('a', 'propose', kind='rule', rule='vote_rule', value='two_thirds')
        prop = w.begin_meeting()
        for voter in prop['eligible']:
            w.send(voter, 'vote', proposal_id=prop['id'], vote='yes')
        w.at(prop['deadline'])
        self.assertEqual(w.g.snapshot()[0]['rules']['vote_rule'], 'two_thirds')
        # Under two_thirds, 2 of 3 votes is no longer enough.
        w.send('a', 'propose', kind='quota', resource='water', quota=2)
        prop = w.begin_meeting()
        for voter in ['a', 'b']:
            w.send(voter, 'vote', proposal_id=prop['id'], vote='yes')
        w.at(prop['deadline'])
        self.assertEqual(w.g.snapshot()[0]['quotas']['water'], 4)  # unchanged
        closed = [e for e in w.events if e['kind'] == 'governance_vote_closed'][-1]
        self.assertEqual((closed['passed'], closed['reason']), (False, 'no_majority'))
        # Unanimous 3 of 3 passes under two_thirds.
        w.send('a', 'propose', kind='quota', resource='water', quota=2)
        prop = w.begin_meeting()
        for voter in ['a', 'b', 'c']:
            w.send(voter, 'vote', proposal_id=prop['id'], vote='yes')
        w.at(prop['deadline'])
        self.assertEqual(w.g.snapshot()[0]['quotas']['water'], 2)


if __name__ == '__main__':
    unittest.main()
