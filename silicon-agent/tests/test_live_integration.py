"""Real API/service/bridge tests for the optional manual integration.

Any private world mutation below is TEST FIXTURE SETUP ONLY. It creates nearby,
stationary eligible actors; unlike the default live natural scene, this is NOT
an assertion that a randomly placed live actor can immediately apply/join.
No packages are installed and no test is invoked by this module itself.
"""
import asyncio
from contextlib import asynccontextmanager
from collections import deque
from pathlib import Path
import sys

import pytest

BACKEND = Path(__file__).resolve().parents[2] / "silicon-civilization-backend"
if not BACKEND.is_dir():
    pytest.skip("sibling authoritative backend is required", allow_module_level=True)
sys.dont_write_bytecode = True
sys.path.insert(0, str(BACKEND))
httpx = pytest.importorskip("httpx", reason="API tests require the backend's httpx test dependency")
from fastapi import FastAPI
from fastapi.testclient import TestClient
from backend.app.main import create_app
from backend.app.engine.full_runner import RunConfig
from silicon_agent.integration.backend_runtime import install
from silicon_agent.integration.engine import EngineAdapter

PREFIX = "/api/agent-integration"


def new_app(**config):
    app = create_app(now_ns=lambda: 0, starting_config=RunConfig(
        quota_mode=config.pop("quota_mode", "negotiated"), drought=False,
        reference_groups=config.pop("reference_groups", False), **config))
    install(app)  # Also works if create_app has already optionally installed it.
    return app


def arrange(service):
    # Fixture-only access: runtime code must never import/access World/_runner.
    world = service._runner.world
    world.auto_agents = False
    world.obstacles = []
    a, b = list(world.agents)[:2]
    for index, actor in enumerate(world.agents.values()):
        actor.position = (30.0 + index, 30.0)
    world.agents[a].position = (1.0, 1.0)
    world.agents[b].position = (2.0, 1.0)
    return a, b


def command(client, action, **extra):
    state = client.get("/api/runs/current").json()
    return client.post(f"/api/runs/{state['run_id']}/control", json={
        "command_id": f"{action}_{state['control_version']}",
        "expected_version": state["control_version"], "action": action, **extra})


def body(run, actor, request_id="step_1", **payload):
    return {"run_id": run, "agent_id": actor, "request_id": request_id, "payload": payload}


@pytest.fixture
def live():
    app = new_app()
    with TestClient(app) as client:
        a, b = arrange(app.state.service)
        assert command(client, "start").status_code == 200
        yield app, client, a, b, client.get("/api/runs/current").json()["run_id"]


def test_install_is_idempotent_and_original_lifespan_still_closes():
    app = new_app()
    before = [route.path for route in app.routes]
    install(app)
    assert [route.path for route in app.routes] == before
    assert before.count(PREFIX + "/status") == 1
    with TestClient(app) as client:
        runtime = app.state.agent_integration_runtime
        state = client.get(PREFIX + "/status").json()
        assert state["installed"] is True
        assert state["mode"] == "week1-manual-mock"
        assert state["automatic"] is state["model"] is False
        assert state["eligible"] is False
        assert state["reason"] == "requires_running_status"
        assert state["allowed_actions"] == ["apply", "accept", "join", "vote"]
        assert state["recent_results"] == []
        assert runtime.service is app.state.service
        assert runtime.bridge is app.state.policy_bridge
        # Read-only status must not consume the existing bridge's budget.
        assert app.state.policy_bridge._issued == 0
        assert client.get(PREFIX + "/status").status_code == 200
        assert app.state.policy_bridge._issued == 0
    assert runtime._closed
    assert runtime._observer.done()
    assert not runtime._owned and not runtime._collectors


