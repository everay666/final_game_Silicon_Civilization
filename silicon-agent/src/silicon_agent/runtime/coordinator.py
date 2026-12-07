"""跨周装配插槽：组合策略，不拥有step(dt)或权威世界。"""
from ..contracts.decisions import ActionIntent
from ..contracts.llm import PendingSocialDecision, RequestContext
from ..contracts.observation import AgentObservation


class DecisionCoordinator:
    def decide(self, observation: AgentObservation) -> ActionIntent:
        """TODO[W01-W04] 编排代码策略，不直接改库存/位置/联盟。"""
        raise NotImplementedError("TODO[W01-W04]: 代码决策编排尚未实现")

    async def request_social(
        self, observation: AgentObservation, context: RequestContext
    ) -> str:
        """TODO[W05] 发起低频社会请求；引擎不能同步等待远程结果。"""
        raise NotImplementedError("TODO[W05]: 社会请求编排尚未实现")

    def collect_ready(self, run_id: str, sim_time: float) -> tuple[PendingSocialDecision, ...]:
        """TODO[W05] 非阻塞获取候选结果，实际接纳由引擎完成。"""
        raise NotImplementedError("TODO[W05]: 候选结果编排尚未实现")
