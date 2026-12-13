"""No-network local validation and explicit loopback-only model HTTP commands.

No SDK is constructed here. All paid work is owned by the backend's trusted
startup profiles, shared budget, and existing Bridge -> Service route.
"""
from __future__ import annotations

import argparse
from contextlib import nullcontext
import json
import math
import re
import sys
from typing import Mapping, TextIO
from urllib.parse import urlsplit

from .contracts.model_runtime import ModelStepRequest
from .llm.config import load_profiles, profile_status

DEFAULT_URL = "http://127.0.0.1:8000"
_PREFIX = "/api/agent-integration/"
_ID = re.compile(r"[A-Za-z0-9_-]{1,80}\Z")
_PROFILE = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
_CODE = re.compile(r"[a-z][a-z0-9_]{0,79}\Z")
_LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/:+ -]{0,159}\Z")


class _CLIError(Exception):
    def __init__(self, code: str, exit_code: int = 2):
        self.code = code
        self.exit_code = exit_code


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's default includes the supplied argument (possibly a secret).
        raise _CLIError("invalid_arguments")


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="python -m silicon_agent", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    config = commands.add_parser("config", help="local TOML only; never calls an SDK")
    config_commands = config.add_subparsers(dest="config_command", required=True)
    for command in ("validate", "status"):
        local = config_commands.add_parser(command)
        local.add_argument("--config", required=True, help="local [profiles.NAME] TOML")
        local.add_argument("--profile", help="select one local profile (otherwise all)")
    for command in ("status", "records", "step"):
        remote = commands.add_parser(command, help=f"loopback model {command}")
        remote.add_argument("--url", default=DEFAULT_URL, help="HTTP loopback origin only")
        if command == "records":
            remote.add_argument("--run-id")
            remote.add_argument("--request-id")
        elif command == "step":
            for name in ("run-id", "agent-id", "request-id"):
                remote.add_argument(f"--{name}", required=True)
            remote.add_argument("--profile", default="default", help="trusted startup profile ID")
            remote.add_argument("--mode", choices=("preview", "suggest", "submit"), default="preview")
            remote.add_argument("--confirm-network", action="store_true",
                                help="required for suggest/submit; may incur provider fees")
    return parser


def _origin(value: str) -> str:
    """Accept an origin, not arbitrary route/credentials; canonicalize localhost.

    Using a literal address for localhost avoids resolver changes. Environment
    proxies are disabled and redirects are never followed by our HTTP client.
    """
    try:
        if not value or any(ord(c) <= 32 or ord(c) == 127 for c in value):
            raise ValueError
        parsed = urlsplit(value)
        if (parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "::1", "localhost"}
                or parsed.username is not None or parsed.password is not None
                or parsed.path not in {"", "/"} or parsed.query or parsed.fragment
                or "?" in value or "#" in value or "\\" in value or "%" in value):
            raise ValueError
        port = parsed.port
        if port is not None and not 1 <= port <= 65535:
            raise ValueError
        host = "[::1]" if parsed.hostname == "::1" else "127.0.0.1"
        # Reject malformed authority suffixes accepted by permissive URL parsers.
        authority = parsed.netloc.lower()
        expected = ("[::1]" if parsed.hostname == "::1" else parsed.hostname)
        if port is not None:
            expected += f":{port}"
        if authority != expected:
            raise ValueError
        return f"http://{host}" + (f":{port}" if port is not None else "")
    except (ValueError, TypeError):
        raise _CLIError("invalid_backend_url") from None


def _identifier(value: str | None, *, profile: bool = False) -> None:
    if value is not None and not (_PROFILE if profile else _ID).fullmatch(value):
        raise _CLIError("invalid_identifier")


def _local(args, environ: Mapping[str, str] | None) -> dict:
    _identifier(args.profile, profile=True)
    try:
        profiles = load_profiles(args.config)
    except OSError:
        raise _CLIError("config_unreadable") from None
    except Exception:
        # In particular NEVER print Pydantic inputs or TOML/SDK error messages.
        raise _CLIError("config_invalid") from None
    if not profiles or any(not _PROFILE.fullmatch(name) for name in profiles):
        raise _CLIError("config_invalid")
    if args.profile is not None:
        if args.profile not in profiles:
            raise _CLIError("profile_not_configured")
        profiles = {args.profile: profiles[args.profile]}
    safe = {}
    for name, profile in sorted(profiles.items()):
        status = profile_status(profile, environ=environ)
        # No base_url, environment-variable name/value, raw config or credentials.
        safe[name] = {key: status[key] for key in
                      ("driver", "provider", "model", "off", "ready", "reasons")}
    return {"ok": True, "code": "config_valid", "valid": True,
            "ready": all(item["ready"] for item in safe.values()),
            "mode": "local-no-network", "profiles": safe}


# An explicit output projection, not a dump of arbitrary successful HTTP bodies.
# Error bodies are never parsed. Unknown fields (including nested message/error,
# config, headers, prompt, response and credentials) cannot reach the terminal.
_BOOL_FIELDS = {"installed", "automatic", "model", "eligible", "shared_budget", "off", "ready", "enabled"}
_NUMBER_FIELDS = {
    "request_cache", "request_cache_limit", "expires_tick", "bridge_attempts", "bridge_attempt",
    "sim_time", "wall_time", "model_accepted_at", "applied_sim_time", "tick_id", "attempt",
    "input_tokens", "output_tokens", "submitted_at_sim_time", "accepted_at_sim_time",
    "submitted_at_wall_time", "received_at_wall_time", "cache_read_input_tokens",
    "cache_creation_input_tokens", "thoughts_tokens", "total_tokens", "quota",
    "dispatched_steps", "completed_steps", "max_steps_per_run", "poll_interval_seconds",
    "max_wall_seconds_per_run",
}
_ID_FIELDS = {"run_id", "agent_id", "request_id", "topic_id", "command_id", "proposal_id",
              "target_id", "evidence_id", "application_id", "alliance_id", "provider_request_id", "profile", "pending_request_id", "last_request_id"}
