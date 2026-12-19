"""FastAPI REST + WebSocket server for SkyBot Command Center."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from skybot import __version__
from skybot.config import SkyBotConfig
from skybot.desktop import ALL_DESKTOP_ACTIONS, DesktopAction
from skybot.engine import SkyBotEngine
from skybot.mcp import MCPServerConfig
from skybot.memory import MemoryCategory
from skybot.models import PROVIDER_PRESETS, PrivacyLockViolationError


class ChatRequest(BaseModel):
    message: str
    use_vision: bool = True


class ApprovalDecisionRequest(BaseModel):
    approved: bool
    note: str | None = None


class StopRequest(BaseModel):
    reason: str = "Emergency STOP activated by user"


class MemoryCreateRequest(BaseModel):
    content: str
    category: MemoryCategory = "fact"
    tags: list[str] = []


class RoutineCreateRequest(BaseModel):
    name: str
    schedule: str
    prompt: str
    enabled: bool = True


class MCPInvokeRequest(BaseModel):
    tool_name: str
    arguments: dict[str, Any] = {}


class WorkerSubmitRequest(BaseModel):
    title: str
    prompt: str


class ModelConfigPatch(BaseModel):
    privacy_lock: bool | None = None
    allow_cloud_open_weights: bool | None = None
    vision_provider: str | None = None
    vision_model: str | None = None
    reasoning_provider: str | None = None
    reasoning_model: str | None = None


def create_app(config: SkyBotConfig | None = None) -> FastAPI:
    cfg = config or SkyBotConfig()
    engine = SkyBotEngine(cfg)

    app = FastAPI(
        title="SkyBot API",
        version=__version__,
        description="Open-source GrokBot + Opensky Hybrid Command Center API",
    )
    app.state.engine = engine

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "mock_mode": engine.router.mock_mode,
            "driver": engine.desktop.get_state().driver,
            "emergency_stop": engine.emergency_stop.state().model_dump(),
            "privacy_lock": engine.router.privacy_lock,
            "exposure": {k: v.model_dump() for k, v in engine.router.get_exposure_summary().items()},
            "audit_head": engine.audit.verify_chain().model_dump(),
            "pending_approvals": len(engine.approvals.list(status="pending")),
            "desktop_actions": [a.value for a in ALL_DESKTOP_ACTIONS],
        }

    # --- Desktop ---
    @app.get("/api/desktop/state")
    async def desktop_state() -> dict[str, Any]:
        return engine.desktop.get_state().model_dump()

    @app.get("/api/desktop/screenshot")
    async def desktop_screenshot() -> Response:
        png = engine.desktop.capture_png()
        return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.post("/api/desktop/action")
    async def desktop_action(action: DesktopAction) -> dict[str, Any]:
        try:
            env = engine.execute_desktop_action(action, actor="user")
            return env.model_dump()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc

    @app.post("/api/desktop/overlays/clear")
    async def desktop_clear_overlays() -> dict[str, Any]:
        engine.desktop.clear_overlays()
        return {"ok": True, "state": engine.desktop.get_state().model_dump()}

    # --- Chat ---
    @app.get("/api/chat/history")
    async def chat_history() -> list[dict[str, Any]]:
        return engine.chat_history

    @app.post("/api/chat")
    async def chat(req: ChatRequest) -> dict[str, Any]:
        try:
            turn = await engine.chat(req.message, use_vision=req.use_vision)
            return turn.model_dump()
        except PrivacyLockViolationError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc

    # --- Approvals & Emergency STOP ---
    @app.get("/api/approvals")
    async def list_approvals(status: str | None = None) -> list[dict[str, Any]]:
        return [a.model_dump() for a in engine.approvals.list(status=status)]

    @app.post("/api/approvals/{approval_id}/decide")
    async def decide_approval(approval_id: str, req: ApprovalDecisionRequest) -> dict[str, Any]:
        try:
            return await engine.resolve_approval(
                approval_id, approved=req.approved, note=req.note
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc

    @app.post("/api/emergency-stop")
    async def trigger_stop(req: StopRequest | None = None) -> dict[str, Any]:
        reason = req.reason if req else "Emergency STOP activated by user"
        return engine.trigger_emergency_stop(reason)

    @app.post("/api/emergency-stop/reset")
    async def reset_stop() -> dict[str, Any]:
        return engine.reset_emergency_stop()

    # --- Models & Privacy Lock ---
    @app.get("/api/models")
    async def models_info() -> dict[str, Any]:
        return {
            "privacy_lock": engine.router.privacy_lock,
            "allow_cloud_open_weights": engine.router.allow_cloud_open_weights,
            "mock_mode": engine.router.mock_mode,
            "exposure": {k: v.model_dump() for k, v in engine.router.get_exposure_summary().items()},
            "presets": [p.model_dump() for p in PROVIDER_PRESETS.values()],
        }

    @app.patch("/api/models")
    async def patch_models(patch: ModelConfigPatch) -> dict[str, Any]:
        try:
            exposure = engine.router.update_config(
                privacy_lock=patch.privacy_lock,
                allow_cloud_open_weights=patch.allow_cloud_open_weights,
                vision_provider=patch.vision_provider,
                vision_model=patch.vision_model,
                reasoning_provider=patch.reasoning_provider,
                reasoning_model=patch.reasoning_model,
            )
            return {
                "privacy_lock": engine.router.privacy_lock,
                "allow_cloud_open_weights": engine.router.allow_cloud_open_weights,
                "exposure": {k: v.model_dump() for k, v in exposure.items()},
            }
        except (PrivacyLockViolationError, ValueError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    # --- Memory ---
    @app.get("/api/memory")
    async def list_memory(q: str | None = None, category: MemoryCategory | None = None) -> list[dict[str, Any]]:
        items = engine.memory.search(q) if q else engine.memory.list(category=category)
        return [m.model_dump() for m in items]

    @app.post("/api/memory")
    async def add_memory(req: MemoryCreateRequest) -> dict[str, Any]:
        try:
            item = engine.memory.add(content=req.content, category=req.category, tags=req.tags)
            engine.audit.record(
                event_type="memory_write",
                actor="user",
                action="memory.add",
                effect="nothing",
                target=item.id,
                payload={"category": item.category},
                outcome="ok",
            )
            return item.model_dump()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/memory/{memory_id}")
    async def delete_memory(memory_id: str) -> dict[str, Any]:
        deleted = engine.memory.forget(memory_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Memory item not found")
        return {"ok": True, "deleted": memory_id}

    # --- MCP ---
    @app.get("/api/mcp/tools")
    async def list_mcp_tools() -> dict[str, Any]:
        return {
            "tools": [t.model_dump() for t in engine.mcp.list_tools()],
            "servers": [s.model_dump() for s in engine.mcp.list_servers()],
        }

    @app.post("/api/mcp/servers")
    async def register_mcp_server(cfg_in: MCPServerConfig) -> dict[str, Any]:
        try:
            tools = await engine.mcp.register_server(cfg_in)
            return {"ok": True, "discovered": [t.model_dump() for t in tools]}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/mcp/invoke")
    async def invoke_mcp(req: MCPInvokeRequest) -> dict[str, Any]:
        try:
            env = await engine.invoke_mcp_tool(
                tool_name=req.tool_name, arguments=req.arguments, actor="user"
            )
            return env.model_dump()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc

    # --- Routines ---
    @app.get("/api/routines")
    async def list_routines() -> dict[str, Any]:
        return {
            "routines": [r.model_dump() for r in engine.routines.list()],
            "runs": [run.model_dump() for run in engine.routines.list_runs(limit=25)],
        }

    @app.post("/api/routines")
    async def create_routine(req: RoutineCreateRequest) -> dict[str, Any]:
        try:
            rtn = engine.routines.create(
                name=req.name, schedule=req.schedule, prompt=req.prompt, enabled=req.enabled
            )
            return rtn.model_dump()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/routines/{routine_id}/run")
    async def run_routine(routine_id: str) -> dict[str, Any]:
        try:
            run = await engine.run_routine_now(routine_id)
            return run.model_dump()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.delete("/api/routines/{routine_id}")
    async def delete_routine(routine_id: str) -> dict[str, Any]:
        if not engine.routines.delete(routine_id):
            raise HTTPException(status_code=404, detail="Routine not found")
        return {"ok": True}

    # --- Background Workers ---
    @app.get("/api/workers")
    async def list_workers() -> list[dict[str, Any]]:
        return [w.model_dump() for w in engine.workers.list()]

    @app.post("/api/workers")
    async def submit_worker(req: WorkerSubmitRequest) -> dict[str, Any]:
        try:
            item = engine.submit_background_task(title=req.title, prompt=req.prompt)
            return item.model_dump()
        except RuntimeError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc

    # --- Audit Chain ---
    @app.get("/api/audit")
    async def list_audit(
        limit: int = Query(default=100, ge=1, le=500),
        event_type: str | None = None,
    ) -> dict[str, Any]:
        return {
            "verification": engine.audit.verify_chain().model_dump(),
            "entries": [e.model_dump() for e in engine.audit.list_entries(limit=limit, event_type=event_type)],
        }

    @app.get("/api/audit/verify")
    async def verify_audit() -> dict[str, Any]:
        return engine.audit.verify_chain().model_dump()

    # --- WebSocket live stream ---
    @app.websocket("/ws/events")
    async def ws_events(ws: WebSocket) -> None:
        await ws.accept()
        q = engine.subscribe_events()
        try:
            while True:
                try:
                    event = await asyncio.wait_for(q.get(), timeout=25.0)
                    await ws.send_json(event)
                except TimeoutError:
                    await ws.send_json({"type": "heartbeat"})
        except WebSocketDisconnect:
            pass
        finally:
            engine.unsubscribe_events(q)

    # Optionally serve built frontend bundle
    dist_dir = cfg.web_dist_dir
    if dist_dir is None:
        candidate = Path(__file__).resolve().parents[2] / "web" / "dist"
        if candidate.is_dir():
            dist_dir = candidate
    if dist_dir and dist_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="web")

    return app
