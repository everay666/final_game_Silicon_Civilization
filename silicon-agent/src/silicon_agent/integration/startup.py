"""Explicit, no-network environment composition for the optional integration.

No default config discovery, dotenv loading, SDK construction or credential
lookup takes place here. Automatic submission is OFF unless explicitly set to
``SILICON_LLM_AUTO_SUBMIT=1``; merely supplying profiles never enables it.
"""
from __future__ import annotations

import math
import os
import re
from collections.abc import Mapping
from typing import Any

from ..contracts.automatic import AutomaticModelConfig
from ..llm.config import load_profiles
from .backend_runtime import install


class StartupConfigurationError(ValueError):
    """A deliberately redacted startup error; never contains values or paths."""


def _fail(name: str) -> StartupConfigurationError:
    return StartupConfigurationError(f"Invalid startup configuration: {name}")


def _integer(env: Mapping[str, str], name: str, default: int, low: int, high: int) -> int:
    value = env.get(name)
    if value is None:
        return default
    if not isinstance(value, str) or re.fullmatch(r"[0-9]+", value) is None:
        raise _fail(name)
    try:
        number = int(value)
    except ValueError:
        raise _fail(name) from None
    if not low <= number <= high:
        raise _fail(name)
    return number


def _seconds(env: Mapping[str, str], name: str, default: float, low: float, high: float) -> float:
    value = env.get(name)
    if value is None:
        return default
    if (not isinstance(value, str)
            or re.fullmatch(r"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", value) is None):
        raise _fail(name)
    try:
        number = float(value)
    except ValueError:
        raise _fail(name) from None
    if not math.isfinite(number) or not low <= number <= high:
        raise _fail(name)
    return number


_AGENT_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


def _agent_ids(env: Mapping[str, str], name: str) -> tuple[str, ...]:
    """Comma-separated agent_ids; empty/unset means "exclude nobody".

    Malformed input reports the variable name only (never the submitted value),
    because the values themselves are operator-configured.
    """
    value = env.get(name)
    if value is None:
        return ()
    if not isinstance(value, str):
        raise _fail(name)
    text = value.strip()
    if not text:
        return ()
    selected: list[str] = []
    for part in text.split(","):
        token = part.strip()
        if _AGENT_ID.fullmatch(token) is None:
            raise _fail(name)
        if token not in selected:
            selected.append(token)
    return tuple(selected)


def configure_from_environment(app: Any, *, environ: Mapping[str, str] | None = None) -> None:
    """Validate explicit configuration, then compose the existing installer.

    All validation precedes install, so invalid settings cannot leave partial
    routes/lifespans. Errors expose variable names only, never submitted values,
    config contents, filesystem paths, endpoint URLs or credentials. Installed
    package/import/composition bugs are NOT downgraded to an absent integration.
    ``environ`` supports deterministic offline tests; it is never modified.
    """
    env = os.environ if environ is None else environ
    flag = env.get("SILICON_LLM_AUTO_SUBMIT", "0")
    if flag not in ("0", "1"):
        raise _fail("SILICON_LLM_AUTO_SUBMIT")
    enabled = flag == "1"
    profile = env.get("SILICON_LLM_AUTO_PROFILE", "default")
    if (not isinstance(profile, str) or not profile or profile != profile.strip()
            or any(ord(character) < 32 for character in profile)):
        raise _fail("SILICON_LLM_AUTO_PROFILE")
    max_steps = _integer(env, "SILICON_LLM_AUTO_MAX_STEPS", 3, 1, 240)
    concurrency = _integer(env, "SILICON_LLM_AUTO_CONCURRENCY", 12, 1, 36)
    council = _seconds(env, "SILICON_LLM_AUTO_COUNCIL_INTERVAL", 30.0, 1.0, 600.0)
    storm = _integer(env, "SILICON_LLM_AUTO_FALLBACK_STORM", 5, 0, 100)
    excluded_agents = _agent_ids(env, "SILICON_LLM_AUTO_EXCLUDE_AGENTS")
    poll = _seconds(env, "SILICON_LLM_AUTO_POLL_SECONDS", 0.5, 0.05, 60.0)
    wall = _seconds(env, "SILICON_LLM_AUTO_MAX_WALL_SECONDS", 300.0, 1.0, 3600.0)
    path = env.get("SILICON_LLM_CONFIG")
    deliberation = env.get("SILICON_DELIBERATION_MODE", "pause")
    if deliberation not in ("pause", "off"):
        raise _fail("SILICON_DELIBERATION_MODE")
    profiles = {}
    if path is not None:
        if not isinstance(path, str) or not path.strip():
            raise _fail("SILICON_LLM_CONFIG")
        try:
            profiles = load_profiles(path)
        except Exception:
            # File/TOML/Pydantic errors can include private paths or user input.
            raise _fail("SILICON_LLM_CONFIG") from None
    if enabled and path is None:
        raise _fail("SILICON_LLM_CONFIG is required for automatic submission")
    if enabled and profile not in profiles:
        raise _fail("SILICON_LLM_AUTO_PROFILE must name a configured profile")
    if enabled and not profiles[profile].enabled:
        raise _fail("SILICON_LLM_AUTO_PROFILE must name an enabled profile")
    try:
        automatic = AutomaticModelConfig(enabled=enabled, profile=profile,
                                         poll_interval_seconds=poll,
                                         max_steps_per_run=max_steps,
                                         max_wall_seconds_per_run=wall,
                                         max_concurrency=concurrency,
                                         council_interval_sim_seconds=council,
                                         excluded_agents=excluded_agents,
                                         fallback_storm_threshold=storm)
    except ValueError:
        raise _fail("automatic settings") from None
    install(app, profiles=profiles, automatic=automatic, config_path=path,
            deliberation=deliberation)
