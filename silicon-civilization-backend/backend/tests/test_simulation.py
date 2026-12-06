import json
import unittest

from backend.app.engine.simulation import (create_world, observation, snapshot, step,
                                           submit_action, trigger_drought)


def run(world, ticks):
    return [event for _ in range(ticks) for event in step(world)]


class SimulationTest(unittest.TestCase):
    def setUp(self):
        self.world = create_world('test', seed=7, drought=False)
        self.world.auto_agents = False
        self.a = self.world.agents['a01']
        self.b = self.world.agents['a02']

    def assertBalanced(self, world):
        for sums in snapshot(world)['ledger'].values():
            self.assertAlmostEqual(sums['balance_error'], 0., places=7)

    def test_v2_defaults_reproducible_and_balanced(self):
        a = create_world('deterministic', 29, end_tick=1300)
        b = create_world('deterministic', 29, end_tick=1300)
        initial = snapshot(a)
        self.assertEqual((len(initial['agents']), len(initial['animals']), len(initial['resources'])), (12, 4, 6))
        self.assertEqual(initial['end_tick'], 1300)
        self.assertNotEqual(snapshot(create_world('deterministic', 30))['agents'], initial['agents'])
        actual = run(a, 1301)
        self.assertEqual(actual, run(b, 1300))
        self.assertEqual(snapshot(a), snapshot(b))
        self.assertEqual(a.sim_time, 65.)
        self.assertTrue(a.finished)
        self.assertTrue(any(e['kind'] == 'resource_harvested' for e in actual))
        self.assertEqual(len({e['event_id'] for e in actual}), len(actual))
        self.assertBalanced(a)
        json.dumps(snapshot(a), allow_nan=False)
        json.dumps(actual, allow_nan=False)

    def test_seeded_contention_does_not_overdraw(self):
        world = self.world
        plant = world.plants['p1']
        self.a.position = self.b.position = plant.position
        for agent in (self.a, self.b):
            submit_action(world, agent.id, {'type': 'HARVEST', 'target_id': plant.id})
        run(world, 39)
        # Move the rest into an unoccupied node, preserving the initial ledger.
        world.plants['p2'].amount += plant.amount - 2
        world.plants['p2'].capacity = 60.
        plant.amount = 2.
        events = step(world)
        harvests = [e for e in events if e['kind'] == 'resource_harvested']
        self.assertEqual(sorted(e['amount'] for e in harvests), [0., 2.])
        self.assertEqual(plant.amount, .05 * .05)
        self.assertBalanced(world)

    def test_move_routes_around_obstacle_and_observation_is_filtered(self):
        world = self.world
        self.a.position = (9.8, 9.)
        self.b.position = (14.2, 9.)
        self.assertNotIn(self.b.id, [a['id'] for a in observation(world, self.a.id)['agents']])
        with self.assertRaisesRegex(ValueError, 'blocked_target'):
            submit_action(world, self.a.id, {'type': 'MOVE', 'target': [12, 9]})
        submit_action(world, self.a.id, {'action': 'move', 'target': list(self.b.position)})
        for _ in range(100):
            previous = self.a.position
            step(world)
            for ob in world.obstacles:
                self.assertFalse(ob.intersects(previous, self.a.position))
        self.assertEqual(self.a.position, self.b.position)
        view = observation(world, self.a.id)
        neighbor = next(a for a in view['agents'] if a['id'] == self.b.id)
        self.assertEqual(set(neighbor), {'id', 'position', 'alliance_id', 'health_band'})
        self.assertEqual(view['self']['food'], self.a.food)
        self.assertIn('governance', view)
        view['self']['position'][0] = 100
        self.assertEqual(self.a.position, (14.2, 9.))

    def test_completion_rechecks_distance_and_strict_validation(self):
        world = self.world
        self.a.position, self.b.position = (5., 5.), (6., 5.)
        payloads = [None, {'type': []}, {'type': 'MOVE', 'target': [float('nan'), 0]},
                    {'type': 'MOVE', 'target': [True, 0]}, {'type': 'GIVE', 'target_id': []},
                    {'type': 'GIVE', 'target_id': self.b.id, 'amount': [], 'resource': 'food'},
                    {'type': 'ATTACK', 'target_id': self.b.id, 'random': 1}]
        for payload in payloads:
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                submit_action(world, self.a.id, payload)
        self.assertEqual(self.a.stamina, 80)
        submit_action(world, self.a.id, {'type': 'ATTACK', 'target_id': self.b.id})
        submit_action(world, self.b.id, {'type': 'MOVE', 'target': [9, 5]})
        events = run(world, 10)
        self.assertTrue(any(e['kind'] == 'action_failed' and e['reason'] == 'out_of_reach' for e in events))
        self.assertEqual(self.b.hp, 100)
        self.b.position = (6., 5.)
        with self.assertRaisesRegex(ValueError, 'cooldown'):
            submit_action(world, self.a.id, {'type': 'ATTACK', 'target_id': self.b.id})

    def test_simultaneous_game_attacks_drop_preserved_supplies(self):
        world = self.world
        self.a.position = (5., 5.)
        self.b.position = (5.5, 5.)
        self.a.hp = self.b.hp = 20.
        for actor, target in ((self.a, self.b), (self.b, self.a)):
            submit_action(world, actor.id, {'type': 'ATTACK', 'target_id': target.id})
        deaths = [e for e in run(world, 10) if e['kind'] == 'death']
        self.assertEqual({(e['agent_id'], e['source_id']) for e in deaths},
                         {(self.a.id, self.b.id), (self.b.id, self.a.id)})
        self.assertEqual(len(world.loot), 2)
        self.assertEqual(self.a.food + self.b.water, 0.)
        self.assertBalanced(world)
        run(world, 2400)
        self.assertEqual(world.loot, {})
        self.assertGreater(snapshot(world)['ledger']['water']['expired'], 0.)
        self.assertBalanced(world)

    def test_give_and_loot_pickup_do_not_create_resources(self):
        world = self.world
        self.a.position = self.b.position = (5., 5.)
        submit_action(world, self.a.id, {'type': 'GIVE', 'target_id': self.b.id, 'resource': 'water', 'amount': 2})
        events = run(world, 10)
        transfer = next(e for e in events if e['kind'] == 'resource_transferred')
        self.assertEqual(transfer['amount'], 2.)
        self.assertAlmostEqual(self.b.water, 8. - 10 * .004)
        self.assertBalanced(world)
        self.b.hp = 20.
        submit_action(world, self.a.id, {'type': 'ATTACK', 'target_id': self.b.id})
        run(world, 10)
        item = next(iter(world.loot.values()))
        submit_action(world, self.a.id, {'type': 'PICKUP', 'target_id': item.id, 'resource': 'water'})
        events = run(world, 20)
        self.assertEqual(sum(e['amount'] for e in events if e['kind'] == 'resource_transferred'), 4.)
        self.assertBalanced(world)

    def test_defense_and_damage_interrupt(self):
        world = self.world
        self.a.position = self.b.position = world.waters['w1'].position
        submit_action(world, self.b.id, {'type': 'FETCH_WATER', 'target_id': 'w1'})
        submit_action(world, self.a.id, {'type': 'ATTACK', 'target_id': self.b.id})
        events = run(world, 10)
        self.assertTrue(any(e['kind'] == 'action_failed' and e['reason'] == 'interrupted_by_damage' for e in events))
        self.assertEqual(self.b.hp, 80)
        run(world, 30)
        submit_action(world, self.b.id, {'type': 'DEFEND'})
        submit_action(world, self.a.id, {'type': 'ATTACK', 'target_id': self.b.id})
        run(world, 10)
        self.assertEqual(self.b.hp, 70)

    def test_fractional_starvation_and_drought_boundaries(self):
        world = self.world
        self.a.position = (5., 12.)
        self.b.water += self.a.water - .002  # preserve the initial ledger
        self.a.water = .002
        trigger_drought(world, 2)
        with self.assertRaisesRegex(ValueError, 'overlaps'):
            trigger_drought(world, 3)
        before = world.waters['w1'].amount
        events = step(world)
        self.assertTrue(world.drought)
        self.assertEqual(next(e for e in events if e['kind'] == 'drought_started')['tick_id'], 0)
        self.assertAlmostEqual(self.a.hp, 99.975)
        self.assertAlmostEqual(world.waters['w1'].amount - before, .01)
        events = step(world)
        self.assertFalse(world.drought)
        self.assertEqual(next(e for e in events if e['kind'] == 'drought_ended')['tick_id'], 2)
        step(world)
        self.assertAlmostEqual(world.waters['w1'].amount - before, .05)
        self.assertBalanced(world)

    def test_natural_drought_timing_and_overlap_rejection(self):
        world = create_world('dry', 0, end_tick=6001)
        world.auto_agents = False
        self.assertEqual(world.drought_windows[0][:2], (3600, 6000))
        with self.assertRaisesRegex(ValueError, 'overlaps'):
            trigger_drought(world, 3601)
        trigger_drought(world, 3600)  # adjacent scheduled event is legal
        self.assertEqual(world.drought_windows[0], (0, 3600, 'manual'))

    def test_hunting_adds_only_explicit_ledger_food(self):
        world = self.world
        animal = world.animals['h1']
        animal.hp = 20.
        self.a.position = animal.position
        submit_action(world, self.a.id, {'type': 'HUNT', 'target_id': animal.id})
        # Animal may move at most 1.2 m before the 0.8 s strike.
        events = run(world, 16)
        self.assertFalse(animal.alive)
        self.assertEqual(next(e for e in events if e['kind'] == 'death')['reason'], 'hunting')
        self.assertEqual(next(iter(world.loot.values())).food, 6.)
        self.assertEqual(snapshot(world)['ledger']['food']['hunted'], 6.)
        self.assertBalanced(world)

    def test_alliance_quota_limits_physical_action_and_records_excess(self):
        world = self.world
        self.a.position = self.b.position = world.plants['p1'].position
        gov = world.governance
        gov.submit(world, self.a.id, {'action': 'apply', 'target_id': self.b.id})
        application = gov.observation(world, self.b.id)['applications'][0]['id']
        gov.submit(world, self.b.id, {'action': 'accept', 'application_id': application})
        gov.submit(world, self.a.id, {'action': 'join', 'application_id': application})
        with self.assertRaisesRegex(ValueError, 'busy'):
            submit_action(world, self.a.id, {'type': 'MOVE', 'target': [5, 5]})
        run(world, 10)
        alliance_id = gov.membership(self.a.id)
        self.assertEqual(snapshot(world)['agents'][0]['alliance_id'], alliance_id)
        self.assertEqual(gov.membership(self.b.id), alliance_id)
        gathered = []
        events = []
        for violate in (False, False, True):
            submit_action(world, self.a.id, {'type': 'HARVEST', 'target_id': 'p1', 'violate_quota': violate})
            recent = run(world, 40)
            events.extend(recent)
            gathered.append(next(e['amount'] for e in recent if e['kind'] == 'resource_harvested'))
        self.assertEqual(gathered, [3., 1., 3.])
        self.assertEqual(sum(e['kind'] == 'quota_violation' for e in events), 1)
        self.assertEqual(len(observation(world, self.b.id)['governance']['evidence']), 1)
        self.assertBalanced(world)


if __name__ == '__main__':
    unittest.main()
