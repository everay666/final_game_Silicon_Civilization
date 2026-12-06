"""Deterministic two-agent world; this module does not read the real clock."""

from dataclasses import dataclass
from typing import Optional, Tuple

from .actions import Move, Position
from .clock import DT


@dataclass
class Agent:
    id: str
    position: Position
    action: Optional[Move] = None


@dataclass
class World:
    run_id: str
    agents: Tuple[Agent, ...]
    end_tick: int = 12_000
    tick_id: int = 0

    @property
    def sim_time(self) -> float:
        return self.tick_id / 20

    @property
    def finished(self) -> bool:
        return self.tick_id >= self.end_tick


@dataclass(frozen=True)
class MoveCompleted:
    run_id: str
    tick_id: int
    sim_time: float
    agent_id: str
    position: Position


def new_demo_world(run_id: str) -> World:
    return World(run_id, (
        Agent("a01", (2.0, 4.0), Move((22.0, 4.0), 1.0)),
        Agent("a02", (4.0, 20.0), Move((4.0, 2.0), 1.0)),
    ))


def step(world: World, dt: float = DT) -> Tuple[MoveCompleted, ...]:
    if dt != DT:
        raise ValueError("the world requires its fixed dt (0.05s)")
    if world.finished:
        return ()
    world.tick_id += 1
    events = []
    for agent in world.agents:
        if agent.action is None:
            continue
        agent.position, arrived = agent.action.advance(agent.position, dt)
        if arrived:
            agent.action = None
            events.append(MoveCompleted(world.run_id, world.tick_id,
                                        world.sim_time, agent.id, agent.position))
    return tuple(events)
