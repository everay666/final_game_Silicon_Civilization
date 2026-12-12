"""Frozen model wire and prestartup-only trusted injection; no SDK/network."""
from pathlib import Path
import sys

from fastapi.testclient import TestClient

BACKEND = Path(__file__).resolve().parents[2] / "silicon-civilization-backend"
sys.path.insert(0, str(BACKEND))
from backend.app.engine.full_runner import RunConfig
from backend.app.main import create_app
from silicon_agent.integration.backend_runtime import install


class NeverCalled:
    def __init__(self, profile, *, budget):
        self.budget = budget
    async def decide(self, **kw):
        raise AssertionError("preview/status must not call facade")


def app():
    app = create_app(now_ns=lambda: 0, starting_config=RunConfig(
        quota_mode="negotiated", drought=False, reference_groups=False))
    # create_app auto-installs once. A repeated PRESTART install may set trusted
    # injection, but must not register another route/lifespan wrapper.
    install(app, profiles={"offline": object()}, facade_factory=NeverCalled)
    install(app)
    return app


def start(client):
    snapshot = client.get("/api/runs/current").json()
    response = client.post(f'/api/runs/{snapshot["run_id"]}/control', json={
        "command_id": "start", "expected_version": snapshot["control_version"], "action": "start"})
    assert response.status_code == 200
    return response.json()["snapshot"]


def test_status_preview_and_records_are_separate_from_original_manual_wire():
    instance = app()
    assert sum(route.path == "/api/agent-integration/model-status" for route in instance.routes) == 1
    with TestClient(instance) as client:
        model = client.get("/api/agent-integration/model-status").json()
        assert model["profiles"] == ["offline"] and model["automatic"] is False
        assert client.get("/api/agent-integration/status").json()["mode"] == "week1-manual-mock"
        snapshot = start(client)
        own = snapshot["agents"][0]["id"]
        body = {"run_id": snapshot["run_id"], "request_id": "preview", "agent_id": own}
        response = client.post("/api/agent-integration/model-steps", json=body)
        assert response.status_code == 200, response.text
        assert response.json()["mode"] == response.json()["source"] == "preview"
        assert response.json()["bridge_attempts"] == 0
        records = client.get("/api/agent-integration/model-records", params={"request_id": "preview"}).json()
        assert records["records"] == []
        assert records["stages"][0]["schema_version"] == "model-stages-v2"
        assert records["stages"][0]["command_id"] is None
        assert records["stages"][0]["provider_request_id"] is None
        assert client.post("/api/agent-integration/model-steps", json=body).json() == response.json()
        # Profiles/driver/key/path/URL can never be injected over this HTTP wire.
        for key in ("key", "api_key", "env_key", "config_path", "base_url", "driver"):
            rejected = client.post("/api/agent-integration/model-steps", json={**body, key: "secret"})
            assert rejected.status_code == 422
        assert client.post("/api/agent-integration/model-steps", json={**body, "mode": "submit"}).status_code == 422
        unknown = client.post("/api/agent-integration/model-steps", json={**body, "request_id": "unknown",
            "mode": "suggest", "confirm_network": True, "profile": "unknown"})
        assert unknown.status_code == 404
        assert unknown.json()["detail"]["code"] == "profile_not_configured"


def test_default_model_off_does_not_disable_preview_or_old_manual():
    instance = create_app(now_ns=lambda: 0, starting_config=RunConfig(
        quota_mode="negotiated", drought=False, reference_groups=False))
    with TestClient(instance) as client:
        status = client.get("/api/agent-integration/model-status").json()
        assert status["model"] is False and status["profiles"] == []
        assert client.get("/api/agent-integration/status").status_code == 200
        snapshot = start(client)
        body = {"run_id": snapshot["run_id"], "agent_id": snapshot["agents"][0]["id"], "request_id": "x"}
        assert client.post("/api/agent-integration/model-steps", json=body).status_code == 200
        response = client.post("/api/agent-integration/model-steps", json={**body, "request_id": "paid",
            "mode": "submit", "confirm_network": True})
        assert response.status_code == 404
        assert instance.state.policy_bridge._issued == 0
