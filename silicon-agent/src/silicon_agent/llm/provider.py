"""W05 插槽：供应商SDK适配。未选提供方，不安装或调用具体SDK。"""
from ..contracts.llm import LLMRequest, LLMResponse


class SDKProvider:
    async def generate(self, request: LLMRequest) -> LLMResponse:
        """TODO[W05] 凭据从环境/团队配置获取，不进入请求记录或返回值。"""
        raise NotImplementedError("TODO[W05]: SDK 适配尚未实现，不会发出网络请求")
