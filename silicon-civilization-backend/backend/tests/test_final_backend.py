import asyncio
import unittest

from fastapi.testclient import TestClient

from backend.app.demo import ManualTime
from backend.app.engine.full_runner import RunConfig
from backend.app.main import create_app
from backend.app.policy_bridge import PolicyBridge
from backend.app.service import Command, SimulationService


class FinalBackendTest(unittest.TestCase):
    def setUp(self):
        self.clock = ManualTime()
        self.client = self.enterContext(TestClient(create_app(self.clock)))
        self.assertEqual(self.client.post("/api/runs", json={"seed": -1}).status_code, 422)
        load = self.client.post("/api/runs", json={"scenario": "full", "seed": 23,
                               "quota_mode": "negotiated", "drought": False,
                               "personalities": ["fair"] * 12, "reference_groups": False})
        self.assertEqual(load.status_code, 201)
        self.state = load.json()
        self.assertEqual({a["personality"] for a in self.state["agents"]}, {"fair"})

    def send(self, path, command_id, body=None, update=True):
        response = self.client.post(f"/api/runs/{self.state['run_id']}/{path}", json={
            "command_id": command_id, "expected_version": self.state["control_version"], **(body or {})})
        if update and response.is_success and "snapshot" in response.json():
            self.state = response.json()["snapshot"]
        return response

    def test_full_snapshots_record_and_export(self):
        run_id = self.state["run_id"]
        with self.client.websocket_connect("/ws/runs/current") as ws:
            self.assertEqual(len(ws.receive_json()["snapshot"]["agents"]), 12)
            self.assertEqual(self.send("control", "start", {"action": "start"}).status_code, 200)
            self.assertEqual(ws.receive_json()["snapshot"]["status"], "RUNNING")
            self.assertEqual(self.send("events", "drought", {"duration_ticks": 20}).status_code, 200)
            self.clock.advance(0.5)
            while True:
                updated = ws.receive_json()["snapshot"]
                if updated["tick_id"] >= 10:
                    break
            self.assertTrue(updated["drought"])
            self.assertEqual(self.send("events", "again", {"duration_ticks": 20}).status_code, 409)
            self.assertEqual(self.send("control", "finish", {"action": "finish"}).status_code, 200)
            self.assertEqual(self.state["status"], "FINISHED")
        response = self.client.get(f"/api/runs/{run_id}/export")
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response.headers["content-disposition"])
        data = response.json()
        self.assertTrue(any(e["kind"] == "drought_started" for e in data["events"]))
        self.assertEqual(data["summary"]["status"], "FINISHED")
        self.assertEqual(data["dropped_events"], 0)
        self.assertIsNotNone(self.client.get(f"/api/runs/{run_id}/replay?limit=1").json()["next"])
        self.assertEqual(self.send("reset", "reset").status_code, 200)
        self.assertNotEqual(self.state["run_id"], run_id)
        self.assertEqual(self.client.get(f"/api/runs/{run_id}").json()["status"], "FINISHED")

    def test_opt_in_websocket_events_and_no_public_message_body(self):
        with self.client.websocket_connect("/ws/runs/current?events=true") as ws:
            self.assertEqual(ws.receive_json()["type"], "snapshot")
            self.send("control", "start", {"action": "start"})
            response = self.send("decisions", "msg", {
                "agent_id": "a01", "channel": "message", "expires_tick": 60,
                "payload": {"scope": "local", "target_id": "a02", "text": "hello"},
            })
            self.assertEqual(response.status_code, 200)
            for _ in range(6):
                data = ws.receive_json()
                if data["type"] == "events" and any(e["kind"] == "message_sent" for e in data["events"]):
                    self.assertNotIn("hello", str(data))
                    break
            else:
                self.fail("did not receive message event")

    def test_paused_adapter_result_is_applied_only_after_resume(self):
        self.send("control", "start", {"action": "start"})
        self.send("control", "pause", {"action": "pause"})
        run_id = self.state["run_id"]
        before = self.client.get(f"/api/runs/{run_id}/agents/a01/observation").json()
        self.assertTrue(before["agents"] and "food" not in before["agents"][0])
        payload = {"agent_id": "a01", "channel": "governance", "expires_tick": 90,
                   "payload": {"action": "apply", "target_id": "a02"}}
        queued = self.send("decisions", "proposal", payload)
        self.assertEqual(queued.json()["type"], "decision_queued")
        self.clock.advance(20)
        after = self.client.get(f"/api/runs/{run_id}/agents/a01/observation").json()
        self.assertEqual(after, before)
        self.send("control", "resume", {"action": "resume"})
        after = self.client.get(f"/api/runs/{run_id}/agents/a01/observation").json()
        self.assertEqual(after["tick_id"], 0)
        self.assertEqual(after["governance"]["applications"][0]["target_id"], "a02")
        kinds = [e["kind"] for e in self.client.get(f"/api/runs/{run_id}/events").json()["events"]]
        self.assertIn("decision_queued", kinds)
        self.assertIn("decision_applied", kinds)

    def test_reset_invalidates_queued_result(self):
        self.send("control", "start", {"action": "start"})
        self.send("control", "pause", {"action": "pause"})
        old_id = self.state["run_id"]
        old_version = self.state["control_version"]
        body = {"agent_id": "a01", "channel": "governance", "expires_tick": 90,
                "payload": {"action": "apply", "target_id": "a02"}}
        self.send("decisions", "before-reset", body)
        self.send("reset", "new-world")
        repeat = self.client.post(f"/api/runs/{old_id}/decisions", json={
            "command_id": "before-reset", "expected_version": old_version, **body,
        })
        self.assertEqual(repeat.json()["type"], "decision_discarded")
        stale = self.client.post(f"/api/runs/{old_id}/decisions", json={
            "command_id": "never-seen", "expected_version": old_version, **body,
        })
        self.assertEqual(stale.status_code, 404)

    def test_one_request_verifies_the_backend_without_mutating_the_run(self):
        response = self.client.get("/api/acceptance")
        self.assertEqual(response.status_code, 200)
        report = response.json()
        self.assertTrue(report["passed"], report["checks"])
        self.assertGreaterEqual(len(report["checks"]), 7)
        self.assertEqual(self.client.get("/api/runs/current").json(), self.state)