def test_real_api_bridge_apply_accept_join_and_existing_observation_ws(live):
    app, client, a, b, run = live
    obs = client.get(f"/api/runs/{run}/agents/{a}/observation").json()
    assert obs["run_id"] == run and b in {item["id"] for item in obs["agents"]}
    applied = client.post(PREFIX + "/steps", json=body(run, a, action="apply", target_id=b))
    assert applied.status_code == 200, applied.text
    result = applied.json()
    assert result["type"] == "mock_step_result"
    assert result["result"]["type"] == "control_ack"
    application = client.get(f"/api/runs/{run}/agents/{b}/observation").json()["governance"]["applications"][0]
    assert application["applicant_id"] == a
    accepted = client.post(PREFIX + "/steps", json=body(
        run, b, "accept_1", action="accept", application_id=application["id"]))
    assert accepted.status_code == 200 and accepted.json()["result"]["type"] == "control_ack"
    joined = client.post(PREFIX + "/steps", json=body(
        run, a, "join_1", action="join", application_id=application["id"]))
    assert joined.status_code == 200 and joined.json()["result"]["type"] == "control_ack"
    # An ack is not fabricated alliance settlement: the original backend owns it.
    assert joined.json()["result"]["decision_result"]["pending"] is True
    with client.websocket_connect(f"/ws/runs/{run}") as ws:
        message = ws.receive_json()
        assert message["type"] == "snapshot"
        assert message["snapshot"]["run_id"] == run
        assert len(message["snapshot"]["agents"]) == 12
        assert message["snapshot"]["end_tick"] == 12000
    assert len(client.get(PREFIX + "/status").json()["recent_results"]) == 3


@pytest.mark.parametrize("payload", [
    {"action": "apply", "target_id": "not_visible"},
    {"action": "accept", "application_id": "missing"},
    {"action": "join", "application_id": "missing"},
    {"action": "vote", "proposal_id": "missing", "vote": "yes"},
])
def test_unsatisfied_local_conditions_preserve_bridge_no_action(live, payload):
    _, client, a, _, run = live
    response = client.post(PREFIX + "/steps", json=body(run, a, **payload))
    assert response.status_code == 200
    assert response.json()["result"] == {"type": "adapter_no_action", "run_id": run, "agent_id": a}


@pytest.mark.parametrize("config,reason", [
    ({"quota_mode": "fixed"}, "requires_negotiated_mode"),
    ({"reference_groups": True}, "reference_groups_must_be_false"),
    ({"scenario": "demo"}, "requires_full_scenario"),
])
def test_ineligible_modes_are_explicit(config, reason):
    app = new_app(**config)
    with TestClient(app) as client:
        assert command(client, "start").status_code == 200
        status = client.get(PREFIX + "/status").json()
        assert not status["eligible"] and status["reason"] == reason
        denied = client.post(PREFIX + "/steps", json=body(status["run_id"], "agent", action="apply", target_id="target"))
        assert denied.status_code == 409 and denied.json()["detail"]["code"] == reason


def test_paused_stale_run_and_changed_body_conflicts(live):
    _, client, a, b, run = live
    original = body(run, a, action="apply", target_id=b)
    first = client.post(PREFIX + "/steps", json=original)
    assert first.status_code == 200
    assert client.post(PREFIX + "/steps", json=original).json() == first.json()
    changed = {**original, "ttl_ticks": 201}
    assert client.post(PREFIX + "/steps", json=changed).status_code == 409
    assert command(client, "pause").status_code == 200
    # Same-run replay is not new admission and must survive a pause.
    assert client.post(PREFIX + "/steps", json=original).json() == first.json()
    conflict = client.post(PREFIX + "/steps", json=changed)
    assert conflict.status_code == 409 and conflict.json()["detail"]["code"] == "request_id_reused"
    denied = client.post(PREFIX + "/steps", json={**original, "request_id": "paused"})
    assert denied.status_code == 409 and denied.json()["detail"]["code"] == "requires_running_status"
    state = client.get("/api/runs/current").json()
    reset = client.post(f"/api/runs/{run}/reset", json={
        "command_id": "reset_manual", "expected_version": state["control_version"]})
    assert reset.status_code == 200
    status = client.get(PREFIX + "/status").json()
    assert status["run_id"] != run and status["recent_results"] == []
    stale = client.post(PREFIX + "/steps", json=original)
    assert stale.status_code == 409 and stale.json()["detail"]["code"] == "stale_run"


@pytest.mark.parametrize("change", [
    {"ttl_ticks": True}, {"ttl_ticks": 0}, {"ttl_ticks": 1201}, {"ttl_ticks": 2.0},
    {"request_id": "bad id"}, {"request_id": "x" * 81}, {"request_id": ""},
    {"payload": {"action": "propose", "kind": "quota"}}, {"agent_id": " "},
    {"payload": {"action": "apply", "target_id": "x", "extra": True}},
])
def test_strict_request_schema(live, change):
    _, client, a, b, run = live
    response = client.post(PREFIX + "/steps", json={**body(run, a, action="apply", target_id=b), **change})
    assert response.status_code == 422


