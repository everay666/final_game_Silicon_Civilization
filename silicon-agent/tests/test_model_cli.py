"""CLI-only tests: in-memory TOML + MockTransport, no temp dirs/server/SDK calls."""
from io import BytesIO, StringIO
import json
from pathlib import Path
import runpy
import sys

import httpx
import pytest

from silicon_agent import cli
from silicon_agent.llm import config as config_module

SECRET = "sk-DO-NOT-PRINT-credential"
STEP = ["step", "--run-id", "run-1", "--agent-id", "agent-1", "--request-id", "req-1"]


def invoke(arguments, *, handler=None, environ=None):
    output, errors = StringIO(), StringIO()
    requests = []

    def receive(request):
        requests.append(request)
        if handler is None:
            raise AssertionError("HTTP was not expected")
        return handler(request)

    with httpx.Client(transport=httpx.MockTransport(receive), trust_env=False) as client:
        code = cli.main(arguments, client=client, stdout=output, stderr=errors, environ=environ)
    text = output.getvalue() + errors.getvalue()
    assert SECRET not in text
    return code, json.loads(text), requests


@pytest.fixture
def toml_memory(monkeypatch):
    """Exercise the real loader without tmp_path's Windows sandbox temp area."""
    def install(text):
        def open_memory(path, mode="r", *args, **kwargs):
            assert str(path) == "in-memory.toml" and mode == "rb"
            return BytesIO(text.encode("utf-8"))
        monkeypatch.setattr(Path, "open", open_memory)
        monkeypatch.setattr(config_module.importlib.util, "find_spec", lambda name: None)
    return install


def test_disabled_toml_validate_and_status_are_local_and_redacted(toml_memory):
    toml_memory('''[profiles.default]
provider = "chosen-provider"
model = "chosen-model"
env_key = "TEST_CREDENTIAL_ENV"
base_url = "https://provider.example/private-endpoint"
''')
    for command in ("validate", "status"):
        code, result, requests = invoke(["config", command, "--config", "in-memory.toml"],
                                        environ={"TEST_CREDENTIAL_ENV": SECRET})
        assert code == 0 and result["valid"] is True and result["ready"] is False
        status = result["profiles"]["default"]
        assert status == {"driver": "openai", "provider": "chosen-provider", "model": "chosen-model",
                          "off": True, "ready": False, "reasons": ["disabled", "missing_dependency"]}
        text = json.dumps(result)
        assert "TEST_CREDENTIAL_ENV" not in text and "provider.example" not in text
        assert "in-memory.toml" not in text and requests == []


def test_example_default_off_config_is_valid_without_a_credential():
    example = Path(__file__).resolve().parents[1] / "configs" / "llm.example.toml"
    code, result, requests = invoke(["config", "validate", "--config", str(example)], environ={})
    assert code == 0 and result["profiles"]["default"]["off"] is True
    assert {"disabled", "missing_provider", "missing_model", "missing_credentials"} <= set(
        result["profiles"]["default"]["reasons"])
    assert requests == []


@pytest.mark.parametrize("driver", ["openai", "anthropic", "google-genai"])
def test_all_supported_driver_names_and_missing_dependency_visible(toml_memory, driver):
    toml_memory(f'''[profiles.work]
enabled = true
driver = "{driver}"
provider = "provider"
model = "model"
env_key = "TEST_CREDENTIAL_ENV"
''')
    code, result, requests = invoke(["config", "status", "--config", "in-memory.toml", "--profile", "work"],
                                    environ={})
    assert code == 0 and requests == []
    assert result["profiles"]["work"]["driver"] == driver
    assert result["profiles"]["work"]["reasons"] == ["missing_credentials", "missing_dependency"]


