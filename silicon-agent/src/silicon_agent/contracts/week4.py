"""Versioned autonomous governance wire; Week1's four-action union stays unchanged.

These are requests, never authoritative membership, evidence, votes or quota effects.
"""
from typing import Annotated, Literal

from pydantic import Field, JsonValue, TypeAdapter

from .base import ContractModel, Identifier
from .decisions import ApplyPayload, AcceptPayload, JoinPayload, VotePayload, Tick


class LeavePayload(ContractModel):
    action: Literal['leave'] = 'leave'


class QuotaProposalPayload(ContractModel):
    action: Literal['propose'] = 'propose'
    kind: Literal['quota'] = 'quota'
    resource: Literal['food', 'water']
    quota: Annotated[int, Field(strict=True)]

    @classmethod
    def allowed_quotas(cls, resource: str) -> tuple[int, ...]:
        return {'food': (2, 4, 6), 'water': (2, 4, 8)}[resource]

    def model_post_init(self, context):
        if self.quota not in self.allowed_quotas(self.resource):
            raise ValueError('unsupported quota tier')


RULE_CHOICES = {
    'food_quota': (2, 4, 6),
    'water_quota': (2, 4, 8),
    'meeting_period': (30, 60, 120),
    'vote_rule': ('majority', 'two_thirds'),
}


class RuleProposalPayload(ContractModel):
    action: Literal['propose'] = 'propose'
    kind: Literal['rule'] = 'rule'
    rule: Literal['food_quota', 'water_quota', 'meeting_period', 'vote_rule']
    value: JsonValue

    def model_post_init(self, context):
        if self.value not in RULE_CHOICES[self.rule]:
            raise ValueError('unsupported rule value')


class ExpelProposalPayload(ContractModel):
    action: Literal['propose'] = 'propose'
    kind: Literal['expel'] = 'expel'
    target_id: Identifier
    evidence_id: Identifier


ProposalPayload = Annotated[QuotaProposalPayload | ExpelProposalPayload | RuleProposalPayload,
                            Field(discriminator='kind')]
GovernancePayload = Annotated[
    ApplyPayload | AcceptPayload | JoinPayload | LeavePayload | VotePayload | ProposalPayload,
    Field(discriminator='action'),
]
GOVERNANCE_PAYLOAD = TypeAdapter(GovernancePayload)


class GovernanceIntent(ContractModel):
    run_id: Identifier
    agent_id: Identifier
    tick_id: Tick
    payload: GovernancePayload


def native_payload(payload: dict) -> dict:
    """Strict validation, exact native fields, no optional null padding."""
    return GOVERNANCE_PAYLOAD.validate_python(payload).model_dump(mode='json')
