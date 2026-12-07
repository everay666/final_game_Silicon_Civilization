"""W05 插槽：原方案最多一次重试；不擅定可重试错误或预算口径。"""
from ..contracts.llm import RequestContext


class RetryPolicy:
    def should_retry(self, error_code: str, attempt: int, context: RequestContext) -> bool:
        """TODO[W05] 错误类型、有效期与次数；不可无限重试。"""
        raise NotImplementedError("TODO[W05]: 重试策略尚未实现")