@pytest.mark.parametrize("text", [
    '[profiles.default]\nmax_concurrency = "' + SECRET + '"',
    '[profiles.default]\ndriver = "' + SECRET + '"',
    '[profiles.default]\nmax_retries = "' + SECRET + '"',
    '[profiles.default]\nbase_url = "https://user:' + SECRET + '@example.com"',
    '[profiles.default]\nprovider = "' + SECRET + '\\n"',
    '[profiles.default]\n' + SECRET,
    '[profiles."bad.profile"]\nenabled = false',
    '[settings]\nkey = "' + SECRET + '"',
    '[profiles]',
])
def test_invalid_toml_never_displays_validation_input(toml_memory, text):
    toml_memory(text)
    code, result, requests = invoke(["config", "validate", "--config", "in-memory.toml"])
    assert code == 2 and result == {"ok": False, "code": "config_invalid"} and requests == []


def test_config_with_api_key_validates_but_secret_never_printed(toml_memory):
    toml_memory('[profiles.default]\nenabled = true\napi_key = "' + SECRET + '"\n')
    code, result, requests = invoke(["config", "validate", "--config", "in-memory.toml"])
    assert code == 0 and requests == []
    assert SECRET not in json.dumps(result)
    code, result, requests = invoke(["config", "status", "--config", "in-memory.toml"])
    assert code == 0 and requests == []
    assert SECRET not in json.dumps(result)


def test_unreadable_config_does_not_echo_filename(monkeypatch):
    def fail(path):
        raise OSError(SECRET)
    monkeypatch.setattr(cli, "load_profiles", fail)
    code, result, requests = invoke(["config", "status", "--config", SECRET])
    assert code == 2 and result["code"] == "config_unreadable" and requests == []


def test_profile_selection_is_explicit(toml_memory):
    toml_memory('[profiles.default]\nenabled = false\n[profiles.other]\nenabled = false')
    code, result, _ = invoke(["config", "status", "--config", "in-memory.toml", "--profile", "other"])
    assert code == 0 and set(result["profiles"]) == {"other"}
    code, result, _ = invoke(["config", "status", "--config", "in-memory.toml", "--profile", "missing"])
    assert code == 2 and result["code"] == "profile_not_configured"


def test_preview_defaults_and_unconfigured_profile_use_existing_route_only(monkeypatch):
    monkeypatch.setattr(cli, "load_profiles", lambda path: pytest.fail("preview cannot load local config"))
    def handler(request):
        assert request.method == "POST"
        assert str(request.url) == "http://127.0.0.1:8000/api/agent-integration/model-steps"
        assert json.loads(request.content) == {
            "run_id": "run-1", "agent_id": "agent-1", "request_id": "req-1",
            "profile": "not-installed", "mode": "preview", "confirm_network": False, "ttl_ticks": 200}
        return httpx.Response(200, json={"type": "model_step_result", "mode": "preview",
            "source": "preview", "bridge_attempts": 0, "payload": {"action": "leave"}})
    code, result, requests = invoke(STEP + ["--profile", "not-installed"], handler=handler)
    assert code == 0 and len(requests) == 1
    assert result["data"]["mode"] == "preview" and result["data"]["payload"] == {"action": "leave"}


@pytest.mark.parametrize("mode", ["suggest", "submit"])
def test_nonpreview_without_confirmation_never_sends_http(mode):
    code, result, requests = invoke(STEP + ["--mode", mode])
    assert code == 2 and result["code"] == "network_confirmation_required" and requests == []


@pytest.mark.parametrize("mode", ["suggest", "submit"])
def test_confirmed_calls_send_profile_only_one_logical_http_request(mode):
    def handler(request):
        assert request.url.path == "/api/agent-integration/model-steps"
        body = json.loads(request.content)
        assert body["mode"] == mode and body["confirm_network"] is True and body["profile"] == "trusted"
        assert set(body) == {"run_id", "agent_id", "request_id", "profile", "mode", "confirm_network", "ttl_ticks"}
        return httpx.Response(200, json={"type": "model_step_result", "mode": mode,
            "source": "llm", "payload": {"action": "vote", "proposal_id": "p-1", "vote": "yes"},
            "result": {"type": "decision_queued", "command_id": "c-1"}})
    code, result, requests = invoke(STEP + ["--mode", mode, "--confirm-network", "--profile", "trusted"],
                                    handler=handler)
    assert code == 0 and len(requests) == 1
    assert result["data"]["payload"]["vote"] == "yes"
    assert result["data"]["result"] == {"type": "decision_queued", "command_id": "c-1"}


