"""Week2 reserve preference only; no sharing, fairness enforcement or punishment."""
from ..contracts.observation import AgentObservation
from ..contracts.week2 import PhysicalIntent, Week2Config


class PersonalityPolicy:
    def __init__(self, config: Week2Config | None = None):
        self.config = Week2Config.model_validate((config or Week2Config()).model_dump())

    def reserve_seconds(self, observation: AgentObservation) -> float:
        return (self.config.selfish_reserve_seconds
                if observation.self_state.personality == 'selfish'
                else self.config.other_reserve_seconds)

    def choose(self, observation: AgentObservation,
               candidates: tuple[PhysicalIntent, ...]) -> PhysicalIntent | None:
        """Stable caller-ranked choice. Personality changes reserve, never permissions."""
        if not candidates:
            return None
        for candidate in candidates:
            if (candidate.run_id, candidate.agent_id, candidate.tick_id) != (
                    observation.run_id, observation.self_state.id, observation.tick_id):
                raise ValueError('candidate context mismatch')
        return PhysicalIntent.model_validate(candidates[0].model_dump())
