"""W05 插槽：后台结果只进收件箱，不直接写世界。"""
from ..contracts.llm import PendingSocialDecision


class DecisionInbox:
    def put(self, decision: PendingSocialDecision) -> None:
        """TODO[W05] 去重、有界队列与线程/事件循环边界。"""
        raise NotImplementedError("TODO[W05]: 结果入箱尚未实现")

    def drain(self, run_id: str, sim_time: float) -> tuple[PendingSocialDecision, ...]:
        """TODO[W05] 由权威循环在合法时机消费，不自行推进时钟。"""
        raise NotImplementedError("TODO[W05]: 结果消费尚未实现")
