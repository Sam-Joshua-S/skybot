"""SkyBotEngine: unified orchestrator for Opensky desktop control + GrokBot autonomous brain."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field

from skybot.audit import AuditLog
from skybot.config import SkyBotConfig
from skybot.desktop import (
    DesktopAction,
    DesktopActionResult,
    DesktopDriver,
    SystemDesktopDriver,
    VirtualDesktopDriver,
    validate_action_bounds,
)
from skybot.mcp import MCPRegistry, MCPToolResult
from skybot.memory import MemoryStore
from skybot.models import DataExposureNotice, DualModelRouter
from skybot.routines import RoutineRun, RoutineStore
from skybot.safety import ApprovalQueue, ApprovalRequest, EmergencyStop, PolicyEngine, SideEffect
from skybot.workers import BackgroundTaskItem, BackgroundWorkerPool


class ActionExecutionEnvelope(BaseModel):
    status: str  # "executed" | "paused_for_approval" | "denied"
    result: DesktopActionResult | None = None
    approval: ApprovalRequest | None = None


class MCPExecutionEnvelope(BaseModel):
    status: str  # "executed" | "paused_for_approval" | "denied"
    result: MCPToolResult | None = None
    approval: ApprovalRequest | None = None


class ChatTurnResponse(BaseModel):
    reply: str
    exposure: DataExposureNotice
    executed_actions: list[DesktopActionResult] = Field(default_factory=list)
    pending_approvals: list[ApprovalRequest] = Field(default_factory=list)
    tool_results: list[MCPToolResult] = Field(default_factory=list)


class SkyBotEngine:
    """Core runtime combining foreground desktop grounding and background autonomous capabilities."""

    def __init__(self, config: SkyBotConfig | None = None) -> None:
        self.config = config or SkyBotConfig()
        self.audit = AuditLog(self.config.db_path)
        self.approvals = ApprovalQueue(self.config.db_path)
        self.memory = MemoryStore(self.config.db_path)
        self.routines = RoutineStore(self.config.db_path)
        self.policy = PolicyEngine(require_approval_for_run=self.config.require_approval_for_run)
        self.emergency_stop = EmergencyStop()
        self.workers = BackgroundWorkerPool(self.emergency_stop)
        self.mcp = MCPRegistry()

        self.desktop: DesktopDriver = (
            VirtualDesktopDriver(
                width=self.config.desktop_width,
                height=self.config.desktop_height,
            )
            if self.config.desktop_driver == "virtual"
            else SystemDesktopDriver(
                width=self.config.desktop_width,
                height=self.config.desktop_height,
            )
        )

        self.router = DualModelRouter(
            vision_provider=self.config.vision_provider,
            vision_model=self.config.vision_model,
            vision_base_url=self.config.vision_base_url,
            reasoning_provider=self.config.reasoning_provider,
            reasoning_model=self.config.reasoning_model,
            reasoning_base_url=self.config.reasoning_base_url,
            privacy_lock=self.config.privacy_lock,
            allow_cloud_open_weights=self.config.allow_cloud_open_weights,
            mock_mode=self.config.mock_mode,
            api_key=self.config.api_key,
        )

        self._ws_queues: set[asyncio.Queue[dict[str, Any]]] = set()
        self.chat_history: list[dict[str, Any]] = []
        self._seed_defaults_if_empty()

    def _seed_defaults_if_empty(self) -> None:
        if not self.memory.list(limit=1):
            self.memory.add(
                category="preference",
                content="Always keep Privacy Lock ON unless explicitly opting into open-weights cloud routing.",
                tags=["privacy", "policy"],
            )
            self.memory.add(
                category="workstream",
                content="Q4 Open-Weight Inference Rollout: qwen3-vl:8b (vision) + qwen3:32b (reasoning) on Ollama.",
                tags=["models", "ollama"],
            )
        if not self.routines.list():
            self.routines.create(
                name="Local Model & Health Heartbeat",
                schedule="@every 30m",
                prompt="Run system health MCP check and summarize runtime status.",
                enabled=True,
            )

    def subscribe_events(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
        self._ws_queues.add(q)
        return q

    def unsubscribe_events(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._ws_queues.discard(q)

    def _broadcast(self, event_type: str, data: dict[str, Any]) -> None:
        event = {
            "type": event_type,
            "timestamp": datetime.now(UTC).isoformat(),
            "data": data,
        }
        for q in list(self._ws_queues):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass

    def execute_desktop_action(
        self,
        action: DesktopAction,
        *,
        actor: str = "agent",
        bypass_approval: bool = False,
    ) -> ActionExecutionEnvelope:
        self.emergency_stop.assert_not_stopped()
        validate_action_bounds(action, width=self.desktop.width, height=self.desktop.height)

        decision = self.policy.evaluate(
            effect=action.effect,
            action_name=f"desktop.{action.action.value}",
            target=action.target,
            payload=action.model_dump(exclude_none=True),
        )

        if decision.requires_approval and not bypass_approval:
            req = self.approvals.create(
                action_type="desktop",
                action_name=action.action.value,
                effect=action.effect,
                target=action.target or f"({action.x}, {action.y})",
                payload=action.model_dump(exclude_none=True),
                reason=decision.reason,
            )
            self.audit.record(
                event_type="approval_requested",
                actor=actor,
                action=f"desktop.{action.action.value}",
                effect=action.effect.value,
                target=req.target,
                payload={"approval_id": req.id, "action": action.model_dump(exclude_none=True)},
                outcome="paused_for_approval",
            )
            self._broadcast("approval_requested", req.model_dump())
            return ActionExecutionEnvelope(status="paused_for_approval", approval=req)

        result = self.desktop.execute(action)
        self.audit.record(
            event_type="desktop_action",
            actor=actor,
            action=f"desktop.{action.action.value}",
            effect=action.effect.value,
            target=action.target,
            payload=action.model_dump(exclude_none=True),
            outcome="ok",
        )
        self._broadcast("desktop_action", result.model_dump())
        return ActionExecutionEnvelope(status="executed", result=result)

    async def invoke_mcp_tool(
        self,
        *,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        actor: str = "agent",
        bypass_approval: bool = False,
    ) -> MCPExecutionEnvelope:
        self.emergency_stop.assert_not_stopped()
        defn = self.mcp.get_tool(tool_name)
        args = arguments or {}
        decision = self.policy.evaluate(
            effect=defn.effect,
            action_name=f"mcp.{tool_name}",
            target=tool_name,
            payload=args,
        )

        if decision.requires_approval and not bypass_approval:
            req = self.approvals.create(
                action_type="mcp",
                action_name=tool_name,
                effect=defn.effect,
                target=tool_name,
                payload={"tool_name": tool_name, "arguments": args},
                reason=decision.reason,
            )
            self.audit.record(
                event_type="approval_requested",
                actor=actor,
                action=f"mcp.{tool_name}",
                effect=defn.effect.value,
                target=tool_name,
                payload={"approval_id": req.id, "arguments": args},
                outcome="paused_for_approval",
            )
            self._broadcast("approval_requested", req.model_dump())
            return MCPExecutionEnvelope(status="paused_for_approval", approval=req)

        res = await self.mcp.invoke(tool_name, args)
        self.audit.record(
            event_type="mcp_call",
            actor=actor,
            action=f"mcp.{tool_name}",
            effect=defn.effect.value,
            target=tool_name,
            payload={"arguments": args, "ok": res.ok},
            outcome="ok" if res.ok else "error",
        )
        self._broadcast("mcp_call", res.model_dump())
        return MCPExecutionEnvelope(status="executed", result=res)

    async def resolve_approval(
        self,
        approval_id: str,
        *,
        approved: bool,
        note: str | None = None,
    ) -> dict[str, Any]:
        req = self.approvals.decide(approval_id, approved=approved, note=note)
        self.audit.record(
            event_type="approval_decision",
            actor="human",
            action=f"{req.action_type}.{req.action_name}",
            effect=req.effect.value,
            target=req.target,
            payload={"approval_id": req.id, "approved": approved, "note": note},
            outcome="approved" if approved else "denied",
        )
        self._broadcast("approval_decision", req.model_dump())

        execution: dict[str, Any] | None = None
        if approved:
            self.emergency_stop.assert_not_stopped()
            if req.action_type == "desktop":
                action = DesktopAction(**req.payload)
                env = self.execute_desktop_action(
                    action, actor="human_approved", bypass_approval=True
                )
                execution = env.model_dump()
            elif req.action_type == "mcp":
                env_mcp = await self.invoke_mcp_tool(
                    tool_name=req.payload["tool_name"],
                    arguments=req.payload.get("arguments", {}),
                    actor="human_approved",
                    bypass_approval=True,
                )
                execution = env_mcp.model_dump()

        return {"approval": req.model_dump(), "execution": execution}

    def trigger_emergency_stop(self, reason: str = "Emergency STOP activated by user") -> dict[str, Any]:
        state = self.emergency_stop.trigger(reason)
        cancelled_tasks = self.workers.cancel_all(reason=reason)
        cancelled_approvals = self.approvals.cancel_all_pending(note=reason)
        self.audit.record(
            event_type="emergency_stop",
            actor="human",
            action="system.emergency_stop",
            effect=SideEffect.NOTHING.value,
            target="engine",
            payload={
                "reason": reason,
                "cancelled_tasks": cancelled_tasks,
                "cancelled_approvals": cancelled_approvals,
            },
            outcome="stopped",
        )
        self._broadcast("emergency_stop", state.model_dump())
        return {
            "state": state.model_dump(),
            "cancelled_tasks": cancelled_tasks,
            "cancelled_approvals": cancelled_approvals,
        }

    def reset_emergency_stop(self) -> dict[str, Any]:
        state = self.emergency_stop.reset()
        self.audit.record(
            event_type="emergency_stop_reset",
            actor="human",
            action="system.emergency_stop_reset",
            effect=SideEffect.NOTHING.value,
            target="engine",
            payload={},
            outcome="ok",
        )
        self._broadcast("emergency_stop", state.model_dump())
        return state.model_dump()

    async def chat(self, message: str, *, use_vision: bool = True) -> ChatTurnResponse:
        self.emergency_stop.assert_not_stopped()
        self.chat_history.append(
            {"role": "user", "content": message, "timestamp": datetime.now(UTC).isoformat()}
        )

        image_b64 = self.desktop.capture_base64() if use_vision else None
        role = "vision" if use_vision else "reasoning"

        model_resp = await self.router.route(
            role=role,
            prompt=message,
            image_base64=image_b64,
            system_prompt=(
                "You are SkyBot, an open-source vision-grounded desktop and autonomous agent. "
                "Every desktop step must declare its side-effect from {nothing, move, run, send, agree, delete, pay}."
            ),
        )

        self.audit.record(
            event_type="model_call",
            actor="agent",
            action=f"model.{role}",
            effect=SideEffect.NOTHING.value,
            target=f"{model_resp.exposure.provider}:{model_resp.exposure.model}",
            payload={
                "host": model_resp.exposure.host,
                "is_local": model_resp.exposure.is_local,
                "data_sent": model_resp.exposure.data_sent,
                "privacy_lock": model_resp.exposure.privacy_lock,
            },
            outcome="ok",
        )

        executed_actions: list[DesktopActionResult] = []
        pending_approvals: list[ApprovalRequest] = []
        tool_results: list[MCPToolResult] = []

        for raw_act in model_resp.proposed_actions:
            self.emergency_stop.assert_not_stopped()
            act = DesktopAction(**raw_act)
            env = self.execute_desktop_action(act, actor="agent")
            if env.status == "executed" and env.result:
                executed_actions.append(env.result)
            elif env.status == "paused_for_approval" and env.approval:
                pending_approvals.append(env.approval)

        for call in model_resp.tool_calls:
            self.emergency_stop.assert_not_stopped()
            env_mcp = await self.invoke_mcp_tool(
                tool_name=call["tool"],
                arguments=call.get("arguments", {}),
                actor="agent",
            )
            if env_mcp.status == "executed" and env_mcp.result:
                tool_results.append(env_mcp.result)
            elif env_mcp.status == "paused_for_approval" and env_mcp.approval:
                pending_approvals.append(env_mcp.approval)

        turn = ChatTurnResponse(
            reply=model_resp.content,
            exposure=model_resp.exposure,
            executed_actions=executed_actions,
            pending_approvals=pending_approvals,
            tool_results=tool_results,
        )
        self.chat_history.append(
            {
                "role": "assistant",
                "content": turn.reply,
                "exposure": turn.exposure.model_dump(),
                "executed_actions": [a.model_dump() for a in executed_actions],
                "pending_approvals": [p.model_dump() for p in pending_approvals],
                "tool_results": [t.model_dump() for t in tool_results],
                "timestamp": datetime.now(UTC).isoformat(),
            }
        )
        self._broadcast("chat_turn", turn.model_dump())
        return turn

    async def run_routine_now(self, routine_id: str) -> RoutineRun:
        routine = self.routines.get(routine_id)
        if not routine:
            raise KeyError(f"Routine '{routine_id}' not found")
        started_at = datetime.now(UTC).isoformat()
        if self.emergency_stop.is_stopped:
            return self.routines.record_run(
                routine_id,
                started_at=started_at,
                status="stopped",
                summary="Skipped because Emergency STOP is active.",
            )
        try:
            turn = await self.chat(routine.prompt, use_vision=False)
            status = "paused_for_approval" if turn.pending_approvals else "ok"
            summary = turn.reply[:240]
            run = self.routines.record_run(
                routine_id, started_at=started_at, status=status, summary=summary
            )
            self.audit.record(
                event_type="routine_run",
                actor="scheduler",
                action=f"routine.{routine.name}",
                effect=SideEffect.RUN.value,
                target=routine.id,
                payload={"run_id": run.id, "status": status},
                outcome=status,
            )
            return run
        except Exception as exc:
            return self.routines.record_run(
                routine_id, started_at=started_at, status="error", summary=str(exc)
            )

    def submit_background_task(self, *, title: str, prompt: str) -> BackgroundTaskItem:
        async def _work() -> dict[str, Any]:
            turn = await self.chat(prompt, use_vision=False)
            return turn.model_dump()

        item = self.workers.submit(title=title, coro_factory=_work)
        self.audit.record(
            event_type="background_task",
            actor="agent",
            action="worker.submit",
            effect=SideEffect.RUN.value,
            target=item.id,
            payload={"title": title},
            outcome="queued",
        )
        return item
