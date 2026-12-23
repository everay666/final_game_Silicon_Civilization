"""Session-local, shared driver budget. Counts attempts, not successful replies."""
from __future__ import annotations

import asyncio
from collections import defaultdict
from contextlib import asynccontextmanager


class SharedBudget:
    """Use ONE instance for all facades in a continuous backend session.

    State is in-memory, scoped by run, and must not be described as a durable ledger.
    All operations run on the owning event loop; admission/count mutations contain
    no await. Waiting for a slot itself never consumes an SDK attempt.
    """

    def __init__(self, max_concurrency: int = 36, max_attempts_per_run: int = 100):
        if type(max_concurrency) is not int or not 1 <= max_concurrency <= 36:
            raise ValueError("max_concurrency must be 1..36")
        if type(max_attempts_per_run) is not int or not 1 <= max_attempts_per_run <= 240:
            raise ValueError("max_attempts_per_run must be 1..240")
        self.max_concurrency = max_concurrency
        self.max_attempts_per_run = max_attempts_per_run
        self._condition = asyncio.Condition()
        self._active = 0
        self._attempts: dict[str, int] = defaultdict(int)
        self._last: dict[tuple[str, str], float] = {}
        self._topics: set[tuple[str, str, str]] = set()

    @property
    def active(self) -> int:
        return self._active

    def attempts_for(self, run_id: str) -> int:
        return self._attempts.get(run_id, 0)

    @asynccontextmanager
    async def slot(self, limit: int = 2):
        async with self._condition:
            await self._condition.wait_for(lambda: self._active < min(limit, self.max_concurrency))
            self._active += 1
        try:
            yield
        finally:
            async with self._condition:
                self._active -= 1
                self._condition.notify_all()

    def admit(self, run_id: str, agent_id: str, topic_id: str, sim_time: float,
              *, topic_ids: tuple[str, ...] = (),
              cooldown_sim_seconds: float = 30.0) -> str | None:
        if any((run_id, agent_id, topic) in self._topics for topic in {topic_id, *topic_ids}):
            return "topic_duplicate"
        last = self._last.get((run_id, agent_id))
        if last is not None and sim_time - last < cooldown_sim_seconds:
            return "agent_cooldown"
        return None

    def start_attempt(self, run_id: str, agent_id: str, topic_id: str, sim_time: float,
                      *, first: bool, limit: int = 100,
                      topic_ids: tuple[str, ...] = (),
                      cooldown_sim_seconds: float = 30.0) -> str | None:
        if self.attempts_for(run_id) >= min(limit, self.max_attempts_per_run):
            return "attempt_budget_exhausted"
        if first:
            reason = self.admit(run_id, agent_id, topic_id, sim_time, topic_ids=topic_ids,
                                cooldown_sim_seconds=cooldown_sim_seconds)
            if reason:
                return reason
            self._last[run_id, agent_id] = sim_time
            self._topics.update((run_id, agent_id, topic) for topic in {topic_id, *topic_ids})
        self._attempts[run_id] += 1
        return None


# Old scaffold import retained; real admission is asynchronous via SharedBudget.slot.
BudgetManager = SharedBudget
