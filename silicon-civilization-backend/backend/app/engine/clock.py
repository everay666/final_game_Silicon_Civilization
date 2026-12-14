"""Real-time scheduling, independent from the world and its fixed steps."""

from enum import Enum
from time import monotonic_ns
from typing import Callable

TICK_NS = 50_000_000
DT = TICK_NS / 1_000_000_000
# Store time in half-nanoseconds so 0.5x never loses fractional time.
_SPEED_UNITS = {0.5: 1, 1.0: 2, 2.0: 4, 4.0: 8, 8.0: 16}


class Status(str, Enum):
    READY = "READY"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    FINISHED = "FINISHED"


class FixedClock:
    def __init__(self, now_ns: Callable[[], int] = monotonic_ns,
                 max_steps: int = 20) -> None:
        if max_steps < 1:
            raise ValueError("max_steps must be positive")
        self._now_ns = now_ns
        self._max_steps = max_steps
        self.status = Status.READY
        self.speed = 1.0
        self._last = 0
        self._pending = 0

    @property
    def backlog_steps(self) -> int:
        return self._pending // (2 * TICK_NS)

    def _collect(self) -> None:
        now = self._now_ns()
        self._pending += (now - self._last) * _SPEED_UNITS[self.speed]
        self._last = now

    def start(self) -> None:
        if self.status != Status.READY:
            raise ValueError("start requires READY")
        self._last = self._now_ns()
        self.status = Status.RUNNING

    def pause(self) -> None:
        if self.status == Status.PAUSED:
            return
        if self.status != Status.RUNNING:
            raise ValueError("pause requires RUNNING")
        # Freeze at the last completed tick; drop unsimulated real-time debt.
        self._pending = 0
        self.status = Status.PAUSED

    def resume(self) -> None:
        if self.status == Status.RUNNING:
            return
        if self.status != Status.PAUSED:
            raise ValueError("resume requires PAUSED")
        self._last = self._now_ns()
        self.status = Status.RUNNING

    def set_speed(self, speed: float) -> None:
        if isinstance(speed, bool) or speed not in _SPEED_UNITS:
            raise ValueError("speed must be 0.5, 1, 2, 4, or 8")
        if self.status == Status.FINISHED:
            raise ValueError("reset before changing a finished run")
        if self.status == Status.RUNNING:
            self._collect()  # Already elapsed time belongs to the old speed.
        self.speed = float(speed)

    def finish(self) -> None:
        self._pending = 0
        self.status = Status.FINISHED

    def reset(self) -> None:
        self._pending = 0
        self.status = Status.READY
        self.speed = 1.0

    def take_steps(self) -> int:
        if self.status != Status.RUNNING:
            return 0
        self._collect()
        steps = min(self.backlog_steps, self._max_steps)
        self._pending -= steps * (2 * TICK_NS)
        return steps
