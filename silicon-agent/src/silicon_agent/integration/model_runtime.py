"""Model seam over the SAME authoritative Bridge/Service, with an opt-in dispatcher.

A paused adapter returns None to its first Bridge attempt. Its detached payload
is held by our collector, which waits for lifecycle notification and reschedules
only the cached result with the ORIGINAL deadline (never a second SDK call).
"""
from __future__ import annotations

import asyncio
from collections.abc import Mapping
from contextlib import suppress
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import json
from time import monotonic

from fastapi import HTTPException

from ..contracts.model_runtime import ModelStepRequest
from ..contracts.automatic import AutomaticModelConfig
from ..contracts.config import LLMProfile
from ..llm.config import profile_status
from ..llm.strategy_prompts import STRATEGY_PROMPT_VERSION, strategy_system_text
from ..policies.strategy_menu import StrategyMenuBuilder, option_key
from .automatic_runtime import AutomaticModelRuntime
from ..observation.builder import parse_observation
from ..social.governance import GovernancePolicy
from ..telemetry.model_records import ModelRecords


def _error(code, message, status=409):
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _value(result, name, default=None):
    return result.get(name, default) if isinstance(result, dict) else getattr(result, name, default)


def _toml_string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


@dataclass
class _ExecutionPermit:
    deadline: float | None = None
    revoked: bool = False

    def reason(self):
        if self.revoked:
            return "step_cancelled"
        if self.deadline is not None and monotonic() >= self.deadline:
            return "wall_limit"
        return None


@dataclass
class _Entry:
    body: dict
    task: asyncio.Task
    permit: _ExecutionPermit


