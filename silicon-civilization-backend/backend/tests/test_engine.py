import unittest

from backend.app.demo import ManualTime
from backend.app.engine.clock import DT, FixedClock
from backend.app.engine.runner import Runner
from backend.app.engine.world import new_demo_world, step


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.time = ManualTime()
        self.runner = Runner(self.time)

    def advance(self, seconds):
        self.time.advance(seconds)
        return self.runner.pump()

    def test_ready_pause_resume_and_speed(self):
        self.advance(1)
        self.assertEqual(self.runner.snapshot()["tick_id"], 0)
        self.runner.start()
        self.advance(0.5)
        before = self.runner.snapshot()
        self.assertEqual(before["tick_id"], 10)
        self.runner.pause()
        self.runner.pause()
        self.advance(10)
        paused = self.runner.snapshot()
        self.assertEqual(paused, dict(before, status="PAUSED"))
        self.runner.resume()
        self.runner.resume()
        self.runner.set_speed(2)
        self.advance(0.5)
        after = self.runner.snapshot()
        self.assertEqual(after["tick_id"], 30)
        self.assertAlmostEqual(after["agents"][0]["position"][0], 3.5)
        self.assertAlmostEqual(after["agents"][1]["position"][1], 18.5)

    def test_speed_change_prices_elapsed_time_at_prior_speed(self):
        self.runner.start()
        self.time.advance(0.25)
        self.runner.set_speed(2)
        self.advance(0.25)
        self.assertEqual(self.runner.snapshot()["tick_id"], 15)
        self.runner.set_speed(0.5)
        self.advance(0.10)
        self.assertEqual(self.runner.snapshot()["tick_id"], 16)

    def test_reset_replaces_run_and_motion(self):
        original = self.runner.snapshot()
        self.runner.start()
        self.runner.set_speed(2)
        self.advance(0.2)
        self.runner.reset()
        reset = self.runner.snapshot()
        self.assertNotEqual(reset["run_id"], original["run_id"])
        self.assertEqual(reset, dict(original, run_id=reset["run_id"]))
        self.advance(10)
        self.assertEqual(self.runner.snapshot(), reset)

    def test_cap_retains_backlog_while_running(self):
        clock = FixedClock(self.time, max_steps=3)
        clock.start()
        self.time.advance(0.5)
        self.assertEqual(clock.take_steps(), 3)
        self.assertEqual(clock.backlog_steps, 7)
        self.assertEqual([clock.take_steps() for _ in range(4)], [3, 3, 1, 0])

    def test_pump_frequency_and_set_speed_do_not_change_same_tick_results(self):
        self.runner.start()
        for _ in range(20):
            self.advance(0.05)
        other_time = ManualTime()
        other = Runner(other_time)
        other.set_speed(2)
        other.start()
        other_time.advance(0.5)
        other.pump()
        self.assertEqual(self.runner.snapshot()["sim_time"], other.snapshot()["sim_time"])
        self.assertEqual(self.runner.snapshot()["agents"], other.snapshot()["agents"])

    def test_headless_arrivals_are_exact_and_emitted_once(self):
        world = new_demo_world("test-run")
        events = [event for _ in range(500) for event in step(world)]
        self.assertEqual([(e.agent_id, e.tick_id) for e in events],
                         [("a02", 360), ("a01", 400)])
        self.assertEqual([a.position for a in world.agents], [(22.0, 4.0), (4.0, 2.0)])
        self.assertEqual([a.action for a in world.agents], [None, None])
        with self.assertRaises(ValueError):
            step(world, 2 * DT)

    def test_finished_world_and_invalid_transitions(self):
        with self.assertRaises(ValueError):
            self.runner.resume()
        with self.assertRaises(ValueError):
            self.runner.set_speed(3)
        self.runner.start()
        for _ in range(600):
            self.advance(1)
        self.assertEqual(self.runner.snapshot()["status"], "FINISHED")
        self.assertEqual(self.runner.snapshot()["tick_id"], 12_000)
        self.advance(10)
        self.assertEqual(self.runner.snapshot()["tick_id"], 12_000)


if __name__ == "__main__":
    unittest.main()
