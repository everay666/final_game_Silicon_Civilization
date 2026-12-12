"""Authorized-local T1--T5 threat policy; proposals do not consume attempts.

Call observe at the existing decision cadence (not an extra tick observer), then
peek. Only mark a selected/submitted intent. Only precise own action_started
feedback grants movement ownership; no global event stream is accepted here.
"""
from dataclasses import dataclass, field
from math import dist, isfinite, sqrt

from ..contracts.observation import AgentObservation
from ..contracts.week2 import CancelPayload, MovePayload, OwnFeedback, RestPayload
from ..contracts.week3 import DefendPayload, Week3Intent
from ..policies.survival import NORMAL_FAILURES, TARGET_FAILURES

EPS = 1e-9
D = sqrt(0.5)
DIRECTIONS = ((1., 0.), (D, D), (0., 1.), (-D, D),
              (-1., 0.), (-D, -D), (0., -1.), (D, -D))


@dataclass
class _State:
    observation: AgentObservation | None = None
    active: bool = False
    clear_since: float | None = None
    threats: tuple[tuple[float, float], ...] = ()
    pending: Week3Intent | None = None
    owned: Week3Intent | None = None
    last_position: tuple[float, float] | None = None
    progress_time: float = 0.0
    last_attempt: float = float('-inf')
    fallback: bool = False
    retry_until: float = 0.0
    avoided: dict[tuple[float, float], float] = field(default_factory=dict)
    feedback_ids: set[str] = field(default_factory=set)
    feedback_tick: int = -1


