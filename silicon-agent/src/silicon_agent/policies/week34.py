"""Opt-in W3/4 composition. W2 is unchanged; only chosen intents own state.

The synchronous headless path never imports an SDK or reads a World. A per-agent
copy of the *W2 policy* is used as a transaction: previewing a losing candidate
must not create a pending command, ownership, exploration visit or quota block.
"""
from copy import deepcopy
from dataclasses import dataclass, field
from math import dist
from typing import Literal

from ..contracts.observation import AgentObservation
from ..contracts.week2 import (CancelPayload, MovePayload, OwnFeedback,
                                RestPayload, Week2Config)
from ..contracts.week3 import HelpPayload
from ..social.compliance import CompliancePolicy
from ..social.governance import GovernancePolicy
from ..social.sharing import SharingPolicy
from ..social.threat import ThreatPolicy
from .survival import CONSUMPTION, SurvivalPolicy, _State
from .targeting import EPS


@dataclass(frozen=True)
class RuleDecision:
    run_id: str
    agent_id: str
    tick_id: int
    channel: Literal['physical', 'governance', 'message']
    payload: dict
    reason: str
    source: str = 'rule'

    def model_dump(self, **_):
        return deepcopy(vars(self))


class _SurvivalTransaction(SurvivalPolicy):
    """Read only our own W2 execution state, never alter the standalone baseline."""
    def owns_move(self, obs):
        state = self._states.get((obs.run_id, obs.self_state.id))
        return bool(state and state.active and isinstance(state.active.payload, MovePayload)
                    and obs.self_state.action == 'MOVE')

    def executable_resources(self, obs, *, low_rest=False):
        own = obs.self_state
        state = self._states.get((obs.run_id, own.id))
        if (low_rest or own.action not in ('IDLE', 'REST') or own.stamina < .05
                or state is None or state.pending is not None
                or obs.sim_time + EPS < state.retry_until):
            return frozenset()
        result = set()
        reserve = self.personalities.reserve_seconds(obs)
        for resource in ('food', 'water'):
            if getattr(own, resource) + EPS >= reserve * CONSUMPTION[resource]:
                continue
            if (resource in state.quota_blocks and state.quota_blocks[resource]
                    == self._quota_signature(obs, resource)):
                continue
            excluded = frozenset(k for k, until in state.avoided_nodes.items()
                                 if until > obs.sim_time)
            target = self.targets.select(obs, resource, excluded)
            if target is not None:
                result.add(resource)
        return frozenset(result)


@dataclass
class _Session:
    survival: _SurvivalTransaction
    governance: GovernancePolicy
    threat: ThreatPolicy = field(default_factory=ThreatPolicy)
    sharing: SharingPolicy = field(default_factory=SharingPolicy)
    sample: AgentObservation | None = None
    low_rest: bool = False
    submitted_at: float = -float('inf')