def test_preview_rejects_network_flag():
    code, result, requests = invoke(STEP + ["--confirm-network"])
    assert code == 2 and result["code"] == "preview_forbids_network_confirmation" and requests == []


@pytest.mark.parametrize("url,normalized", [
    ("http://127.0.0.1:8765", "http://127.0.0.1:8765"),
    ("http://localhost:8765/", "http://127.0.0.1:8765"),
    ("http://[::1]:8765", "http://[::1]:8765"),
])
def test_loopback_origins_only(url, normalized):
    def handler(request):
        assert str(request.url) == normalized + "/api/agent-integration/model-status"
        return httpx.Response(200, json={"installed": True, "profiles": ["trusted"], "automatic": False})
    code, result, requests = invoke(["status", "--url", url], handler=handler)
    assert code == 0 and result["data"]["profiles"] == ["trusted"] and len(requests) == 1


@pytest.mark.parametrize("url", [
    "https://127.0.0.1", "http://example.com", "http://127.0.0.2", "http://0.0.0.0", "http://127.1",
    "http://localhost.example.com", "http://127.0.0.1/private", "http://localhost/api/agent-integration",
    "http://localhost?secret=" + SECRET, "http://localhost#" + SECRET,
    "http://user:" + SECRET + "@localhost", "http://@localhost", "http://localhost:",
    "http://127.0.0.1:0", "http://localhost:70000", "http://localhost:0080",
    "http://[::1%25lo]:8000", "http://localhost\\@example.com", "http://localhost\n",
    "http://localhost?", "http://localhost#", "http://localhost/%2e%2e",
])
def test_reject_invalid_or_secret_backend_url_before_http(url):
    code, result, requests = invoke(["status", "--url", url])
    assert code == 2 and result["code"] == "invalid_backend_url" and requests == []


@pytest.mark.parametrize("arguments", [
    STEP + ["--api-key", SECRET], STEP + ["--config", SECRET],
    ["config", "validate", "--config", "anything", "--api-key", SECRET],
    STEP + ["--mode", SECRET], ["status", "--unknown", SECRET], [],
])
def test_argument_failures_are_generic_and_never_echo_values(arguments):
    code, result, requests = invoke(arguments)
    assert code == 2 and result == {"ok": False, "code": "invalid_arguments"} and requests == []


@pytest.mark.parametrize("flag", ["--run-id", "--agent-id", "--request-id", "--profile"])
def test_invalid_identifiers_rejected_locally(flag):
    code, result, requests = invoke(STEP + [flag, "bad/id"])
    assert code == 2 and result["code"] == "invalid_identifier" and requests == []


def test_automatic_status_retains_safe_counters_and_removes_private_fields():
    detail = {
        "enabled": True, "profile": "default", "mode": "submit", "state": "pending",
        "run_id": "run-1", "dispatched_steps": 1, "completed_steps": 0,
        "max_steps_per_run": 3, "poll_interval_seconds": 0.5,
        "max_wall_seconds_per_run": 300.0, "pending_request_id": "auto_123_1",
        "last_request_id": "auto_123_1", "last_source": None,
        "last_reason": None, "stop_reason": None,
    }

    def handler(request):
        assert request.method == "GET" and request.url.path.endswith("/model-status")
        return httpx.Response(200, json={
            "automatic": True, "mode": "automatic-submit",
            "automatic_detail": {**detail, "config": SECRET, "base_url": SECRET,
                                 "api_key": SECRET, "message": SECRET},
        })

    code, result, requests = invoke(["status"], handler=handler)
    assert code == 0 and len(requests) == 1
    assert result["data"] == {"automatic": True, "mode": "automatic-submit",
                              "automatic_detail": detail}


