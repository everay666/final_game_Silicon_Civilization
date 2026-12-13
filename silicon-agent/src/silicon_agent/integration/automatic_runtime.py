"""Opt-in, bounded per-agent strategy dispatcher over ModelRuntime.

Candidate probes do not allocate request IDs/cache entries or call SDKs. A single
pending submit is allowed; all writes still pass through the original Bridge and
Service execution guard. Every living resident takes its own LLM decision from
its own authorized local observation (stateless, personality-prompted), across
all quota modes and physical/governance/message channels.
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
    # User-approved strategy cadence/caps. The 5s cooldown is per agent in
    # simulation seconds; dispatch caps guarantee fairness across 12 residents.
    PER_AGENT_COOLDOWN_SIM_SECONDS = 5.0
    PER_AGENT_MAX_DISPATCHES_PER_RUN = 20
    STRATEGY_MAX_DISPATCHES_PER_RUN = 240

    def __init__(self, runtime, config: AutomaticModelConfig):
        self.runtime, self.config = runtime, config
        if config.enabled:
            profile = runtime.profiles.get(config.profile)
            if profile is None or not getattr(profile, "enabled", False):
                raise ValueError("automatic_model_requires_enabled_profile")
        self._task = None
        self._pending = None
        self._pending_id = None
        self._pending_run = None
        self._pending_agent = None
        self._agent_dispatch_wall: dict[str, float] = {}
        self._run_id = None
        self._prefix = "auto_" + uuid4().hex
        self._serial = 0
        self._cursor = 0
        self._started_at = None
        self._dispatched = 0
        self._completed = 0
        self._per_agent: dict[str, int] = {}
        self._agent_last: dict[str, float] = {}
        self._agent_detail: dict[str, dict] = {}
        self._last_request_id = None
        self._last_source = None
        self._last_reason = None
        self._stop_reason = None
        self._state = "waiting_run" if config.enabled else "disabled"
        self._closed = False

    def start(self):
        if self.config.enabled:
            self._task = asyncio.create_task(self._run(), name="automatic-model-submit")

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
        return {"enabled": self.config.enabled, "profile": self.config.profile, "mode": "submit",
                "state": self._state, "run_id": self._run_id,
                "dispatched_steps": self._dispatched, "completed_steps": self._completed,
                "max_steps_per_run": self.config.max_steps_per_run,
                "poll_interval_seconds": self.config.poll_interval_seconds,
                "max_wall_seconds_per_run": self.config.max_wall_seconds_per_run,
                "pending_request_id": self._pending_id, "last_request_id": self._last_request_id,
                "last_source": self._last_source, "last_reason": self._last_reason,
                "stop_reason": self._stop_reason,
                "thinking_agent_id": self._pending_agent, "agent_detail": detail}

    def _cancel_pending(self):
        # ModelRuntime.step shields its work from HTTP disconnects. This owner
        # must explicitly cancel its request, not merely cancel the waiter.
        if self._pending_id is not None:
            self.runtime.cancel_request(self._pending_id, run_id=self._pending_run)
        if self._pending is not None and not self._pending.done():
            self._pending.cancel()

    async def _drain_pending(self):
        pending = self._pending
        self._cancel_pending()
        if pending is not None:
            await asyncio.gather(pending, return_exceptions=True)
        self._pending = self._pending_id = self._pending_run = self._pending_agent = None

    def _collect(self):
        if self._pending is None or not self._pending.done():
            return
        task = self._pending
        agent_id = self._pending_agent
        started = self._agent_dispatch_wall.pop(agent_id, None) if agent_id else None
        self._pending = self._pending_id = self._pending_run = self._pending_agent = None
        self._completed += 1
        detail = self._agent_detail.get(agent_id) if agent_id else None
        if detail is not None:
            detail["thinking"] = False
        try:
            result = task.result()
        except asyncio.CancelledError:
            self._last_reason = "step_cancelled"
            return
        except HTTPException:
            # Never expose exception bodies (even those supplied by a fake facade).
            self._last_reason = "step_rejected"
            self._stop_reason = "step_rejected"
            return
        except Exception:
            self._last_reason = self._stop_reason = "automatic_failure"
            return
        self._last_source = result.get("source")
        if detail is not None:
            payload = result.get("payload")
            detail.update({
                "last_channel": result.get("channel"),
                "last_source": result.get("source"),
                "last_action": payload.get("action") if isinstance(payload, dict) else None,
                "last_payload": deepcopy(payload) if isinstance(payload, dict) else None,
                "last_latency_wall_ms": int((monotonic() - started) * 1000) if started is not None else None,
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
            self._per_agent.clear()
            self._agent_last.clear()
            self._agent_detail.clear()
            self._agent_dispatch_wall.clear()
            self._started_at = None
            self._stop_reason = self._last_reason = self._last_source = self._last_request_id = None
        self._collect()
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
        if self._pending is not None:
            self._state = "pending"
            return
        if self._dispatched >= min(self.STRATEGY_MAX_DISPATCHES_PER_RUN, self.config.max_steps_per_run):
            self._stop_reason, self._state = "step_limit", "stopped"
            return
        if len(self.runtime._cache) >= self.runtime.CACHE_LIMIT:
            self._stop_reason, self._state = "request_cache_full", "stopped"
            return
        profile = self.runtime.profiles[self.config.profile]
        # Same readiness as the facade; injected SDK providers may carry a
        # synthetic environment for offline tests. No network is performed here.
        provider = getattr(self.runtime.facades[self.config.profile], "provider", None)
        ready = profile_status(profile, getattr(provider, "environ", None))
        if not ready["ready"]:
            self._state = "not_ready"
            self._last_reason = ready["reasons"][0]
            return
        budget = self.runtime.budget
        if budget and budget.attempts_for(self._run_id) >= min(profile.max_requests_per_run, budget.max_attempts_per_run):
            self._stop_reason, self._state = "attempt_budget_exhausted", "stopped"
            return
        agents = state.get("agents") or []
        sim_time = float(state.get("sim_time", 0.0))
        self._state, self._last_reason = "waiting_candidates", "no_eligible_candidates"
        for offset in range(len(agents)):
            index = (self._cursor + offset) % len(agents)
            item = agents[index]
            agent_id = item.get("id")
            if not agent_id or item.get("alive") is False or agent_id in self.runtime._active:
                continue
            if sim_time - self._agent_last.get(agent_id, -float("inf")) < self.PER_AGENT_COOLDOWN_SIM_SECONDS:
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
                                       cooldown_sim_seconds=self.PER_AGENT_COOLDOWN_SIM_SECONDS):
                continue
            # No await between the final lifecycle check and creating the owner.
            fresh = self.runtime._refresh()
            if fresh["run_id"] != self._run_id or self.runtime._strategy_reason(fresh):
                return
            self._serial += 1
            request_id = f"{self._prefix}_{self._serial}"
            body = ModelStepRequest(run_id=self._run_id, request_id=request_id, agent_id=agent_id,
                                    profile=self.config.profile, mode="submit", confirm_network=True)
            self._pending_id = self._last_request_id = request_id
            self._pending_run = self._run_id
            self._pending_agent = agent_id
            self._agent_dispatch_wall[agent_id] = now
            detail = self._agent_detail.setdefault(agent_id, {})
            detail["thinking"] = True
            detail["last_request_id"] = request_id
            if isinstance(item.get("personality"), str):
                detail["personality"] = item["personality"]
            detail["last_sim_time"] = float(observation.sim_time)
            deadline = self._started_at + self.config.max_wall_seconds_per_run
            self._pending = asyncio.create_task(
                self.runtime.step(body, execution_deadline=deadline,
                                  eligibility=self.runtime._strategy_reason, strategy=True),
                name="automatic-model-step")
            self._dispatched += 1
            self._per_agent[agent_id] = self._per_agent.get(agent_id, 0) + 1
            self._agent_last[agent_id] = float(observation.sim_time)
            self._cursor = (index + 1) % len(agents)
            self._state, self._last_reason = "pending", None
            return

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