class PolicyBridgeTest(unittest.IsolatedAsyncioTestCase):
    async def test_timeout_does_not_freeze_engine(self):
        clock = ManualTime()
        service = SimulationService(clock, RunConfig(quota_mode="negotiated", reference_groups=False))
        bridge = PolicyBridge(service, concurrency=1, per_run=1, timeout=0.08)
        run = asyncio.create_task(service.run())
        try:
            state = service.snapshot
            await service.submit(Command(state["run_id"], "start", 0, "start"))

            async def slow(view):
                self.assertEqual(view["self"]["id"], "a01")
                await asyncio.sleep(5)

            task = bridge.schedule("a01", slow)
            self.assertIsNone(bridge.schedule("a02", slow))
            clock.advance(0.4)
            await asyncio.sleep(0.04)
            self.assertEqual(service.snapshot["tick_id"], 8)
            self.assertEqual((await task)["type"], "adapter_timeout")
            self.assertIsNone(bridge.schedule("a01", slow))
        finally:
            await bridge.close()
            run.cancel()
            await asyncio.gather(run, return_exceptions=True)

    async def test_default_bridge_lets_many_residents_think_at_once(self):
        # The shipped default must admit every resident concurrently; a 2-lane
        # default would reject the majority with bridge_gate before any call.
        clock = ManualTime()
        service = SimulationService(clock, RunConfig(
            quota_mode="negotiated", reference_groups=False, personalities=("fair",) * 12))
        bridge = PolicyBridge(service)
        self.assertGreaterEqual(bridge.concurrency, 12)
        self.assertEqual(bridge.per_run, 240)
        self.assertEqual(bridge.timeout, 15.0)
        run = asyncio.create_task(service.run())
        gate = asyncio.Event()
        try:
            state = service.snapshot
            await service.submit(Command(state["run_id"], "start", 0, "start"))

            async def blocked(view):
                await gate.wait()
                return None

            tasks = []
            for agent_id in ("a01", "a02", "a03"):
                task = bridge.schedule(agent_id, blocked)
                self.assertIsNotNone(task, f"{agent_id} must obtain a lane")
                tasks.append(task)
            self.assertGreaterEqual(len(bridge._tasks), 3)
            keys = list(bridge._tasks)
            self.assertEqual({key[0] for key in keys}, {state["run_id"]})
            self.assertEqual(len({key[1] for key in keys}), len(keys))
            self.assertEqual(len(set(tasks)), len(tasks))
            gate.set()
            results = await asyncio.gather(*tasks, return_exceptions=True)
            self.assertEqual([result.get("type") for result in results], ["adapter_no_action"] * 3)
        finally:
            gate.set()
            await bridge.close()
            run.cancel()
            await asyncio.gather(run, return_exceptions=True)
