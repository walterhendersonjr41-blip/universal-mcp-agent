"""LiteLLM tool-calling loop with an approval gate and a live tool log."""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Awaitable

from litellm import acompletion

from .action_log import ActionLog
from .approvals import ApprovalGate
from .config import DEFAULT_MODEL, MAX_TOOL_ROUNDS
from .events import EventBus
from .prompt import TRUTH_SYSTEM_PROMPT
from .redact import redact_value

log = logging.getLogger(__name__)

Completer = Callable[..., Awaitable[Any]]


@dataclass
class Job:
    id: str
    messages: list[dict[str, Any]]
    model: str
    source: str
    status: str = "running"  # running | needs_approval | done | error
    final_text: str = ""
    approval_ids: list[str] = field(default_factory=list)
    # Tool calls waiting on approval: tool_call_id -> call dict
    held_calls: dict[str, dict[str, Any]] = field(default_factory=dict)
    error: str = ""


class ToolRouter:
    """Combine built-in tools with MCP tools. Built-ins win on name clashes."""

    def __init__(self, builtin: Any, mcp: Any | None = None) -> None:
        self.builtin = builtin
        self.mcp = mcp

    def openai_tools(self) -> list[dict[str, Any]]:
        tools = list(self.builtin.openai_tools())
        seen = self.builtin.tool_names()
        if self.mcp is not None:
            for tool in self.mcp.openai_tools():
                name = tool["function"]["name"]
                if name not in seen:
                    tools.append(tool)
                    seen.add(name)
        return tools

    def is_browser_tool(self, name: str) -> bool:
        if name in self.builtin.tool_names():
            return self.builtin.is_browser_tool(name)
        if self.mcp is not None:
            return self.mcp.is_browser_tool(name)
        return False

    async def call(self, name: str, arguments: dict[str, Any] | None) -> str:
        result = await self._call_once(name, arguments)
        if isinstance(result, str) and result.startswith("ERROR"):
            repaired = await self.repair(name, result)
            if repaired:
                retry = await self._call_once(name, arguments)
                if not retry.startswith("ERROR"):
                    return f"(retried after self-repair: {repaired}) {retry}"
                return f"{retry} (self-repair was tried: {repaired})"
        return result

    async def _call_once(self, name: str, arguments: dict[str, Any] | None) -> str:
        if name in self.builtin.tool_names():
            return await self.builtin.call(name, arguments)
        if self.mcp is not None:
            return await self.mcp.call(name, arguments)
        return f"ERROR: unknown tool {name}"

    async def repair(self, name: str, error: str) -> str | None:
        """Restart a failed MCP server or the whole MCP host. Returns what was tried, or None."""
        mcp = self.mcp
        if mcp is None:
            return None
        restart = getattr(mcp, "restart", None)
        if restart is None:
            return None
        # Only repair MCP-owned tools, or when a listed server failed to start.
        names = mcp.tool_names() if hasattr(mcp, "tool_names") else set()
        failed = getattr(mcp, "failed", {}) or {}
        if name not in names and not failed:
            return None
        result = await restart()
        return result