class Week34Policy:
    def __init__(self, *, mode='none', config: Week2Config | None = None):
        GovernancePolicy(mode=mode)  # validate without guessing a backend mode
        self.mode = mode
        self.config = config or Week2Config()
        self._sessions = {}
        self.compliance = CompliancePolicy()

    def reset(self):
        self._sessions.clear()

    def feedback(self, event: OwnFeedback):
        event = OwnFeedback.model_validate(event.model_dump())
        session = self._sessions.get((event.run_id, event.agent_id))
        if session is not None:
            session.survival.feedback(event)
            session.threat.feedback(event)
            session.sharing.feedback(event)

    def decide(self, observation: AgentObservation) -> RuleDecision | None:
        obs = AgentObservation.model_validate(observation.model_dump(by_alias=True))
        own = obs.self_state
        key = (obs.run_id, own.id)
        session = self._sessions.setdefault(key, _Session(
            _SurvivalTransaction(self.config), GovernancePolicy(mode=self.mode)))
        old = session.sample
        if old is not None:
            if obs.tick_id < old.tick_id or obs.sim_time < old.sim_time:
                raise ValueError('reset composition between headless invocations')
            if obs.tick_id == old.tick_id:
                if obs != old:
                    raise ValueError('changed observation at the same tick')
                return None  # at most one command, not replay on repeated callback
        session.sample = obs
        session.threat.observe(obs)
        session.governance.observe(obs)
        if own.stamina < self.config.rest_below:
            session.low_rest = True
        elif own.stamina >= self.config.rest_until:
            session.low_rest = False
        if (not own.alive or own.action in ('DEAD', 'GOVERNANCE')
                or obs.sim_time + EPS < session.submitted_at + .5):
            return None

        preview = deepcopy(session.survival)
        # The hysteresis is an observation state, even when an urgent vote won
        # before REST was emitted. Never lose the 12 -> 45 lock on a losing preview.
        state = preview._states.setdefault(key, _State())
        state.low_rest = session.low_rest
        executable = preview.executable_resources(obs, low_rest=session.low_rest)
        proposed = preview.decide(obs)
        survival = self.compliance.decide(obs, proposed) if proposed is not None else None
        if proposed is None:
            session.survival = preview  # observation-only refresh, no lost pending intent
        elif survival is not None:
            state.pending = state.result = survival  # positive quota may truncate amount
        threat = session.threat.peek(obs, own_move=session.survival.owns_move(obs))
        governance = session.governance.ranked_candidates(obs)
        vote = next((p for p in governance if p['action'] == 'vote'), None)
        alliance = obs.governance.alliance
        proposal = alliance.proposal if alliance else None
        urgent_vote = bool(vote and proposal and proposal.deadline is not None
                           and 0 < proposal.deadline - obs.sim_time <= 2 + EPS)

        def emit(intent=None, *, owner=None, payload=None, reason=None):
            if owner == 'governance':
                channel = 'governance'
                session.governance.mark_attempt(obs, payload)
            else:
                payload = intent.payload.model_dump(mode='json')
                channel = 'message' if isinstance(intent.payload, HelpPayload) else 'physical'
                reason = intent.reason
                if owner == 'survival':
                    session.survival = preview  # commit only the selected W2 transaction
                elif owner == 'threat':
                    session.threat.mark_attempt(intent, obs.sim_time)
                else:
                    session.sharing.mark_attempt(intent, obs.sim_time)
            session.submitted_at = obs.sim_time
            return RuleDecision(obs.run_id, own.id, obs.tick_id, channel,
                                deepcopy(payload), reason)

        if survival and isinstance(survival.payload, CancelPayload):
            return emit(survival, owner='survival')
        if threat is not None:  # includes owned DEFEND release after the safe interval
            return emit(threat, owner='threat')
        if urgent_vote:
            return emit(owner='governance', payload=vote, reason='deadline_vote')
        if (session.low_rest and survival is not None
                and isinstance(survival.payload, RestPayload)):
            return emit(survival, owner='survival')

        supply = survival is not None and survival.reason.startswith(('approach_', 'replenish_'))
        supply_resource = (survival.reason.rsplit('_', 1)[-1] if supply else None)
        urgent_supply = (supply_resource in CONSUMPTION and
                         getattr(own, supply_resource) / CONSUMPTION[supply_resource] < 30)
        if supply and urgent_supply and not session.low_rest:
            return emit(survival, owner='survival')
        # During the low-rest lock only instantaneous votes/help may interleave.
        ordinary = vote if session.low_rest else next(iter(governance), None)
        if ordinary is not None:
            return emit(owner='governance', payload=ordinary,
                        reason='governance_' + ordinary['action'])
        if supply and not session.low_rest:
            return emit(survival, owner='survival')
        help_intent = session.sharing.peek_help(obs, executable_resources=executable)
        if help_intent is not None:
            return emit(help_intent, owner='sharing')
        give = session.sharing.peek_give(obs, executable_supply=bool(executable),
                    low_rest=session.low_rest, threat_active=session.threat.is_active(obs))
        if give is not None:
            return emit(give, owner='sharing')
        if survival is not None and not session.low_rest:
            # W2 already enforces quota; retain a separate defensive compliance seam.
            safe = self.compliance.decide(obs, survival)
            if safe is not None:
                return emit(safe, owner='survival')
        return None
