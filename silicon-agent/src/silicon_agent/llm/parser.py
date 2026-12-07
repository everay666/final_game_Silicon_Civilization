"""W04/W05 插槽：响应Schema、社会动作白名单、参数关联校验。"""
from ..contracts.decisions import SocialIntent
from ..contracts.llm import RequestContext


class ResponseParser:
    def parse(self, raw_text: str, context: RequestContext) -> SocialIntent:
        """TODO[W04/W05] 不信任模型给出的身份/运行ID；校验与上下文绑定。"""
        raise NotImplementedError("TODO[W04/W05]: 响应解析和白名单校验尚未实现")
