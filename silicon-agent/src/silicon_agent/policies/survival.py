"""W02 插槽：觅食、取水、休息和当前动作保持。"""
from ..contracts.decisions import ActionIntent
from ..contracts.observation import AgentObservation


class SurvivalPolicy:
    def decide(self, observation: AgentObservation) -> ActionIntent:
        """TODO[W02] 需求排序、储备、空目标与动作重选；不直接执行动作。"""
        raise NotImplementedError("TODO[W02]: 生存策略尚未实现")
