"""Own-task lifecycle helper, not an autonomous world scheduler."""
from __future__ import annotations

import asyncio


class LLMScheduler:
    """Only schedules work explicitly submitted by a caller; no polling thread."""
    def __init__(self):
        self._tasks: set[asyncio.Task] = set()
        self._closed = False

    def submit(self, awaitable) -> asyncio.Task:
        if self._closed:
            if hasattr(awaitable, "close"):
                awaitable.close()
            raise RuntimeError("scheduler_closed")
        task = asyncio.create_task(awaitable)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def close(self) -> None:
        self._closed = True
        tasks = tuple(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
