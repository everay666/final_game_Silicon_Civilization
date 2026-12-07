"""Pure decisions-body adapter; no new router, HTTP client or service."""
from typing import Annotated, Literal
from pydantic import Field
from ..contracts.base import ContractModel
from ..contracts.decisions import GovernancePayload, SocialIntent, validate_week1_intent
from ..contracts.observation import AgentObservation
from ..runtime.coordinator import DecisionCoordinator


class DecisionRequest(ContractModel):
    command_id: Annotated[str, Field(min_length=1, max_length=80, pattern=r'^[a-zA-Z0-9_-]+$')]
    expected_version: Annotated[int, Field(strict=True, ge=0)]
    agent_id: Annotated[str, Field(min_length=1, max_length=32)]
    channel: Literal['governance'] = 'governance'
    expires_tick: Annotated[int, Field(strict=True, gt=0, le=12000)]
    payload: GovernancePayload


def build_decision_request(intent: SocialIntent, observation: AgentObservation, *,
                           command_id: str, expected_version: int, expires_tick: int) -> dict:
    """run_id selects /api/runs/{run_id}/decisions; it is NOT an extra body key.

    Caller supplies current control version, unique command ID and absolute expiry.
    No transport, retries or lifecycle ownership is implied.
    """
    if not isinstance(intent, SocialIntent):
        raise TypeError('only governance SocialIntent may be submitted')
    intent = validate_week1_intent(intent, observation)
    request = DecisionRequest(command_id=command_id, expected_version=expected_version,
                              agent_id=intent.agent_id, expires_tick=expires_tick, payload=intent.payload)
    if request.expires_tick <= observation.tick_id:
        raise ValueError('expires_tick must be strictly in the future')
    return request.model_dump(mode='json')


def create_router(coordinator: DecisionCoordinator):
    """Unimplemented legacy declaration; use the authoritative backend API."""
    raise NotImplementedError('No second API service is authorized for Week1')
