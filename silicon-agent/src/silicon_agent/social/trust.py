"""Read-only interpretation of backend-authorized trust and governance evidence.

No update/decay/penalty formula lives here. Messages and personality labels never
become evidence; absent trust uses the backend initial value zero.
"""
from ..contracts.observation import AgentObservation


class TrustPolicy:
    @staticmethod
    def score(observation: AgentObservation, agent_id: str) -> float:
        return observation.self_state.trust.get(agent_id, 0.0)

    @staticmethod
    def has_violation(observation: AgentObservation, agent_id: str) -> bool:
        """Own genuine evidence in the current alliance, including former offenders.

        This is not an expulsion eligibility check: governance must separately
        require that its target is still a living/current member.
        """
        alliance = observation.governance.alliance
        own = observation.self_state
        if (alliance is None or own.alliance_id != alliance.id
                or observation.governance.alliance_id != alliance.id
                or own.id not in alliance.members or agent_id == own.id):
            return False
        return any(e.alliance_id == alliance.id and e.offender_id == agent_id
                   for e in observation.governance.evidence)