def test_bridge_budget_gate_is_http_409(live):
    app, client, a, b, run = live
    app.state.policy_bridge.per_run = 1
    assert client.post(PREFIX + "/steps", json=body(run, a, action="apply", target_id=b)).status_code == 200
    denied = client.post(PREFIX + "/steps", json=body(run, b, "next", action="apply", target_id=a))
    assert denied.status_code == 409 and denied.json()["detail"]["code"] == "bridge_gate"


@pytest.mark.parametrize("failure", ["raise", "timeout", "invalid"])
def test_adapter_failures_are_visible_and_do_not_kill_service(live, monkeypatch, failure):
    app, client, a, b, run = live

    async def broken(self, raw):
        if failure == "raise":
            raise RuntimeError("fixture adapter fault")
        if failure == "timeout":
            raise TimeoutError("fixture timeout")
        return "not a governance dictionary"

    monkeypatch.setattr(EngineAdapter, "governance_adapter", broken)
    response = client.post(PREFIX + "/steps", json=body(run, a, action="apply", target_id=b))
    expected = {"raise": "adapter_failure", "timeout": "adapter_timeout", "invalid": "adapter_invalid_result"}[failure]
    assert response.status_code == 200 and response.json()["result"]["type"] == expected
    assert client.get("/api/health").json() == {"status": "ok"}
    assert command(client, "pause").status_code == 200
    assert client.get(PREFIX + "/status").json()["recent_results"][-1] == response.json()


def test_concurrent_duplicate_and_ttl_cap(monkeypatch):
    async def scenario():
        app = new_app()
        async with app.router.lifespan_context(app):
            a, b = arrange(app.state.service)
            # Fixture-only near-end positioning; default live remains 600s.
            world = app.state.service._runner.world
            world.tick_id = world.end_tick - 7
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                async def control(action):
                    state = (await client.get("/api/runs/current")).json()
                    return await client.post(f"/api/runs/{state['run_id']}/control", json={
                        "command_id": action, "expected_version": state["control_version"], "action": action})
                assert (await control("start")).status_code == 200
                run = app.state.service.snapshot["run_id"]
                entered, release = asyncio.Event(), asyncio.Event()
                original = EngineAdapter.governance_adapter
                async def delayed(self, raw):
                    entered.set()
                    await release.wait()
                    return await original(self, raw)
                monkeypatch.setattr(EngineAdapter, "governance_adapter", delayed)
                bridge = app.state.policy_bridge
                schedule = bridge.schedule
                calls = []
                def counted(*args, **kwargs):
                    calls.append(kwargs["ttl_ticks"])
                    return schedule(*args, **kwargs)
                monkeypatch.setattr(bridge, "schedule", counted)
                data = body(run, a, action="apply", target_id=b)
                first = asyncio.create_task(client.post(PREFIX + "/steps", json=data))
                await entered.wait()
                second = asyncio.create_task(client.post(PREFIX + "/steps", json=data))
                conflict = await client.post(PREFIX + "/steps", json={**data, "ttl_ticks": 300})
                assert conflict.status_code == 409
                release.set()
                results = await asyncio.gather(first, second)
                assert results[0].status_code == results[1].status_code == 200
                assert results[0].json() == results[1].json()
                assert calls == [7] and bridge._issued == 1
                assert results[0].json()["result"]["snapshot"]["end_tick"] == 12000
    asyncio.run(scenario())


