"""Load MCP servers from mcp_servers.json with the official mcp SDK and call their tools."""

from __future__ import annotations

import json
import logging
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any, Protocol

from mcp import Client, StdioServerParameters

from .config import MCP_SERVERS_PATH, ROOT

log = logging.getLogger(__name__)


class ToolCaller(Protocol):
    async def start(self) -> None: ...
    async def close(self) -> None: ...
    def openai_tools(self) -> list[dict[str, Any]]: ...
    def tool_names(self) -> set[str]: ...
    def is_browser_tool(self, name: str) -> bool: ...
    async def call(self, name: str, arguments: dict[str, Any] | None) -> str: ...


def _result_to_text(result: Any) -> str:
    parts: list[str] = []
    if getattr(result, "is_error", False):
        parts.append("ERROR:")
    content = getattr(result, "content", None) or []
    for block in content:
        text = getattr(block, "text", None)
        if text:
            parts.append(text)
        else:
            # Keep a short honest description of non-text blocks.
            kind = getattr(block, "type", block.__class__.__name__)
            parts.append(f"[{kind}]")
    structured = getattr(result, "structured_content", None)
    if structured and not parts:
        parts.append(json.dumps(structured, default=str))
    return "\n".join(parts) if parts else "(empty tool result)"


def load_server_params(path: Path | None = None, root: Path | None = None) -> dict[str, StdioServerParameters]:
    path = path or MCP_SERVERS_PATH
    root = root or ROOT
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    servers = data.get("mcpServers", data)
    params: dict[str, StdioServerParameters] = {}
    for name, spec in servers.items():
        if not isinstance(spec, dict) or "command" not in spec:
            continue
        args = list(spec.get("args") or [])
        resolved_args = []
        for arg in args:
            if isinstance(arg, str) and arg.startswith("./"):
                resolved_args.append(str((root / arg).resolve()))
            else:
                resolved_args.append(arg)
        env = spec.get("env")
        cwd = spec.get("cwd")
        if cwd:
            cwd = str((root / cwd).resolve()) if not Path(cwd).is_absolute() else cwd
        params[name] = StdioServerParameters(
            command=spec["command"],
            args=resolved_args,
            env=env,
            cwd=cwd,
        )
    return params


class McpHost:
    """Live connections to the servers listed in mcp_servers.json."""

    def __init__(self, params: dict[str, StdioServerParameters] | None = None) -> None:
        self.params = params if params is not None else load_server_params()
        self._stack: AsyncExitStack | None = None
        self._clients: dict[str, Client] = {}
        self._tools: dict[str, dict[str, Any]] = {}  # prefixed name -> meta
        self._owners: dict[str, str] = {}  # prefixed name -> server name
        self._original: dict[str, str] = {}  # prefixed name -> original tool name
        self.failed: dict[str, str] = {}

    async def start(self) -> None:
        self._stack = AsyncExitStack()
        await self._stack.__aenter__()
        for name, server in self.params.items():
            try:
                client = Client(server)
                await self._stack.enter_async_context(client)
                listing = await client.list_tools()
                tools = getattr(listing, "tools", listing) or []
                self._clients[name] = client
                for tool in tools:
                    original = tool.name
                    prefixed = f"{name}__{original}"
                    schema = tool.input_schema if hasattr(tool, "input_schema") else {}
                    if hasattr(schema, "model_dump"):
                        schema = schema.model_dump()
                    self._tools[prefixed] = {
                        "name": prefixed,
                        "description": f"[{name}] {tool.description or original}",
                        "input_schema": schema or {"type": "object", "properties": {}},
                    }
                    self._owners[prefixed] = name
                    self._original[prefixed] = original
                log.info("MCP server %s connected, %s tools", name, len(tools))
            except Exception as exc:  # noqa: BLE001 — start should stay up if one server fails
                message = f"{type(exc).__name__}: {exc}"
                self.failed[name] = message
                log.warning("MCP server %s failed to start: %s", name, message)

    async def close(self) -> None:
        if self._stack is not None:
            await self._stack.aclose()
            self._stack = None
        self._clients.clear()
        self._tools.clear()
        self._owners.clear()
        self._original.clear()

    def openai_tools(self) -> list[dict[str, Any]]:
        tools = []
        for name, meta in self._tools.items():
            tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": name,
                        "description": meta["description"],
                        "parameters": meta["input_schema"] or {"type": "object", "properties": {}},
                    },
                }
            )
        return tools

    def tool_names(self) -> set[str]:
        return set(self._tools)

    def is_browser_tool(self, name: str) -> bool:
        owner = self._owners.get(name, "")
        if owner.lower() in {"playwright", "browser"}:
            return True
        lowered = name.lower()
        return "playwright" in lowered or "browser" in lowered

    async def call(self, name: str, arguments: dict[str, Any] | None) -> str:
        if name not in self._owners:
            return f"ERROR: unknown tool {name}"
        owner = self._owners[name]
        client = self._clients[owner]
        original = self._original[name]
        result = await client.call_tool(original, arguments or {})
        return _result_to_text(result)

    async def restart(self) -> str:
        """Close and start every configured MCP server again."""
        await self.close()
        self.failed.clear()
        await self.start()
        failed = ", ".join(f"{name}: {err}" for name, err in self.failed.items())
        running = ", ".join(self._clients) or "none"
        message = f"Restarted MCP servers. Running: {running}."
        if failed:
            message += f" Failed: {failed}."
        return message
