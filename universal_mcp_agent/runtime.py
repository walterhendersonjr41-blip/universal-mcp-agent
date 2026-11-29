"""Wire the working parts together so the API, dashboard, and MCP server share one agent."""

from __future__ import annotations

from dataclasses import dataclass

from .action_log import ActionLog
from .agent import Agent, ToolRouter
from .approvals import ApprovalGate
from .auth import AuthStore
from .builtin import BuiltinTools
from .config import (
    ACTION_LOG_PATH,
    APPROVALS_PATH,
    DEFAULT_MODEL,
    OUTBOX_DIR,
    POLICY_PATH,
    WORKSPACE_DIR,
    ensure_dirs,
)
from .events import EventBus
from .mcp_host import McpHost
from .mcp_server import build_mcp_server
from .outbox import Outbox


@dataclass
class Runtime:
    agent: Agent
    outbox: Outbox
    auth: AuthStore
    events: EventBus
    action_log: ActionLog
    mcp_host: McpHost | None
    mcp_server: object

    async def close(self) -> None:
        if self.mcp_host is not None:
            await self.mcp_host.close()


async def build_runtime(
    *,
    start_mcp: bool = True,
    mcp_host: McpHost | None = None,
    completer=None,
    second_completer=None,
    model: str | None = None,
    outbox: Outbox | None = None,
    auth: AuthStore | None = None,
    gate: ApprovalGate | None = None,
    action_log: ActionLog | None = None,
) -> Runtime:
    ensure_dirs()
    outbox = outbox or Outbox(OUTBOX_DIR)
    events = EventBus()
    action_log = action_log or ActionLog(ACTION_LOG_PATH)
    auth = auth or AuthStore()
    gate = gate or ApprovalGate(POLICY_PATH, APPROVALS_PATH)
    chosen_model = model or DEFAULT_MODEL
    builtin = BuiltinTools(
        outbox,
        workspace=WORKSPACE_DIR,
        primary_model=chosen_model,
        completer=second_completer or completer,
    )
    host = mcp_host
    if host is None and start_mcp:
        host = McpHost()
        await host.start()
    router = ToolRouter(builtin, host)
    agent = Agent(
        router=router,
        gate=gate,
        action_log=action_log,
        events=events,
        completer=completer,
        model=chosen_model,
    )
    mcp_server = build_mcp_server(agent, outbox)
    return Runtime(
        agent=agent,
        outbox=outbox,
        auth=auth,
        events=events,
        action_log=action_log,
        mcp_host=host,
        mcp_server=mcp_server,
    )
