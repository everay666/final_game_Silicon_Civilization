"""Local integration API for the single active demo world."""

import asyncio
import json
from contextlib import asynccontextmanager, suppress
from importlib.util import find_spec
from pathlib import Path
from time import monotonic_ns
from typing import Annotated, Any, Literal
from uuid import uuid4

from fastapi import FastAPI, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .engine.full_runner import RunConfig
from .policy_bridge import PolicyBridge
from .service import Command, ControlError, SimulationService


class CommandFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    command_id: Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")]
    expected_version: Annotated[int, Field(strict=True, ge=0)]


class ControlFields(CommandFields):
    action: Literal["start", "pause", "resume", "set_speed", "finish"]
    speed: Annotated[float | None, Field(strict=True)] = None

    @model_validator(mode="after")
    def check_speed(self):
        if self.action == "set_speed":
            if self.speed not in (0.5, 1.0, 2.0, 4.0, 8.0):
                raise ValueError("set_speed requires speed 0.5, 1, 2, 4, or 8")
        elif "speed" in self.model_fields_set:
            raise ValueError("speed is only allowed for set_speed")
        return self


class ScenarioFields(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    scenario: Literal["full", "demo"] = "full"
    seed: Annotated[int, Field(ge=0, le=2**32 - 1)] = 0
    quota_mode: Literal["none", "fixed", "threshold", "negotiated"] = "fixed"
    drought: bool = True
    predator: bool = False
    personalities: Annotated[list[Literal["selfish", "generous", "fair", "punisher"]], Field(min_length=2, max_length=36)] | None = None
    reference_groups: bool = True


class DecisionFields(CommandFields):
    agent_id: Annotated[str, Field(min_length=1, max_length=32)]
    channel: Literal["physical", "governance", "message"]
    expires_tick: Annotated[int, Field(strict=True, gt=0, le=12000)]
    payload: Annotated[dict[str, Any], Field(min_length=1, max_length=10)]


class DroughtFields(CommandFields):
    duration_ticks: Annotated[int, Field(strict=True, ge=20, le=2400)] = 2400


Cursor = Annotated[int, Query(ge=0)]
PageSize = Annotated[int, Query(ge=1, le=600)]


def create_app(now_ns=monotonic_ns, starting_config=None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        service = SimulationService(now_ns, starting_config)
        app.state.service = service
        bridge = app.state.policy_bridge = PolicyBridge(service)
        worker = asyncio.create_task(service.run())
        try:
            yield
        finally:
            await bridge.close()
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker
            service.cancel_pending()

    app = FastAPI(title="Silicon Civilization — Local Simulation", lifespan=lifespan)
    page_dir = Path(__file__).with_name("acceptance")
    app.mount("/acceptance-assets", StaticFiles(directory=page_dir), name="acceptance-assets")

    @app.get("/", include_in_schema=False)
    async def acceptance_page():
        return FileResponse(page_dir / "index.html", headers={"Cache-Control": "no-cache"})

    @app.exception_handler(ControlError)
    async def control_error(_: Request, exc: ControlError):
        return JSONResponse(status_code=exc.status, content={"code": exc.code, "message": str(exc)})

    @app.get("/api/health")
    async def health():
        return {"status": "ok"}

    @app.get("/api/runs/current")
    async def current(request: Request):
        return request.app.state.service.snapshot

    @app.get("/api/runs/{run_id}/snapshot")
    async def snapshot(run_id: str, request: Request):
        state = request.app.state.service.snapshot
        if run_id != state["run_id"]:
            raise ControlError(404, "run_not_found", "The requested run is not active")
        return state

    @app.post("/api/runs/{run_id}/control")
    async def control(run_id: str, body: ControlFields, request: Request):
        return await request.app.state.service.submit(Command(
            run_id, body.command_id, body.expected_version, body.action, body.speed))

    @app.post("/api/runs/{run_id}/reset")
    async def reset(run_id: str, body: CommandFields, request: Request):
        return await request.app.state.service.submit(Command(
            run_id, body.command_id, body.expected_version, "reset"))

    @app.get("/api/scenarios")
    async def scenarios():
        return {"scenarios": [{"id": "full", "label": "完整荒岛", "supports_drought": True},
                              {"id": "demo", "label": "双点时钟", "supports_drought": False}],
                "quota_modes": ["none", "fixed", "threshold", "negotiated"]}

    @app.post("/api/runs", status_code=201)
    async def load(body: ScenarioFields, request: Request):
        service = request.app.state.service
        state = service.snapshot
        ack = await service.submit(Command(state["run_id"], uuid4().hex, state["control_version"],
                                           "load", payload=RunConfig(**body.model_dump())))
        return ack["snapshot"]

    @app.get("/api/runs/{run_id}")
    async def summary(run_id: str, request: Request):
        service = request.app.state.service
        if run_id == service.snapshot["run_id"]:
            return service.snapshot
        return service.export(run_id)["summary"]

    @app.get("/api/runs/{run_id}/agents/{agent_id}/observation")
    async def observe(run_id: str, agent_id: str, request: Request):
        return request.app.state.service.observation(run_id, agent_id)

    @app.post("/api/runs/{run_id}/decisions")
    async def decision(run_id: str, body: DecisionFields, request: Request):
        payload = body.model_dump(exclude={"command_id", "expected_version"})
        return await request.app.state.service.submit(Command(
            run_id, body.command_id, body.expected_version, "decision", payload=payload))

    @app.post("/api/runs/{run_id}/events")
    async def inject_drought(run_id: str, body: DroughtFields, request: Request):
        return await request.app.state.service.submit(Command(
            run_id, body.command_id, body.expected_version, "drought", payload={"duration_ticks": body.duration_ticks}))

    @app.get("/api/runs/{run_id}/events")
    async def events(run_id: str, request: Request, after: Cursor = 0, limit: PageSize = 120):
        return request.app.state.service.events(run_id, after, limit)

    @app.get("/api/runs/{run_id}/replay")
    async def replay(run_id: str, request: Request, after: Cursor = 0, limit: PageSize = 120):
        return request.app.state.service.replay(run_id, after, limit)

    @app.get("/api/runs/{run_id}/export")
    async def export(run_id: str, request: Request):
        data = request.app.state.service.export(run_id)
        encoded = await asyncio.to_thread(json.dumps, data, ensure_ascii=False, allow_nan=False)
        return Response(encoded, media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="run-{run_id}.json"'})

    @app.get("/api/acceptance")
    def acceptance():
        from .verify import run_checks
        return run_checks()

    @app.websocket("/ws/runs/{run_id}")
    async def stream(websocket: WebSocket, run_id: str):
        service = websocket.app.state.service
        await websocket.accept()
        last_seq = -1
        event_run = None
        event_cursor = 0
        want_events = websocket.query_params.get("events") == "true"
        reader = asyncio.create_task(websocket.receive())
        try:
            while True:
                state = service.snapshot
                if run_id != "current" and run_id != state["run_id"]:
                    await websocket.close(code=1008, reason="Run is not active")
                    return
                if state["seq"] != last_seq:
                    await asyncio.wait_for(websocket.send_json({"type": "snapshot", "snapshot": state}), timeout=2)
                    last_seq = state["seq"]
                if want_events and state["run_id"] == service.snapshot["run_id"]:
                    if state["run_id"] != event_run:
                        event_run, event_cursor = state["run_id"], 0
                    batch = service.events(event_run, event_cursor, 120)
                    if batch["events"]:
                        event_cursor += len(batch["events"])
                        await asyncio.wait_for(websocket.send_json({"type": "events", **batch}), timeout=2)
                done, _ = await asyncio.wait({reader}, timeout=0.1)
                if done:
                    # This endpoint is read-only; control requests go through HTTP.
                    message = reader.result()
                    if message["type"] != "websocket.disconnect":
                        await websocket.close(code=1008, reason="Use HTTP for control")
                    return
        except (WebSocketDisconnect, OSError):
            return
        except TimeoutError:
            with suppress(WebSocketDisconnect, OSError, TimeoutError):
                await asyncio.wait_for(websocket.close(code=1013), timeout=1)
        finally:
            reader.cancel()
            with suppress(asyncio.CancelledError):
                await reader

    # Optional teammate integration: preserve this service and its original entrypoint.
    # Only an absent package is skipped; broken installed integrations must fail visibly.
    if find_spec("silicon_agent") is not None:
        from silicon_agent.integration.startup import configure_from_environment
        configure_from_environment(app)

    return app


app = create_app(starting_config=RunConfig())