@pytest.mark.parametrize("transition", ["finish", "reset"])
def test_inflight_owned_task_cancelled_and_collected_on_transition(monkeypatch, transition):
    async def scenario():
        app = new_app()
        async with app.router.lifespan_context(app):
            a, b = arrange(app.state.service)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                async def send_control(action):
                    state = (await client.get("/api/runs/current")).json()
                    suffix = "reset" if action == "reset" else "control"
                    data = {"command_id": action, "expected_version": state["control_version"]}
                    if action != "reset":
                        data["action"] = action
                    return await client.post(f"/api/runs/{state['run_id']}/{suffix}", json=data)
                assert (await send_control("start")).status_code == 200
                run = app.state.service.snapshot["run_id"]
                entered = asyncio.Event()
                async def blocked(self, raw):
                    entered.set()
                    await asyncio.Event().wait()
                monkeypatch.setattr(EngineAdapter, "governance_adapter", blocked)
                pending = asyncio.create_task(client.post(PREFIX + "/steps", json=body(run, a, action="apply", target_id=b)))
                await entered.wait()
                assert (await send_control(transition)).status_code == 200
                status = (await client.get(PREFIX + "/status")).json()  # synchronously observes change
                response = await asyncio.wait_for(pending, timeout=2)
                assert response.status_code == 409
                runtime = app.state.agent_integration_runtime
                assert not runtime._owned
                if transition == "reset":
                    assert status["run_id"] != run
                    assert (await client.get(PREFIX + "/status")).json()["recent_results"] == []
                assert (await client.get("/api/health")).status_code == 200
    asyncio.run(scenario())


@pytest.mark.parametrize("target_stays_near", [True, False])
def test_inflight_pause_preserves_original_queue_and_resume_revalidation(monkeypatch, target_stays_near):
    async def scenario():
        app = new_app()
        async with app.router.lifespan_context(app):
            a, b = arrange(app.state.service)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                async def control(action):
                    state = (await client.get("/api/runs/current")).json()
                    return await client.post(f"/api/runs/{state['run_id']}/control", json={
                        "command_id": action, "expected_version": state["control_version"], "action": action})
                assert (await control("start")).status_code == 200
                run = app.state.service.snapshot["run_id"]
                entered, release = asyncio.Event(), asyncio.Event()
                original = EngineAdapter.governance_adapter
                async def delayed(self, raw):
                    entered.set()
                    await release.wait()
                    return await original(self, raw)
                monkeypatch.setattr(EngineAdapter, "governance_adapter", delayed)
                data = body(run, a, action="apply", target_id=b)
                pending = asyncio.create_task(client.post(PREFIX + "/steps", json=data))
                await entered.wait()
                assert (await control("pause")).status_code == 200
                status = (await client.get(PREFIX + "/status")).json()
                assert not status["eligible"] and status["reason"] == "requires_running_status"
                assert not pending.done()
                # A status eligibility read is NOT a cancellation decision.
                runtime = app.state.agent_integration_runtime
                assert runtime._owned and all(not task.cancelled() for task in runtime._owned)
                denied = await client.post(PREFIX + "/steps", json={**data, "request_id": "new_paused"})
                assert denied.status_code == 409
                release.set()
                response = await asyncio.wait_for(pending, 2)
                assert response.status_code == 200
                queued = response.json()
                assert queued["result"]["type"] == "decision_queued"
                assert not (await client.get(f"/api/runs/{run}/agents/{b}/observation")).json()["governance"]["applications"]
                assert (await client.post(PREFIX + "/steps", json=data)).json() == queued
                if not target_stays_near:
                    # TEST FIXTURE ONLY: exercise authority revalidation after
                    # local policy already read its detached observation.
                    app.state.service._runner.world.agents[b].position = (40.0, 40.0)
                assert (await control("resume")).status_code == 200
                applications = (await client.get(f"/api/runs/{run}/agents/{a}/observation")).json()["governance"]["applications"]
                assert bool(applications) is target_stays_near
                events = (await client.get(f"/api/runs/{run}/events")).json()["events"]
                command_id = queued["result"]["command_id"]
                outcomes = [event["kind"] for event in events if event.get("command_id") == command_id]
                assert "decision_queued" in outcomes
                assert ("decision_applied" if target_stays_near else "decision_rejected") in outcomes
                # The replay remains the original bridge acknowledgement, not
                # a synthetic later success or a second bridge submission.
                assert (await client.post(PREFIX + "/steps", json=data)).json() == queued
                assert app.state.policy_bridge._issued == 1
    asyncio.run(scenario())


