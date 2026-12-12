"""Independent stage evidence; the original 15-field LLMCallRecord is unchanged."""
from pydantic import BaseModel, ConfigDict


class ModelStageRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: str = "model-stages-v2"
    run_id: str
    request_id: str
    agent_id: str
    stage: str
    sim_time: float | None = None
    wall_time: float
    source: str | None = None
    reason_code: str | None = None
    topic_id: str | None = None
    command_id: str | None = None
    proposal_id: str | None = None
    evidence_event_ids: tuple[str, ...] = ()
    provider_request_id: str | None = None
    bridge_attempt: int | None = None
    expires_tick: int | None = None
    model_accepted_at: float | None = None


class NativeUsageRecord(BaseModel):
    """Optional SDK-native counts, never pretend they are priced cost totals."""
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: str = "model-native-usage-v2"
    run_id: str
    request_id: str
    agent_id: str
    attempt: int
    cache_read_input_tokens: int | None = None
    cache_creation_input_tokens: int | None = None
    thoughts_tokens: int | None = None
    total_tokens: int | None = None
