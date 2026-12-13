"""Offline startup composition tests: synthetic temp profiles only, no real keys.

These tests never discover/read llm.local, .env or the user's private profiles.
No SDK constructor or network call is required to assemble the application.
"""
from __future__ import annotations

import importlib
from pathlib import Path

import pytest
from fastapi import FastAPI

from silicon_agent.integration import startup

ENV_NAMES = (
    "SILICON_LLM_CONFIG", "SILICON_LLM_AUTO_SUBMIT", "SILICON_LLM_AUTO_PROFILE",
    "SILICON_LLM_AUTO_MAX_STEPS", "SILICON_LLM_AUTO_POLL_SECONDS",
    "SILICON_LLM_AUTO_MAX_WALL_SECONDS",
)
BACKEND = Path(__file__).resolve().parents[2] / "silicon-civilization-backend"


@pytest.fixture(autouse=True)
def isolated_startup_environment(monkeypatch):
    # Remove known startup variables without inspecting/printing their values.
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def installation(monkeypatch):
    calls = []
    def record(app, **kwargs):
        calls.append((app, kwargs))
    monkeypatch.setattr(startup, "install", record)
    return calls


def profiles_file(tmp_path, *, name="default", enabled=True):
    path = tmp_path / "synthetic-profiles.toml"
    path.write_text(
        f'[profiles.{name}]\nenabled = {str(enabled).lower()}\n'
        'driver = "openai"\nprovider = "synthetic"\nmodel = "offline-test"\n'
        'env_key = "SILICON_SYNTHETIC_TEST_KEY_NEVER_READ"\n'
        'base_url = "https://synthetic.invalid/v1"\n', encoding="utf-8")
    return path


def main_module(monkeypatch):
    if not BACKEND.is_dir():
        pytest.skip("sibling backend is required for entrypoint boundary tests")
    monkeypatch.syspath_prepend(str(BACKEND))
    return importlib.import_module("backend.app.main")