class ThreatPolicy:
    def __init__(self):
        self._states: dict[tuple[str, str], _State] = {}

    def reset(self) -> None:
        self._states.clear()

    @staticmethod
    def _damage_sources(obs: AgentObservation) -> set[str]:
        sources = set()
        for item in obs.self_state.memory:
            if (item.get('kind') not in ('damage', 'damage_contribution')
                    or item.get('target_id') != obs.self_state.id):
                continue
            time, amount, source = (item.get('sim_time'), item.get('amount'),
                                    item.get('source_id'))
            if (type(time) not in (int, float) or not isfinite(time)
                    or not 0 <= obs.sim_time - time <= 5.0 + EPS
                    or type(amount) not in (int, float) or not isfinite(amount)
                    or amount <= 0 or not isinstance(source, str)):
                continue
            sources.add(source)
        return sources

    def observe(self, observation: AgentObservation) -> None:
        obs = AgentObservation.model_validate(observation.model_dump(by_alias=True))
        own = obs.self_state
        state = self._states.setdefault((obs.run_id, own.id), _State())
        old = state.observation
        if old is not None:
            if obs.tick_id < old.tick_id or obs.sim_time < old.sim_time:
                raise ValueError('observation regressed; reset between runs')
            if obs.tick_id == old.tick_id:
                if obs != old:
                    raise ValueError('observation changed at same tick')
                return
        continuous = (old is not None and obs.tick_id - old.tick_id <= 10
                      and obs.sim_time - old.sim_time <= 0.5 + EPS)
        state.observation = obs
        if not own.alive or own.action == 'DEAD':
            state.active = False
            state.threats = ()
            state.clear_since = None
            state.pending = state.owned = None
            return
        sources = self._damage_sources(obs)
        radius = 4.0 if state.active else 3.0
        positions = [a.position for a in obs.animals if a.kind == 'predator']
        positions += [a.position for a in obs.agents if a.id in sources and a.id != own.id]
        # Trigger/hold radii do not erase other currently visible known threats
        # from escape scoring: fleeing one must not blindly approach another.
        state.threats = tuple(positions)
        qualifying = any(dist(own.position, p) <= radius + EPS for p in positions)
        if qualifying:
            state.active = True
            state.clear_since = None
        elif state.active:
            if not continuous or state.clear_since is None:
                state.clear_since = obs.sim_time
            if obs.sim_time - state.clear_since + EPS >= 3.0:
                state.active = False
                state.clear_since = None
                state.fallback = False
        if (not continuous or state.last_position is None
                or dist(own.position, state.last_position) > EPS):
            state.last_position = own.position
            state.progress_time = obs.sim_time
        if own.action not in ('MOVE', 'DEFEND'):
            state.owned = None
        elif state.owned is not None and state.owned.payload.type != own.action:
            state.owned = None
        state.avoided = {p: t for p, t in state.avoided.items() if t > obs.sim_time}

    def is_active(self, obs: AgentObservation) -> bool:
        self.observe(obs)
        return self._states[(obs.run_id, obs.self_state.id)].active

    def owns_move(self, obs: AgentObservation) -> bool:
        self.observe(obs)
        state = self._states[(obs.run_id, obs.self_state.id)]
        return (obs.self_state.action == 'MOVE' and state.owned is not None
                and isinstance(state.owned.payload, MovePayload))

    @staticmethod
    def _key(point):
        return tuple(round(c, 6) for c in point)

    def _escape(self, obs: AgentObservation, state: _State):
        if not state.threats:
            return None  # Do not chase a threat's historical location through LOS loss.
        start = obs.self_state.position
        before = min(dist(start, p) for p in state.threats)
        best, best_distance = None, before
        for dx, dy in DIRECTIONS:
            point = (max(0., min(24., start[0] + 2.0 * dx)),
                     max(0., min(24., start[1] + 2.0 * dy)))
            if dist(start, point) <= EPS or self._key(point) in state.avoided:
                continue
            clearance = min(dist(point, p) for p in state.threats)
            if clearance > best_distance + EPS:
                best, best_distance = point, clearance
        return best

    def peek(self, obs: AgentObservation, own_move: bool = False) -> Week3Intent | None:
        self.observe(obs)
        own = obs.self_state
        state = self._states[(obs.run_id, own.id)]
        if (not own.alive or own.action in ('DEAD', 'GOVERNANCE')
                or state.pending is not None or obs.sim_time + EPS < state.retry_until
                or obs.sim_time - state.last_attempt + EPS < 0.5):
            return None

        def intent(payload, reason):
            return Week3Intent(run_id=obs.run_id, agent_id=own.id, tick_id=obs.tick_id,
                               payload=payload, reason=reason)

        owned_move = self.owns_move(obs)
        if not state.active:
            if state.owned is not None and isinstance(state.owned.payload, DefendPayload):
                return intent(RestPayload(), 'threat_cleared')
            return None
        if own.action == 'MOVE':
            if owned_move:
                if obs.sim_time - state.progress_time + EPS >= 2.0:
                    return intent(CancelPayload(), 'threat_move_stuck')
                return None  # Preserve an already-executing escape MOVE.
            return intent(CancelPayload(), 'threat_override_move') if own_move else None
        if own.action not in ('IDLE', 'REST', 'DEFEND'):
            return None  # No cancellation or replacement of finite/foreign actions.
        if own.action == 'DEFEND':
            if state.owned is None or not isinstance(state.owned.payload, DefendPayload):
                return None
            if obs.sim_time - state.last_attempt + EPS < 1.0:
                return None
        if not state.threats:
            return None if own.action == 'REST' else intent(RestPayload(), 'threat_hold_rest')
        point = None if state.fallback else self._escape(obs, state)
        if point is not None and own.stamina + EPS >= 0.05:
            return intent(MovePayload(target=point), 'threat_escape')
        if own.stamina + EPS >= 0.1:  # Backend DEFEND's minimum 2*DT, not a new cost.
            return intent(DefendPayload(), 'threat_defend')
        return None if own.action == 'REST' else intent(RestPayload(), 'threat_exhausted')

    def mark_attempt(self, intent: Week3Intent, sim_time: float) -> None:
        intent = Week3Intent.model_validate(intent.model_dump())
        state = self._states.get((intent.run_id, intent.agent_id))
        if (state is None or state.observation is None
                or intent.tick_id != state.observation.tick_id
                or sim_time != state.observation.sim_time):
            raise ValueError('attempt must match current authorized observation')
        if state.pending is not None or sim_time - state.last_attempt + EPS < 0.5:
            raise ValueError('attempt already pending or inside command cadence')
        if not isinstance(intent.payload, (MovePayload, CancelPayload, DefendPayload, RestPayload)):
            raise ValueError('not a threat-policy payload')
        state.pending = intent
        state.last_attempt = sim_time
        if intent.reason == 'threat_move_stuck':
            state.fallback = True
            if state.owned is not None and isinstance(state.owned.payload, MovePayload):
                state.avoided[self._key(state.owned.payload.target)] = sim_time + 5.0
        elif isinstance(intent.payload, (DefendPayload, RestPayload)):
            state.fallback = False

    def feedback(self, feedback: OwnFeedback) -> None:
        event = OwnFeedback.model_validate(feedback.model_dump())
        state = self._states.get((event.run_id, event.agent_id))
        if state is None or event.event_id in state.feedback_ids:
            return
        state.feedback_ids.add(event.event_id)
        command_tick = max((i.tick_id for i in (state.pending, state.owned) if i), default=-1)
        if event.tick_id < max(command_tick, state.feedback_tick):
            return
        state.feedback_tick = event.tick_id
        if event.kind == 'resource_harvested':
            return
        if event.kind == 'action_started':
            pending = state.pending
            if (pending is not None and pending.tick_id == event.tick_id
                    and pending.payload.type == event.action
                    and event.target_id == getattr(pending.payload, 'target_id', None)):
                state.owned, state.pending = pending, None
                state.progress_time = state.last_attempt
            else:
                state.owned = None  # Same-kind foreign starts are not our command.
            return
        pending = state.pending
        if (pending is not None and isinstance(pending.payload, CancelPayload)
                and event.tick_id == pending.tick_id and event.kind == 'action_failed'
                and event.action == 'MOVE' and event.target_id is None
                and event.reason == 'cancelled'):
            # The composed path may have canceled SurvivalPolicy's proven-owned
            # MOVE rather than our own escape. It still completes this CANCEL.
            state.pending = state.owned = None
            return
        rejected = event.kind == 'decision_rejected'
        intent = pending if rejected else state.owned
        if intent is None:
            return
        if rejected:
            if event.tick_id != intent.tick_id:
                return
        elif (event.action != intent.payload.type
              or event.target_id != getattr(intent.payload, 'target_id', None)):
            return
        if event.kind in ('action_failed', 'decision_rejected'):
            if event.reason not in NORMAL_FAILURES:
                raise RuntimeError(f'unexpected backend failure: {event.reason}')
            now = event.tick_id / 20.0
            state.retry_until = now + 0.5
            if isinstance(intent.payload, MovePayload) and event.reason in TARGET_FAILURES:
                state.avoided[self._key(intent.payload.target)] = now + 5.0
        if rejected:
            state.pending = None
        else:
            state.owned = None
            if pending is not None and isinstance(pending.payload, CancelPayload):
                state.pending = None
