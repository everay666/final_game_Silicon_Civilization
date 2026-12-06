import unittest

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.app.demo import ManualTime
from backend.app.main import create_app


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.clock = ManualTime()
        self.client = self.enterContext(TestClient(create_app(self.clock)))
        self.state = self.current()

    def current(self):
        return self.client.get("/api/runs/current").json()

    def control(self, state, action, command_id=None, **extra):
        return self.client.post(f"/api/runs/{state['run_id']}/control", json={
            "command_id": command_id or action,
            "expected_version": state["control_version"], "action": action, **extra,
        })

    def test_acceptance_page_and_script_are_served(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn('id="verify"', response.text)
        script = self.client.get("/acceptance-assets/page.js")
        self.assertEqual(script.status_code, 200)
        self.assertIn("/ws/runs/current", script.text)

    def test_health_and_active_snapshot(self):
        self.assertEqual(self.client.get("/api/health").json(), {"status": "ok"})
        self.assertEqual(self.state["status"], "READY")
        self.assertEqual(self.state, self.client.get(f"/api/runs/{self.state['run_id']}/snapshot").json())
        self.assertEqual(self.client.get("/api/runs/missing/snapshot").status_code, 404)

    def test_http_and_ws_share_pause_and_reset_state(self):
        with self.client.websocket_connect("/ws/runs/current") as ws:
            self.assertEqual(ws.receive_json(), {"type": "snapshot", "snapshot": self.state})
            start = self.control(self.state, "start").json()
            self.assertEqual(start["type"], "control_ack")
            self.assertEqual(ws.receive_json()["snapshot"], start["snapshot"])
            self.clock.advance(0.25)
            moving = ws.receive_json()["snapshot"]
            self.assertEqual(moving["tick_id"], 5)
            self.assertAlmostEqual(moving["agents"][0]["position"][0], 2.25)

            paused = self.control(moving, "pause").json()["snapshot"]
            self.clock.advance(10)
            self.assertEqual(ws.receive_json()["snapshot"], paused)
            self.assertEqual(self.current(), paused)
            self.assertEqual(paused["tick_id"], 5)
            resume = self.control(paused, "resume").json()["snapshot"]
            self.assertEqual(ws.receive_json()["snapshot"], resume)
            self.assertEqual(resume["tick_id"], 5)

            reset = self.client.post(f"/api/runs/{resume['run_id']}/reset", json={
                "command_id": "reset", "expected_version": resume["control_version"]})
            self.assertEqual(reset.status_code, 200)
            replacement = reset.json()["snapshot"]
            self.assertNotEqual(replacement["run_id"], resume["run_id"])
            self.assertEqual((replacement["status"], replacement["tick_id"]), ("READY", 0))
            self.assertEqual(ws.receive_json()["snapshot"], replacement)
            self.assertEqual(self.control(resume, "pause", "old-run").status_code, 404)

    def test_retries_stale_versions_and_invalid_payloads(self):
        self.assertEqual(self.control(self.state, "pause").json()["code"], "invalid_transition")
        first = self.control(self.state, "start")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(self.control(self.state, "start").json(), first.json())
        self.assertEqual(self.control(self.state, "pause", "start").json()["code"], "command_id_reused")
        self.assertEqual(self.control(self.state, "pause").json()["code"], "stale_control_version")
        current = self.current()
        for value in (3, True, "2"):
            self.assertEqual(self.control(current, "set_speed", speed=value).status_code, 422)
        self.assertEqual(self.control(current, "set_speed", speed=2).json()["snapshot"]["speed"], 2.0)

    def test_unknown_websocket_run_closes(self):
        with self.client.websocket_connect("/ws/runs/missing") as ws:
            with self.assertRaises(WebSocketDisconnect) as error:
                ws.receive_json()
            self.assertEqual(error.exception.code, 1008)
