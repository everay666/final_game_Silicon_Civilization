"""Week1 stateless fixed script, NOT an autonomous governance/foraging policy."""
from collections.abc import Sequence
from ..contracts.decisions import (
    ActionIntent, IdlePayload, SocialIntent, Week1IntentError, validate_week1_intent,
)
from ..contracts.mock import MockStep
from ..contracts.observation import AgentObservation


class MockPolicy:
    def __init__(self, script: Sequence[MockStep] = ()):
        self._script = tuple(MockStep.model_validate(step.model_dump(warnings=False)) for step in script)

    @property
    def script(self) -> tuple[MockStep, ...]:
        return self._script

    def decide(self, observation: AgentObservation) -> ActionIntent:
        observation = AgentObservation.model_validate(observation.model_dump(by_alias=True, warnings=False))
        intent = ActionIntent(run_id=observation.run_id, agent_id=observation.self_state.id,
                              tick_id=observation.tick_id, payload=IdlePayload())
        return validate_week1_intent(intent, observation)

    def decide_social(self, observation: AgentObservation) -> SocialIntent | None:
        observation = AgentObservation.model_validate(observation.model_dump(by_alias=True, warnings=False))
        self.decide(observation)  # alive/shape check only; NEVER submit this IDLE.
        for step in self._script:
            if step.run_id != observation.run_id or step.agent_id != observation.self_state.id:
                continue
            intent = SocialIntent(run_id=step.run_id, agent_id=step.agent_id,
                                  tick_id=observation.tick_id, payload=step.payload)
            try:
                return validate_week1_intent(intent, observation)
            except Week1IntentError:
                continue
        return None
