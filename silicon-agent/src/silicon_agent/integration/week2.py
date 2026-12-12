"""Opt-in headless Week2 bridge. Week1/realtime adapters remain untouched."""
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..contracts.week2 import OwnFeedback, Week2Config
from ..observation.builder import parse_observation
from ..policies.survival import SurvivalPolicy

FEEDBACK_KINDS = frozenset(OwnFeedback.model_fields['kind'].annotation.__args__)


class Week2Adapter:
    def __init__(self, policy: SurvivalPolicy | None = None):
        self.policy = policy or SurvivalPolicy()
        self.reset()

    def reset(self) -> None:
        self.policy.reset()
        self._run_id: str | None = None
        self._agents: set[str] = set()
        self._last_callback_tick = -1
        self.decision_counts: Counter = Counter()
        self.agent_decision_counts: Counter = Counter()
        self.reasons: Counter = Counter()
        self.event_counts: Counter = Counter()
        self.rejections: Counter = Counter()
        self.failures: Counter = Counter()
        self.harvested: Counter = Counter()
        self.trace: list[dict] = []  # Bounded diagnostics; never fed to policy.

    def headless_policy(self, raw: Mapping[str, Any]) -> tuple[tuple[str, dict], ...]:
        observation = parse_observation(raw)
        if self._run_id is None:
            self._run_id = observation.run_id
        if observation.run_id != self._run_id:
            raise ValueError('adapter belongs to one run; call reset before a new run')
        self._agents.add(observation.self_state.id)
        intent = self.policy.decide(observation)
        if intent is None:
            return ()
        self.decision_counts[intent.payload.type] += 1
        self.agent_decision_counts[intent.agent_id] += 1
        self.reasons[intent.reason] += 1
        self.trace = (self.trace + [intent.model_dump(mode='json')])[-256:]
        return (('physical', intent.payload.model_dump(mode='json')),)

    def on_step(self, tick: int, events: Sequence[Mapping[str, Any]]) -> None:
        if type(tick) is not int or tick <= self._last_callback_tick:
            raise ValueError('callback regressed; reset adapter between headless runs')
        self._last_callback_tick = tick
        for raw in events:
            kind = raw.get('kind')
            agent_id = raw.get('agent_id')
            if (kind not in FEEDBACK_KINDS or raw.get('run_id') != self._run_id
                    or agent_id not in self._agents):
                continue
            if kind == 'decision_rejected' and raw.get('channel') != 'physical':
                continue
            # Field projection is deliberate: no messages, remote state, coordinates,
            # source/contribution lists, global totals, or unrecognized extension fields.
            event = OwnFeedback(
                run_id=self._run_id, agent_id=agent_id, tick_id=raw['tick_id'],
                event_id=raw['event_id'], kind=kind,
                action=raw.get('action') if kind != 'decision_rejected' else None,
                target_id=raw.get('target_id') if kind != 'decision_rejected' else None,
                reason=raw.get('reason') if kind in ('decision_rejected', 'action_failed') else None,
                amount=raw.get('amount') if kind == 'resource_harvested' else None,
            )
            self.event_counts[kind] += 1
            if kind == 'decision_rejected':
                self.rejections[event.reason] += 1
            if kind == 'action_failed':
                self.failures[event.reason] += 1
            if kind == 'resource_harvested':
                resource = raw.get('resource')
                if resource not in ('food', 'water'):
                    raise ValueError('unexpected harvested resource')
                self.harvested[resource] += event.amount or 0.0
            self.policy.feedback(event)

    def diagnostics(self) -> dict:
        return dict(decisions=dict(self.decision_counts), agents=dict(self.agent_decision_counts),
                    reasons=dict(self.reasons), events=dict(self.event_counts),
                    rejections=dict(self.rejections), failures=dict(self.failures),
                    harvested=dict(self.harvested), trace=list(self.trace))


@dataclass(frozen=True)
class Week2RunResult:
    snapshot: dict
    diagnostics: dict


def run_week2(config=None, *, end_tick: int = 12000,
              policy_config: Week2Config | None = None,
              recorder: Callable | None = None) -> Week2RunResult:
    """One fresh strategy session per call, no alternate engine or wall-clock loop.

    Backend is an optional sibling dependency; load it only for this explicit entry.
    Recorder is an external test/evidence consumer, never an input to the strategy.
    """
    from backend.app.engine.full_runner import RunConfig, run_headless
    config = config or RunConfig(quota_mode='none', drought=False, predator=False,
                                 reference_groups=False)
    if config.reference_groups or config.predator or config.quota_mode != 'none':
        raise ValueError('Week2 baseline requires no reference groups, predators or quotas')
    adapter = Week2Adapter(SurvivalPolicy(policy_config))

    def on_step(tick, events):
        adapter.on_step(tick, events)
        if recorder is not None:
            recorder(tick, events)

    final = run_headless(config, end_tick=end_tick, policy=adapter.headless_policy,
                         on_step=on_step, auto_agents=False)
    return Week2RunResult(snapshot=final, diagnostics=adapter.diagnostics())
