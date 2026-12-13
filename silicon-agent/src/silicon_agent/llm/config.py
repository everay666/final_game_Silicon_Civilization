"""Pure, no-network profile loading and redacted readiness preview."""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import tomllib
from typing import Mapping

from ..contracts.config import LLMProfile

_MODULES = {"openai": "openai", "anthropic": "anthropic", "google-genai": "google.genai"}


def load_profiles(path: str | Path) -> dict[str, LLMProfile]:
    """Load [profiles.NAME] tables. A missing file is an explicit caller error."""
    with Path(path).open("rb") as handle:
        document = tomllib.load(handle)
    if set(document) != {"profiles"} or not isinstance(document["profiles"], dict):
        raise ValueError("expected only [profiles.NAME] tables")
    profiles = {}
    for name, values in document["profiles"].items():
        if not isinstance(name, str) or not name or not isinstance(values, dict):
            raise ValueError("invalid profile table")
        profiles[name] = LLMProfile.model_validate(values)
    return profiles


def profile_status(profile: LLMProfile, environ: Mapping[str, str] | None = None) -> dict:
    """No SDK construction, credential lookup outside the named env var, or network."""
    env = os.environ if environ is None else environ
    reasons = []
    if not profile.enabled:
        reasons.append("disabled")
    if not profile.provider:
        reasons.append("missing_provider")
    if not profile.model:
        reasons.append("missing_model")
    if not profile.env_key:
        reasons.append("missing_env_key")
    elif not profile.api_key and not env.get(profile.env_key):
        reasons.append("missing_credentials")
    try:
        available = importlib.util.find_spec(_MODULES[profile.driver]) is not None
    except (ModuleNotFoundError, ValueError):
        available = False
    if not available:
        reasons.append("missing_dependency")
    return {"ready": not reasons, "reasons": reasons, "driver": profile.driver,
            "provider": profile.provider, "model": profile.model, "off": not profile.enabled,
            "base_url": profile.base_url}
