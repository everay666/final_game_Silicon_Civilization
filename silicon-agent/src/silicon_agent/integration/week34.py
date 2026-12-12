"""Independent four-mode headless seam; no real SDK in this execution path."""
from collections.abc import Callable, Mapping

from ..contracts.week2 import Week2Config
from ..observation.builder import parse_observation
from ..policies.week34 import Week34Policy
from .week2 import Week2Adapter, Week2RunResult


class Week34Adapter(Week2Adapter):
    def __init__(self, *, mode='none', policy=None):
        super().__init__(policy or Week34Policy(mode=mode))

    def headless_policy(self, raw: Mapping):
        obs = parse_observation(raw)
        if self._run_id is None:
            self._run_id = obs.run_id
        if self._run_id != obs.run_id:
            raise ValueError('adapter belongs to one run; reset before a new run')
        self._agents.add(obs.self_state.id)
        decision = self.policy.decide(obs)
        if decision is None:
            return ()
        key = (decision.payload.get('type') or decision.payload.get('action')
               or 'local_help')
        self.decision_counts[key] += 1
        self.agent_decision_counts[decision.agent_id] += 1
        self.reasons[decision.reason] += 1
        self.trace = (self.trace + [decision.model_dump()])[-256:]
        return ((decision.channel, decision.payload),)


def run_week34(config=None, *, end_tick=12000, policy_config: Week2Config | None = None,
               recorder: Callable | None = None):
    from backend.app.engine.full_runner import RunConfig, run_headless
    config = config or RunConfig(quota_mode='none', drought=False, predator=False,
                                 reference_groups=False)
    if config.reference_groups or config.predator:
        raise ValueError('W3/4 engineering path requires no reference groups or predators')
    policy = Week34Policy(mode=config.quota_mode, config=policy_config)
    adapter = Week34Adapter(mode=config.quota_mode, policy=policy)

    def on_step(tick, events):
        adapter.on_step(tick, events)  # only minimal OWN physical feedback reaches policy
        if recorder is not None:
            recorder(tick, events)  # engineering output only; never policy input

    final = run_headless(config, end_tick=end_tick, policy=adapter.headless_policy,
                         on_step=on_step, auto_agents=False)
    return Week2RunResult(snapshot=final, diagnostics=adapter.diagnostics())
