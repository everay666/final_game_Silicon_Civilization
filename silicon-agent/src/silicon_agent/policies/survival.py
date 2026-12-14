"""Approved Week2 code policy. Own state only; no backend imports or world references."""
from dataclasses import dataclass, field
from math import dist

from ..contracts.observation import AgentObservation
from ..contracts.week2 import (
    CancelPayload, HarvestPayload, MovePayload, OwnFeedback, PhysicalIdlePayload,
    PhysicalIntent, RestPayload, WaterPayload, Week2Config,
)
from .personalities import PersonalityPolicy
from .targeting import EPS, TargetSelector

# Authoritative execution facts, not new physics or configurable strategy thresholds.
CONSUMPTION = {'food': 0.05, 'water': 0.08}
NORMAL_FAILURES = frozenset({
    'busy_or_cooldown', 'agent_busy', 'insufficient_stamina', 'no_path', 'blocked_target',
    'invalid_target', 'target_dead', 'out_of_reach', 'resource_empty', 'inventory_full',
    'quota_exhausted', 'interrupted_by_damage', 'cancelled', 'no_action', 'actor_dead',
})
TARGET_FAILURES = frozenset({'no_path', 'blocked_target', 'invalid_target', 'target_dead',
                             'out_of_reach', 'resource_empty'})


@dataclass
class _State:
    last_observation: AgentObservation | None = None
    result: PhysicalIntent | None = None
    pending: PhysicalIntent | None = None
    active: PhysicalIntent | None = None
    move_resource_id: str | None = None
    pending_resource_id: str | None = None
    low_rest: bool = False
    retry_until: float = 0.0
    last_position: tuple[float, float] | None = None
    progress_time: float = 0.0
    avoided_nodes: dict[str, float] = field(default_factory=dict)
    avoided_points: dict[tuple[float, float], float] = field(default_factory=dict)
    visited: dict[tuple[int, int], int] = field(default_factory=dict)
    feedback_ids: list[str] = field(default_factory=list)
    feedback_tick: int = -1
    quota_blocks: dict[str, tuple] = field(default_factory=dict)


