"""配置形状占位；无读取环境、加载文件或参数选择逻辑。"""
from .base import ContractModel
from .enums import DecisionMode


class LLMLimits(ContractModel):
    max_concurrency: int
    max_requests_per_run: int
    max_output_tokens: int
    timeout_wall_seconds: float
    max_retries: int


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
