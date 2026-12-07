"""W03/W04 插槽：结盟意愿、创建、申请、退盟。"""
from ..contracts.decisions import SocialIntent
from ..contracts.observation import AgentObservation


class AlliancePolicy:
    def decide(self, observation: AgentObservation) -> SocialIntent | None:
        """TODO[W03/W04] 只给建议；2-6人、唯一归属由引擎结算。"""
        raise NotImplementedError("TODO[W03/W04]: 联盟决策尚未实现")
