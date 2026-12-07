"""异步请求上下文声明；模拟有效期与真实超时不得混用。"""
from .base import ContractModel
from .decisions import SocialIntent


class RequestContext(ContractModel):
    run_id: str
    request_id: str
    agent_id: str
    alliance_id: str | None
    topic_id: str | None
    target_id: str | None
    submitted_at_sim_time: float
    valid_until_sim_time: float
    submitted_at_wall_time: float
    timeout_wall_seconds: float


class PromptPayload(ContractModel):
    prompt_version: str
    system_text: str
    user_text: str


class LLMRequest(ContractModel):
    context: RequestContext
    prompt: PromptPayload
    provider: str
    model: str
    max_output_tokens: int


class LLMResponse(ContractModel):
    context: RequestContext
    received_at_wall_time: float
    raw_text: str | None
    input_tokens: int | None
    output_tokens: int | None
    error_code: str | None
    provider_request_id: str | None


class PendingSocialDecision(ContractModel):
    """未经权威引擎接受的候选结果，不能直接写世界。"""

    context: RequestContext
    intent: SocialIntent
    received_at_wall_time: float
    source: str
