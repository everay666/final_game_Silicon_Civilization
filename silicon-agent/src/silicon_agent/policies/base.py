"""策略接口声明；W01 Mock提供IDLE，W02求生等策略仍待实现。"""
from typing import Protocol
from ..contracts.decisions import ActionIntent
from ..contracts.observation import AgentObservation


class AgentPolicy(Protocol):
    def decide(self, observation: AgentObservation) -> ActionIntent:
        """实现方不得越过观察边界读取全局世界。"""
        ...
