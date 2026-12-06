"""Async adapter seam: online model work never runs in the simulation loop."""

import asyncio
from collections.abc import Awaitable, Callable
from uuid import uuid4

from .service import Command, ControlError

Adapter = Callable[[dict], Awaitable[dict | None]]


class PolicyBridge:
    """Submit bounded governance results for a currently active run.

    The injected teammate adapter owns prompts, SDK credentials and parsing.
    It receives a detached AgentObservation and returns one governance payload,
    or None. Timeout/failure leaves the ordinary code behavior in place.
    """

    def __init__(self, service, *, concurrency=2, per_run=100, timeout=15.0):
        if concurrency < 1 or per_run < 1 or timeout <= 0:
            raise ValueError("invalid policy budgets")
        self.service = service
        self.concurrency = concurrency
        self.per_run = per_run
        self.timeout = timeout
        self._run_id = None
        self._issued = 0
        self._tasks = {}

    def schedule(self, agent_id: str, adapter: Adapter, *, ttl_ticks: int = 200):
        state = self.service.snapshot
        run_id = state["run_id"]
        if self._run_id != run_id:
            for task in self._tasks.values():
                task.cancel()
            self._run_id, self._issued = run_id, 0
        if (state["scenario"] != "full" or state["status"] != "RUNNING"
                or state["quota_mode"] != "negotiated"):
            raise ValueError("async adapter requires running negotiated mode")
        if type(ttl_ticks) is not int or not 1 <= ttl_ticks <= 1200:
            raise ValueError("ttl_ticks must be 1..1200")
        key = (run_id, agent_id)
        if key in self._tasks or len(self._tasks) >= self.concurrency or self._issued >= self.per_run:
            return None
        observation = self.service.observation(run_id, agent_id)
        self._issued += 1
        task = asyncio.create_task(self._execute(run_id, agent_id, observation, adapter,
                                                 state["tick_id"] + ttl_ticks))
        self._tasks[key] = task
        task.add_done_callback(lambda done: self._tasks.pop(key, None))
        return task

    async def _execute(self, run_id, agent_id, observation, adapter, expires_tick):
        try:
            result = await asyncio.wait_for(adapter(observation), self.timeout)
        except TimeoutError:
            return {"type": "adapter_timeout", "run_id": run_id, "agent_id": agent_id}
        except Exception as exc:
            return {"type": "adapter_failure", "run_id": run_id, "agent_id": agent_id,
                    "reason": type(exc).__name__}
        if result is None:
            return {"type": "adapter_no_action", "run_id": run_id, "agent_id": agent_id}
        if not isinstance(result, dict):
            return {"type": "adapter_invalid_result", "run_id": run_id, "agent_id": agent_id}
        state = self.service.snapshot
        if state["run_id"] != run_id:
            return {"type": "decision_discarded", "run_id": run_id, "agent_id": agent_id, "reason": "run_closed"}
        try:
            return await self.service.submit(Command(
                run_id, uuid4().hex, state["control_version"], "decision",
                payload={"agent_id": agent_id, "channel": "governance", "payload": result,
                         "expires_tick": expires_tick}))
        except ControlError as exc:
            return {"type": "decision_rejected", "run_id": run_id, "agent_id": agent_id, "reason": exc.code}

    async def close(self):
        tasks = tuple(self._tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
