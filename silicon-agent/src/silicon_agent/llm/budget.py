"""W05 插槽：每场预算；原子性、重试计数方式须先确认。"""
from ..contracts.llm import LLMRequest


class BudgetManager:
    def reserve(self, request: LLMRequest, attempt: int) -> bool:
        """TODO[W05] 并发安全预留、预算耗尽路径与用量未知情况。"""
        raise NotImplementedError("TODO[W05]: 预算控制尚未实现")
