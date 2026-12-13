"""Trusted-startup-only limits for optional, paid per-agent strategy submissions."""
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class AutomaticModelConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    enabled: bool = False
    profile: Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")] = "default"
    poll_interval_seconds: Annotated[float, Field(ge=0.05, le=60, allow_inf_nan=False)] = 0.5
    max_steps_per_run: Annotated[int, Field(ge=1, le=240)] = 3
    max_wall_seconds_per_run: Annotated[float, Field(ge=1, le=3600, allow_inf_nan=False)] = 300.0