class ModelRuntime:
    CACHE_LIMIT = 256

    def __init__(self, service, bridge, *, profiles: Mapping | None = None, facade_factory=None,
                 automatic: AutomaticModelConfig | None = None):
        self.service, self.bridge = service, bridge
        self.profiles = dict(profiles or {})
        self.facades = {}
        self.budget = None
        self._facade_factory = facade_factory
        if self.profiles:
            from ..llm.budget import SharedBudget
            self.budget = SharedBudget(max_attempts_per_run=240)
            if self._facade_factory is None:
                from ..llm.facade import LLMFacade
                self._facade_factory = LLMFacade
            self.facades = {name: self._facade_factory(profile, budget=self.budget)
                            for name, profile in self.profiles.items()}
        self._run_id = service.snapshot["run_id"]
        self._cache: dict[str, _Entry] = {}
        self._policies: dict[str, GovernancePolicy] = {}
        self._strategy_builders: dict[tuple[str, str], StrategyMenuBuilder] = {}
        self._active: dict[str, asyncio.Task] = {}
        self._last_submission: dict[str, float] = {}
        # Requests whose menu fingerprint drifted but whose chosen action stayed
        # legal. One evidence row per request, never a discard reason.
        self._topic_drift: set[str] = set()
        self._bridge_tasks: set[asyncio.Task] = set()
        self._owned_tasks: set[asyncio.Task] = set()
        self._observer = None
        self._changed = asyncio.Event()
        self._closed = False
        self._failure = None
        self.records = ModelRecords()
        # Sanitized per-agent effect aggregate: counts, sources, latency only.
        # Never prompts, reply bodies, credentials or free-form text.
        self._agent_stats: dict[str, dict] = {}
        self._effect_seen: set[tuple[str, str]] = set()
        self.automatic_runtime = AutomaticModelRuntime(self, automatic or AutomaticModelConfig())

    def start(self):
        if self._observer is not None or self._closed:
            raise RuntimeError("model runtime cannot be started twice")
        self._observer = asyncio.create_task(self._observe(), name="model-lifecycle-observer")
        self.automatic_runtime.start()

    def cancel_request(self, request_id, *, run_id):
        """Revoke atomically before cancellation, including a paused Service inbox."""
        if run_id != self._run_id:
            return
        entry = self._cache.get(request_id)
        if entry is not None:
            entry.permit.revoked = True
            if not entry.task.done():
                entry.task.cancel()

    def _release_agent(self, body, task):
        if body.run_id == self._run_id and self._active.get(body.agent_id) is task:
            self._active.pop(body.agent_id, None)

    def _lane_reserved_by_other(self, body) -> bool:
        """An automatic lane may own an agent before its step() starts running."""
        lanes = getattr(self.automatic_runtime, "_pending_request", {})
        request_id = lanes.get(body.agent_id)
        return request_id is not None and request_id != body.request_id

    def _cancel(self):
        for entry in self._cache.values():
            entry.permit.revoked = True
        for task in tuple(self._owned_tasks):
            if not task.done() and task is not asyncio.current_task():
                task.cancel()
        for task in tuple(self._bridge_tasks):
            if not task.done():
                task.cancel()

    def _refresh(self):
        state = self.service.snapshot
        if state["run_id"] != self._run_id:
            self._cancel()
            self._run_id = state["run_id"]
            self._cache.clear()
            self._policies.clear()
            self._strategy_builders.clear()
            self._active.clear()
            self._last_submission.clear()
            self._topic_drift.clear()
            self._agent_stats.clear()
            self._effect_seen.clear()
            # Retain sanitized per-run evidence for read-only export; resetting
            # the active request cache must not erase already-billable attempts.
            self._changed.set()
        if state.get("status") == "FINISHED" or self._closed or self._failure:
            self._cancel()
            self._changed.set()
        return state

    async def _observe(self):
        previous = None
        try:
            while True:
                state = self._refresh()
                signature = (state["run_id"], state["status"], state["tick_id"], state.get("seq"))
                if signature != previous:
                    previous = signature
                    self._changed.set()
                await asyncio.sleep(.02)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._failure = type(exc).__name__
            self._cancel()
            self._changed.set()

    def _reason(self, state):
        if self._closed:
            return "runtime_closed"
        if self._failure:
            return "runtime_failure"
        if state.get("scenario") != "full":
            return "requires_full_scenario"
        if state.get("reference_groups") is not False:
            return "reference_groups_must_be_false"
        if state.get("quota_mode") != "negotiated":
            return "requires_negotiated_mode"
        if state.get("status") != "RUNNING":
            return "requires_running_status"
        if state["tick_id"] >= state["end_tick"]:
            return "run_has_ended"
        return None

    def _strategy_reason(self, state):
        """Per-agent strategy gate: all quota modes, physical/message/governance."""
        if self._closed:
            return "runtime_closed"
        if self._failure:
            return "runtime_failure"
        if state.get("scenario") != "full":
            return "requires_full_scenario"
        if state.get("reference_groups") is not False:
            return "reference_groups_must_be_false"
        if state.get("status") != "RUNNING":
            return "requires_running_status"
        if state["tick_id"] >= state["end_tick"]:
            return "run_has_ended"
        return None

    def deliberating(self) -> bool:
        """Pace hint for the deliberation window: a resident is mid-decision."""
        return self.automatic_runtime.lanes_busy() > 0

    def status(self):
        state = self._refresh()
        reason = self._reason(state)
        return {"installed": True, "automatic": self.automatic_runtime.config.enabled, "model": bool(self.facades),
                "mode": "automatic-submit" if self.automatic_runtime.config.enabled else "explicit-single-shot",
                "automatic_detail": self.automatic_runtime.status(), "run_id": state["run_id"],
                "profiles": sorted(self.profiles), "eligible": reason is None,
                "reason": reason, "status": state["status"],
                "request_cache": len(self._cache), "request_cache_limit": self.CACHE_LIMIT,
                "shared_budget": self.budget is not None,
                "budget_attempts": self.budget.attempts_for(state["run_id"]) if self.budget is not None else None,
                "per_agent_effect": self.per_agent_status(),
                "runtime_error": self._failure}

    # -- per-agent effect aggregate -----------------------------------------
    # Only counters/enums/identifiers are retained: no prompt, no reply text,
    # no credential and no exception body ever reaches this projection.
    @staticmethod
    def _source_bucket(source) -> str:
        if source == "llm":
            return "llm"
        if source in ("fallback", "llm_fallback"):
            return "fallback"
        return "code"

    def _agent_row(self, agent_id: str) -> dict:
        row = self._agent_stats.get(agent_id)
        if row is None:
            row = self._agent_stats[agent_id] = {
                "dispatches": 0, "completed": 0,
                "source_counts": {"llm": 0, "fallback": 0, "code": 0},
                "applied": 0, "rejected": 0, "discarded": 0, "diverged_from_fallback": 0,
                "last_source": None, "last_action": None, "last_channel": None,
                "last_latency_ms": None, "last_sim_time": None}
        return row

    _EFFECT_STAGES = {"decision_applied": "applied", "decision_rejected": "rejected",
                      "decision_discarded": "discarded", "discarded": "discarded",
                      "step_cancelled": "discarded"}

    def _stage_effect(self, body, stage: str) -> None:
        category = self._EFFECT_STAGES.get(stage)
        if category is None or body.run_id != self._run_id:
            return
        # One outcome per request: a guard discard plus a service rejection of
        # the SAME withdrawn payload must not be counted twice.
        key = (body.request_id, category)
        if key in self._effect_seen:
            return
        self._effect_seen.add(key)
        self._agent_row(body.agent_id)[category] += 1

    @staticmethod
    def _payload_action(payload) -> str | None:
        if not isinstance(payload, dict):
            return None
        action = payload.get("action")
        if not isinstance(action, str):
            action = payload.get("type")  # physical/message intents use "type".
        return action if isinstance(action, str) else None

    def _finish_effect(self, body, row: dict, response, started: float) -> None:
        if isinstance(response, dict):
            source = response.get("source")
            payload = response.get("payload")
            bucket = self._source_bucket(source)
            row["completed"] += 1
            row["source_counts"][bucket] += 1
            row["last_source"] = source if isinstance(source, str) else None
            if bucket == "llm" and payload != response.get("fallback"):
                row["diverged_from_fallback"] += 1
            result = response.get("result")
            if isinstance(result, dict) and result.get("type") == "decision_rejected":
                # A bridge-level rejection never emits a stage; count it once and
                # only when this request was not already locally discarded.
                key = (body.request_id, "rejected")
                if (key not in self._effect_seen
                        and (body.request_id, "discarded") not in self._effect_seen):
                    self._effect_seen.add(key)
                    row["rejected"] += 1
        row["last_latency_ms"] = int((monotonic() - started) * 1000)
        state = self.service.snapshot
        if state.get("run_id") == body.run_id and state.get("sim_time") is not None:
            row["last_sim_time"] = float(state["sim_time"])

    def per_agent_status(self, run_id: str | None = None):
        """Read-only per-agent effect table (counts/enums only, never text)."""
        state = self._refresh()
        automatic = self.automatic_runtime
        target = run_id or self._run_id or state.get("run_id")
        # A lane reserves its agent the moment it is dispatched, which is one
        # event-loop hop before the step itself starts. Show that lane at once.
        for agent_id in automatic.thinking_agent_ids():
            self._agent_row(agent_id)
        agents = []
        for agent_id, row in self._agent_stats.items():
            completed = row["completed"]
            agents.append({
                "agent_id": agent_id,
                "dispatches": row["dispatches"], "completed": completed,
                "source_counts": dict(row["source_counts"]),
                "applied": row["applied"], "rejected": row["rejected"],
                "discarded": row["discarded"],
                "diverged_from_fallback": row["diverged_from_fallback"],
                "last_source": row["last_source"], "last_action": row["last_action"],
                "last_channel": row["last_channel"], "last_latency_ms": row["last_latency_ms"],
                "thinking": agent_id in self._active,
                "last_sim_time": row["last_sim_time"],
                "llm_share": (row["source_counts"]["llm"] / completed) if completed else 0.0,
                "applied_rate": (row["applied"] / completed) if completed else 0.0,
            })
        return {"run_id": target,
                "lanes": {"max": automatic.max_lanes(), "busy": automatic.lanes_busy()},
                "agents": agents}

    def export(self, run_id=None, request_id=None):
        state = self._refresh()
        run_id = run_id or state["run_id"]
        return self.records.export(run_id, request_id)

    def settings_status(self):
        """Write-only credential view: the api_key value never leaves this module."""
        name = self.automatic_runtime.config.profile
        profile = self.profiles.get(name)
        if profile is None:
            return {"profile": name, "configured": False, "enabled": False, "driver": None,
                    "provider": None, "model": None, "base_url": None, "has_key": False,
                    "ready": False, "reasons": ["missing_profile"],
                    "response_format": None,
                    "automatic": self.automatic_runtime.config.enabled}
        facade = self.facades.get(name)
        environ = getattr(getattr(facade, "provider", None), "environ", None)
        ready = profile_status(profile, environ)
        return {"profile": name, "configured": True, "enabled": profile.enabled,
                "driver": profile.driver, "provider": profile.provider, "model": profile.model,
                "base_url": profile.base_url, "response_format": profile.response_format,
                "has_key": bool(profile.api_key or (environ and environ.get(profile.env_key))),
                "ready": ready["ready"], "reasons": ready["reasons"],
                "automatic": self.automatic_runtime.config.enabled}

    def apply_settings(self, updates: Mapping[str, object], *, config_path: str | None = None) -> dict:
        """Validate, rebuild the active facade, and persist to the trusted TOML."""
        name = self.automatic_runtime.config.profile
        current = self.profiles.get(name)
        if current is None:
            raise _error("profile_not_configured", "No model profile is configured", 404)
        candidate = current.model_dump()
        for field in ("driver", "provider", "model", "base_url", "response_format"):
            if field in updates and updates[field] is not None:
                candidate[field] = updates[field]
        if updates.get("api_key"):
            candidate["api_key"] = updates["api_key"]
        try:
            updated = LLMProfile.model_validate(candidate)
        except ValueError:
            raise _error("invalid_settings", "Model settings were rejected", 400) from None
        if updated != current:
            self.profiles[name] = updated
            self.facades[name] = self._facade_factory(updated, budget=self.budget)
        persisted = False
        if config_path:
            self._write_profiles(config_path)
            persisted = True
        result = self.settings_status()
        result["persisted"] = persisted
        return result

    def _write_profiles(self, config_path: str) -> None:
        from pathlib import Path
        target = Path(config_path)
        lines = ["# Generated by the local model settings API; never commit this file.", ""]
        for name, profile in sorted(self.profiles.items()):
            lines.append(f"[profiles.{name}]")
            lines.append(f"enabled = {'true' if profile.enabled else 'false'}")
            lines.append(f"driver = {_toml_string(profile.driver)}")
            lines.append(f"provider = {_toml_string(profile.provider)}")
            lines.append(f"model = {_toml_string(profile.model)}")
            lines.append(f"env_key = {_toml_string(profile.env_key)}")
            if profile.api_key:
                lines.append(f"api_key = {_toml_string(profile.api_key)}")
            if profile.base_url is not None:
                lines.append(f"base_url = {_toml_string(profile.base_url)}")
            lines.append(f"response_format = {_toml_string(profile.response_format)}")
            lines.append(f"max_concurrency = {profile.max_concurrency}")
            lines.append(f"max_requests_per_run = {profile.max_requests_per_run}")
            lines.append(f"max_output_tokens = {profile.max_output_tokens}")
            lines.append(f"max_input_characters = {profile.max_input_characters}")
            lines.append(f"timeout_wall_seconds = {profile.timeout_wall_seconds}")
            lines.append(f"max_retries = {profile.max_retries}")
            lines.append("")
        text = "\n".join(lines)
        temporary = target.with_name(target.name + ".tmp")
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(target)

    @staticmethod
    def _topic(observation, candidates):
        # Local correlation ID, NOT an invented engine/provider command ID.
        alliance = observation.governance.alliance
        canonical = json.dumps({"alliance_id": observation.governance.alliance_id,
                                "meeting": alliance.next_meeting_at if alliance and any(
                                    item.get("action") == "propose" for item in candidates) else None,
                                "candidates": sorted(candidates, key=lambda item: json.dumps(item, sort_keys=True))},
                               sort_keys=True, separators=(",", ":"))
        return "local-" + sha256(canonical.encode()).hexdigest()[:32]

    @staticmethod
    def _dedup_topics(observation, candidates):
        # Payable logical issues are independent of the mutable menu fingerprint.
        # Reserve every offered issue on the FIRST actual SDK attempt, including
        # valid null/suggest responses; changing profiles or quota tiers cannot repay.
        alliance = observation.governance.alliance
        issues = set()
        for item in candidates:
            action = item.get("action")
            if action == "propose":
                issue = ("meeting", observation.governance.alliance_id,
                         alliance.next_meeting_at if alliance else None)
            elif action == "vote":
                issue = ("proposal", item.get("proposal_id"))
            elif action in ("accept", "join"):
                issue = ("application", item.get("application_id"))
            elif action == "apply":
                issue = ("apply", item.get("target_id"))
            elif action == "leave":
                issue = ("leave", observation.governance.alliance_id)
            else:
                issue = (action, json.dumps(item, sort_keys=True))
            canonical = json.dumps(issue, separators=(",", ":"))
            issues.add("issue-" + sha256(canonical.encode()).hexdigest()[:32])
        return tuple(sorted(issues))

    def _mode_for(self, body):
        """Run's governance mode without side effects (None when the run moved)."""
        state = self.service.snapshot
        return state.get("quota_mode") if state.get("run_id") == body.run_id else None

    def _context(self, observation, mode=None):
        own = observation.self_state.model_dump(mode="json")
        memory = own.pop("memory")
        # Visible resource/animal/loot nodes are part of the authorized local
        # observation; omitting them hid scarcity (and every drought shock) from
        # the model, so its choices could not respond to the thing being studied.
        return {"tick_id": observation.tick_id, "sim_time": observation.sim_time,
                "quota_mode": mode,
                "self": own, "governance": observation.governance.model_dump(mode="json"),
                "resources": [item.model_dump(mode="json") for item in observation.resources],
                "animals": [item.model_dump(mode="json") for item in observation.animals],
                "loot": [item.model_dump(mode="json") for item in observation.loot],
                "agents": [item.model_dump(mode="json") for item in observation.agents],
                "memory": memory,
                "messages": [item.model_dump(mode="json") for item in observation.messages]}

    def _plan(self, body):
        raw = self.service.observation(body.run_id, body.agent_id)
        observation = parse_observation(raw, body.agent_id)
        if not observation.self_state.alive:
            raise _error("agent_dead", "Only living agents can request a model decision")
        policy = self._policies.setdefault(body.agent_id, GovernancePolicy(mode="negotiated"))
        policy.observe(observation)
        candidates = policy.legal_candidates(observation)
        fallback = policy.choose(observation)
        alliance = observation.governance.alliance
        proposal = alliance.proposal if alliance else None
        if proposal and proposal.deadline is not None and 0 < proposal.deadline - observation.sim_time <= 2:
            urgent_votes = tuple(item for item in candidates if item.get("action") == "vote")
            if urgent_votes:
                # G's late vote priority never authorizes physical interruption.
                candidates = urgent_votes
                if fallback not in candidates:
                    fallback = candidates[0]
        return observation, policy, candidates, fallback, self._topic(observation, candidates)

    def _strategy_builder(self, body, mode):
        return self._strategy_builders.setdefault((body.run_id, body.agent_id),
                                                  StrategyMenuBuilder(mode))

    def _personality(self, body):
        state = self._refresh()
        agents = state.get("agents") or []
        for item in agents:
            if item.get("id") == body.agent_id:
                personality = item.get("personality")
                if isinstance(personality, str):
                    return personality
        return "fair"

    def _strategy_plan(self, body):
        """Legal per-agent menu across physical/governance/message channels."""
        state = self._refresh()
        raw = self.service.observation(body.run_id, body.agent_id)
        observation = parse_observation(raw, body.agent_id)
        if not observation.self_state.alive:
            raise _error("agent_dead", "Only living agents can request a model decision")
        mode = state.get("quota_mode", "none")
        builder = self._strategy_builder(body, mode)
        options = builder.menu(observation)
        candidates = [option.payload for option in options]
        fallback = candidates[0] if candidates else None
        topic = self._strategy_topic(options) if options else None
        channels = tuple(option.channel for option in options)
        return (observation, builder, options, candidates, fallback, topic, channels,
                self._personality(body))

    def _probe_strategy(self, body):
        """Bounded candidate probe; never allocates request IDs or calls an SDK."""
        state = self._refresh()
        raw = self.service.observation(body.run_id, body.agent_id)
        observation = parse_observation(raw, body.agent_id)
        if not observation.self_state.alive:
            return None, (), (), None, ()
        builder = self._strategy_builder(body, state.get("quota_mode", "none"))
        options = builder.menu(observation)
        candidates = [option.payload for option in options]
        topic = self._strategy_topic(options) if options else None
        dedup = self._strategy_dedup_topics(options)
        return observation, options, candidates, topic, dedup

    @staticmethod
    def _strategy_topic(options):
        keys = sorted((option.key for option in options),
                      key=lambda key: json.dumps(key, sort_keys=True, separators=(",", ":")))
        canonical = json.dumps({"options": keys}, sort_keys=True, separators=(",", ":"))
        return "issue-" + sha256(canonical.encode()).hexdigest()[:32]

    @staticmethod
    def _strategy_dedup_topics(options):
        # Only governance issues are one-shot: votes/meetings consume their menu.
        # Physical/message repeats (re-harvest, help again) are legitimate and
        # are paced by the per-agent 5-second cooldown instead.
        topics = set()
        for option in options:
            if option.channel != "governance":
                continue
            canonical = json.dumps(option.key, sort_keys=True, separators=(",", ":"))
            topics.add("issue-" + sha256(canonical.encode()).hexdigest()[:32])
        return tuple(sorted(topics))

    def _safe(self, body, payload, channel, topic, expires, eligibility, strategy):
        state = self._refresh()
        if state["run_id"] != body.run_id:
            return None, "stale_run"
        if state["tick_id"] >= expires:
            return None, "decision_expired"
        reason = (eligibility or self._reason)(state)
        if reason:
            return None, reason
        try:
            if strategy:
                fresh = self._strategy_plan(body)
            else:
                fresh = self._plan(body)
        except HTTPException as exc:
            return None, exc.detail.get("code", "observation_unavailable")
        except Exception as exc:
            if getattr(exc, "code", None) == "observation_unavailable":
                return None, "observation_unavailable"
            raise
        if strategy:
            fresh_obs, builder, fresh_options, _, _, fresh_topic, _, _ = fresh
            offered = tuple(option.key for option in fresh_options)
            chosen = option_key(channel, payload) if payload is not None else None
            stale = payload is not None and chosen not in offered
        else:
            fresh_obs, fresh_policy, fresh_candidates, _, fresh_topic = fresh
            fresh_channels = ("governance",) * len(fresh_candidates)
            offered = tuple(zip(fresh_channels, fresh_candidates))
            stale = payload is not None and (channel, payload) not in offered
        if stale:
            # Legality, not the whole menu fingerprint, is what may veto a choice.
            # The menu legitimately drifts between planning and execution (a peer
            # command, physics, a new message), and discarding on that drift threw
            # away real model decisions while the engine already re-validates the
            # submitted payload against its own authoritative state.
            return None, "candidate_changed"
        if fresh_topic != topic and body.request_id not in self._topic_drift:
            self._topic_drift.add(body.request_id)
            self._stage(body, "topic_drift", topic_id=fresh_topic)
        if fresh_obs.sim_time < self._last_submission.get(body.agent_id, -float("inf")) + .5 - 1e-9:
            return None, "submission_cooldown"
        return fresh, None

    def _stage(self, body, stage, **values):
        state = self.service.snapshot
        sim_time = state.get("sim_time") if state.get("run_id") == body.run_id else None
        self.records.stage(body, stage, sim_time=sim_time, **values)
        # Single choke point for engine/applied/rejected/discarded accounting;
        # a Service queue may invoke a deferred guard AFTER this step returned.
        self._stage_effect(body, stage)

    def _sync_calls(self, body):
        facade = self.facades.get(body.profile)
        getter = getattr(facade, "records_for", None)
        if getter is not None:
            self.records.add_calls(getter(body.run_id, body.request_id))
        native = getattr(facade, "native_usage_for", None)
        if native is not None:
            self.records.add_native_usage(body, native(body.run_id, body.request_id))

    @staticmethod
    async def _result(task):
        try:
            return deepcopy(await asyncio.shield(task))
        except asyncio.CancelledError:
            if task.cancelled():
                raise _error("step_cancelled", "Run replaced/finished or integration closed/failed") from None
            raise

    async def step(self, body: ModelStepRequest, *, execution_deadline: float | None = None,
                   eligibility=None, strategy: bool = False):
        state = self._refresh()
        if body.run_id != state["run_id"]:
            raise _error("stale_run", "The requested run is no longer active")
        canonical = body.model_dump(mode="json")
        entry = self._cache.get(body.request_id)
        if entry:
            if canonical != entry.body:
                raise _error("request_id_reused", "request_id was used with a different canonical body")
            return await self._result(entry.task)
        gate = eligibility or self._reason
        reason = gate(state)
        if reason:
            raise _error(reason, "Model steps require a running full scenario without reference groups")
        if len(self._cache) >= self.CACHE_LIMIT:
            raise _error("request_cache_full", "Request IDs are retained until run end; new requests rejected")
        if body.agent_id in self._active or self._lane_reserved_by_other(body):
            raise _error("agent_busy", "This agent already has a pending model request")
        if body.mode != "preview" and body.profile not in self.facades:
            raise _error("profile_not_configured", "Select a trusted startup profile", 404)
        plan = self._strategy_plan(body) if strategy else self._plan(body)
        permit = _ExecutionPermit(deadline=execution_deadline)
        task = asyncio.create_task(self._execute(body, plan, state["tick_id"] + body.ttl_ticks,
                                                 permit, gate, strategy),
                                   name=f"model-step-{body.request_id}")
        self._cache[body.request_id] = _Entry(canonical, task, permit)
        self._active[body.agent_id] = task
        self._owned_tasks.add(task)
        # A task cancelled before its first instruction never enters finally.
        task.add_done_callback(lambda done: self._release_agent(body, done))
        task.add_done_callback(self._owned_tasks.discard)
        # Retrieve exceptions even if every HTTP client disconnects.
        task.add_done_callback(lambda done: None if done.cancelled() else done.exception())
        return await self._result(task)

    async def _execute(self, body, plan, expires, permit, gate, strategy):
        if body.run_id != self._run_id:
            # A step finishing after a run switch must not touch the new run's table.
            return await self._run_execution(body, plan, expires, permit, gate, strategy)
        started = monotonic()
        row = self._agent_row(body.agent_id)
        row["dispatches"] += 1
        response = None
        try:
            response = await self._run_execution(body, plan, expires, permit, gate, strategy)
            return response
        finally:
            if body.run_id == self._run_id:
                self._finish_effect(body, row, response, started)

    async def _run_execution(self, body, plan, expires, permit, gate, strategy):
        if strategy:
            observation, builder, options, candidates, fallback, topic, channels, personality = plan
        else:
            observation, policy, candidates, fallback, topic = plan
            channels = ("governance",) * len(candidates)
        source = None
        response = {"type": "model_step_result", "run_id": body.run_id,
                    "request_id": body.request_id, "agent_id": body.agent_id,
                    "mode": body.mode, "topic_id": topic, "expires_tick": expires,
                    "candidates": list(candidates), "fallback": fallback,
                    "payload": fallback, "channel": channels[0] if channels else None,
                    "source": "code", "reasons": [],
                    "result": None, "bridge_attempts": 0}
        try:
            self._stage(body, "planned", topic_id=topic, expires_tick=expires)
            if body.mode == "preview" or not candidates:
                response["source"] = "preview" if body.mode == "preview" else "code"
                return response
            facade = self.facades[body.profile]
            held = False
            decided = False
            payload = None
            channel = None
            source = None

            def discard(reason):
                response["payload"] = None
                response["reasons"].append(reason)
                self._stage(body, "discarded", source=source, reason_code=reason, topic_id=topic)

            def mark_selected(valid):
                fresh_obs = valid[0]
                if strategy:
                    builder = valid[1]
                    builder.mark(fresh_obs, channel, payload)
                else:
                    fresh_policy = valid[1]
                    fresh_policy.mark_attempt(fresh_obs, payload)
                self._last_submission[body.agent_id] = fresh_obs.sim_time

            def execution_guard():
                # Invoked synchronously by the ORIGINAL Service owner just before
                # actual execution (including its paused inbox), never by a tick SDK.
                reason = permit.reason()
                if reason:
                    discard(reason)
                    return False
                valid, reason = self._safe(body, payload, channel, topic, expires, gate, strategy)
                if reason or payload is None:
                    discard(reason or "no_action")
                    return False
                mark_selected(valid)
                return True

            async def adapter(raw):
                nonlocal held, decided, payload, source, channel
                reason = permit.reason()
                if reason:
                    discard(reason)
                    return None
                if not decided:
                    system_text = strategy_system_text(personality) if strategy else None
                    dedup_topics = (self._strategy_dedup_topics(options) if strategy
                                    else self._dedup_topics(observation, candidates))
                    result = await facade.decide(run_id=body.run_id, request_id=body.request_id,
                        agent_id=body.agent_id, sim_time=observation.sim_time, topic_id=topic,
                        candidates=candidates, fallback=fallback,
                        required=self._context(observation, self._mode_for(body)),
                        dedup_topics=dedup_topics,
                        system_text=system_text,
                        prompt_version=STRATEGY_PROMPT_VERSION if strategy else None,
                        cooldown_sim_seconds=5.0 if strategy else 30.0)
                    decided = True
                    payload = deepcopy(_value(result, "payload"))
                    channel = None
                    if isinstance(payload, dict) and payload in candidates:
                        channel = channels[candidates.index(payload)]
                    source = _value(result, "source", "fallback")
                    response.update(payload=payload, source=source, channel=channel,
                                    reasons=list(_value(result, "reasons", ()) or ()))
                    # Record the model's INTENT here: a later local discard clears
                    # response["payload"], yet the effect table still shows what
                    # this resident tried to do (never the prompt/reply text).
                    effect = self._agent_row(body.agent_id) if body.run_id == self._run_id else None
                    if effect is not None:
                        effect["last_source"] = source if isinstance(source, str) else None
                        effect["last_action"] = self._payload_action(payload)
                        effect["last_channel"] = channel if isinstance(channel, str) else None
                        effect["last_sim_time"] = float(observation.sim_time)
                    self.records.add_calls(_value(result, "call_records", ()) or ())
                    self._sync_calls(body)
                    self._stage(body, "model_completed", source=source, topic_id=topic)
                reason = permit.reason()
                if reason:
                    discard(reason)
                    return None
                state = self._refresh()
                if state["run_id"] == body.run_id and state["status"] == "PAUSED":
                    held = True
                    self._stage(body, "held_paused", source=source, topic_id=topic, expires_tick=expires)
                    return None
                valid, reason = self._safe(body, payload, channel, topic, expires, gate, strategy)
                if reason:
                    discard(reason)
                    return None
                if body.mode == "suggest" or payload is None:
                    return None
                # Selection bookkeeping happens only in the atomic Service guard,
                # not here: pause/queue races must retain an unconsumed legal menu.
                self._stage(body, "payload_returned", source=source, topic_id=topic,
                            expires_tick=expires, bridge_attempt=response["bridge_attempts"],
                            proposal_id=payload.get("proposal_id"),
                            evidence_event_ids=(payload["evidence_id"],) if payload.get("evidence_id") else ())
                return (deepcopy(channel), deepcopy(payload))

            if body.mode == "suggest":
                # No Bridge budget/physical command for suggestions.
                await adapter(None)
                while held:
                    self._changed.clear()
                    state = self._refresh()
                    if state["status"] != "PAUSED" or state["run_id"] != body.run_id:
                        held = False
                        await adapter(None)  # decided=True: cached result, never another SDK call
                        break
                    await self._changed.wait()
                return response
            while True:
                remaining = expires - self.service.snapshot["tick_id"]
                if remaining <= 0:
                    discard("decision_expired")
                    return response
                held = False
                try:
                    task = self.bridge.schedule(body.agent_id, adapter, ttl_ticks=remaining,
                                                decision_guard=execution_guard)
                except ValueError:
                    raise _error("bridge_gate", "Original PolicyBridge rejected current lifecycle") from None
                if task is None:
                    raise _error("bridge_gate", "Original PolicyBridge budget/concurrency denied the logical attempt")
                response["bridge_attempts"] += 1
                self._stage(body, "bridge_scheduled", topic_id=topic, expires_tick=expires,
                            bridge_attempt=response["bridge_attempts"])
                self._bridge_tasks.add(task)
                try:
                    result = await task
                finally:
                    self._bridge_tasks.discard(task)
                response["result"] = result
                command_id = result.get("command_id") if isinstance(result, dict) else None
                self._stage(body, "bridge_result", source=source, topic_id=topic,
                            command_id=command_id, bridge_attempt=response["bridge_attempts"])
                if held:
                    # The Bridge timeout has ended; pause hold is outside SDK/Bridge.
                    while True:
                        self._changed.clear()
                        state = self._refresh()
                        if state["run_id"] != body.run_id:
                            raise _error("stale_run", "Run changed while a paused result was held")
                        if state["status"] != "PAUSED":
                            break
                        await self._changed.wait()
                    valid, reason = self._safe(body, payload, channel, topic, expires, gate, strategy)
                    if reason:
                        discard(reason)
                        return response
                    continue
                if isinstance(result, dict) and "decision_result" in result:
                    accepted = result.get("applied_sim_time")
                    if source == "llm" and accepted is not None:
                        self.records.accepted(body.run_id, body.request_id, accepted)
                    self._stage(body, "decision_applied", source=source, command_id=command_id,
                                topic_id=topic, model_accepted_at=float(accepted) if source == "llm" and accepted is not None else None)
                elif isinstance(result, dict) and result.get("type") == "decision_queued" and command_id:
                    await self._await_applied(body, command_id, source, topic)
                return response
        except asyncio.CancelledError:
            permit.revoked = True
            self._stage(body, "step_cancelled", source=source, topic_id=topic, reason_code="lifecycle_or_shutdown")
            raise _error("step_cancelled", "Run replaced/finished or integration closed/failed") from None
        finally:
            # A Service queue retains the guard closure after this task ends.
            # Never let that detached command outlive this request's authority.
            permit.revoked = True
            # Cancellation/timeouts can happen after a billable SDK attempt but
            # before decide returns; keep already-produced sanitized records.
            self._sync_calls(body)
            # Neither stale generations nor a late callback may release a new owner.
            self._release_agent(body, asyncio.current_task())

    async def _await_applied(self, body, command_id, source, topic):
        cursor = 0
        while True:
            self._changed.clear()
            state = self._refresh()
            batch = self.service.events(body.run_id, cursor, 600)
            cursor += len(batch["events"])
            for event in batch["events"]:
                if event.get("command_id") != command_id:
                    continue
                kind = event.get("kind")
                if kind in ("decision_applied", "decision_rejected", "decision_discarded"):
                    accepted = event.get("sim_time") if kind == "decision_applied" and source == "llm" else None
                    if accepted is not None:
                        self.records.accepted(body.run_id, body.request_id, accepted)
                    self._stage(body, kind, source=source, command_id=command_id, topic_id=topic,
                                model_accepted_at=accepted, reason_code=event.get("reason"))
                    return
            if state["run_id"] != body.run_id or state["status"] == "FINISHED":
                return
            if cursor < batch.get("latest", cursor):
                continue
            await self._changed.wait()

    async def close(self):
        if self._closed:
            return
        self._closed = True
        await self.automatic_runtime.close()
        self._cancel()
        if self._observer:
            self._observer.cancel()
            with suppress(asyncio.CancelledError):
                await self._observer
        await asyncio.gather(*tuple(self._owned_tasks), *tuple(self._bridge_tasks), return_exceptions=True)
        for facade in self.facades.values():
            close = getattr(facade, "close", None)
            if close:
                result = close()
                if hasattr(result, "__await__"):
                    await result
