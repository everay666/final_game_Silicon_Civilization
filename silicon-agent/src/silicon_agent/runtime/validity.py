"""W05 插槽：引擎接纳前的候选结果检查。"""
from ..contracts.llm import PendingSocialDecision
from ..contracts.observation import AgentObservation


class DecisionValidity:
    def validate(self, decision: PendingSocialDecision, current: AgentObservation) -> bool:
        """TODO[W05] run/身份/议题/有效期/成员/目标；最终仍由引擎验证。"""
        raise NotImplementedError("TODO[W05]: 决策有效性检查尚未实现")