_CODE_FIELDS = {"source", "reason", "reason_code", "error_code", "fallback_reason", "stage", "last_source", "last_reason", "stop_reason"}
_ENUM_FIELDS = {
    "mode": {"explicit-single-shot", "automatic-submit", "preview", "suggest", "submit"},
    "status": {"IDLE", "READY", "RUNNING", "PAUSED", "FINISHED"},
    "state": {"waiting_run", "disabled", "stopped", "pending", "not_ready", "waiting_candidates", "closed"},
    "action": {"apply", "accept", "join", "leave", "propose", "vote"},
    "kind": {"quota", "expel", "admit"}, "resource": {"food", "water"},
    "vote": {"yes", "no", "abstain"},
    "type": {"model_step_result", "decision_queued", "decision_applied", "decision_rejected",
             "decision_discarded", "decision_result", "ack", "command_ack"},
    "schema_version": {"model-stages-v2", "model-native-usage-v2"},
}
_OBJECT_FIELDS = {"result", "payload", "fallback", "decision_result", "automatic_detail"}
_LIST_FIELDS = {"candidates", "records", "stages", "native_usage"}


def _project(document: dict) -> dict:
    safe = {}
    for name, value in document.items():
        if name in _BOOL_FIELDS and type(value) is bool:
            safe[name] = value
        elif name in _NUMBER_FIELDS and (value is None or (
                type(value) in (int, float) and math.isfinite(value))):
            safe[name] = value
        elif name in _ID_FIELDS and (value is None or (
                isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,160}", value))):
            safe[name] = value
        elif name in _CODE_FIELDS and (value is None or (
                isinstance(value, str) and _CODE.fullmatch(value))):
            safe[name] = value
        elif name in _ENUM_FIELDS and isinstance(value, str) and value in _ENUM_FIELDS[name]:
            safe[name] = value
        elif name in {"provider", "model", "prompt_version"} and isinstance(value, str) and _LABEL.fullmatch(value):
            safe[name] = value
        elif name in _OBJECT_FIELDS and (value is None or isinstance(value, dict)):
            safe[name] = None if value is None else _project(value)
        elif name in _LIST_FIELDS and isinstance(value, list):
            safe[name] = [_project(item) for item in value if isinstance(item, dict)]
        elif name in {"profiles", "evidence_event_ids"} and isinstance(value, list):
            safe[name] = [item for item in value if isinstance(item, str) and _ID.fullmatch(item)]
        elif name == "reasons" and isinstance(value, list):
            safe[name] = [item for item in value if isinstance(item, str) and _CODE.fullmatch(item)]
    return safe


def _remote(args, client) -> dict:
    origin = _origin(args.url)
    params = {}
    body = None
    if args.command == "step":
        for name in ("run_id", "agent_id", "request_id"):
            _identifier(getattr(args, name))
        _identifier(args.profile, profile=True)
        if args.mode != "preview" and not args.confirm_network:
            raise _CLIError("network_confirmation_required")
        if args.mode == "preview" and args.confirm_network:
            raise _CLIError("preview_forbids_network_confirmation")
        body = ModelStepRequest(run_id=args.run_id, agent_id=args.agent_id,
                                request_id=args.request_id, profile=args.profile,
                                mode=args.mode, confirm_network=args.confirm_network).model_dump(mode="json")
        route = "model-steps"
    elif args.command == "records":
        for name in ("run_id", "request_id"):
            value = getattr(args, name)
            _identifier(value)
            if value is not None:
                params[name] = value
        route = "model-records"
    else:
        route = "model-status"
    try:
        import httpx
    except ImportError:
        raise _CLIError("http_dependency_missing", 3) from None
    try:
        # No retries. The backend owns logical idempotency, retry and paid budgets.
        context = (httpx.Client(trust_env=False, follow_redirects=False, timeout=20.0)
                   if client is None else nullcontext(client))
        with context as connection:
            kwargs = {"follow_redirects": False, "timeout": 20.0}
            if body is not None:
                response = connection.post(origin + _PREFIX + route, json=body, **kwargs)
            else:
                response = connection.get(origin + _PREFIX + route, params=params, **kwargs)
            if not 200 <= response.status_code < 300:
                raise _CLIError("backend_http_error", 3)
            document = response.json()
    except _CLIError:
        raise
    except Exception:
        # Includes transport, timeout and decode errors, with NO exception text.
        raise _CLIError("backend_request_failed", 3) from None
    if not isinstance(document, dict):
        raise _CLIError("backend_response_invalid", 3)
    return {"ok": True, "code": "backend_response", "data": _project(document)}


def main(argv: list[str] | None = None, *, client=None, stdout: TextIO | None = None,
         stderr: TextIO | None = None, environ: Mapping[str, str] | None = None) -> int:
    """Inject an httpx.Client/MockTransport in tests; never take HTTP configuration."""
    out, err = stdout or sys.stdout, stderr or sys.stderr
    try:
        args = _parser().parse_args(argv)
        document = _local(args, environ) if args.command == "config" else _remote(args, client)
        print(json.dumps(document, ensure_ascii=True, allow_nan=False), file=out)
        return 0
    except _CLIError as exc:
        print(json.dumps({"ok": False, "code": exc.code}), file=err)
        return exc.exit_code
    except KeyboardInterrupt:
        print('{"ok": false, "code": "interrupted"}', file=err)
        return 130
    except Exception:
        print('{"ok": false, "code": "cli_failure"}', file=err)
        return 3
