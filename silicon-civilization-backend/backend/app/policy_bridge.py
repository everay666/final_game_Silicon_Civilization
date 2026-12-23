"""Async adapter seam: online model work never runs in the simulation loop."""

import asyncio
from collections.abc import Awaitable, Callable
from uuid import uuid4

from .service import Command, ControlError

# The adapter may return a bare payload dict (legacy: governance channel) or an
# explicit (channel, payload) tuple for physical/governance/message routing.
AdapterResult = dict | tuple[str, dict] | None
Adapter = Callable[[dict], Awaitable[AdapterResult]]
CHANNELS = frozenset({"physical", "governance", "message"})


class PolicyBridge:
    """Submit bounded per-agent decisions for a currently active run.

    The injected teammate adapter owns prompts, SDK credentials and parsing.
    It receives a detached AgentObservation and returns one decision payload
    (governance by default) or an explicit (channel, payload) tuple, or None.
    Timeout/failure leaves the ordinary code behavior in place.
    """

    # The lane ceiling exists so every resident (12 on the full roster) can be
    # thinking at the same time — it is NOT a throughput optimization. 36 leaves
    # headroom above the roster; the single-flight key below still caps each
    # (run_id, agent_id) at one in-flight decision and per_run still bounds the
    # total billed attempts for the run.
    def __init__(self, service, *, concurrency=36, per_run=240, timeout=15.0):
        if concurrency < 1 or per_run < 1 or timeout <= 0:
            raise ValueError("invalid policy budgets")
        self.service = service
        self.concurrency = concurrency
        self.per_run = per_run
        self.timeout = timeout
        self._run_id = None
        self._issued = 0
        self._tasks = {}

    def schedule(self, agent_id: str, adapter: Adapter, *, ttl_ticks: int = 200,
                 decision_guard: Callable[[], bool] | None = None,
                 channel: str | None = None):
        state = self.service.snapshot
        run_id = state["run_id"]
        if self._run_id != run_id:
            for task in self._tasks.values():
                task.cancel()
            self._run_id, self._issued = run_id, 0
        if state["scenario"] != "full" or state["status"] != "RUNNING":
            raise ValueError("async adapter requires a running full scenario")
        if channel is not None and channel not in CHANNELS:
            raise ValueError("unknown decision channel")
        if type(ttl_ticks) is not int or not 1 <= ttl_ticks <= 1200:
            raise ValueError("ttl_ticks must be 1..1200")
        key = (run_id, agent_id)
        if key in self._tasks or len(self._tasks) >= self.concurrency or self._issued >= self.per_run:
            return None
        observation = self.service.observation(run_id, agent_id)
        self._issued += 1
        task = asyncio.create_task(self._execute(run_id, agent_id, observation, adapter,
                                                 state["tick_id"] + ttl_ticks, decision_guard,
                                                 channel))
        self._tasks[key] = task
        task.add_done_callback(lambda done: self._tasks.pop(key, None))
        return task

    async def _execute(self, run_id, agent_id, observation, adapter, expires_tick, decision_guard=None,
                       channel=None):
        try:
            result = await asyncio.wait_for(adapter(observation), self.timeout)
        except TimeoutError:
            return {"type": "adapter_timeout", "run_id": run_id, "agent_id": agent_id}
        except Exception as exc:
            return {"type": "adapter_failure", "run_id": run_id, "agent_id": agent_id,
                    "reason": type(exc).__name__}
        if result is None:
            return {"type": "adapter_no_action", "run_id": run_id, "agent_id": agent_id}
        if isinstance(result, tuple):
            if len(result) != 2 or result[0] not in CHANNELS or not isinstance(result[1], dict):
                return {"type": "adapter_invalid_result", "run_id": run_id, "agent_id": agent_id}
            selected_channel, payload = result
        elif isinstance(result, dict):
            selected_channel, payload = "governance", result
        else:
            return {"type": "adapter_invalid_result", "run_id": run_id, "agent_id": agent_id}
        if channel is not None and selected_channel != channel:
            return {"type": "adapter_invalid_result", "run_id": run_id, "agent_id": agent_id,
                    "reason": "channel_mismatch"}
        state = self.service.snapshot
        if state["run_id"] != run_id:
            return {"type": "decision_discarded", "run_id": run_id, "agent_id": agent_id, "reason": "run_closed"}
        try:
            return await self.service.submit(Command(
                run_id, uuid4().hex, state["control_version"], "decision",
                payload={"agent_id": agent_id, "channel": selected_channel, "payload": payload,
                         "expires_tick": expires_tick}, decision_guard=decision_guard))
        except ControlError as exc:
            return {"type": "decision_rejected", "run_id": run_id, "agent_id": agent_id, "reason": exc.code}

    async def close(self):
        tasks = tuple(self._tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
