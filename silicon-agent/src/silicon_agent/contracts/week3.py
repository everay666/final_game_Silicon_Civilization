"""Opt-in Week3 intents; Week1/Week2 wire contracts remain unchanged.

Help is a message-channel payload (scope/text), never a physical action. All
physical settlement, validation, resource transfer and trust remain backend-owned.
"""
from typing import Annotated, Literal

from pydantic import Field

from .base import ContractModel, Identifier
from .decisions import Tick
from .week2 import CancelPayload, MovePayload, OwnFeedback, RestPayload

Resource = Literal['food', 'water']


class DefendPayload(ContractModel):
    type: Literal['DEFEND'] = 'DEFEND'


class GivePayload(ContractModel):
    type: Literal['GIVE'] = 'GIVE'
    target_id: Identifier
    resource: Resource
    amount: Annotated[float, Field(strict=True, gt=0, le=1, allow_inf_nan=False)]


class HelpPayload(ContractModel):
    scope: Literal['local'] = 'local'
    text: Literal['SC3_HELP:food', 'SC3_HELP:water']


class OfferPayload(ContractModel):
    """A binding barter offer; the engine settles it atomically on acceptance."""

    kind: Literal['offer'] = 'offer'
    target_id: Identifier
    give_resource: Resource
    give_amount: Annotated[float, Field(strict=True, gt=0, le=2, allow_inf_nan=False)]
    want_resource: Resource
    want_amount: Annotated[float, Field(strict=True, gt=0, le=2, allow_inf_nan=False)]


class DealResponsePayload(ContractModel):
    """Answer someone else's offer: settle it now, or decline it."""

    kind: Literal['accept', 'reject']
    offer_id: Identifier


Week3Payload = (MovePayload | CancelPayload | RestPayload | DefendPayload | GivePayload
                | HelpPayload | OfferPayload | DealResponsePayload)


class Week3Intent(ContractModel):
    run_id: Identifier
    agent_id: Identifier
    tick_id: Tick
    payload: Week3Payload
    reason: Identifier
    request_event_id: Identifier | None = None
