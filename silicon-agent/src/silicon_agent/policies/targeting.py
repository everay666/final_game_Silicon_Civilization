"""Week2 current-visible targeting and bounded exploration; never implements pathfinding."""
from collections.abc import Mapping
from math import dist, sqrt

from ..contracts.observation import AgentObservation
from ..contracts.week2 import Week2Config

EPS = 1e-9


class TargetSelector:
    def __init__(self, config: Week2Config | None = None):
        self.config = Week2Config.model_validate((config or Week2Config()).model_dump())

    def select(self, observation: AgentObservation, need: str,
               excluded: frozenset[str] = frozenset()) -> str | None:
        if need not in ('food', 'water'):
            raise ValueError('unknown need')
        alliance = observation.governance.alliance
        if alliance is not None and alliance.remaining_quota.get(need, 1.0) <= EPS:
            return None  # Missing key means unrestricted, never invent a zero quota.
        kind = 'plant' if need == 'food' else 'water'
        nodes = [node for node in observation.resources
                 if node.kind == kind and node.amount > EPS and node.id not in excluded]
        nodes.sort(key=lambda node: (dist(observation.self_state.position, node.position), node.id))
        return nodes[0].id if nodes else None

    def explore(self, observation: AgentObservation,
                visited: Mapping[tuple[int, int], int],
                avoided: frozenset[tuple[float, float]]) -> tuple[float, float] | None:
        """Only own travelled positions plus the public 24m map boundary are used."""
        d = sqrt(0.5)
        directions = ((1., 0.), (d, d), (0., 1.), (-d, d),
                      (-1., 0.), (-d, -d), (0., -1.), (d, -d))
        actor = observation.self_state.id
        offset = sum((i + 1) * ord(char) for i, char in enumerate(actor)) % len(directions)
        start = observation.self_state.position
        candidates = []
        for order in range(len(directions)):
            dx, dy = directions[(order + offset) % len(directions)]
            target = (max(0., min(24., start[0] + self.config.exploration_metres * dx)),
                      max(0., min(24., start[1] + self.config.exploration_metres * dy)))
            if dist(start, target) <= EPS or self.key(target) in avoided:
                continue
            cell = self.cell(target)
            candidates.append((visited.get(cell, 0), order, target))
        return min(candidates)[2] if candidates else None

    @staticmethod
    def cell(position: tuple[float, float]) -> tuple[int, int]:
        return round(position[0]), round(position[1])

    @staticmethod
    def key(position: tuple[float, float]) -> tuple[float, float]:
        return round(position[0], 6), round(position[1], 6)
