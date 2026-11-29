"""Expose this agent as an MCP server so another AI can add it as a tool."""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

from .agent import Agent
from .outbox import Outbox


def build_mcp_server(agent: Agent, outbox: Outbox) -> MCPServer:
    server = MCPServer(
        name="universal-mcp-agent",
        instructions=(
            "This is a worker agent with a browser, a filesystem, an outbox, and an approval gate. "
            "Use run_task to give it work. Sends, posts, payments, signatures, livestreams, "
            "and paid jobs wait for the human owner to approve."
        ),
    )

    @server.tool()
    async def run_task(prompt: str) -> str:
        """Give the worker a task. It will use its tools and return a truthful result or say when it is waiting for approval."""
        job = await agent.run(prompt, source="mcp")
        return _job_text(job)

    @server.tool()
    async def get_task(job_id: str) -> str:
        """Look up a task the worker already started."""
        job = agent.jobs.get(job_id)
        if job is None:
            return f"ERROR: unknown job {job_id}"
        return _job_text(job)

    @server.tool()
    async def list_outbox() -> str:
        """List finished files in the pickup outbox."""
        items = outbox.list_items()
        if not items:
            return "The outbox is empty."
        return "\n".join(f"{item['name']} ({item['size']} bytes)" for item in items)

    @server.tool()
    async def status() -> str:
        """Show whether the worker is ready, which model it uses, and if the browser is paused."""
        failed = ""
        mcp = getattr(agent.router, "mcp", None)
        if mcp is not None and getattr(mcp, "failed", None):
            failed = " MCP servers that failed to start: " + ", ".join(
                f"{name} ({err})" for name, err in mcp.failed.items()
            )
        pause = "paused for the owner" if agent.browser_paused else "available"
        return (
            f"Model: {agent.model}. Browser: {pause}. "
            f"Pending approvals: {len(agent.gate.pending())}."
            f"{failed}"
        )

    return server


def _job_text(job: Any) -> str:
    parts = [f"job_id={job.id}", f"status={job.status}"]
    if job.approval_ids:
        parts.append("approval_ids=" + ", ".join(job.approval_ids))
    if job.final_text:
        parts.append(job.final_text)
    elif job.status == "needs_approval":
        parts.append("Waiting for the owner to approve an action. Check the dashboard.")
    return "\n".join(parts)
