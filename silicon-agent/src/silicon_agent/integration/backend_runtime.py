"""Optional, manual-only API over the application's existing service/PolicyBridge.

No world access, simulation worker, autonomous policy, or strategy scheduler lives
here. The small observer only cancels this module's work on run replacement,
FINISHED, close or its own failure. PAUSED results retain the original bridge's
queue-and-resume semantics; eligibility checks never decide cancellation.
"""
from __future__ import annotations

import asyncio
import inspect
from collections import OrderedDict, deque
from contextlib import asynccontextmanager, suppress
from copy import deepcopy
from dataclasses import dataclass
from typing import Annotated, Any, Literal, TYPE_CHECKING
from collections.abc import Mapping

if TYPE_CHECKING:
    from ..llm.config import LLMProfile

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from ..contracts.base import Identifier
from ..contracts.decisions import GovernancePayload
from ..contracts.mock import MockStep
from ..policies.mock import MockPolicy
from .engine import EngineAdapter
from ..contracts.model_runtime import ModelStepRequest
from ..contracts.automatic import AutomaticModelConfig
from .model_runtime import ModelRuntime


class StepRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    run_id: Identifier
    agent_id: Identifier
    request_id: Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")]
    payload: GovernancePayload
    ttl_ticks: Annotated[int, Field(strict=True, ge=1, le=1200)] = 200


class ModelSettingsBody(BaseModel):
    """Local-only settings; the api_key value is write-only and never echoed."""
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    driver: Literal["openai", "anthropic", "google-genai"] | None = None
    provider: str | None = None
    model: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    # Opt-in request shape: "text" is the gateway-safe default; "json_object" is
    # only for providers that genuinely accept it (some streams answer 500/400).
    response_format: Literal["text", "json_object"] | None = None


def _error(code: str, message: str, status: int = 409) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


_SECRET_KEY_PARTS = ("api_key", "apikey", "secret", "password", "credential", "private_key")


def _scrub_secrets(value: Any, depth: int = 0) -> Any:
    """Belt-and-braces projection: read-only statistics must never carry credentials."""
    if depth > 8:
        return None
    if isinstance(value, dict):
        return {key: _scrub_secrets(item, depth + 1) for key, item in value.items()
                if not (isinstance(key, str) and (
                    key.lower().endswith("token")
                    or any(part in key.lower() for part in _SECRET_KEY_PARTS)))}
    if isinstance(value, (list, tuple)):
        return [_scrub_secrets(item, depth + 1) for item in value]
    return value


@dataclass
class _Entry:
    body: dict[str, Any]
    bridge_task: asyncio.Task
    result_task: asyncio.Task | None = None


