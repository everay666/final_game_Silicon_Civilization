"""W06 bounded offline acceptance, NOT real API or clean-install certification.

Full lifecycle/authority coverage is in test_model_runtime/test_model_lifecycle.
No test here claims formal 4-group experiments, frontend or recorder integration.
"""
from pathlib import Path
from types import SimpleNamespace
import sys

from fastapi.testclient import TestClient

BACKEND = Path(__file__).resolve().parents[3] / "silicon-civilization-backend"
sys.path.insert(0, str(BACKEND))
from backend.app.engine.full_runner import RunConfig
from backend.app.main import create_app
from silicon_agent.contracts.model_runtime import ModelStepRequest
from silicon_agent.contracts.telemetry import LLMCallRecord
from silicon_agent.integration.model_runtime import ModelRuntime
from silicon_agent.llm.prompts import PROMPT_VERSION
from silicon_agent.llm.provider import SDKProvider


def test_versions_and_decision_source_are_traceable_without_widening_old_record():
    runtime = ModelRuntime(SimpleNamespace(snapshot={"run_id": "r"}), None)
    body = ModelStepRequest(run_id="r", agent_id="a", request_id="q")
    runtime.records.stage(body, "planned", sim_time=0., source="code")
    runtime.records.stage(body, "held_paused", sim_time=0., source="llm_fallback", reason_code="timeout")
    rows = runtime.export()["stages"]
    assert {row["schema_version"] for row in rows} == {"model-stages-v2"}
    assert [row["source"] for row in rows] == ["code", "llm_fallback"]
    assert all(row["command_id"] is row["provider_request_id"] is row["model_accepted_at"] is None for row in rows)
    assert PROMPT_VERSION == "governance-choice-v1"
    assert len(LLMCallRecord.model_fields) == 15
    assert runtime.export()["records"] == []  # stages are not invented paid calls


def test_read_only_export_never_replays_network_or_mutates_records():
    runtime = ModelRuntime(SimpleNamespace(snapshot={"run_id": "r"}), None)
    class ForbiddenFacade:
        async def decide(self, **kw):
            raise AssertionError("export is read only")
    runtime.facades["never"] = ForbiddenFacade()
    body = ModelStepRequest(run_id="r", agent_id="a", request_id="q")
    runtime.records.stage(body, "decision_queued", sim_time=0., source="llm", command_id="actual-ack-id")
    first = runtime.export()
    for _ in range(4):
        assert runtime.export() == first
    first["stages"][0]["stage"] = "tampered"
    assert runtime.export()["stages"][0]["stage"] == "decision_queued"
    assert runtime.export()["stages"][0]["model_accepted_at"] is None
    assert runtime.export("different-run")["stages"] == []


def test_default_off_routes_and_failure_examples_without_sdk_calls(monkeypatch):
    async def forbidden(*args, **kwargs):
        raise AssertionError("no network calls are authorized in acceptance")
    monkeypatch.setattr(SDKProvider, "generate", forbidden)
    app = create_app(now_ns=lambda: 0, starting_config=RunConfig(
        quota_mode="negotiated", reference_groups=False, drought=False))
    with TestClient(app) as client:
        status = client.get("/api/agent-integration/model-status").json()
        assert status["automatic"] is status["model"] is False
        old = client.get("/api/agent-integration/status").json()
        assert old["mode"] == "week1-manual-mock"
        state = client.get("/api/runs/current").json()
        started = client.post(f'/api/runs/{state["run_id"]}/control', json={
            "command_id": "acceptance-start", "expected_version": state["control_version"], "action": "start"})
        assert started.status_code == 200
        state = started.json()["snapshot"]
        body = dict(run_id=state["run_id"], agent_id=state["agents"][0]["id"], request_id="preview")
        preview = client.post("/api/agent-integration/model-steps", json=body)
        assert preview.status_code == 200 and preview.json()["source"] == "preview"
        assert preview.json()["bridge_attempts"] == 0
        unconfigured = client.post("/api/agent-integration/model-steps", json={**body, "request_id": "off",
            "mode": "submit", "confirm_network": True})
        assert unconfigured.status_code == 404
        assert unconfigured.json()["detail"]["code"] == "profile_not_configured"
        assert client.post("/api/agent-integration/model-steps", json={**body, "api_key": "not-accepted"}).status_code == 422
        rows = client.get("/api/agent-integration/model-records").json()
        assert rows["records"] == rows["native_usage"] == []
        assert app.state.policy_bridge._issued == 0
