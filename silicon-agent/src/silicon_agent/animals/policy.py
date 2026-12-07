"""W02/W03 插槽：动物状态机，与 LLM 无关。"""
from ..contracts.decisions import ActionIntent
from ..contracts.observation import AnimalObservation


class AnimalPolicy:
    def decide(self, observation: AnimalObservation) -> ActionIntent:
        """TODO[W02/W03] 觅食/移动/休息/逃离；动作标识契约待团队确认。"""
        raise NotImplementedError("TODO[W02/W03]: 动物状态机尚未实现")
