"""Own the demo world and clock; call this runner from a single task."""

from time import monotonic_ns
from typing import Any, Callable, Dict, Tuple
from uuid import uuid4

from .clock import FixedClock
from .world import MoveCompleted, new_demo_world, step


class Runner:
    def __init__(self, now_ns: Callable[[], int] = monotonic_ns) -> None:
        self.clock = FixedClock(now_ns)
        self._world = new_demo_world(uuid4().hex)

    def start(self) -> None:
        self.clock.start()

    def pause(self) -> None:
        self.clock.pause()

    def resume(self) -> None:
        self.clock.resume()

    def set_speed(self, speed: float) -> None:
        self.clock.set_speed(speed)

    def reset(self) -> None:
        self._world = new_demo_world(uuid4().hex)
        self.clock.reset()

    def pump(self) -> Tuple[MoveCompleted, ...]:
        events = []
        for _ in range(self.clock.take_steps()):
            events.extend(step(self._world))
            if self._world.finished:
                self.clock.finish()
                break
        return tuple(events)

    def snapshot(self) -> Dict[str, Any]:
        return {
            "schema_version": "0.1",
            "run_id": self._world.run_id,
            "tick_id": self._world.tick_id,
            "sim_time": self._world.sim_time,
            "status": self.clock.status.value,
            "speed": self.clock.speed,
            "backlog_steps": self.clock.backlog_steps,
            "agents": [
                {"id": agent.id, "position": list(agent.position),
                 "action": "MOVE" if agent.action is not None else "IDLE"}
                for agent in self._world.agents
            ],
        }
