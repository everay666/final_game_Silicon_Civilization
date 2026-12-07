"""W04 插槽：修改配额/接纳/开除提案及投票。"""
from ..contracts.decisions import SocialIntent
from ..contracts.observation import AgentObservation


class GovernancePolicy:
    def decide(self, observation: AgentObservation) -> SocialIntent | None:
        """TODO[W04] 生成议事意图；分母/生效时间等未决规则须先确认。"""
        raise NotImplementedError("TODO[W04]: 提案与投票尚未实现")
