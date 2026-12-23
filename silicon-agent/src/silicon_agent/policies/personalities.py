"""Week2 reserve preference plus the single personality behaviour table.

The reserve preference stays configurable via Week2Config; every OTHER persona
lever lives in one table below, so an experiment can read the exact behavioural
contract and aggregate outcomes per persona instead of hunting scattered ifs.
"""

from ..contracts.observation import AgentObservation
from ..contracts.week2 import PhysicalIntent, Week2Config

# Single source of truth for the new-mechanism behaviour per persona.
#   rob:      False = never; "needy" = only when that resource is actually short.
#   attack:   False = never; "offender" = only a proven violator.
#   offer/accept_margin: -1 profit-only, 0 even, +1 can be generous,
#             "offender" = refuses to deal with a known violator.
#   cooperate: "eager" applies freely; "secure" applies only when safe and
#             stocked; "clean" refuses to associate with a known violator.
PERSONALITY_PROFILE = {
    "selfish":  {"rob": "needy",    "attack": False,      "offer_margin": -1, "accept_margin": -1,
                 "cooperate": "secure"},
    "generous": {"rob": False,      "attack": False,      "offer_margin": +1, "accept_margin": +1,
                 "cooperate": "eager"},
    "fair":     {"rob": False,      "attack": False,      "offer_margin": 0,  "accept_margin": 0,
                 "cooperate": "eager"},
    "punisher": {"rob": False,      "attack": "offender", "offer_margin": 0,  "accept_margin": "offender",
                 "cooperate": "clean"},
}

DEFAULT_PROFILE = {"rob": False, "attack": False, "offer_margin": 0,
                   "accept_margin": 0, "cooperate": "eager"}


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

