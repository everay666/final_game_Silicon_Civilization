"""Actions supported by the first engine milestone."""

from dataclasses import dataclass
from math import hypot, isclose, isfinite
from typing import Tuple

Position = Tuple[float, float]


@dataclass(frozen=True)
class Move:
    target: Position
    meters_per_second: float

    def __post_init__(self) -> None:
        if not all(isfinite(coordinate) for coordinate in self.target):
            raise ValueError("move target must be finite")
        if not isfinite(self.meters_per_second) or self.meters_per_second <= 0:
            raise ValueError("move speed must be finite and positive")

    def advance(self, position: Position, dt: float) -> Tuple[Position, bool]:
        x, y = position
        dx, dy = self.target[0] - x, self.target[1] - y
        remaining = hypot(dx, dy)
        distance = self.meters_per_second * dt
        if remaining <= distance or isclose(remaining, distance, abs_tol=1e-12):
            return self.target, True
        fraction = distance / remaining
        return (x + dx * fraction, y + dy * fraction), False
