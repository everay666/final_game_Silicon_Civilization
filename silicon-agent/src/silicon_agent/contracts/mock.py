"""Fixed script of native governance payloads; no hidden success cursor."""
from .base import ContractModel, Identifier
from .decisions import GovernancePayload


class MockStep(ContractModel):
    run_id: Identifier
    agent_id: Identifier
    payload: GovernancePayload