class SurvivalPolicy:
    def __init__(self, config: Week2Config | None = None):
        self.config = Week2Config.model_validate((config or Week2Config()).model_dump())
        self.personalities = PersonalityPolicy(self.config)
        self.targets = TargetSelector(self.config)
        self._states: dict[tuple[str, str], _State] = {}

    def reset(self) -> None:
        """Required between headless invocations, whose backend run_id is constant."""
        self._states.clear()

    @staticmethod
    def _quota_signature(observation: AgentObservation, need: str) -> tuple:
        alliance = observation.governance.alliance
        return (None,) if alliance is None else (
            alliance.id, alliance.remaining_quota.get(need), alliance.quotas.get(need))

    def feedback(self, feedback: OwnFeedback) -> None:
        event = OwnFeedback.model_validate(feedback.model_dump())
        state = self._states.get((event.run_id, event.agent_id))
        if state is None or event.event_id in state.feedback_ids:
            return
        state.feedback_ids = (state.feedback_ids + [event.event_id])[-256:]
        # A delayed event cannot revoke ownership or penalize a newer command.
        command_tick = max((intent.tick_id for intent in (state.active, state.pending)
                            if intent is not None), default=-1)
        if event.tick_id < max(state.feedback_tick, command_tick):
            return
        state.feedback_tick = event.tick_id
        if event.kind == 'resource_harvested':
            return  # Actual amount is recorded by the adapter, not inferred from ACK/start.
        if event.kind == 'action_started':
            pending = state.pending
            if (pending is not None and pending.tick_id == event.tick_id
                    and pending.payload.type == event.action):
                state.active = pending
                state.move_resource_id = state.pending_resource_id
                state.pending = None
                state.pending_resource_id = None
                state.progress_time = event.tick_id / 20.0
            else:
                # Source unknown: never retain permission to cancel somebody else's MOVE.
                state.active = None
                state.move_resource_id = None
            return
        if event.kind == 'decision_rejected':
            intent = state.pending
            if intent is None or event.tick_id != intent.tick_id:
                return
        else:
            intent = state.active
            if intent is None or intent.payload.type != event.action:
                return
            if (event.target_id is not None
                    and event.target_id != getattr(intent.payload, 'target_id', None)):
                return  # A same-kind action on another node is not this command's outcome.
        if event.kind in ('decision_rejected', 'action_failed'):
            if event.reason not in NORMAL_FAILURES:
                raise RuntimeError(f'unexpected backend failure: {event.reason}')
            now = event.tick_id / 20.0
            state.retry_until = max(state.retry_until, now + self.config.retry_seconds)
            if event.reason in TARGET_FAILURES:
                self._avoid(state, intent, now)
            if event.reason == 'quota_exhausted' and state.last_observation is not None:
                need = 'food' if intent.payload.type == 'HARVEST' else 'water'
                state.quota_blocks[need] = self._quota_signature(state.last_observation, need)
        if event.kind == 'decision_rejected':
            state.pending = None
            state.pending_resource_id = None
        else:
            state.active = None
            state.move_resource_id = None
            if state.pending is not None and state.pending.payload.type == 'CANCEL':
                state.pending = None
                state.pending_resource_id = None

    def _avoid(self, state: _State, intent: PhysicalIntent, now: float) -> None:
        until = now + self.config.avoid_seconds
        if isinstance(intent.payload, MovePayload):
            state.avoided_points[self.targets.key(intent.payload.target)] = until
            resource = state.move_resource_id or state.pending_resource_id
        else:
            resource = getattr(intent.payload, 'target_id', None)
        if resource is not None:
            state.avoided_nodes[resource] = until

    def decide(self, observation: AgentObservation) -> PhysicalIntent | None:
        obs = AgentObservation.model_validate(observation.model_dump(by_alias=True, warnings=False))
        own = obs.self_state
        if not own.alive or own.action == 'DEAD':
            raise ValueError('cannot decide for a dead agent')
        state = self._states.setdefault((obs.run_id, own.id), _State())
        old = state.last_observation
        if old is not None:
            if obs.tick_id < old.tick_id or obs.sim_time < old.sim_time:
                raise ValueError('observation regressed; reset between runs')
            if obs.tick_id == old.tick_id:
                if obs != old:
                    raise ValueError('observation changed at same tick')
                return None  # No duplicate physical command, including CANCEL.
        state.last_observation = obs
        state.result = None
        if state.last_position is None or dist(own.position, state.last_position) > EPS:
            state.last_position = own.position
            state.progress_time = obs.sim_time  # Any real movement, including a detour, is progress.
            cell = self.targets.cell(own.position)
            state.visited[cell] = state.visited.get(cell, 0) + 1
        state.avoided_nodes = {k: t for k, t in state.avoided_nodes.items() if t > obs.sim_time}
        state.avoided_points = {k: t for k, t in state.avoided_points.items() if t > obs.sim_time}
        for need, signature in list(state.quota_blocks.items()):
            if signature != self._quota_signature(obs, need):
                del state.quota_blocks[need]
        if own.action == 'GOVERNANCE' or obs.sim_time + EPS < state.retry_until:
            return None
        if state.pending is not None:
            return None  # Acceptance/rejection must be known, never manufacture a result.

        def emit(payload, reason: str, resource: str | None = None):
            intent = PhysicalIntent(run_id=obs.run_id, agent_id=own.id, tick_id=obs.tick_id,
                                    payload=payload, reason=reason)
            state.pending = intent
            state.pending_resource_id = resource
            state.result = intent
            return intent

        if own.action not in ('IDLE', 'REST'):
            active = state.active
            if (own.action == 'MOVE' and active is not None
                    and isinstance(active.payload, MovePayload)):
                resource = state.move_resource_id
                node = next((n for n in obs.resources if n.id == resource), None)
                invalid = resource is not None and (node is None or node.amount <= EPS)
                stuck = obs.sim_time - state.progress_time + EPS >= self.config.stuck_seconds
                if invalid or stuck:
                    self._avoid(state, active, obs.sim_time)
                    return emit(CancelPayload(), 'move_target_invalid' if invalid else 'move_stuck')
            return None
        # Observation says no finite action is running; do not keep stale MOVE ownership.
        state.active = None
        state.move_resource_id = None
        if own.stamina < self.config.rest_below:
            state.low_rest = True
        if state.low_rest and own.stamina >= self.config.rest_until:
            state.low_rest = False
        if state.low_rest:
            return None if own.action == 'REST' else emit(RestPayload(), 'low_stamina')

        reserve = self.personalities.reserve_seconds(obs)
        food_seconds = own.food / CONSUMPTION['food']
        water_seconds = own.water / CONSUMPTION['water']
        # Exact decimal ties can differ by a few float ULPs (e.g. .15/.05 vs .24/.08).
        needs = ('water', 'food') if water_seconds <= food_seconds + EPS else ('food', 'water')
        unmet = [n for n in needs if getattr(own, n) / CONSUMPTION[n] + EPS < reserve]
        allowed = []
        for need in unmet:
            alliance = obs.governance.alliance
            if (need in state.quota_blocks or
                    (alliance is not None and alliance.remaining_quota.get(need, 1.0) <= EPS)):
                continue
            allowed.append(need)
            target_id = self.targets.select(obs, need, frozenset(state.avoided_nodes))
            if target_id is None:
                continue  # User approved secondary executable need before exploration.
            node = next(n for n in obs.resources if n.id == target_id)
            if dist(own.position, node.position) > 1.5 + EPS:
                return emit(MovePayload(target=node.position), f'approach_{need}', target_id)
            cap = 3.0 if need == 'food' else 4.0
            amount = min(cap, 20.0 - getattr(own, need),
                         reserve * CONSUMPTION[need] - getattr(own, need))
            if amount <= EPS:
                continue
            payload = (HarvestPayload(target_id=target_id, amount=amount) if need == 'food'
                       else WaterPayload(target_id=target_id, amount=amount))
            return emit(payload, f'replenish_{need}')
        if allowed:
            waypoint = self.targets.explore(obs, state.visited, frozenset(state.avoided_points))
            if waypoint is not None:
                return emit(MovePayload(target=waypoint), 'explore_no_visible_target')
        # 资源充足（无未满足需求）：四处游荡探索，与本地演示一致，避免原地呆着不动
        if not unmet:
            waypoint = self.targets.explore(obs, state.visited, frozenset(state.avoided_points))
            if waypoint is not None:
                return emit(MovePayload(target=waypoint), 'wander')
        # Ordinary rest is re-evaluated every call; unlike low-rest it never locks out supply.
        if own.stamina < self.config.idle_rest_until:
            return None if own.action == 'REST' else emit(RestPayload(), 'rest_without_supply_action')
        return None if own.action == 'IDLE' else emit(PhysicalIdlePayload(), 'idle')
