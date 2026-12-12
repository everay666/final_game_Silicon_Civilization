"""S1--S6 local help and reserve-preserving GIVE proposals.

Messages are untrusted data. Peek never consumes cooldown/dedup: composition must
call mark_attempt only when this candidate is actually chosen for submission.
"""
from dataclasses import dataclass, field
from math import dist

from ..contracts.observation import AgentObservation
from ..contracts.week2 import OwnFeedback
from ..contracts.week3 import GivePayload, HelpPayload, Week3Intent
from ..policies.survival import NORMAL_FAILURES
from .trust import TrustPolicy

EPS = 1e-9
CONSUMPTION = {'food': 0.05, 'water': 0.08}
HELP_TEXT = {'food': 'SC3_HELP:food', 'water': 'SC3_HELP:water'}
HEALTH_ORDER = {'critical': 0, 'hurt': 1, 'healthy': 2}


@dataclass
class _State:
    observation: AgentObservation | None = None
    last_help: float = float('-inf')
    last_give: float = float('-inf')
    answered: set[str] = field(default_factory=set)
    pending: Week3Intent | None = None
    active: Week3Intent | None = None
    feedback_ids: set[str] = field(default_factory=set)
    feedback_tick: int = -1


class SharingPolicy:
    def __init__(self):
        self._states: dict[tuple[str, str], _State] = {}
        self.trust = TrustPolicy()

    def reset(self) -> None:
        self._states.clear()

    def _state(self, observation: AgentObservation) -> tuple[AgentObservation, _State]:
        obs = AgentObservation.model_validate(observation.model_dump(by_alias=True))
        state = self._states.setdefault((obs.run_id, obs.self_state.id), _State())
        old = state.observation
        if old is not None:
            if obs.tick_id < old.tick_id or obs.sim_time < old.sim_time:
                raise ValueError('observation regressed; reset between runs')
            if obs.tick_id == old.tick_id and obs != old:
                raise ValueError('observation changed at same tick')
        state.observation = obs
        return obs, state

    def peek_help(self, obs: AgentObservation,
                  executable_resources: frozenset[str] = frozenset()) -> Week3Intent | None:
        obs, state = self._state(obs)
        own = obs.self_state
        if (not own.alive or own.action in ('DEAD', 'GOVERNANCE')
                or obs.sim_time - state.last_help + EPS < 5.0
                or not any(a.id != own.id and dist(own.position, a.position) <= 6.0 + EPS
                           for a in obs.agents)):
            return None
        food, water = own.food / 0.05, own.water / 0.08
        needs = ('water', 'food') if water <= food + EPS else ('food', 'water')
        for resource in needs:
            seconds = getattr(own, resource) / CONSUMPTION[resource]
            if seconds + EPS < 30.0 and resource not in executable_resources:
                return Week3Intent(run_id=obs.run_id, agent_id=own.id, tick_id=obs.tick_id,
                                   payload=HelpPayload(text=HELP_TEXT[resource]),
                                   reason=f'help_{resource}')
        return None

    def peek_give(self, obs: AgentObservation, executable_supply: bool = False,
                  low_rest: bool = False, threat_active: bool = False) -> Week3Intent | None:
        obs, state = self._state(obs)
        own = obs.self_state
        if (not own.alive or own.action not in ('IDLE', 'REST')
                or own.personality == 'selfish' or own.stamina + EPS < 1.0
                or own.stamina < 12.0 or low_rest or threat_active or executable_supply
                or state.pending is not None or obs.sim_time - state.last_give + EPS < 5.0):
            return None
        reserve = 95.0 if own.personality == 'selfish' else 70.0
        surplus = {r: getattr(own, r) - (reserve + 0.5) * rate
                   for r, rate in CONSUMPTION.items()}
        if any(amount < -EPS for amount in surplus.values()):
            return None  # Both resources must cover the GIVE duration, not only its resource.
        nearby = {a.id: a for a in obs.agents if a.id != own.id
                  and dist(own.position, a.position) <= 1.5 + EPS}
        candidates = []
        for request in obs.messages:
            if (request.event_id in state.answered or request.scope != 'local'
                    or not 0 <= obs.sim_time - request.sim_time <= 5.0 + EPS
                    or request.text not in HELP_TEXT.values()):
                continue
            target = nearby.get(request.sender_id)
            if target is None:
                continue
            if own.personality == 'fair' and self.trust.score(obs, target.id) < 0:
                continue
            if own.personality == 'punisher' and self.trust.has_violation(obs, target.id):
                continue
            resource = request.text.removeprefix('SC3_HELP:')
            amount = min(1.0, surplus[resource])
            if amount <= EPS:
                continue
            candidates.append((HEALTH_ORDER[target.health_band], request.sim_time,
                               dist(own.position, target.position), target.id,
                               request.event_id, resource, amount))
        if not candidates:
            return None
        _, _, _, target_id, event_id, resource, amount = min(candidates)
        return Week3Intent(run_id=obs.run_id, agent_id=own.id, tick_id=obs.tick_id,
                           payload=GivePayload(target_id=target_id, resource=resource,
                                               amount=amount),
                           reason=f'share_{resource}', request_event_id=event_id)

    def mark_attempt(self, intent: Week3Intent, sim_time: float) -> None:
        intent = Week3Intent.model_validate(intent.model_dump())
        state = self._states.get((intent.run_id, intent.agent_id))
        if (state is None or state.observation is None
                or intent.tick_id != state.observation.tick_id
                or sim_time != state.observation.sim_time):
            raise ValueError('attempt must match current authorized observation')
        if isinstance(intent.payload, HelpPayload):
            if sim_time - state.last_help + EPS < 5.0:
                raise ValueError('help attempt inside cooldown')
            state.last_help = sim_time
        elif isinstance(intent.payload, GivePayload):
            if (state.pending is not None or sim_time - state.last_give + EPS < 5.0
                    or intent.request_event_id is None
                    or intent.request_event_id in state.answered):
                raise ValueError('give attempt pending, repeated, or inside cooldown')
            state.last_give = sim_time
            state.answered.add(intent.request_event_id)
            state.pending = intent
        else:
            raise ValueError('not a sharing-policy payload')

    def feedback(self, feedback: OwnFeedback) -> None:
        event = OwnFeedback.model_validate(feedback.model_dump())
        state = self._states.get((event.run_id, event.agent_id))
        if state is None or event.event_id in state.feedback_ids:
            return
        state.feedback_ids.add(event.event_id)
        command_tick = max((i.tick_id for i in (state.pending, state.active) if i), default=-1)
        if event.tick_id < max(command_tick, state.feedback_tick):
            return
        state.feedback_tick = event.tick_id
        if event.kind == 'resource_harvested':
            return
        if event.kind == 'action_started':
            pending = state.pending
            if (pending is not None and event.tick_id == pending.tick_id
                    and event.action == 'GIVE' and event.target_id == pending.payload.target_id):
                state.active, state.pending = pending, None
            else:
                state.active = None
            return
        rejected = event.kind == 'decision_rejected'
        intent = state.pending if rejected else state.active
        if intent is None:
            return
        if rejected:
            if event.tick_id != intent.tick_id:
                return
        elif event.action != 'GIVE' or event.target_id != intent.payload.target_id:
            return
        if event.kind in ('decision_rejected', 'action_failed'):
            if event.reason not in NORMAL_FAILURES | {'insufficient_resource'}:
                raise RuntimeError(f'unexpected backend failure: {event.reason}')
        if rejected:
            state.pending = None
        else:
            state.active = None
