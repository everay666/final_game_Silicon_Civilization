"""W03 插槽：威胁逃离、防御、抢夺与攻击选择。"""
from ..contracts.decisions import ActionIntent
from ..contracts.observation import AgentObservation


class ThreatPolicy:
    def decide(self, observation: AgentObservation) -> ActionIntent | None:
        """TODO[W03] 仅凭可见威胁选择行动；不提前读取他人私有意图。"""
        raise NotImplementedError("TODO[W03]: 威胁与冲突决策尚未实现")
