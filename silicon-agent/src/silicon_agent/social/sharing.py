"""W03 插槽：分享/求助；真实LLM回应在W05接入。"""
from ..contracts.decisions import ActionIntent, SocialIntent
from ..contracts.observation import AgentObservation


class SharingPolicy:
    def decide(self, observation: AgentObservation) -> ActionIntent | SocialIntent | None:
        """TODO[W03] 自保储备、求助响应和赠送意图，转移由引擎验证。"""
        raise NotImplementedError("TODO[W03]: 分享与求助逻辑尚未实现")