def test_default_off_never_discovers_any_configuration(installation, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("default startup must not read a profile file")
    monkeypatch.setattr(startup, "load_profiles", forbidden)
    app = FastAPI()
    startup.configure_from_environment(app, environ={})
    assert len(installation) == 1 and installation[0][0] is app
    settings = installation[0][1]
    assert settings["profiles"] == {}
    assert settings["automatic"].model_dump() == {
        "enabled": False, "profile": "default", "poll_interval_seconds": 0.5,
        "max_steps_per_run": 3, "max_wall_seconds_per_run": 300.0,
    }


def test_profiles_alone_do_not_enable_automatic_submission(tmp_path, installation):
    path = profiles_file(tmp_path)
    startup.configure_from_environment(FastAPI(), environ={"SILICON_LLM_CONFIG": str(path)})
    values = installation[-1][1]
    assert values["profiles"]["default"].enabled
    assert not values["automatic"].enabled


def test_explicit_off_allows_disabled_profile(tmp_path, installation):
    path = profiles_file(tmp_path, enabled=False)
    startup.configure_from_environment(FastAPI(), environ={
        "SILICON_LLM_CONFIG": str(path), "SILICON_LLM_AUTO_SUBMIT": "0"})
    assert not installation[-1][1]["profiles"]["default"].enabled
    assert not installation[-1][1]["automatic"].enabled


def test_explicit_auto_configuration_passes_typed_trusted_values(tmp_path, installation):
    path = profiles_file(tmp_path, name="selected")
    env = {"SILICON_LLM_CONFIG": str(path), "SILICON_LLM_AUTO_SUBMIT": "1",
           "SILICON_LLM_AUTO_PROFILE": "selected", "SILICON_LLM_AUTO_MAX_STEPS": "7",
           "SILICON_LLM_AUTO_POLL_SECONDS": "0.25", "SILICON_LLM_AUTO_MAX_WALL_SECONDS": "45"}
    startup.configure_from_environment(FastAPI(), environ=env)
    settings = installation[-1][1]
    assert set(settings["profiles"]) == {"selected"}
    assert settings["automatic"].model_dump() == {
        "enabled": True, "profile": "selected", "poll_interval_seconds": 0.25,
        "max_steps_per_run": 7, "max_wall_seconds_per_run": 45.0,
    }
    assert type(settings["automatic"].max_steps_per_run) is int
    assert type(settings["automatic"].poll_interval_seconds) is float
    assert env["SILICON_LLM_AUTO_SUBMIT"] == "1"  # No environment mutation.


@pytest.mark.parametrize("name,value", [
    ("SILICON_LLM_AUTO_SUBMIT", "true"), ("SILICON_LLM_AUTO_SUBMIT", ""),
    ("SILICON_LLM_AUTO_SUBMIT", "01"), ("SILICON_LLM_AUTO_SUBMIT", " 1"),
    ("SILICON_LLM_AUTO_MAX_STEPS", "0"), ("SILICON_LLM_AUTO_MAX_STEPS", "241"),
    ("SILICON_LLM_AUTO_MAX_STEPS", "1.0"), ("SILICON_LLM_AUTO_MAX_STEPS", "1_0"),
    ("SILICON_LLM_AUTO_MAX_STEPS", "-1"), ("SILICON_LLM_AUTO_MAX_STEPS", " 3"),
    ("SILICON_LLM_AUTO_POLL_SECONDS", "0.049"), ("SILICON_LLM_AUTO_POLL_SECONDS", "60.01"),
    ("SILICON_LLM_AUTO_POLL_SECONDS", "NaN"), ("SILICON_LLM_AUTO_POLL_SECONDS", "inf"),
    ("SILICON_LLM_AUTO_POLL_SECONDS", "1e999"), ("SILICON_LLM_AUTO_POLL_SECONDS", "0,5"),
    ("SILICON_LLM_AUTO_MAX_WALL_SECONDS", "0.99"), ("SILICON_LLM_AUTO_MAX_WALL_SECONDS", "3600.01"),
    ("SILICON_LLM_AUTO_MAX_WALL_SECONDS", "nan"), ("SILICON_LLM_AUTO_MAX_WALL_SECONDS", "-5"),
    ("SILICON_LLM_AUTO_PROFILE", ""), ("SILICON_LLM_AUTO_PROFILE", " default"),
    ("SILICON_LLM_AUTO_PROFILE", "bad\nprofile"), ("SILICON_LLM_AUTO_PROFILE", "bad/profile"),
    ("SILICON_LLM_CONFIG", ""), ("SILICON_LLM_CONFIG", "   "),
])
def test_invalid_explicit_settings_fail_even_when_auto_is_off(name, value, installation):
    with pytest.raises(startup.StartupConfigurationError):
        startup.configure_from_environment(FastAPI(), environ={name: value})
    assert not installation


@pytest.mark.parametrize("steps,poll,wall", [("1", "0.05", "1"), ("100", "60", "3600")])
def test_numeric_boundaries_are_inclusive(steps, poll, wall, installation):
    startup.configure_from_environment(FastAPI(), environ={
        "SILICON_LLM_AUTO_MAX_STEPS": steps, "SILICON_LLM_AUTO_POLL_SECONDS": poll,
        "SILICON_LLM_AUTO_MAX_WALL_SECONDS": wall})
    automatic = installation[-1][1]["automatic"]
    assert automatic.max_steps_per_run == int(steps)
    assert automatic.poll_interval_seconds == float(poll)
    assert automatic.max_wall_seconds_per_run == float(wall)
    assert not automatic.enabled


def test_auto_requires_explicit_configuration_path(installation):
    with pytest.raises(startup.StartupConfigurationError, match="SILICON_LLM_CONFIG"):
        startup.configure_from_environment(FastAPI(), environ={"SILICON_LLM_AUTO_SUBMIT": "1"})
    assert not installation


@pytest.mark.parametrize("disabled", [False, True])
def test_auto_requires_existing_enabled_selected_profile(tmp_path, installation, disabled):
    path = profiles_file(tmp_path, name="other" if not disabled else "default", enabled=not disabled)
    with pytest.raises(startup.StartupConfigurationError, match="SILICON_LLM_AUTO_PROFILE"):
        startup.configure_from_environment(FastAPI(), environ={
            "SILICON_LLM_CONFIG": str(path), "SILICON_LLM_AUTO_SUBMIT": "1"})
    assert not installation


@pytest.mark.parametrize("malformed", [False, True])
def test_configuration_errors_never_echo_synthetic_sensitive_inputs(tmp_path, installation, malformed):
    secret = "SYNTHETIC_SECRET_MUST_NOT_APPEAR"
    path = tmp_path / f"{secret}.toml"
    if malformed:
        path.write_text(f'[profiles.default]\ndriver="{secret}"\n', encoding="utf-8")
    with pytest.raises(startup.StartupConfigurationError) as caught:
        startup.configure_from_environment(FastAPI(), environ={"SILICON_LLM_CONFIG": str(path)})
    error = str(caught.value)
    assert secret not in error and str(path) not in error
    assert "SILICON_LLM_CONFIG" in error
    assert caught.value.__suppress_context__
    assert not installation


def test_parameter_error_redacts_value(installation):
    secret = "SYNTHETIC_SECRET_PARAMETER"
    with pytest.raises(startup.StartupConfigurationError) as caught:
        startup.configure_from_environment(FastAPI(), environ={"SILICON_LLM_AUTO_SUBMIT": secret})
    assert secret not in str(caught.value)
    assert not installation


def test_only_named_startup_environment_is_read(tmp_path, installation):
    path = profiles_file(tmp_path)
    class WatchedEnvironment(dict):
        def get(self, key, default=None):
            assert key in ENV_NAMES, "startup must not look up credentials or unrelated environment"
            return super().get(key, default)
        def __iter__(self):
            pytest.fail("startup must not scan environment variables")
    env = WatchedEnvironment(SILICON_LLM_CONFIG=str(path), SILICON_LLM_AUTO_SUBMIT="1")
    startup.configure_from_environment(FastAPI(), environ=env)
    assert installation[-1][1]["automatic"].enabled


def test_installer_failure_is_not_silently_downgraded(monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("synthetic composition failure")
    monkeypatch.setattr(startup, "install", broken)
    with pytest.raises(RuntimeError, match="synthetic composition failure"):
        startup.configure_from_environment(FastAPI(), environ={})


def test_main_delegates_only_to_explicit_startup_configuration(tmp_path, monkeypatch, installation):
    main = main_module(monkeypatch)
    installation.clear()  # Ignore module-level default app composition if just imported.
    path = profiles_file(tmp_path)
    monkeypatch.setenv("SILICON_LLM_CONFIG", str(path))
    monkeypatch.setenv("SILICON_LLM_AUTO_SUBMIT", "1")
    app = main.create_app(now_ns=lambda: 0)
    assert len(installation) == 1 and installation[0][0] is app
    assert installation[0][1]["automatic"].enabled
    assert set(installation[0][1]["profiles"]) == {"default"}


def test_missing_optional_package_preserves_original_backend(monkeypatch, installation):
    main = main_module(monkeypatch)
    monkeypatch.setattr(main, "find_spec", lambda name: None)
    def forbidden(*args, **kwargs):
        pytest.fail("absent optional package must skip integration composition")
    monkeypatch.setattr(startup, "configure_from_environment", forbidden)
    # Even an invalid optional env cannot affect the no-package backend path.
    monkeypatch.setenv("SILICON_LLM_AUTO_SUBMIT", "invalid-synthetic")
    app = main.create_app(now_ns=lambda: 0)
    assert not getattr(app.state, "agent_integration_installed", False)
    paths = {route.path for route in app.routes}
    assert "/api/health" in paths and "/api/runs/current" in paths
    assert "/api/agent-integration/model-status" not in paths
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient
    with TestClient(app) as client:
        assert client.get("/api/health").json() == {"status": "ok"}
        assert client.get("/api/runs/current").status_code == 200


def test_present_package_invalid_config_fails_main_startup(tmp_path, monkeypatch, installation):
    main = main_module(monkeypatch)
    path = tmp_path / "synthetic-does-not-exist.toml"
    monkeypatch.setenv("SILICON_LLM_CONFIG", str(path))
    with pytest.raises(startup.StartupConfigurationError):
        main.create_app(now_ns=lambda: 0)
