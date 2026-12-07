"""W04 插槽：遵守或违反配额的选择，不计算权威违约事实。"""
from ..contracts.decisions import ActionIntent
from ..contracts.observation import AgentObservation


class CompliancePolicy:
    def decide(self, observation: AgentObservation, candidate: ActionIntent) -> ActionIntent:
        """TODO[W04] 配额可被违反；证据、统计和处罚由引擎及日志处理。"""
        raise NotImplementedError("TODO[W04]: 配额响应尚未实现")
