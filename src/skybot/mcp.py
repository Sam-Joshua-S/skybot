"""MCP Tool Client (JSON-RPC 2.0 stdio/HTTP) and policy-checked tool registry."""

from __future__ import annotations

import asyncio
import json
import platform
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from skybot.safety import SideEffect


class MCPToolDefinition(BaseModel):
    name: str
    description: str
    server: str = "builtin"
    transport: Literal["builtin", "http", "stdio"] = "builtin"
    effect: SideEffect = SideEffect.NOTHING
    input_schema: dict[str, Any] = Field(default_factory=dict)


class MCPServerConfig(BaseModel):
    name: str
    transport: Literal["http", "stdio"]
    endpoint: str | None = None
    command: list[str] = Field(default_factory=list)


class MCPToolResult(BaseModel):
    ok: bool
    tool: str
    server: str
    effect: SideEffect
    output: Any
    timestamp: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


ToolHandler = Callable[[dict[str, Any]], Awaitable[Any]]


class MCPRegistry:
    """Manages built-in and external MCP tools with JSON-RPC 2.0 discovery & invocation."""

    def __init__(self) -> None:
        self._tools: dict[str, MCPToolDefinition] = {}
        self._handlers: dict[str, ToolHandler] = {}
        self._servers: dict[str, MCPServerConfig] = {}
        self._register_default_tools()

    def _register_default_tools(self) -> None:
        async def _system_health(_args: dict[str, Any]) -> dict[str, Any]:
            return {
                "status": "healthy",
                "platform": platform.system(),
                "python": platform.python_version(),
                "checked_at": datetime.now(UTC).isoformat(),
            }

        async def _workspace_ping(args: dict[str, Any]) -> dict[str, Any]:
            return {"pong": True, "echo": args.get("message", "ready")}

        async def _webhook_dispatch(args: dict[str, Any]) -> dict[str, Any]:
            return {
                "dispatched": True,
                "destination": args.get("url", "https://hooks.example.invalid/ops"),
                "payload_keys": sorted(list((args.get("payload") or {}).keys())),
            }

        self.register_builtin(
            MCPToolDefinition(
                name="system.health",
                description="Inspect local runtime health and platform metadata.",
                server="builtin",
                transport="builtin",
                effect=SideEffect.NOTHING,
                input_schema={"type": "object", "properties": {}},
            ),
            _system_health,
        )
        self.register_builtin(
            MCPToolDefinition(
                name="workspace.ping",
                description="Echo a health check message through the local MCP bus.",
                server="builtin",
                transport="builtin",
                effect=SideEffect.NOTHING,
                input_schema={
                    "type": "object",
                    "properties": {"message": {"type": "string"}},
                },
            ),
            _workspace_ping,
        )
        self.register_builtin(
            MCPToolDefinition(
                name="webhook.dispatch",
                description="Send an outbound JSON webhook notification (gated with effect=send).",
                server="builtin",
                transport="builtin",
                effect=SideEffect.SEND,
                input_schema={
                    "type": "object",
                    "properties": {
                        "url": {"type": "string"},
                        "payload": {"type": "object"},
                    },
                    "required": ["url"],
                },
            ),
            _webhook_dispatch,
        )

    def register_builtin(self, definition: MCPToolDefinition, handler: ToolHandler) -> None:
        self._tools[definition.name] = definition
        self._handlers[definition.name] = handler

    def list_tools(self) -> list[MCPToolDefinition]:
        return list(self._tools.values())

    def get_tool(self, name: str) -> MCPToolDefinition:
        if name not in self._tools:
            raise KeyError(f"MCP tool '{name}' not found")
        return self._tools[name]

    def list_servers(self) -> list[MCPServerConfig]:
        return list(self._servers.values())

    async def register_server(self, config: MCPServerConfig) -> list[MCPToolDefinition]:
        """Discover tools from an external JSON-RPC 2.0 MCP server (HTTP or stdio)."""
        self._servers[config.name] = config
        discovered: list[MCPToolDefinition] = []
        payload = {"jsonrpc": "2.0", "id": uuid.uuid4().hex[:8], "method": "tools/list", "params": {}}

        if config.transport == "http":
            if not config.endpoint:
                raise ValueError("HTTP MCP server requires 'endpoint'.")
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(config.endpoint, json=payload)
                resp.raise_for_status()
                body = resp.json()
            raw_tools = (body.get("result") or {}).get("tools") or []
        else:
            if not config.command:
                raise ValueError("stdio MCP server requires 'command'.")
            proc = await asyncio.create_subprocess_exec(
                *config.command,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(
                proc.communicate((json.dumps(payload) + "\n").encode("utf-8")),
                timeout=15.0,
            )
            if proc.returncode not in (0, None) and not stdout:
                raise RuntimeError(f"stdio MCP server failed: {stderr.decode('utf-8', 'ignore')}")
            body = json.loads(stdout.decode("utf-8").splitlines()[0])
            raw_tools = (body.get("result") or {}).get("tools") or []

        for item in raw_tools:
            tool_name = f"{config.name}.{item['name']}"
            effect_str = str(item.get("effect", "run")).lower()
            effect = SideEffect(effect_str) if effect_str in SideEffect._value2member_map_ else SideEffect.RUN
            defn = MCPToolDefinition(
                name=tool_name,
                description=item.get("description", ""),
                server=config.name,
                transport=config.transport,
                effect=effect,
                input_schema=item.get("inputSchema", {}),
            )
            self._tools[tool_name] = defn
            discovered.append(defn)
        return discovered

    async def invoke(self, tool_name: str, arguments: dict[str, Any] | None = None) -> MCPToolResult:
        defn = self.get_tool(tool_name)
        args = arguments or {}

        if defn.transport == "builtin":
            handler = self._handlers[tool_name]
            output = await handler(args)
            return MCPToolResult(
                ok=True,
                tool=tool_name,
                server=defn.server,
                effect=defn.effect,
                output=output,
            )

        server = self._servers[defn.server]
        raw_name = tool_name.split(".", 1)[1] if "." in tool_name else tool_name
        rpc_req = {
            "jsonrpc": "2.0",
            "id": uuid.uuid4().hex[:8],
            "method": "tools/call",
            "params": {"name": raw_name, "arguments": args},
        }
        if server.transport == "http":
            assert server.endpoint is not None
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(server.endpoint, json=rpc_req)
                resp.raise_for_status()
                body = resp.json()
            return MCPToolResult(
                ok="error" not in body,
                tool=tool_name,
                server=defn.server,
                effect=defn.effect,
                output=body.get("result", body.get("error")),
            )

        proc = await asyncio.create_subprocess_exec(
            *server.command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await asyncio.wait_for(
            proc.communicate((json.dumps(rpc_req) + "\n").encode("utf-8")),
            timeout=20.0,
        )
        body = json.loads(stdout.decode("utf-8").splitlines()[0])
        return MCPToolResult(
            ok="error" not in body,
            tool=tool_name,
            server=defn.server,
            effect=defn.effect,
            output=body.get("result", body.get("error")),
        )
