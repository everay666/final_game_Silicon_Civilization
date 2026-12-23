"""Opt-in, bounded per-agent strategy dispatcher over ModelRuntime.

Candidate probes do not allocate request IDs/cache entries or call SDKs. Every
living resident owns ONE lane: at most one submit per agent is in flight, and up
to ``AutomaticModelConfig.max_concurrency`` residents may think at the same time
(6 by default). All writes still pass through the original Bridge and
Service execution guard. Every living resident takes its own
LLM decision from its own authorized local observation (stateless,
personality-prompted), across all quota modes and physical/governance/message
channels.
"""
from __future__ import annotations

import asyncio
from copy import deepcopy
from time import monotonic
from uuid import uuid4

from fastapi import HTTPException

from ..contracts.automatic import AutomaticModelConfig
from ..contracts.model_runtime import ModelStepRequest
from ..llm.config import profile_status


class AutomaticModelRuntime:
    _FATAL = frozenset({"authentication", "unsupported_request", "missing_credentials",
                        "missing_configuration", "missing_dependency", "disabled",
                        "internal_error", "mandatory_input_too_large"})
    # Council cadence: every council_interval_sim_seconds simulated seconds ALL
    # living residents deliberate once, in one synchronized round. There is no
    # continuous per-agent autonomous dispatch, so the council is the ONLY
    # automatic path that ever calls the model.
    PER_AGENT_MAX_DISPATCHES_PER_RUN = 20
    STRATEGY_MAX_DISPATCHES_PER_RUN = 240
    # Money guard: a gateway that rejects every request would otherwise burn the
    # whole per-run attempt budget on silent rule fallbacks. N consecutive
    # fallback/llm_fallback decisions stop automatic dispatch for this run
    # (configurable; 0 disables the breaker).
    FALLBACK_STORM_THRESHOLD = 5

    @property
    def fallback_storm_threshold(self) -> int:
        return int(self.config.fallback_storm_threshold)

    def __init__(self, runtime, config: AutomaticModelConfig):
        self.runtime, self.config = runtime, config
        if config.enabled:
            profile = runtime.profiles.get(config.profile)
            if profile is None or not getattr(profile, "enabled", False):
                raise ValueError("automatic_model_requires_enabled_profile")
        self._task = None
        # One lane per agent_id: at most one in-flight submit per resident, and
        # up to max_concurrency residents in flight at once.
        self._pending: dict[str, asyncio.Task] = {}
        self._pending_request: dict[str, str] = {}
        self._agent_dispatch_wall: dict[str, float] = {}
        self._run_id = None
        self._prefix = "auto_" + uuid4().hex
        self._serial = 0
        self._cursor = 0
        self._started_at = None
        self._dispatched = 0
        self._completed = 0
        self._council_rounds = 0
        self._next_council_at: float | None = None
        self._per_agent: dict[str, int] = {}
        self._agent_last: dict[str, float] = {}
        self._agent_detail: dict[str, dict] = {}
        self._last_dispatched_agent = None
        self._last_request_id = None
        self._last_source = None
        self._last_reason = None
        self._stop_reason = None
        self._fallback_streak = 0
        # Council-level breaker: a council round is one batch, so a single slow
        # gateway moment must not stop every future round. Count whole rounds
        # with zero LLM decisions instead of individual fallbacks.
        self._round_llm_ok = False
        self._failed_rounds = 0
        self._evaluated_round = 0
        self._state = "waiting_run" if config.enabled else "disabled"
        self._closed = False

    def start(self):
        if self.config.enabled:
            self._task = asyncio.create_task(self._run(), name="automatic-model-submit")

    # -- read-only lane helpers (status/tests/CLI all share them) ------------
    def max_lanes(self) -> int:
        return int(self.config.max_concurrency)

    def lanes_busy(self) -> int:
        return len(self._pending)

    def thinking_agent_ids(self) -> list[str]:
        """Agents currently in flight, in dispatch order (at most one each)."""
        return list(self._pending)

    def pending_tasks(self) -> list[asyncio.Task]:
        return list(self._pending.values())

    def status(self):
        detail = {}
        for agent_id, entry in self._agent_detail.items():
            row = deepcopy(entry)
            # dispatches/last_sim_time stay single-source in the tick bookkeeping.
            row["dispatches"] = self._per_agent.get(agent_id, 0)
            last = self._agent_last.get(agent_id)
            if last is not None and row.get("last_sim_time") is None:
                row["last_sim_time"] = float(last)
            detail[agent_id] = row
        thinking = self.thinking_agent_ids()
        # Compatibility: singular fields mirror the MOST RECENT lane in flight.
        thinking_agent_id = (self._last_dispatched_agent
                             if self._last_dispatched_agent in self._pending
                             else (thinking[-1] if thinking else None))
        return {"enabled": self.config.enabled, "profile": self.config.profile, "mode": "submit",
                "state": self._state, "run_id": self._run_id,
                "dispatched_steps": self._dispatched, "completed_steps": self._completed,
                "max_steps_per_run": self.config.max_steps_per_run,
                "poll_interval_seconds": self.config.poll_interval_seconds,
                "max_wall_seconds_per_run": self.config.max_wall_seconds_per_run,
                "pending_request_id": (self._pending_request.get(thinking_agent_id)
                                       if thinking_agent_id is not None else None),
                "last_request_id": self._last_request_id,
                "last_source": self._last_source, "last_reason": self._last_reason,
                "stop_reason": self._stop_reason,
                "thinking_agent_id": thinking_agent_id,
                "thinking_agent_ids": thinking,
                "lanes_busy": len(thinking), "max_lanes": self.max_lanes(),
                "council_interval_sim_seconds": self.config.council_interval_sim_seconds,
                "council_rounds": self._council_rounds,
                "next_council_at_sim": self._next_council_at,
                "excluded_agents": list(self.config.excluded_agents),
                "fallback_streak": self._fallback_streak,
                "failed_rounds": self._failed_rounds,
                "fallback_storm_threshold": self.fallback_storm_threshold,
                "agent_detail": detail}

    def _cancel_pending(self):
        # ModelRuntime.step shields its work from HTTP disconnects. This owner
        # must explicitly cancel every in-flight request, not merely the waiter.
        for agent_id, task in tuple(self._pending.items()):
            request_id = self._pending_request.get(agent_id)
            if request_id is not None:
                self.runtime.cancel_request(request_id, run_id=self._run_id)
            if not task.done():
                task.cancel()

    async def _drain_pending(self):
        tasks = tuple(self._pending.values())
        self._cancel_pending()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._pending.clear()
        self._pending_request.clear()
        for entry in self._agent_detail.values():
            entry["thinking"] = False

    def _collect(self):
        """Collect EVERY finished lane before dispatching new work."""
        for agent_id, task in tuple(self._pending.items()):
            if not task.done():
                continue
            self._pending.pop(agent_id, None)
            self._pending_request.pop(agent_id, None)
            started = self._agent_dispatch_wall.pop(agent_id, None)
            self._completed += 1
            detail = self._agent_detail.get(agent_id)
            if detail is not None:
                detail["thinking"] = False
            try:
                result = task.result()
            except asyncio.CancelledError:
                self._last_reason = "step_cancelled"
                continue
            except HTTPException:
                # Never expose exception bodies (even those supplied by a fake facade).
                self._last_reason = "step_rejected"
                self._stop_reason = "step_rejected"
                continue
            except Exception:
                self._last_reason = self._stop_reason = "automatic_failure"
                continue
            self._last_source = result.get("source")
            # Per-decision streak stays for display only; the stop decision is
            # made per council ROUND below, so one slow gateway moment cannot
            # kill every future round.
            if self._last_source == "llm":
                self._fallback_streak = 0
                self._round_llm_ok = True
            elif self._last_source in ("fallback", "llm_fallback"):
                self._fallback_streak += 1
            if detail is not None:
                payload = result.get("payload")
                detail.update({
                    "last_channel": result.get("channel"),
                    "last_source": result.get("source"),
                    "last_action": payload.get("action") if isinstance(payload, dict) else None,
                    "last_payload": deepcopy(payload) if isinstance(payload, dict) else None,
                    "last_latency_wall_ms": (int((monotonic() - started) * 1000)
                                             if started is not None else None),
                })
            reasons = result.get("reasons") or []
            self._last_reason = reasons[0] if reasons and reasons[0] in self._FATAL else None
            if any(reason in self._FATAL for reason in reasons):
                self._stop_reason = "model_configuration_error"

    async def _tick(self):
        state = self.runtime._refresh()
        if self._run_id != state["run_id"]:
            await self._drain_pending()
            self._run_id = state["run_id"]
            self._cursor = self._dispatched = self._completed = 0
            self._council_rounds = 0
            self._next_council_at = None
            self._round_llm_ok = False
            self._failed_rounds = 0
            self._evaluated_round = 0
            self._per_agent.clear()
            self._agent_last.clear()
            self._agent_detail.clear()
            self._agent_dispatch_wall.clear()
            self._started_at = None
            self._last_dispatched_agent = None
            self._fallback_streak = 0
            self._stop_reason = self._last_reason = self._last_source = self._last_request_id = None
        self._collect()
        # Council-level breaker: evaluate a round exactly once, when every lane
        # has drained. A round with ANY LLM decision is healthy; only whole
        # rounds that produced nothing but fallbacks count against the guard.
        if not self._pending and self._council_rounds > self._evaluated_round:
            self._evaluated_round = self._council_rounds
            if self._round_llm_ok:
                self._failed_rounds = 0
            else:
                self._failed_rounds += 1
            self._round_llm_ok = False
            threshold = self.fallback_storm_threshold
            if threshold > 0 and self._failed_rounds >= threshold:
                self._stop_reason = "fallback_storm"
                self._state = "stopped"
                return
        reason = self.runtime._strategy_reason(state)
        if state.get("status") == "FINISHED" or self.runtime._closed or self.runtime._failure:
            await self._drain_pending()
            self._state = "stopped"
            self._stop_reason = reason or "run_has_ended"
            return
        if self._stop_reason:
            self._state = "stopped"
            return
        now = monotonic()
        if self._started_at is not None and now - self._started_at >= self.config.max_wall_seconds_per_run:
            self._stop_reason = "wall_limit"
            self._state = "stopped"
            await self._drain_pending()
            return
        if reason:
            self._state = "waiting_run"
            self._last_reason = reason
            return
        if self._started_at is None:
            self._started_at = now
        lanes_busy = bool(self._pending)
        limit = min(self.STRATEGY_MAX_DISPATCHES_PER_RUN, self.config.max_steps_per_run)
        if len(self.runtime._cache) >= self.runtime.CACHE_LIMIT:
            if lanes_busy:
                self._state = "pending"
                return
            self._stop_reason, self._state = "request_cache_full", "stopped"
            return
        if self._dispatched >= limit:
            # Lanes already in flight still finish; only then is the run stopped.
            if lanes_busy:
                self._state = "pending"
                return
            self._stop_reason, self._state = "step_limit", "stopped"
            return
        lanes = self.max_lanes()
        if len(self._pending) >= lanes:
            self._state = "pending"
            return
        profile = self.runtime.profiles[self.config.profile]
        # Same readiness as the facade; injected SDK providers may carry a
        # synthetic environment for offline tests. No network is performed here.
        provider = getattr(self.runtime.facades[self.config.profile], "provider", None)
        ready = profile_status(profile, getattr(provider, "environ", None))
        if not ready["ready"]:
            if lanes_busy:
                self._state = "pending"
                return
            self._state = "not_ready"
            self._last_reason = ready["reasons"][0]
            return
        budget = self.runtime.budget
        if budget and budget.attempts_for(self._run_id) >= min(profile.max_requests_per_run, budget.max_attempts_per_run):
            if lanes_busy:
                self._state = "pending"
                return
            self._stop_reason, self._state = "attempt_budget_exhausted", "stopped"
            return
        agents = state.get("agents") or []
        if not agents:
            self._state, self._last_reason = "waiting_candidates", "no_eligible_candidates"
            return
        sim_time = float(state.get("sim_time", 0.0))
        interval = self.config.council_interval_sim_seconds
        # Council gate: only fire once per interval, and only when the world has
        # reached the next boundary. The first round fires immediately so the
        # residents deliberate from the opening tick.
        if self._next_council_at is None:
            self._next_council_at = sim_time  # the opening round fires immediately
        if sim_time + 1e-9 < self._next_council_at:
            self._state = "pending" if self._pending else "waiting_council"
            self._last_reason = None
            return
        self._next_council_at = sim_time + interval
        self._council_rounds += 1
        excluded = set(self.config.excluded_agents)
        # One synchronized round: dispatch every eligible resident, in stable
        # roster order, up to the lane count. The council is the only automatic
        # call site; there is no per-agent continuous dispatch.
        order = list(range(len(agents)))
        self._state, self._last_reason = "waiting_candidates", "no_eligible_candidates"
        dispatched = False
        for index in order:
            if self._dispatched >= limit or len(self._pending) >= lanes:
                break
            item = agents[index]
            agent_id = item.get("id")
            if not agent_id or item.get("alive") is False:
                continue
            if agent_id in excluded:
                continue
            # One lane per resident: never a second request for the same agent.
            if agent_id in self._pending or agent_id in self.runtime._active:
                continue
            if self._per_agent.get(agent_id, 0) >= self.PER_AGENT_MAX_DISPATCHES_PER_RUN:
                continue
            # A bounded, non-network probe. Do not call preview: previews retain
            # cache entries just like paid requests and would exhaust the run.
            probe = ModelStepRequest(run_id=self._run_id, request_id="automatic_probe",
                                     agent_id=agent_id, profile=self.config.profile)
            try:
                observation, options, candidates, topic, dedup_topics = self.runtime._probe_strategy(probe)
            except HTTPException:
                continue
            except Exception as exc:
                if getattr(exc, "code", None) in ("observation_unavailable", "run_not_found"):
                    continue
                raise
            if not candidates:
                continue
            if budget and budget.admit(self._run_id, agent_id, topic, float(observation.sim_time),
                                       topic_ids=dedup_topics,
                                       cooldown_sim_seconds=interval):
                continue
            # No await between the final lifecycle check and creating the owner.
            fresh = self.runtime._refresh()
            if fresh["run_id"] != self._run_id or self.runtime._strategy_reason(fresh):
                return
            self._serial += 1
            request_id = f"{self._prefix}_{self._serial}"
            body = ModelStepRequest(run_id=self._run_id, request_id=request_id, agent_id=agent_id,
                                    profile=self.config.profile, mode="submit", confirm_network=True)
            deadline = self._started_at + self.config.max_wall_seconds_per_run
            task = asyncio.create_task(
                self.runtime.step(body, execution_deadline=deadline,
                                  eligibility=self.runtime._strategy_reason, strategy=True),
                name="automatic-model-step")
            self._pending[agent_id] = task
            self._pending_request[agent_id] = request_id
            self._last_request_id = request_id
            self._last_dispatched_agent = agent_id
            self._agent_dispatch_wall[agent_id] = now
            detail = self._agent_detail.setdefault(agent_id, {})
            detail["thinking"] = True
            detail["last_request_id"] = request_id
            if isinstance(item.get("personality"), str):
                detail["personality"] = item["personality"]
            detail["last_sim_time"] = float(observation.sim_time)
            self._dispatched += 1
            self._per_agent[agent_id] = self._per_agent.get(agent_id, 0) + 1
            self._agent_last[agent_id] = float(observation.sim_time)
            dispatched = True
        if dispatched:
            self._state, self._last_reason = "pending", None

    async def _run(self):
        try:
            while not self._closed:
                await self._tick()
                delay = self.config.poll_interval_seconds
                if self._started_at is not None and self._stop_reason is None:
                    remaining = (self._started_at + self.config.max_wall_seconds_per_run) - monotonic()
                    delay = min(delay, max(0.0, remaining))
                await asyncio.sleep(delay)
        except asyncio.CancelledError:
            raise
        except Exception:
            self._stop_reason = "automatic_failure"
            self._state = "stopped"
        finally:
            await self._drain_pending()

    async def close(self):
        self._closed = True
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        await self._drain_pending()
        self._state = "closed"
