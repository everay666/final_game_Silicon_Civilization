"""向翁琦凯模块交接的数据声明；不实现持久化或成本估算。"""
from .base import ContractModel


class DecisionRecord(ContractModel):
    run_id: str
    agent_id: str
    sim_time: float
    request_id: str | None
    topic_id: str | None
    source: str
    decision_kind: str
    reason_code: str | None
    evidence_event_ids: tuple[str, ...]


class LLMCallRecord(ContractModel):
    run_id: str
    request_id: str
    agent_id: str
    provider: str
    model: str
    submitted_at_sim_time: float
    accepted_at_sim_time: float | None
    submitted_at_wall_time: float
    received_at_wall_time: float | None
    attempt: int
    input_tokens: int | None
    output_tokens: int | None
    error_code: str | None
    fallback_reason: str | None
    prompt_version: str
    # Unknown usage stays None, not zero; credentials never belong in records.
