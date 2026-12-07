"""W03 插槽：基于真实已知事件的信任变化。"""
from ..contracts.observation import AgentObservation, KnownEvent


class TrustPolicy:
    def update(
        self, observation: AgentObservation, event: KnownEvent, previous_trust: float
    ) -> float:
        """TODO[W03] 事件证据、变化幅度和[-100,100]边界；不修改世界。"""
        raise NotImplementedError("TODO[W03]: 信任逻辑尚未实现")
