"""后端对齐只读端口；不拥有世界或执行生命周期。"""
from collections.abc import Mapping
from typing import Protocol

from .contracts.decisions import ActionIntent, SocialIntent
from .contracts.llm import LLMRequest, LLMResponse
from .contracts.telemetry import DecisionRecord, LLMCallRecord


class WorldReadPort(Protocol):
    """Only already-authorized local observations, never a global snapshot."""

    def get_observation_source(self, agent_id: str) -> Mapping[str, object]:
        """Return detached backend-local wire; backend owns LOS and permissions."""
        ...


class IntentSink(Protocol):
    """权威引擎的命令入口；结果仍须重新验证。"""

    def submit(self, intent: ActionIntent | SocialIntent) -> None:
        ...


class TelemetryPort(Protocol):
    """交给翁琦凯记录；不得让模型持有磁盘或世界写权限。"""

    def record(self, record: DecisionRecord | LLMCallRecord) -> None:
        ...


class LLMProvider(Protocol):
    """不选择供应商或SDK；仅支持社会决策请求。"""

    async def generate(self, request: LLMRequest) -> LLMResponse:
        ...