class ManualRuntime:
    CACHE_LIMIT = 256
    RECENT_LIMIT = 32

    def __init__(self, service: Any, bridge: Any):
        self.service = service
        self.bridge = bridge
        self._run_id = service.snapshot["run_id"]
        self._generation = 0
        self._cache: OrderedDict[str, _Entry] = OrderedDict()
        self._recent: deque[dict] = deque(maxlen=self.RECENT_LIMIT)
        self._owned: set[asyncio.Task] = set()
        self._collectors: set[asyncio.Task] = set()
        self._closed = False
        self._failure: str | None = None
        self._observer: asyncio.Task | None = None

    def start(self) -> None:
        if self._observer is not None or self._closed:
            raise RuntimeError("manual runtime cannot be started twice")
        self._observer = asyncio.create_task(self._observe(), name="manual-mock-run-observer")

    def _reason(self, state: dict) -> str | None:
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
        if state.get("quota_mode") != "negotiated":
            return "requires_negotiated_mode"
        if state["tick_id"] >= state["end_tick"]:
            return "run_has_ended"
        return None

    def _cancel_owned(self) -> None:
        for task in tuple(self._owned):
            if not task.done():
                task.cancel()

    def _refresh(self) -> dict:
        state = self.service.snapshot
        if state["run_id"] != self._run_id:
            self._generation += 1
            self._run_id = state["run_id"]
            self._cache.clear()
            self._recent.clear()
            self._cancel_owned()
        elif state.get("status") == "FINISHED" or self._closed or self._failure:
            # Do not reuse the admission gate here: PAUSED rejects NEW work but
            # the original bridge/service must still queue existing results.
            self._cancel_owned()
        return state

    async def _observe(self) -> None:
        try:
            while True:
                await asyncio.sleep(0.1)
                self._refresh()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # Runtime faults are visible, but must never kill the original worker.
            self._failure = type(exc).__name__
            self._cancel_owned()

    def status(self) -> dict:
        state = self._refresh()
        reason = self._reason(state)
        return {
            "installed": True, "mode": "week1-manual-mock", "automatic": False,
            "model": False, "run_id": state["run_id"], "eligible": reason is None,
            "reason": reason, "allowed_actions": ["apply", "accept", "join", "vote"],
            "recent_results": deepcopy(list(self._recent)),
            "status": state["status"], "reference_groups": state.get("reference_groups"),
            "budgets": {"concurrency": self.bridge.concurrency, "per_run": self.bridge.per_run,
                        "timeout_seconds": self.bridge.timeout, "request_cache": self.CACHE_LIMIT,
                        "recent_results": self.RECENT_LIMIT},
            **({"runtime_error": self._failure} if self._failure else {}),
        }

    def _collector_done(self, task: asyncio.Task) -> None:
        self._collectors.discard(task)
        # A disconnected HTTP caller must not leave an unobserved exception.
        if not task.cancelled():
            task.exception()

    async def _collect(self, body: StepRequest, task: asyncio.Task, generation: int) -> dict:
        try:
            try:
                result = await task
            except asyncio.CancelledError:
                raise _error("step_cancelled", "Run replaced/finished or the integration closed/failed") from None
            except Exception as exc:
                raise _error("bridge_execution_failed", type(exc).__name__, 502) from exc
            state = self._refresh()
            if generation != self._generation or body.run_id != state["run_id"]:
                raise _error("stale_run", "The step completed for a previous run")
            if not isinstance(result, dict):
                raise _error("invalid_bridge_result", "PolicyBridge did not return a result dictionary", 502)
            response = {"type": "mock_step_result", "run_id": body.run_id,
                        "agent_id": body.agent_id, "request_id": body.request_id, "result": result}
            self._recent.append(deepcopy(response))
            return response
        except HTTPException as exc:
            # Keep errors observable through status even after a client disconnect.
            if generation == self._generation:
                self._recent.append({"type": "mock_step_error", "run_id": body.run_id,
                                     "agent_id": body.agent_id, "request_id": body.request_id,
                                     "http_status": exc.status_code, "error": deepcopy(exc.detail)})
            raise
        finally:
            self._owned.discard(task)

    async def step(self, body: StepRequest) -> dict:
        # No await until cache registration: concurrent identical HTTP requests
        # share exactly one schedule() call, bridge budget debit and collector.
        state = self._refresh()
        if body.run_id != state["run_id"]:
            raise _error("stale_run", "The requested run is no longer active")
        canonical = body.model_dump(mode="json")
        entry = self._cache.get(body.request_id)
        if entry is not None:
            if entry.body != canonical:
                raise _error("request_id_reused", "request_id was already used with a different body")
            assert entry.result_task is not None
            return deepcopy(await asyncio.shield(entry.result_task))
        # Deduplication precedes NEW-work admission, so pause/finish retries
        # retain the original result. The bounded per-run retention window is
        # CACHE_LIMIT requests; only completed entries can be evicted. Default
        # bridge per_run=100 is below this module's default 256-entry window.
        reason = self._reason(state)
        if reason is not None:
            raise _error(reason, "Manual steps require a running full negotiated run without reference groups")
        if len(self._cache) >= self.CACHE_LIMIT:
            oldest = next((key for key, value in self._cache.items()
                           if value.result_task is not None and value.result_task.done()), None)
            if oldest is None:
                raise _error("request_cache_full", "All bounded request cache entries are still pending")
            self._cache.pop(oldest)
        adapter = EngineAdapter(MockPolicy((MockStep(run_id=body.run_id, agent_id=body.agent_id,
                                                    payload=body.payload),)))
        ttl = min(body.ttl_ticks, state["end_tick"] - state["tick_id"])
        try:
            # schedule obtains only service.observation(run_id, agent_id) and
            # sends the adapter result back through its existing authority seam.
            task = self.bridge.schedule(body.agent_id, adapter.governance_adapter, ttl_ticks=ttl)
        except ValueError as exc:
            raise _error("bridge_gate", str(exc)) from exc
        except HTTPException:
            raise
        except Exception as exc:
            # Backend ControlError remains handled by its existing API handler.
            if hasattr(exc, "status") and hasattr(exc, "code"):
                raise
            raise _error("bridge_schedule_failed", type(exc).__name__, 502) from exc
        if task is None:
            raise _error("bridge_gate", "PolicyBridge concurrency, per-agent or per-run budget denied the step")
        entry = _Entry(canonical, task)
        self._owned.add(task)
        entry.result_task = asyncio.create_task(self._collect(body, task, self._generation),
                                                name=f"manual-mock-result-{body.request_id}")
        self._cache[body.request_id] = entry
        self._collectors.add(entry.result_task)
        entry.result_task.add_done_callback(self._collector_done)
        return deepcopy(await asyncio.shield(entry.result_task))

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._observer is not None:
            self._observer.cancel()
            with suppress(asyncio.CancelledError):
                await self._observer
        self._cancel_owned()
        if self._collectors:
            await asyncio.gather(*tuple(self._collectors), return_exceptions=True)


