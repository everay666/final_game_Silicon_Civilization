"""Approved Week2 code-policy configuration and physical wire, separate from Week1 Mock."""
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .base import ContractModel, Identifier, NonNegativeFinite
from .decisions import Tick

Positive = Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]
Coordinate = Annotated[float, Field(strict=True, ge=0, le=24, allow_inf_nan=False)]


class Week2Config(ContractModel):
    rest_below: Positive = 12.0
    rest_until: Positive = 45.0
    idle_rest_until: Positive = 90.0
    selfish_reserve_seconds: Positive = 95.0
    other_reserve_seconds: Positive = 70.0
    exploration_metres: Annotated[float, Field(strict=True, gt=0, le=2, allow_inf_nan=False)] = 2.0
    stuck_seconds: Positive = 2.0
    avoid_seconds: Positive = 5.0
    retry_seconds: Positive = 0.5

    @model_validator(mode='after')
    def ordered_stamina(self):
        if not self.rest_below < self.rest_until <= self.idle_rest_until <= 100:
            raise ValueError('require rest_below < rest_until <= idle_rest_until <= 100')
        return self


class MovePayload(ContractModel):
    type: Literal['MOVE'] = 'MOVE'
    target: tuple[Coordinate, Coordinate]


class RestPayload(ContractModel):
    type: Literal['REST'] = 'REST'


class PhysicalIdlePayload(ContractModel):
    type: Literal['IDLE'] = 'IDLE'


class CancelPayload(ContractModel):
    type: Literal['CANCEL'] = 'CANCEL'


class HarvestPayload(ContractModel):
    type: Literal['HARVEST'] = 'HARVEST'
    target_id: Identifier
    amount: Annotated[float, Field(strict=True, gt=0, le=3, allow_inf_nan=False)]
    violate_quota: Literal[False] = False


class WaterPayload(ContractModel):
    type: Literal['FETCH_WATER'] = 'FETCH_WATER'
    target_id: Identifier
    amount: Annotated[float, Field(strict=True, gt=0, le=4, allow_inf_nan=False)]
    violate_quota: Literal[False] = False


# Conflict intents. The engine has always executed these four kinds (see
# backend/app/engine/simulation.py SPEC): they were simply never offered to the
# model. Amounts match the engine caps exactly so a chosen payload is never
# rejected for shape alone; legality (range/stamina/cooldown) stays engine-owned.
class AttackPayload(ContractModel):
    type: Literal['ATTACK'] = 'ATTACK'
    target_id: Identifier


class RobPayload(ContractModel):
    type: Literal['ROB'] = 'ROB'
    target_id: Identifier
    resource: Literal['food', 'water']
    amount: Annotated[float, Field(strict=True, gt=0, le=3, allow_inf_nan=False)]


class HuntPayload(ContractModel):
    type: Literal['HUNT'] = 'HUNT'
    target_id: Identifier


class PickupPayload(ContractModel):
    type: Literal['PICKUP'] = 'PICKUP'
    target_id: Identifier
    resource: Literal['food', 'water']
    amount: Annotated[float, Field(strict=True, gt=0, le=4, allow_inf_nan=False)]


PhysicalPayload = Annotated[
    MovePayload | RestPayload | PhysicalIdlePayload | CancelPayload | HarvestPayload | WaterPayload
    | AttackPayload | RobPayload | HuntPayload | PickupPayload,
    Field(discriminator='type'),
]


class PhysicalIntent(ContractModel):
    run_id: Identifier
    agent_id: Identifier
    tick_id: Tick
    payload: PhysicalPayload
    reason: Identifier  # Module explanation, NEVER sent as part of the backend payload.


class OwnFeedback(ContractModel):
    """Minimum own execution fields. Not a global event or a success prediction."""
    run_id: Identifier
    agent_id: Identifier
    tick_id: Tick
    event_id: Identifier
    kind: Literal['action_started', 'action_completed', 'action_failed',
                  'decision_rejected', 'resource_harvested']
    action: str | None = None
    target_id: str | None = None
    reason: str | None = None
    amount: NonNegativeFinite | None = None
