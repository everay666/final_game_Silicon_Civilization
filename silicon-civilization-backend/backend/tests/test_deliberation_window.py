"""Deliberation window: the authoritative clock waits while a resident thinks."""
import unittest

from fastapi.testclient import TestClient

from backend.app.demo import ManualTime
from backend.app.engine.clock import FixedClock
from backend.app.main import create_app


class ClockFreezeTest(unittest.TestCase):
    def setUp(self):
        self.time = ManualTime()
        self.clock = FixedClock(self.time)
        self.clock.start()

    def test_frozen_clock_advances_nothing_and_never_banks_a_burst(self):
        self.time.advance(0.1)
        self.assertEqual(self.clock.take_steps(), 2)
        self.clock.set_deliberation_frozen(True)
        self.time.advance(5.0)
        self.assertEqual(self.clock.take_steps(), 0)
        self.assertEqual(self.clock.backlog_steps, 0)
        # Unfreezing resumes from now: five frozen seconds are not replayed.
        self.clock.set_deliberation_frozen(False)
        self.assertEqual(self.clock.take_steps(), 0)
        self.time.advance(0.05)
        self.assertEqual(self.clock.take_steps(), 1)

    def test_freeze_is_independent_of_status_and_user_speed(self):
        self.clock.set_speed(2.0)
        self.clock.set_deliberation_frozen(True)
        self.assertEqual(self.clock.status.value, "RUNNING")
        self.assertEqual(self.clock.speed, 2.0)
        self.clock.pause()
        self.clock.set_deliberation_frozen(False)
        self.clock.resume()
        self.time.advance(0.05)
        self.assertEqual(self.clock.take_steps(), 2)  # 0.05s at 2x


class ServicePaceSourceTest(unittest.TestCase):
    def setUp(self):
        self.clock = ManualTime()
        self.client = self.enterContext(TestClient(create_app(self.clock)))
        response = self.client.post("/api/runs", json={
            "scenario": "full", "seed": 5, "quota_mode": "negotiated",
            "drought": False, "reference_groups": False})
        self.assertEqual(response.status_code, 201)
        self.state = response.json()
        self.service = self.client.app.state.service
        # The installed model integration may already register a hint; none here.
        self.service.set_pace_source(None)

    def control(self, action):
        response = self.client.post(f"/api/runs/{self.state['run_id']}/control", json={
            "command_id": f"ctl-{action}", "expected_version": self.state["control_version"],
            "action": action})
        self.assertEqual(response.status_code, 200, response.text)
        self.state = response.json()["snapshot"]

    def current(self):
        return self.client.get("/api/runs/current").json()

    def test_freeze_holds_ticks_and_reports_the_stalled_wall_time(self):
        initial = self.current()["deliberation"]
        self.assertFalse(initial["frozen"])
        self.assertEqual((initial["stalls"], initial["stalled_wall_seconds"]), (0, 0.0))
        thinking = {"value": True}
        self.service.set_pace_source(lambda: thinking["value"])
        self.control("start")
        self.clock.advance(0.5)
        frozen = self.current()
        self.assertEqual(frozen["status"], "RUNNING")
        self.assertTrue(frozen["deliberation"]["frozen"])
        self.assertEqual(frozen["tick_id"], 0)
        # Let real time pass while the residents are still thinking.
        self.clock.advance(2.0)
        self.assertEqual(self.current()["tick_id"], 0)
        thinking["value"] = False
        self.clock.advance(0.5)
        for _ in range(200):
            if self.current()["tick_id"] >= 8:
                break
            self.clock.advance(0.05)
        resumed = self.current()
        self.assertGreaterEqual(resumed["tick_id"], 8)
        self.assertFalse(resumed["deliberation"]["frozen"])
        self.assertEqual(resumed["deliberation"]["stalls"], 1)
        self.assertGreaterEqual(resumed["deliberation"]["stalled_wall_seconds"], 2.0)

    def test_a_broken_hint_cannot_stall_the_authoritative_clock(self):
        def broken():
            raise RuntimeError("synthetic hint failure")
        self.service.set_pace_source(broken)
        self.control("start")
        self.clock.advance(0.5)
        for _ in range(200):
            if self.current()["tick_id"] >= 8:
                break
            self.clock.advance(0.05)
        self.assertGreaterEqual(self.current()["tick_id"], 8)
        self.assertFalse(self.current()["deliberation"]["frozen"])


if __name__ == "__main__":
    unittest.main()
