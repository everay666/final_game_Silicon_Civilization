"""Week1 原生治理载荷与局部预检；接受、计票和执行仍由后端负责。"""
from math import dist
from typing import Annotated, Literal, TypeVar

from pydantic import Field

from .base import ContractModel, Identifier
from .observation import AgentObservation

Tick = Annotated[int, Field(strict=True, ge=0)]


class ApplyPayload(ContractModel):
    action: Literal["apply"] = "apply"
    target_id: Identifier


class AcceptPayload(ContractModel):
    action: Literal["accept"] = "accept"
    application_id: Identifier


class JoinPayload(ContractModel):
    action: Literal["join"] = "join"
    application_id: Identifier


class VotePayload(ContractModel):
    action: Literal["vote"] = "vote"
    proposal_id: Identifier
    vote: Literal["yes", "no", "abstain"]


GovernancePayload = Annotated[
    ApplyPayload | AcceptPayload | JoinPayload | VotePayload,
    Field(discriminator="action"),
]


class IdlePayload(ContractModel):
    type: Literal["IDLE"] = "IDLE"


class ActionIntent(ContractModel):
    """仅模块级IDLE结果；薄适配器不会自动提交物理动作。"""
    run_id: Identifier
    agent_id: Identifier
    tick_id: Tick
    payload: IdlePayload


class SocialIntent(ContractModel):
    run_id: Identifier
    agent_id: Identifier
    tick_id: Tick
    payload: GovernancePayload


class ExecutionFeedback(ContractModel):
    """未来反馈类型占位；不能伪造已被后端接受。"""
    run_id: str
    agent_id: str
    sim_time: float
    intent_id: str
    accepted: bool
    reason_code: str | None


class Week1IntentError(ValueError):
    """当前局部观察不满足脚本的公开前置条件。"""


IntentT = TypeVar("IntentT", ActionIntent, SocialIntent)


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise Week1IntentError(message)


def validate_week1_intent(intent: IntentT, observation: AgentObservation) -> IntentT:
    """只检查观察中能证明的条件，不重建世界或替代权威重验。

    相同观察允许重复输出；是否已投票等未公开状态由后端处理。
    """
    if not isinstance(intent, (ActionIntent, SocialIntent)):
        raise TypeError("expected ActionIntent or SocialIntent")
    intent = type(intent).model_validate(intent.model_dump(warnings=False))
    if not isinstance(observation, AgentObservation):
        raise TypeError("expected AgentObservation")
    observation = AgentObservation.model_validate(
        observation.model_dump(by_alias=True, warnings=False))
    own = observation.self_state
    _require(own.alive and own.action != "DEAD", "agent is dead")
    _require(intent.run_id == observation.run_id, "run_id mismatch")
    _require(intent.agent_id == own.id, "agent_id mismatch")
    _require(intent.tick_id == observation.tick_id, "tick_id mismatch")
    if isinstance(intent, ActionIntent):
        return intent

    gov = observation.governance
    payload = intent.payload
    nearby = {a.id: a for a in observation.agents
              if dist(own.position, a.position) <= 3.0 + 1e-9}
    free = gov.alliance_id is None and observation.sim_time + 1e-9 >= gov.cooldown_until
    if isinstance(payload, ApplyPayload):
        _require(free, "application requires a free actor")
        target = nearby.get(payload.target_id)
        _require(target is not None and payload.target_id != own.id,
                 "application target must be locally visible within 3m")
        _require(not any(
            a.applicant_id == own.id and observation.sim_time < a.expires_at
            and (a.target_id == target.id if target.alliance_id is None
                 else a.alliance_id == target.alliance_id)
            for a in gov.applications
        ), "application already pending")
    elif isinstance(payload, (AcceptPayload, JoinPayload)):
        app = next((a for a in gov.applications if a.id == payload.application_id), None)
        _require(app is not None and observation.sim_time < app.expires_at,
                 "application missing or expired")
        _require(free, "actor is not free")
        if isinstance(payload, AcceptPayload):
            _require(app.target_id == own.id and app.alliance_id is None and not app.approved,
                     "not an unapproved application addressed to this agent")
            _require(app.applicant_id in nearby and
                     nearby[app.applicant_id].alliance_id is None, "applicant is not nearby/free")
        else:
            _require(app.applicant_id == own.id and app.approved,
                     "join requires own approved application")
            _require(own.action in ("IDLE", "REST"), "join actor is busy")
            if app.alliance_id is None:
                _require(app.target_id in nearby and
                         nearby[app.target_id].alliance_id is None, "join target is not nearby/free")
            else:
                _require(any(a.alliance_id == app.alliance_id for a in nearby.values()),
                         "no visible nearby member of target alliance")
    else:
        alliance = gov.alliance
        _require(alliance is not None and own.id in alliance.members,
                 "vote requires own alliance membership")
        proposal = alliance.proposal
        _require(proposal is not None and proposal.id == payload.proposal_id,
                 "proposal not visible/current")
        _require(own.id in proposal.eligible, "agent is not eligible")
        _require(proposal.deadline is not None and observation.sim_time < proposal.deadline,
                 "voting deadline unknown or reached")
    return intent
