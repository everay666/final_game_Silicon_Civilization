"""Real-time and headless ownership adapters for the final simulation."""

from dataclasses import asdict, dataclass
from time import monotonic_ns
from typing import Callable
from uuid import uuid4

from .clock import FixedClock, Status
from .runner import Runner


@dataclass(frozen=True)
class RunConfig:
    scenario: str = "full"
    seed: int = 0
    quota_mode: str = "fixed"
    drought: bool = True
    predator: bool = False
    personalities: tuple[str, ...] | None = None
    reference_groups: bool = True

    def __post_init__(self):
        if self.scenario not in {"full", "demo"}:
            raise ValueError("unknown scenario")
        if type(self.seed) is not int or not 0 <= self.seed <= 2**32 - 1:
            raise ValueError("seed must be an unsigned 32-bit integer")
        if self.quota_mode not in {"none", "fixed", "threshold", "negotiated"}:
            raise ValueError("unknown quota mode")
        if any(type(flag) is not bool for flag in (self.drought, self.predator, self.reference_groups)):
            raise ValueError("configuration flags must be booleans")
        if self.personalities is not None:
            roles = ("selfish", "generous", "fair", "punisher")
            if not 2 <= len(self.personalities) <= 36 or any(role not in roles for role in self.personalities):
                raise ValueError("personalities requires 2-36 valid roles")
            object.__setattr__(self, "personalities", tuple(self.personalities))

    def create_world(self, run_id, *, end_tick=12000):
        from .simulation import create_world
        return create_world(run_id, self.seed, self.quota_mode, self.drought, end_tick=end_tick,
                            predator=self.predator, personalities=self.personalities)

    def apply_reference(self, world):
        if self.reference_groups and world.tick_id % 40 == 0:
            from .reference_policy import form_local_alliances
            form_local_alliances(world)


class ActiveRunner:
    """The caller is the sole writer. Adapts the legacy demo without replacing it."""

    def __init__(self, config: RunConfig, now_ns: Callable[[], int] = monotonic_ns):
        self.config = config
        self._now_ns = now_ns
        self.reset()

    def reset(self):
        if self.config.scenario == "demo":
            self.demo = Runner(self._now_ns)
            self.clock = self.demo.clock
            self.world = None
        else:
            self.demo = None
            self.clock = FixedClock(self._now_ns)
            self.world = self.config.create_world(uuid4().hex)

    def start(self):
        self.clock.start()

    def pause(self):
        self.clock.pause()

    def resume(self):
        self.clock.resume()

    def set_speed(self, speed):
        self.clock.set_speed(speed)

    def set_deliberation(self, frozen):
        """Freeze/unfreeze ticks for the deliberation window (demo ignores it)."""
        setter = getattr(self.clock, "set_deliberation_frozen", None)
        if setter is not None:
            setter(frozen)

    def finish(self):
        if self.clock.status not in (Status.RUNNING, Status.PAUSED):
            raise ValueError("finish requires RUNNING or PAUSED")
        self.clock.finish()

    def pump(self):
        if self.demo is not None:
            return tuple(dict(asdict(event), kind="move_completed") for event in self.demo.pump())
        from .simulation import step
        events = []
        for _ in range(self.clock.take_steps()):
            self.config.apply_reference(self.world)
            events.extend(step(self.world))
            if self.world.finished:
                self.clock.finish()
                break
        return tuple(events)

    def take_pending_events(self):
        if self.world is None:
            return ()
        from .simulation import take_events
        return take_events(self.world)

    def snapshot(self):
        if self.demo is not None:
            state = self.demo.snapshot()
        else:
            from .simulation import snapshot
            state = snapshot(self.world)
            state.update(status=self.clock.status.value, speed=self.clock.speed,
                         backlog_steps=self.clock.backlog_steps)
        return dict(state, schema_version="0.2", scenario=self.config.scenario,
                    seed=self.config.seed, quota_mode=self.config.quota_mode, drought_enabled=self.config.drought,
                    predator_enabled=self.config.predator, reference_groups=self.config.reference_groups)

    def observation(self, agent_id):
        if self.world is None:
            raise ValueError("observations require the full scenario")
        from .simulation import observation
        return observation(self.world, agent_id)

    def decision(self, agent_id, channel, payload, expires_tick):
        if self.world is None or self.clock.status != Status.RUNNING:
            raise ValueError("decisions require a running full scenario")
        if self.world.tick_id >= expires_tick:
            raise ValueError("decision expired in simulation time")
        if channel == "governance":
            return self.world.governance.submit(self.world, agent_id, payload)
        if channel == "message":
            from .messages import send_message
            return send_message(self.world, agent_id, payload)
        if channel != "physical":
            raise ValueError("unknown decision channel")
        from .simulation import submit_action
        return submit_action(self.world, agent_id, payload)

    def drought(self, duration_ticks):
        if self.world is None or self.clock.status != Status.RUNNING:
            raise ValueError("drought requires a running full scenario")
        from .simulation import trigger_drought
        trigger_drought(self.world, duration_ticks)


def run_headless(config: RunConfig, *, end_tick: int = 12000, policy=None, on_step=None,
                 auto_agents: bool = True):
    """Advance the real engine without sockets, wall clock or online models.

    Optional policy(observation) yields (channel, payload) decisions on 0.5s
    boundaries. No callback receives the mutable world. on_step(tick, events)
    can stream the same structured event records to a recorder.
    auto_agents controls resident fallback only; physics and wildlife still advance.
    """
    from .simulation import observation, snapshot, step, submit_action
    if type(auto_agents) is not bool:
        raise ValueError("auto_agents must be a boolean")
    if config.scenario != "full":
        raise ValueError("headless experiments require the full scenario")
    world = config.create_world("headless", end_tick=end_tick)
    world.auto_agents = auto_agents
    while not world.finished:
        config.apply_reference(world)
        if policy is not None and world.tick_id % 10 == 0:
            views = [(agent.id, observation(world, agent.id)) for agent in world.agents.values() if agent.alive]
            for agent_id, view in views:
                for channel, payload in policy(view) or ():
                    try:
                        if channel == "governance":
                            world.governance.submit(world, agent_id, payload)
                        elif channel == "physical":
                            submit_action(world, agent_id, payload)
                        elif channel == "message":
                            from .messages import send_message
                            send_message(world, agent_id, payload)
                        else:
                            raise ValueError("unknown decision channel")
                    except (ValueError, KeyError) as exc:
                        world.emit("decision_rejected", agent_id=agent_id, channel=channel, reason=str(exc))
        events = step(world)
        if on_step is not None:
            on_step(world.tick_id, events)
    return snapshot(world)
