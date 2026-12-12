"""Configuration contracts. Credentials are environment references, never values."""
from typing import Literal
from urllib.parse import urlsplit

from pydantic import AliasChoices, ConfigDict, Field, field_validator

from .base import ContractModel
from .enums import DecisionMode


class LLMLimits(ContractModel):
    """Legacy import retained, with the approved ceilings now enforced."""

    max_concurrency: int = Field(strict=True, ge=1, le=2)
    max_requests_per_run: int = Field(strict=True, ge=1, le=100)
    max_output_tokens: int = Field(strict=True, ge=1, le=300)
    timeout_wall_seconds: float = Field(strict=True, gt=0, le=15, allow_inf_nan=False)
    max_retries: int = Field(strict=True, ge=0, le=1)


class LLMProfile(ContractModel):
    """One explicit driver/model; never switches providers or installs packages."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, populate_by_name=True,
                              hide_input_in_errors=True)
    enabled: bool = False
    driver: Literal["openai", "anthropic", "google-genai"] = "openai"
    provider: str = ""
    model: str = ""
    env_key: str = Field(default="", validation_alias=AliasChoices("env_key", "envKey"))
    base_url: str | None = None
    max_concurrency: int = Field(default=2, ge=1, le=2)
    max_requests_per_run: int = Field(default=100, ge=1, le=100)
    max_output_tokens: int = Field(default=300, ge=1, le=300)
    max_input_characters: int = Field(default=12000, ge=1, le=12000)
    timeout_wall_seconds: float = Field(default=13.5, gt=0, le=15, allow_inf_nan=False)
    max_retries: int = Field(default=1, ge=0, le=1)

    @field_validator("provider", "model")
    @classmethod
    def clean_label(cls, value: str) -> str:
        if value != value.strip() or any(ord(c) < 32 for c in value):
            raise ValueError("invalid provider/model label")
        return value

    @field_validator("env_key")
    @classmethod
    def environment_name(cls, value: str) -> str:
        import re
        if value and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value):
            raise ValueError("env_key must name an environment variable")
        return value

    @field_validator("base_url")
    @classmethod
    def endpoint_without_credentials(cls, value: str | None) -> str | None:
        if value is not None:
            parsed = urlsplit(value)
            if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                    or parsed.username or parsed.password or parsed.query or parsed.fragment):
                raise ValueError("base_url must be an HTTP(S) endpoint without credentials/query/fragment")
        return value


class UnresolvedRules(ContractModel):
    """None=尚未决议，不是默认允许或默认拒绝。"""

    vote_denominator: str | None
    member_death_during_vote: str | None
    quota_effective_time: str | None
    violation_consequences: str | None
    retryable_errors: tuple[str, ...] | None
    retry_budget_accounting: str | None
    pause_response_handling: str | None
    batch_llm_timing: str | None
    knowledge_propagation: str | None


class AgentModuleConfig(ContractModel):
    contract_version: str
    implementation_status: str
    mode: DecisionMode
    llm_enabled: bool
    provider: str | None
    model: str | None
    base_url: str | None
    api_key_env: str
    limits: LLMLimits
    unresolved_rules: UnresolvedRules
