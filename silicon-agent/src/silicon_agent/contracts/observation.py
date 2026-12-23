"""Typed backend-local wire. Authorization/LOS belong to the backend, not this model."""
from typing import Annotated, Literal
from pydantic import Field, JsonValue, model_serializer
from .base import ContractModel, Identifier, NonNegativeFinite, FiniteCoordinate
from .enums import ActionState, Personality

Position = tuple[FiniteCoordinate, FiniteCoordinate]
StrictBool = Annotated[bool, Field(strict=True)]
Count = Annotated[int, Field(strict=True, ge=0)]
KnownEvent = dict[str, JsonValue]  # W03 type import only; own backend-authorized memory.


class SelfView(ContractModel):
    id: Identifier
    position: Position
    personality: Personality
    alive: StrictBool
    hp: NonNegativeFinite
    stamina: NonNegativeFinite
    food: NonNegativeFinite
    water: NonNegativeFinite
    alliance_id: Identifier | None
    action: ActionState
    target_id: Identifier | None
    action_progress: FiniteCoordinate | None
    memory: tuple[KnownEvent, ...]
    trust: dict[Identifier, FiniteCoordinate]


class VisibleEntity(ContractModel):
    id: Identifier
    position: Position
    health_band: Literal['healthy', 'hurt', 'critical']
    alliance_id: Identifier | None


class KnownResource(ContractModel):
    id: Identifier
    kind: str
    position: Position
    amount: NonNegativeFinite
    capacity: NonNegativeFinite
    regen_rate: NonNegativeFinite


class VisibleAnimal(ContractModel):
    id: Identifier
    kind: str
    position: Position
    health_band: Literal['healthy', 'hurt', 'critical']


class VisibleLoot(ContractModel):
    id: Identifier
    position: Position
    food: NonNegativeFinite
    water: NonNegativeFinite
    expires_at: NonNegativeFinite


class ApplicationView(ContractModel):
    id: Identifier
    applicant_id: Identifier
    target_id: Identifier
    alliance_id: Identifier | None
    approved: StrictBool
    expires_at: NonNegativeFinite


class ProposalView(ContractModel):
    id: Identifier
    kind: str
    proposer_id: Identifier
    deadline: NonNegativeFinite | None
    target_id: Identifier | None
    resource: str | None
    quota: Count | None
    rule: str | None = None
    value: JsonValue | None = None
    eligible: tuple[Identifier, ...]
    votes_cast: Count


class AllianceView(ContractModel):
    id: Identifier
    members: tuple[Identifier, ...]
    quotas: dict[str, NonNegativeFinite]
    founded_at: NonNegativeFinite
    next_meeting_at: NonNegativeFinite
    proposal: ProposalView | None
    no_attack: StrictBool
    no_rob: StrictBool
    remaining_quota: dict[str, NonNegativeFinite]
    rules: dict[str, JsonValue] = {}


class EvidenceView(ContractModel):
    event_id: Identifier
    alliance_id: Identifier
    offender_id: Identifier
    kind: Literal['quota', 'attack', 'rob']


class GovernanceView(ContractModel):
    alliance_id: Identifier | None
    alliance: AllianceView | None
    applications: tuple[ApplicationView, ...]
    evidence: tuple[EvidenceView, ...]
    cooldown_until: NonNegativeFinite


class OfferView(ContractModel):
    """A binding barter offer as seen by one of its two parties."""

    offer_id: Identifier
    proposer_id: Identifier
    target_id: Identifier
    give_resource: Literal['food', 'water']
    give_amount: NonNegativeFinite
    want_resource: Literal['food', 'water']
    want_amount: NonNegativeFinite
    expires_at: NonNegativeFinite
    status: str = 'open'


class MessageView(ContractModel):
    event_id: Identifier
    sender_id: Identifier
    scope: Literal['local', 'alliance']
    text: str
    sim_time: NonNegativeFinite
    offer: OfferView | None = None

    @model_serializer(mode='wrap')
    def _omit_absent_offer(self, handler):
        """Keep the wire byte-identical for plain messages (no 'offer': null)."""
        data = handler(self)
        if isinstance(data, dict) and data.get('offer') is None:
            data.pop('offer', None)
        return data


class AgentObservation(ContractModel):
    run_id: Identifier
    tick_id: Count
    sim_time: NonNegativeFinite
    self_state: SelfView = Field(alias='self')
    governance: GovernanceView
    messages: tuple[MessageView, ...]
    agents: tuple[VisibleEntity, ...]
    resources: tuple[KnownResource, ...]
    animals: tuple[VisibleAnimal, ...]
    loot: tuple[VisibleLoot, ...]


class AnimalObservation(ContractModel):
    """W02 declaration only; no animal policy or alternative authority."""
    run_id: Identifier
    tick_id: Count
    sim_time: NonNegativeFinite
    animal_id: Identifier
    position: Position
