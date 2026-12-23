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
    # The council cadence: every ``council_interval_sim_seconds`` simulated
    # seconds ALL living residents deliberate once, in a single synchronized
    # round. This is the ONLY automatic path that calls the model; there is no
    # continuous per-agent autonomous dispatch. One lane per resident, so the
    # full roster thinks at the same moment.
    max_concurrency: Annotated[int, Field(ge=1, le=36)] = 12
    council_interval_sim_seconds: Annotated[float, Field(ge=1, le=600, allow_inf_nan=False)] = 30.0
    # Ablation switch: those agent_ids never get an automatic lane (code policy).
    excluded_agents: tuple[
        Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")], ...
    ] = ()
    # Money guard: N consecutive rule-fallback decisions stop automatic dispatch
    # for this run. 0 disables the breaker (exploration runs that expect 429s).
    fallback_storm_threshold: Annotated[int, Field(ge=0, le=100)] = 5