class Agent:
    def __init__(
        self,
        router: ToolRouter,
        gate: ApprovalGate,
        action_log: ActionLog,
        events: EventBus,
        completer: Completer | None = None,
        model: str | None = None,
        max_rounds: int = MAX_TOOL_ROUNDS,
    ) -> None:
        self.router = router
        self.gate = gate
        self.action_log = action_log
        self.events = events
        self.completer = completer or acompletion
        self.model = model or DEFAULT_MODEL
        self.max_rounds = max_rounds
        self.browser_paused = False
        self.jobs: dict[str, Job] = {}

    def set_model(self, model: str) -> None:
        model = model.strip()
        if not model:
            raise ValueError("model is empty")
        self.model = model

    def take_over_browser(self) -> None:
        self.browser_paused = True
        self._emit("browser", "The owner took over the browser. The agent is paused on browser tools.")

    def release_browser(self) -> None:
        self.browser_paused = False
        self._emit("browser", "The owner released the browser. The agent may use it again.")

    def _emit(self, event_type: str, message: str, **fields: Any) -> None:
        payload = {"type": event_type, "message": message, **fields}
        self.events.publish(payload)
        self.action_log.record(event_type, message=message, **fields)

    async def run(self, prompt: str, *, source: str = "dashboard", model: str | None = None) -> Job:
        job = Job(
            id=str(uuid.uuid4()),
            messages=[
                {"role": "system", "content": TRUTH_SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            model=model or self.model,
            source=source,
        )
        self.jobs[job.id] = job
        self._emit("job_start", "Started a task", job_id=job.id, source=source, model=job.model)
        await self._loop(job)
        return job

    async def resume_if_ready(self, job_id: str) -> Job:
        job = self.jobs[job_id]
        if job.held_calls:
            return job
        if job.status == "needs_approval":
            job.status = "running"
            await self._loop(job)
        return job

    async def apply_approval(self, approval_id: str, status: str, note: str = "") -> Job | None:
        item = self.gate.resolve(approval_id, status, note)
        job = self.jobs.get(item.job_id)
        if job is None:
            return None
        call = job.held_calls.pop(item.tool_call_id, None)
        if call is None:
            return job
        if status == "approved":
            result = await self._execute(job, call)
        else:
            result = f"The owner denied this action ({item.rule_id}). Do not try it again unless they ask."
            self._emit(
                "tool_denied",
                f"Denied {call['name']}",
                job_id=job.id,
                tool=call["name"],
                approval_id=item.id,
            )
            job.messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
        if not job.held_calls:
            return await self.resume_if_ready(job.id)
        return job

    async def _loop(self, job: Job) -> None:
        tools = self.router.openai_tools()
        try:
            for _ in range(self.max_rounds):
                kwargs: dict[str, Any] = {"model": job.model, "messages": job.messages}
                if tools:
                    kwargs["tools"] = tools
                    kwargs["tool_choice"] = "auto"
                response = await self.completer(**kwargs)
                message = response.choices[0].message
                tool_calls = _normalize_tool_calls(message)
                assistant: dict[str, Any] = {"role": "assistant", "content": message.content or ""}
                if tool_calls:
                    assistant["tool_calls"] = [
                        {
                            "id": call["id"],
                            "type": "function",
                            "function": {
                                "name": call["name"],
                                "arguments": json.dumps(call["arguments"]),
                            },
                        }
                        for call in tool_calls
                    ]
                job.messages.append(assistant)

                if not tool_calls:
                    job.final_text = (message.content or "").strip()
                    job.status = "done"
                    self._emit("job_done", job.final_text or "(empty reply)", job_id=job.id)
                    return

                held_this_round = False
                for call in tool_calls:
                    if self.browser_paused and self.router.is_browser_tool(call["name"]):
                        result = (
                            "The owner has taken over the browser. "
                            "Do not call browser tools until they release it."
                        )
                        job.messages.append(
                            {"role": "tool", "tool_call_id": call["id"], "content": result}
                        )
                        self._emit("browser_blocked", result, job_id=job.id, tool=call["name"])
                        continue
                    if await self._maybe_hold(job, call):
                        held_this_round = True
                        continue
                    await self._execute(job, call)

                if held_this_round:
                    job.status = "needs_approval"
                    self._emit(
                        "needs_approval",
                        "Waiting for the owner to approve an action",
                        job_id=job.id,
                        approval_ids=list(job.approval_ids),
                    )
                    return

            job.status = "error"
            job.error = f"Stopped after {self.max_rounds} tool rounds without a final answer."
            job.final_text = job.error
            self._emit("job_error", job.error, job_id=job.id)
        except Exception as exc:  # noqa: BLE001 — surface honest errors to the owner
            job.status = "error"
            job.error = f"{type(exc).__name__}: {exc}"
            job.final_text = f"That didn't work: {job.error}"
            self._emit("job_error", job.final_text, job_id=job.id)
            log.exception("job %s failed", job.id)

    async def _maybe_hold(self, job: Job, call: dict[str, Any]) -> bool:
        rule = self.gate.required_rule(call["name"], call["arguments"])
        if rule is None:
            return False
        approval = self.gate.create(
            rule_id=rule.id,
            tool_name=call["name"],
            arguments=call["arguments"],
            source=job.source,
            job_id=job.id,
            tool_call_id=call["id"],
        )
        job.approval_ids.append(approval.id)
        job.held_calls[call["id"]] = call
        self._emit(
            "approval_pending",
            f"Needs approval ({rule.id}): {call['name']}",
            job_id=job.id,
            approval_id=approval.id,
            tool=call["name"],
            arguments=redact_value(call["arguments"]),
            source=job.source,
        )
        return True

    async def _execute(self, job: Job, call: dict[str, Any]) -> str:
        self._emit(
            "tool_call",
            f"Calling {call['name']}",
            job_id=job.id,
            tool=call["name"],
            arguments=redact_value(call["arguments"]),
            source=job.source,
        )
        try:
            result = await self.router.call(call["name"], call["arguments"])
        except Exception as exc:  # noqa: BLE001 — tell the model the truth
            result = f"ERROR: {type(exc).__name__}: {exc}"
        job.messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
        logged = result
        if call["name"] in {"vault_get", "vault_store", "vault_unlock"}:
            logged = "[REDACTED vault secret]"
        self._emit(
            "tool_result",
            logged,
            job_id=job.id,
            tool=call["name"],
        )
        return result


def _normalize_tool_calls(message: Any) -> list[dict[str, Any]]:
    raw = getattr(message, "tool_calls", None) or []
    calls: list[dict[str, Any]] = []
    for item in raw:
        function = getattr(item, "function", item)
        name = getattr(function, "name", None) or (function.get("name") if isinstance(function, dict) else None)
        arguments = getattr(function, "arguments", None)
        if arguments is None and isinstance(function, dict):
            arguments = function.get("arguments")
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments) if arguments.strip() else {}
            except json.JSONDecodeError:
                arguments = {"_raw": arguments}
        if not isinstance(arguments, dict):
            arguments = {"value": arguments}
        call_id = getattr(item, "id", None) or (item.get("id") if isinstance(item, dict) else None) or str(uuid.uuid4())
        if not name:
            continue
        calls.append({"id": call_id, "name": name, "arguments": arguments})
    return calls
