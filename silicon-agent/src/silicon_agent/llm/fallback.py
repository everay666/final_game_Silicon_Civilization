"""W05 插槽：失败后代码兜底，不伪装为真实模型决策。"""
from ..contracts.decisions import SocialIntent
from ..contracts.observation import AgentObservation


class FallbackPolicy:
    def decide(self, observation: AgentObservation, failure_reason: str) -> SocialIntent | None:
        """TODO[W05] 使用受控代码策略，保留兜底原因和来源。"""
        raise NotImplementedError("TODO[W05]: 规则兜底尚未实现")