def test_records_are_read_only_filtered_and_sanitized():
    def handler(request):
        assert request.method == "GET" and request.url.path.endswith("/model-records")
        assert dict(request.url.params) == {"run_id": "run-1", "request_id": "req-1"}
        return httpx.Response(200, json={"run_id": "run-1", "records": [{
            "request_id": "req-1", "provider": "provider", "model": "model", "attempt": 1,
            "input_tokens": None, "output_tokens": 3, "accepted_at_sim_time": None,
            "error_code": "authentication_error", "prompt": SECRET, "headers": {"api_key": SECRET}}],
            "stages": [{"stage": "bridge_result", "command_id": "c-1", "message": SECRET}],
            "native_usage": [{"attempt": 1, "total_tokens": None}], "raw_config": SECRET})
    code, result, requests = invoke(["records", "--run-id", "run-1", "--request-id", "req-1"], handler=handler)
    assert code == 0 and len(requests) == 1
    call = result["data"]["records"][0]
    assert call["input_tokens"] is None and call["accepted_at_sim_time"] is None
    assert call["provider"] == "provider" and call["error_code"] == "authentication_error"
    assert result["data"]["stages"] == [{"stage": "bridge_result", "command_id": "c-1"}]
    assert "prompt" not in call and "raw_config" not in result["data"]


@pytest.mark.parametrize("status", [302, 401, 409, 422, 500])
def test_http_error_bodies_and_redirects_are_not_displayed_or_retried(status):
    def handler(request):
        return httpx.Response(status, headers={"location": "https://outside.example/" + SECRET},
                              text=SECRET)
    code, result, requests = invoke(["status"], handler=handler)
    assert code == 3 and result == {"ok": False, "code": "backend_http_error"}
    assert len(requests) == 1


def test_redirects_disabled_even_when_injected_client_follows_them():
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(302, headers={"location": "https://outside.example/" + SECRET})
    with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True) as client:
        output = StringIO()
        code = cli.main(["status"], client=client, stderr=output)
    assert code == 3 and len(requests) == 1 and SECRET not in output.getvalue()


@pytest.mark.parametrize("kind", ["timeout", "json", "list"])
def test_transport_and_decode_failures_never_echo_exception_or_body(kind):
    def handler(request):
        if kind == "timeout":
            raise httpx.ReadTimeout(SECRET)
        if kind == "json":
            return httpx.Response(200, text=SECRET)
        return httpx.Response(200, json=[SECRET])
    code, result, requests = invoke(["status"], handler=handler)
    assert code == 3 and len(requests) == 1
    assert result["code"] == ("backend_response_invalid" if kind == "list" else "backend_request_failed")


def test_success_body_does_not_dump_unstructured_nested_strings():
    def handler(request):
        return httpx.Response(200, json={"installed": True, "runtime_error": SECRET, "error": SECRET,
            "reason": "HTTP error body " + SECRET, "result": {"message": SECRET, "headers": SECRET},
            "payload": {"action": "vote", "proposal_id": "p-1", "vote": "no", "api_key": SECRET}})
    code, result, _ = invoke(["status"], handler=handler)
    assert code == 0 and result["data"] == {"installed": True, "result": {},
        "payload": {"action": "vote", "proposal_id": "p-1", "vote": "no"}}


def test_module_entry_point_is_callable(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["silicon_agent", "--help"])
    with pytest.raises(SystemExit) as outcome:
        runpy.run_module("silicon_agent", run_name="__main__")
    assert outcome.value.code == 0
    assert "config" in capsys.readouterr().out
