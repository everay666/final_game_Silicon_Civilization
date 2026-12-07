"""Dependency-injected thin adapters; no backend imports, world writes or scheduler."""
from collections.abc import Callable, Mapping
from ..contracts.decisions import ActionIntent
from ..contracts.llm import PendingSocialDecision
from ..contracts.observation import AgentObservation
from ..observation.builder import parse_observation
from ..policies.mock import MockPolicy


class BackendObservationReader:
    def __init__(self, observe_callable: Callable[[str, str], Mapping[str, object]], run_id: str):
        if not isinstance(run_id, str) or not run_id.strip():
            raise ValueError('nonblank run_id required')
        self._observe = observe_callable
        self.run_id = run_id

    def get_observation_source(self, agent_id: str) -> Mapping[str, object]:
        observation = parse_observation(self._observe(self.run_id, agent_id), agent_id)
        if observation.run_id != self.run_id:
            raise ValueError('run_id mismatch')
        return observation.model_dump(mode='python', by_alias=True)


class EngineAdapter:
    def __init__(self, policy: MockPolicy | None = None):
        self.policy = policy if policy is not None else MockPolicy()

    def on_decision_due(self, observation: AgentObservation) -> ActionIntent:
        """Module-only compatibility result; not submitted by either adapter."""
        return self.policy.decide(observation)

    def headless_policy(self, raw: Mapping[str, object]) -> tuple[tuple[str, dict], ...]:
        observation = parse_observation(raw)
        intent = self.policy.decide_social(observation)
        return () if intent is None else (('governance', intent.payload.model_dump(mode='json')),)

    async def governance_adapter(self, raw: dict) -> dict | None:
        """Pass this callable to the backend's EXISTING PolicyBridge."""
        decisions = self.headless_policy(raw)
        return decisions[0][1] if decisions else None

    def on_tick(self, run_id: str, sim_time: float) -> tuple[PendingSocialDecision, ...]:
        """W05 placeholder; do not duplicate the existing backend scheduler."""
        raise NotImplementedError('W05 lifecycle is not implemented here')
