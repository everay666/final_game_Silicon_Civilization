"""Offline settings API tests: synthetic temp profiles, local TestClient only.

The api_key is write-only: no GET response, error body or persisted projection
may expose it. Reconfigure validates and rebuilds the facade without any SDK
construction/network call.
"""
from __future__ import annotations

import json
from contextlib import asynccontextmanager

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from silicon_agent.integration import startup

SECRET = "sk-SETTINGS-SECRET-MUST-NOT-LEAK"


@asynccontextmanager
async def empty_lifespan(app):
    yield


class StubService:
    def __init__(self):
        self.snapshot = {"run_id": "run-settings", "status": "READY", "scenario": "full",
                         "quota_mode": "negotiated", "reference_groups": False,
                         "tick_id": 0, "end_tick": 12000}


class StubBridge:
    pass


def profiles_file(tmp_path, *, enabled=True):
    path = tmp_path / "profiles.toml"
    path.write_text(
        '[profiles.default]\nenabled = %s\ndriver = "openai"\nprovider = "synthetic"\n'
        'model = "offline-a"\nenv_key = "SILICON_SYNTHETIC_TEST_KEY"\n'
        'base_url = "https://synthetic.invalid/v1"\n' % str(enabled).lower(),
        encoding="utf-8")
    return path


def configured_app(tmp_path, *, auto=True, path=None):
    app = FastAPI(lifespan=empty_lifespan)
    app.state.service = StubService()
    app.state.policy_bridge = StubBridge()
    environ = {}
    if path is not None:
        environ["SILICON_LLM_CONFIG"] = str(path)
        environ["SILICON_LLM_AUTO_SUBMIT"] = "1" if auto else "0"
    startup.configure_from_environment(app, environ=environ)
    return app


@pytest.fixture
def client(tmp_path):
    path = profiles_file(tmp_path)
    with TestClient(configured_app(tmp_path, path=path)) as test_client:
        test_client.config_path = path
        yield test_client


def test_get_settings_never_exposes_key(client):
    response = client.get("/api/agent-integration/model-settings")
    assert response.status_code == 200
    body = response.json()
    assert body["profile"] == "default" and body["configured"]
    assert body["driver"] == "openai" and body["model"] == "offline-a"
    assert body["base_url"] == "https://synthetic.invalid/v1"
    assert body["has_key"] is False
    assert "api_key" not in body and SECRET not in json.dumps(body)


def test_post_applies_in_memory_and_persists_without_echo(client):
    response = client.post("/api/agent-integration/model-settings", json={
        "driver": "anthropic", "provider": "lab", "model": "offline-b",
        "base_url": "https://other.invalid/v1", "api_key": SECRET})
    assert response.status_code == 200
    body = response.json()
    assert body["driver"] == "anthropic" and body["model"] == "offline-b"
    assert body["has_key"] is True and body["persisted"] is True
    assert SECRET not in json.dumps(body)
    document = client.config_path.read_text(encoding="utf-8")
    assert "offline-b" in document and SECRET in document
    from silicon_agent.llm.config import load_profiles
    reloaded = load_profiles(client.config_path)
    assert reloaded["default"].model == "offline-b"
    assert reloaded["default"].api_key == SECRET
    runtime = client.app.state.agent_model_runtime
    assert runtime.profiles["default"].model == "offline-b"
    assert runtime.profiles["default"].api_key == SECRET


def test_post_partial_update_keeps_existing_key(client):
    first = client.post("/api/agent-integration/model-settings", json={"api_key": SECRET})
    assert first.status_code == 200 and first.json()["has_key"] is True
    second = client.post("/api/agent-integration/model-settings", json={"model": "offline-c"})
    assert second.status_code == 200
    assert second.json()["model"] == "offline-c" and second.json()["has_key"] is True
    assert client.app.state.agent_model_runtime.profiles["default"].api_key == SECRET


def test_post_forwards_response_format_only_when_explicitly_chosen(client, monkeypatch):
    """The settings form must be able to opt out of json_object (gateway 500/400)."""
    runtime = client.app.state.agent_model_runtime
    original = runtime.apply_settings
    captured = []

    def capture(updates, *, config_path=None):
        captured.append(dict(updates))
        return original(updates, config_path=config_path)

    monkeypatch.setattr(runtime, "apply_settings", capture)

    chosen = client.post("/api/agent-integration/model-settings", json={"response_format": "text"})
    assert chosen.status_code == 200
    assert captured[-1]["response_format"] == "text"
    assert "api_key" not in captured[-1] and SECRET not in json.dumps(chosen.json())

    partial = client.post("/api/agent-integration/model-settings", json={"model": "offline-c"})
    assert partial.status_code == 200
    assert "response_format" not in captured[-1]

    rejected = client.post("/api/agent-integration/model-settings", json={"response_format": "xml"})
    assert rejected.status_code == 422
    assert len(captured) == 2


def test_post_rejects_invalid_base_url_without_echoing_secret(client):
    response = client.post("/api/agent-integration/model-settings", json={
        "base_url": "https://user:" + SECRET + "@example.com"})
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "invalid_settings"
    assert SECRET not in json.dumps(response.json())


def test_post_rejects_control_characters_in_key_without_echo(client):
    response = client.post("/api/agent-integration/model-settings", json={"api_key": "bad\nkey"})
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "invalid_settings"
    assert "bad" not in json.dumps(response.json())


def test_settings_endpoint_requires_a_configured_profile(tmp_path):
    app = FastAPI(lifespan=empty_lifespan)
    app.state.service = StubService()
    app.state.policy_bridge = StubBridge()
    startup.configure_from_environment(app, environ={})
    with TestClient(app) as test_client:
        response = test_client.post("/api/agent-integration/model-settings", json={"model": "x"})
        assert response.status_code == 404
        assert response.json()["detail"]["code"] == "profile_not_configured"
        listed = test_client.get("/api/agent-integration/model-settings").json()
        assert listed["configured"] is False and listed["has_key"] is False


def test_settings_route_missing_when_integration_not_installed(tmp_path):
    app = FastAPI()
    app.state.service = StubService()
    app.state.policy_bridge = StubBridge()
    with TestClient(app) as test_client:
        assert test_client.get("/api/agent-integration/model-settings").status_code == 404