def test_finished_same_run_replays_success_but_rejects_new_work(live):
    app, client, a, b, run = live
    data = body(run, a, action="apply", target_id=b)
    first = client.post(PREFIX + "/steps", json=data)
    assert first.status_code == 200
    assert command(client, "finish").status_code == 200
    assert not client.get(PREFIX + "/status").json()["eligible"]
    replay = client.post(PREFIX + "/steps", json=data)
    assert replay.status_code == 200 and replay.json() == first.json()
    conflict = client.post(PREFIX + "/steps", json={**data, "ttl_ticks": 201})
    assert conflict.status_code == 409 and conflict.json()["detail"]["code"] == "request_id_reused"
    assert client.post(PREFIX + "/steps", json={**data, "request_id": "new_finished"}).status_code == 409
    assert app.state.policy_bridge._issued == 1


def test_lifespan_assembly_error_is_not_silently_downgraded():
    @asynccontextmanager
    async def missing_dependencies(app):
        yield
    app = FastAPI(lifespan=missing_dependencies)
    install(app)
    with pytest.raises(AttributeError):
        with TestClient(app):
            pass


def test_bounded_cache_and_results(live):
    app, client, a, _, run = live
    runtime = app.state.agent_integration_runtime
    runtime.CACHE_LIMIT = 3
    # Instance limits are small here so this test does not consume the production budget.
    runtime._recent = deque(maxlen=2)
    for index in range(5):
        response = client.post(PREFIX + "/steps", json=body(run, a, f"bounded_{index}", action="apply", target_id="missing"))
        assert response.status_code == 200
    assert len(runtime._cache) == 3
    assert len(client.get(PREFIX + "/status").json()["recent_results"]) == 2


def test_unexpected_bridge_exception_is_visible_not_a_service_crash(live, monkeypatch):
    app, client, a, b, run = live
    def schedule(*args, **kwargs):
        async def broken():
            raise RuntimeError("fixture bridge task fault")
        return asyncio.create_task(broken())
    monkeypatch.setattr(app.state.policy_bridge, "schedule", schedule)
    response = client.post(PREFIX + "/steps", json=body(run, a, action="apply", target_id=b))
    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "bridge_execution_failed"
    assert client.get(PREFIX + "/status").json()["recent_results"][-1]["type"] == "mock_step_error"
    assert command(client, "pause").status_code == 200


def test_observer_cancels_only_integration_owned_tasks():
    async def scenario():
        app = new_app()
        external = None
        async with app.router.lifespan_context(app):
            a, _ = arrange(app.state.service)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                async def control(action):
                    state = (await client.get("/api/runs/current")).json()
                    return await client.post(f"/api/runs/{state['run_id']}/control", json={
                        "command_id": action, "expected_version": state["control_version"], "action": action})
                assert (await control("start")).status_code == 200
                release = asyncio.Event()
                entered = asyncio.Event()
                async def unrelated_adapter(raw):
                    entered.set()
                    await release.wait()
                    return None
                # This task belongs to another bridge client, NOT this module.
                external = app.state.policy_bridge.schedule(a, unrelated_adapter)
                await entered.wait()
                assert (await control("finish")).status_code == 200
                assert not (await client.get(PREFIX + "/status")).json()["eligible"]
                assert not external.done()
                release.set()
                assert (await external)["type"] == "adapter_no_action"
        assert external.done() and not external.cancelled()
    asyncio.run(scenario())


def test_shutdown_collects_pending_manual_work(monkeypatch):
    async def scenario():
        app = new_app()
        pending = None
        async with app.router.lifespan_context(app):
            a, b = arrange(app.state.service)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                state = (await client.get("/api/runs/current")).json()
                assert (await client.post(f"/api/runs/{state['run_id']}/control", json={
                    "command_id": "start", "expected_version": state["control_version"], "action": "start"})).status_code == 200
                entered = asyncio.Event()
                async def blocked(self, raw):
                    entered.set()
                    await asyncio.Event().wait()
                monkeypatch.setattr(EngineAdapter, "governance_adapter", blocked)
                pending = asyncio.create_task(client.post(PREFIX + "/steps", json=body(
                    state["run_id"], a, action="apply", target_id=b)))
                await entered.wait()
                runtime = app.state.agent_integration_runtime
                # Exercise our close independently: the original service remains alive.
                await runtime.close()
                assert (await asyncio.wait_for(pending, 2)).status_code == 409
                assert (await client.get("/api/health")).status_code == 200
                assert not runtime._owned and not runtime._collectors
        assert pending.done()
    asyncio.run(scenario())
