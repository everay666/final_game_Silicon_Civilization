"""W05 插槽：有界异步队列、并发、超时及关闭；无任务被启动。"""
from ..contracts.llm import LLMRequest


class LLMScheduler:
    async def submit(self, request: LLMRequest) -> str:
        """TODO[W05] 提交而非在引擎tick中等待远程结果；排队上限待确认。"""
        raise NotImplementedError("TODO[W05]: 异步调度尚未实现")

    async def close(self) -> None:
        """TODO[W05] 关闭/重置时清理后台任务，防止未回收请求。"""
        raise NotImplementedError("TODO[W05]: 调度器生命周期尚未实现")
