"""Single asyncio owner for control, simulation advancement and run records."""

import asyncio
from collections import OrderedDict
from dataclasses import asdict, dataclass, field
from time import monotonic_ns
from typing import Callable

from .engine.full_runner import ActiveRunner, RunConfig


@dataclass(frozen=True)
class Command:
    run_id: str
    command_id: str
    expected_version: int
    action: str
    speed: float | None = None
    payload: dict | RunConfig | None = None
    decision_guard: Callable[[], bool] | None = None


class ControlError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


@dataclass
class Record:
    config: RunConfig
    frames: list[dict] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    dropped_events: int = 0

    def add(self, events):
        remaining = max(0, 80_000 - len(self.events))
        self.events.extend(events[:remaining])
        self.dropped_events += max(0, len(events) - remaining)


class SimulationService:
    def __init__(self, now_ns: Callable[[], int] = monotonic_ns, config: RunConfig | None = None) -> None:
        self._now_ns = now_ns
        self._runner = ActiveRunner(config or RunConfig(scenario="demo"), now_ns)
        self._queue: asyncio.Queue[tuple[Command, asyncio.Future]] = asyncio.Queue(64)
        self._recent: OrderedDict[tuple[str, str], tuple[Command, dict]] = OrderedDict()
        self._deferred: list[Command] = []
        self._records: OrderedDict[str, Record] = OrderedDict()
        self._version = 0
        self._seq = 0
        self.snapshot: dict = {}
        # Deliberation window: an optional external hint (the model integration)
        # freezes tick advancement while residents are thinking, and the frozen
        # wall time is reported instead of silently disappearing.
        self._pace_source = None
        self._deliberation_frozen = False
        self._deliberation_since = None
        self._deliberation_ns = 0
        self._deliberation_stalls = 0
        self._publish()

    def set_pace_source(self, source) -> None:
        """Install a zero-argument hint; True means "freeze simulation time"."""
        self._pace_source = source

    def _close_stall(self) -> bool:
        if self._deliberation_since is None:
            return False
        now = self._now_ns()
        self._deliberation_ns += max(0, now - self._deliberation_since)
        self._deliberation_since = None
        self._deliberation_stalls += 1
        return True

    def _deliberation_state(self) -> dict:
        stalled = self._deliberation_ns
        if self._deliberation_since is not None:
            stalled += max(0, self._now_ns() - self._deliberation_since)
        return {"enabled": self._pace_source is not None,
                "frozen": self._deliberation_frozen,
                "stalls": self._deliberation_stalls,
                "stalled_wall_seconds": round(stalled / 1e9, 3)}

    def _sync_deliberation(self) -> bool:
        """Apply the current hint to the clock; only a RUNNING run moves anyway."""
        source = self._pace_source
        requested = False
        if source is not None:
            try:
                requested = bool(source())
            except Exception:
                requested = False  # A broken hint must never stall the clock.
        changed = False
        if requested != self._deliberation_frozen:
            self._deliberation_frozen = requested
            self._runner.set_deliberation(requested)
            changed = True
        if self._deliberation_frozen:
            if self._deliberation_since is None and source is not None:
                self._deliberation_since = self._now_ns()
                changed = True
        else:
            changed = self._close_stall() or changed
        return changed

    def _reset_deliberation(self) -> None:
        self._deliberation_frozen = False
        self._deliberation_since = None
        self._deliberation_ns = 0
        self._deliberation_stalls = 0

    def _publish(self, state=None, *, record=False) -> None:
        self._seq += 1
        self.snapshot = dict(state or self._runner.snapshot(), seq=self._seq,
                             control_version=self._version)
        self.snapshot["deliberation"] = self._deliberation_state()
        run_id = self.snapshot["run_id"]
        if run_id not in self._records:
            self._records[run_id] = Record(self._runner.config)
            if len(self._records) > 3:
                self._records.popitem(last=False)
        history = self._records[run_id].frames
        if not history or record or self.snapshot["tick_id"] - history[-1]["tick_id"] >= 20:
            if len(history) < 10_000:
                history.append(self.snapshot)
            else:
                history[-1] = self.snapshot

    def _record(self, run_id):
        record = self._records.get(run_id)
        if record is None:
            raise ControlError(404, "run_not_found", "Run not retained by this process")
        return record

    def replay(self, run_id, after=0, limit=120):
        record = self._record(run_id)
        count = len(record.frames)
        return {"run_id": run_id, "frames": record.frames[after:after + limit],
                "next": after + limit if after + limit < count else None,
                "latest": count}

    def events(self, run_id, after=0, limit=120):
        record = self._record(run_id)
        count = len(record.events)
        return {"run_id": run_id, "events": record.events[after:after + limit],
                "next": after + limit if after + limit < count else None,
                "latest": count, "dropped_events": record.dropped_events}

    def export(self, run_id):
        record = self._record(run_id)
        summary = self.snapshot if self.snapshot["run_id"] == run_id else record.frames[-1]
        return {"config": asdict(record.config), "summary": summary,
                "frames": tuple(record.frames), "events": tuple(record.events),
                "dropped_events": record.dropped_events}

    def observation(self, run_id, agent_id):
        if run_id != self.snapshot["run_id"]:
            raise ControlError(404, "run_not_found", "The requested run is not active")
        try:
            return self._runner.observation(agent_id)
        except (KeyError, ValueError) as exc:
            raise ControlError(404, "observation_unavailable", str(exc)) from exc

    async def submit(self, command: Command) -> dict:
        result = asyncio.get_running_loop().create_future()
        try:
            self._queue.put_nowait((command, result))
        except asyncio.QueueFull:
            raise ControlError(503, "queue_full", "Control queue is full") from None
        return await result

    def _remember(self, command, ack):
        self._recent[(command.run_id, command.command_id)] = (command, ack)
        if len(self._recent) > 256:
            self._recent.popitem(last=False)
        return ack

    def _decision_event(self, command, outcome, reason=None):
        context = self.snapshot
        self._seq += 1  # Also provides globally unique transport event IDs.
        self._records[command.run_id].add([{
            "kind": f"decision_{outcome}", "run_id": command.run_id,
            "event_id": f"{command.run_id}:control:{self._seq}",
            "tick_id": context["tick_id"], "sim_time": context["sim_time"],
            "command_id": command.command_id, "agent_id": command.payload["agent_id"],
            "channel": command.payload["channel"], "expires_tick": command.payload["expires_tick"],
            "reason": reason,
        }])

    def _check_decision_guard(self, command):
        """Trusted synchronous admission immediately before actual execution."""
        if command.decision_guard is None:
            return
        try:
            allowed = command.decision_guard()
            if asyncio.iscoroutine(allowed):
                allowed.close()  # Reject async guards without awaiting or leaking a coroutine.
        except (Exception, asyncio.CancelledError):
            allowed = False
        if allowed is not True:
            raise ControlError(409, "decision_guard_rejected", "Decision is no longer eligible")

    def _drain_decisions(self, discard=False):
        if not self._deferred:
            return
        pending, self._deferred = self._deferred, []
        for command in pending:
            if discard:
                self._decision_event(command, "discarded", "run_closed")
                self._remember(command, {"type": "decision_discarded", "command_id": command.command_id,
                                         "run_id": command.run_id, "reason": "run_closed"})
                continue
            try:
                self._check_decision_guard(command)
                result = self._runner.decision(**command.payload)
            except ControlError as exc:
                self._decision_event(command, "rejected", exc.code)
                self._remember(command, {"type": "decision_rejected", "command_id": command.command_id,
                                         "run_id": command.run_id, "reason": exc.code})
            except (KeyError, ValueError) as exc:
                self._decision_event(command, "rejected", str(exc))
                self._remember(command, {"type": "decision_rejected", "command_id": command.command_id,
                                         "run_id": command.run_id, "reason": str(exc)})
            else:
                self._decision_event(command, "applied")
                self._records[command.run_id].add(self._runner.take_pending_events())
                self._publish()
                self._remember(command, {"type": "control_ack", "command_id": command.command_id,
                                         "run_id": command.run_id, "previous_run_id": command.run_id,
                                         "applied_sim_time": self.snapshot["sim_time"], "control_version": self._version,
                                         "snapshot": self.snapshot, "decision_result": result})

    def _apply(self, command: Command) -> dict:
        key = (command.run_id, command.command_id)
        if key in self._recent:
            original, ack = self._recent[key]
            if original != command:
                raise ControlError(409, "command_id_reused", "Command ID was reused with different parameters")
            return ack
        if command.run_id != self.snapshot["run_id"]:
            raise ControlError(404, "run_not_found", "The requested run is not active")
        if command.expected_version != self._version:
            raise ControlError(409, "stale_control_version", "Read the current snapshot and submit a new command")

        previous = self.snapshot
        if command.action == "decision" and previous["status"] == "PAUSED" and previous["scenario"] == "full":
            if previous["tick_id"] >= command.payload["expires_tick"]:
                raise ControlError(409, "decision_expired", "Decision expired in simulation time")
            if len(self._deferred) >= 64:
                raise ControlError(503, "inbox_full", "Paused decision inbox is full")
            self._deferred.append(command)
            self._decision_event(command, "queued")
            return self._remember(command, {"type": "decision_queued", "command_id": command.command_id,
                                            "run_id": command.run_id, "snapshot": previous})
        decision_result = None
        try:
            if command.action == "set_speed":
                self._runner.set_speed(command.speed)
            elif command.action == "reset":
                self._runner.reset()
            elif command.action == "load":
                self._runner = ActiveRunner(command.payload, self._now_ns)
                self._reset_deliberation()
            elif command.action == "decision":
                self._check_decision_guard(command)
                decision_result = self._runner.decision(**command.payload)
                self._decision_event(command, "applied")
                self._records[command.run_id].add(self._runner.take_pending_events())
            elif command.action == "drought":
                self._runner.drought(command.payload["duration_ticks"])
            else:
                controls = {"start": self._runner.start, "pause": self._runner.pause,
                            "resume": self._runner.resume, "finish": self._runner.finish}
                controls[command.action]()
        except (KeyError, ValueError) as exc:
            raise ControlError(409, "invalid_transition", str(exc)) from exc

        # Agent results don't invalidate one another just for being received in the same tick.
        if command.action in {"reset", "load", "finish"}:
            self._drain_decisions(discard=True)
        if command.action != "decision":
            self._version += 1
        self._publish(record=command.action != "decision")
        if previous["run_id"] != self.snapshot["run_id"]:
            old_frames = self._records[previous["run_id"]].frames
            if old_frames[-1]["seq"] != previous["seq"]:
                old_frames.append(previous)
        ack = {"type": "control_ack", "command_id": command.command_id,
               "previous_run_id": command.run_id, "run_id": self.snapshot["run_id"],
               "applied_sim_time": self.snapshot["sim_time"],
               "control_version": self._version, "snapshot": self.snapshot}
        if command.action == "decision":
            ack["decision_result"] = decision_result
        self._records[self.snapshot["run_id"]].add([{
            "type": "control_applied", "kind": "control_applied", "action": command.action,
            "event_id": f"{self.snapshot['run_id']}:control:{self._seq}",
            "command_id": command.command_id, "tick_id": self.snapshot["tick_id"],
            "sim_time": self.snapshot["sim_time"], "run_id": self.snapshot["run_id"],
            **({"agent_id": command.payload["agent_id"], "channel": command.payload["channel"]}
               if command.action == "decision" else {}),
        }])
        return self._remember(command, ack)

    async def run(self) -> None:
        while True:
            for _ in range(16):
                try:
                    command, result = self._queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
                if result.cancelled():
                    continue
                try:
                    result.set_result(self._apply(command))
                except ControlError as exc:
                    result.set_exception(exc)
            pace_changed = False
            if self.snapshot["status"] == "RUNNING":
                pace_changed = self._sync_deliberation()
                self._drain_decisions()
            else:
                # A user pause ends the measured window; the freeze itself stays
                # latched so resuming cannot run ahead of a pending decision.
                pace_changed = self._close_stall()
            previous = self.snapshot
            events = self._runner.pump()
            if events:
                self._records[previous["run_id"]].add(events)
            current = self._runner.snapshot()
            status_changed = current["status"] != previous["status"]
            if status_changed:
                self._version += 1
            if (status_changed or pace_changed
                    or any(current[field] != previous[field] for field in ("tick_id", "backlog_steps"))):
                self._publish(current, record=status_changed)
            await asyncio.sleep(0.01)

    def cancel_pending(self) -> None:
        while not self._queue.empty():
            _, result = self._queue.get_nowait()
            if not result.done():
                result.cancel()
