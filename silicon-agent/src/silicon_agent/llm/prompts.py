"""W04/W05 插槽：结构化社会决策 Prompt，不包含具体提示词。"""
from ..contracts.llm import PromptPayload
from ..contracts.observation import AgentObservation


class PromptBuilder:
    def build(self, observation: AgentObservation, decision_kind: str) -> PromptPayload:
        """TODO[W04/W05] 仅使用合法观察，版本化Prompt，隔离不可信消息。"""
        raise NotImplementedError("TODO[W04/W05]: Prompt 构建尚未实现")
