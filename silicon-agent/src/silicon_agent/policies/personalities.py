"""W02-W03 插槽：四类性格只影响选择，不改变信息/物理能力。"""
from ..contracts.decisions import ActionIntent
from ..contracts.observation import AgentObservation


class PersonalityPolicy:
    def choose(
        self, observation: AgentObservation, candidates: tuple[ActionIntent, ...]
    ) -> ActionIntent:
        """TODO[W02/W03] 自私/慷慨/公平/惩罚者的偏好；参数待配置冻结。"""
        raise NotImplementedError("TODO[W02/W03]: 四类偏好与储备逻辑尚未实现")
