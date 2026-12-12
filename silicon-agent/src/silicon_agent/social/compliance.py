"""Read-only soft-quota guard, never an autonomous deliberate-violation policy.

Backend quota metering/evidence/penalties remain authoritative. Missing keys mean
unknown/unrestricted locally, not a manufactured zero. This is no world barrier.
"""
from copy import deepcopy
from math import isfinite

from ..contracts.observation import AgentObservation


class CompliancePolicy:
    @staticmethod
    def allowed_amount(observation: AgentObservation, resource: str, requested: float) -> float:
        if resource not in ('food', 'water'):
            raise ValueError('unknown quota resource')
        if type(requested) not in (int, float) or not isfinite(requested) or requested < 0:
            raise ValueError('requested amount must be finite and nonnegative')
        alliance = observation.governance.alliance
        if alliance is None or resource not in alliance.remaining_quota:
            return requested
        return min(requested, alliance.remaining_quota[resource])

    def constrain_payload(self, observation: AgentObservation, payload: dict) -> dict | None:
        result = deepcopy(payload)
        kind = result.get('type')
        if kind in ('ROB', 'ATTACK', 'HUNT') or result.get('violate_quota', False) is not False:
            return None
        resource = {'HARVEST': 'food', 'FETCH_WATER': 'water'}.get(kind)
        if resource is not None:
            amount = self.allowed_amount(observation, resource, result['amount'])
            if amount <= 0:
                return None
            result['amount'], result['violate_quota'] = amount, False
        return result

    def decide(self, observation: AgentObservation, candidate):
        """Preserve an intent's type/metadata; reject unsafe or exhausted candidates.

        A native dictionary is also accepted at the composition boundary. No
        candidate or observation is mutated and no execution success is implied.
        """
        if isinstance(candidate, dict):
            return self.constrain_payload(observation, candidate)
        payload = self.constrain_payload(observation, candidate.payload.model_dump(mode='json'))
        if payload is None:
            return None
        data = candidate.model_dump(mode='json')
        data['payload'] = payload
        return type(candidate).model_validate(data)