def install(app: Any, *, profiles: Mapping[str, LLMProfile] | None = None, facade_factory=None,
            automatic: AutomaticModelConfig | None = None, config_path: str | None = None,
            deliberation: str = "pause") -> None:
    """Synchronously install once; enter AFTER the original lifespan's startup.

    Composition errors intentionally propagate. Shutdown only cancels/collects
    our work, then the original context closes its own bridge and worker.
    """
    if profiles is not None or facade_factory is not None or automatic is not None:
        if getattr(app.state, "agent_model_runtime", None) is not None:
            raise RuntimeError("model configuration must be assembled before startup")
        selected = automatic or getattr(app.state, "agent_model_automatic", AutomaticModelConfig())
        available = dict(profiles) if profiles is not None else getattr(app.state, "agent_model_profiles", {})
        if selected.enabled and (selected.profile not in available or not getattr(available[selected.profile], "enabled", False)):
            raise ValueError("automatic_model_requires_enabled_profile")
        if profiles is not None:
            app.state.agent_model_profiles = dict(profiles)
        if automatic is not None:
            app.state.agent_model_automatic = automatic
        if facade_factory is not None:
            app.state.agent_model_facade_factory = facade_factory
    if config_path is not None:
        app.state.agent_model_config_path = config_path
    if deliberation not in ("pause", "off"):
        raise ValueError("deliberation must be 'pause' or 'off'")
    app.state.agent_model_deliberation = deliberation
    if getattr(app.state, "agent_integration_installed", False):
        return
    original = app.router.lifespan_context
    router = APIRouter(prefix="/api/agent-integration", tags=["agent-integration"])

    @router.get("/status")
    async def status(request: Request):
        return request.app.state.agent_integration_runtime.status()

    @router.post("/steps")
    async def steps(body: StepRequest, request: Request):
        return await request.app.state.agent_integration_runtime.step(body)

    @router.get("/model-status")
    async def model_status(request: Request):
        return request.app.state.agent_model_runtime.status()

    @router.post("/model-steps")
    async def model_steps(body: ModelStepRequest, request: Request):
        return await request.app.state.agent_model_runtime.step(body)

    @router.get("/model-records")
    async def model_records(request: Request, run_id: str | None = None, request_id: str | None = None):
        return request.app.state.agent_model_runtime.export(run_id, request_id)

    @router.get("/model-per-agent")
    async def model_per_agent(request: Request, run_id: str | None = None):
        """Read-only per-agent effect table; never echoes credentials or prompts."""
        state = request.app.state.service.snapshot
        target = run_id or state["run_id"]
        if target != state["run_id"]:
            raise _error("run_not_found", "The requested run is not active", 404)
        runtime = request.app.state.agent_model_runtime
        per_agent = getattr(runtime, "per_agent_status", None)
        if not callable(per_agent):
            # Older installed runtimes simply do not own this projection yet.
            raise _error("per_agent_status_unavailable",
                         "The installed model runtime does not expose per-agent status", 503)
        try:
            accepts_run_id = "run_id" in inspect.signature(per_agent).parameters
        except (TypeError, ValueError):
            accepts_run_id = False
        report = per_agent(target) if accepts_run_id else per_agent()
        if not isinstance(report, dict):
            raise _error("per_agent_status_unavailable",
                         "Per-agent status must be a JSON object", 503)
        return _scrub_secrets(report)

    @router.get("/model-settings")
    async def model_settings(request: Request):
        return request.app.state.agent_model_runtime.settings_status()

    @router.post("/model-settings")
    async def update_model_settings(body: ModelSettingsBody, request: Request):
        updates = body.model_dump(exclude_none=True)
        # Forward response_format only when explicitly chosen: an older
        # apply_settings whitelist stays the final authority (it ignores keys it
        # does not own), so a partial save never resets the persisted format.
        if body.response_format is not None:
            updates["response_format"] = body.response_format
        return request.app.state.agent_model_runtime.apply_settings(
            updates,
            config_path=getattr(request.app.state, "agent_model_config_path", None))

    @asynccontextmanager
    async def lifespan(application):
        async with original(application) as state:
            runtime = ManualRuntime(application.state.service, application.state.policy_bridge)
            application.state.agent_integration_runtime = runtime
            trusted_profiles = getattr(application.state, "agent_model_profiles", None)
            trusted_factory = getattr(application.state, "agent_model_facade_factory", None)
            model_runtime = ModelRuntime(application.state.service, application.state.policy_bridge,
                                         profiles=trusted_profiles, facade_factory=trusted_factory,
                                         automatic=getattr(application.state, "agent_model_automatic", None))
            application.state.agent_model_runtime = model_runtime
            runtime.start()
            model_runtime.start()
            if getattr(application.state, "agent_model_deliberation", "pause") != "off":
                # The authoritative clock waits while a resident is thinking, so a
                # decision lands on the world it was made about. The freeze never
                # banks simulated time, and a broken hint cannot stall the clock.
                service = getattr(application.state, "service", None)
                register = getattr(service, "set_pace_source", None)
                if register is not None:
                    register(model_runtime.deliberating)
            try:
                yield state
            finally:
                await model_runtime.close()
                await runtime.close()

    app.include_router(router)
    app.router.lifespan_context = lifespan
    app.state.agent_integration_installed = True
