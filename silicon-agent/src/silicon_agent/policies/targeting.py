"""W02 插槽：合法已知候选目标选择，不实现寻路执行。"""
from ..contracts.observation import AgentObservation


class TargetSelector:
    def select(self, observation: AgentObservation, need: str) -> str | None:
        """TODO[W02] 距离/可达性/资源/危险评分、目标保持和失效重选。"""
        raise NotImplementedError("TODO[W02]: 目标选择尚未实现")
