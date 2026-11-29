"""Built-in tools: outbox delivery and a second-opinion model call."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable, Awaitable

from litellm import acompletion

from .config import DEFAULT_MODEL, SECOND_OPINION_MODEL, WORKSPACE_DIR
from .outbox import Outbox

log = logging.getLogger(__name__)

BUILTIN_SPECS = [
    {
        "type": "function",
        "function": {
            "name": "deliver_to_outbox",
            "description": "Write finished text into the pickup outbox so the owner can collect it.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filename": {"type": "string", "description": "A simple file name, like report.md"},
                    "content": {"type": "string", "description": "The full file contents"},
                },
                "required": ["filename", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "deliver_file_to_outbox",
            "description": "Copy a file from the workspace folder into the pickup outbox.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path under the workspace folder"},
                    "filename": {"type": "string", "description": "Optional new name in the outbox"},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_outbox",
            "description": "List files currently in the pickup outbox.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "second_opinion",
            "description": "Ask a second model for an independent opinion. Use this when a check from another AI would help, or when a controller asks for a second look.",
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {"type": "string", "description": "The question for the second model"},
                    "context": {"type": "string", "description": "Optional background the second model should see"},
                },
                "required": ["question"],
            },
        },
    },
]


class BuiltinTools:
    def __init__(
        self,
        outbox: Outbox,
        workspace: Path | None = None,
        primary_model: str = DEFAULT_MODEL,
        second_model: str | None = None,
        completer: Callable[..., Awaitable[Any]] | None = None,
        extras: list | None = None,
    ) -> None:
        self.outbox = outbox
        self.workspace = (workspace or WORKSPACE_DIR).resolve()
        self.primary_model = primary_model
        self.second_model = second_model if second_model is not None else SECOND_OPINION_MODEL
        self.completer = completer or acompletion
        self.extras = list(extras or [])

    def openai_tools(self) -> list[dict[str, Any]]:
        tools = list(BUILTIN_SPECS)
        for extra in self.extras:
            tools.extend(extra.openai_tools())
        return tools

    def tool_names(self) -> set[str]:
        names = {spec["function"]["name"] for spec in BUILTIN_SPECS}
        for extra in self.extras:
            names |= extra.tool_names()
        return names

    def is_browser_tool(self, name: str) -> bool:
        for extra in self.extras:
            checker = getattr(extra, "is_browser_tool", None)
            if checker and checker(name):
                return True
        return False

    async def call(self, name: str, arguments: dict[str, Any] | None) -> str:
        arguments = arguments or {}
        if name == "deliver_to_outbox":
            meta = self.outbox.deliver_text(arguments["filename"], arguments.get("content", ""))
            return f"Saved to outbox: {meta['name']} ({meta['size']} bytes)"
        if name == "deliver_file_to_outbox":
            source = Path(arguments["path"])
            if not source.is_absolute():
                source = self.workspace / source
            source = source.resolve()
            if self.workspace not in source.parents and source != self.workspace:
                return "ERROR: path is outside the workspace folder"
            meta = self.outbox.deliver_file(source, arguments.get("filename"))
            return f"Copied to outbox: {meta['name']} ({meta['size']} bytes)"
        if name == "list_outbox":
            items = self.outbox.list_items()
            if not items:
                return "The outbox is empty."
            return "\n".join(f"{item['name']} ({item['size']} bytes)" for item in items)
        if name == "second_opinion":
            return await self._second_opinion(
                arguments.get("question", ""),
                arguments.get("context", ""),
            )
        for extra in self.extras:
            if name in extra.tool_names():
                return await extra.call(name, arguments)
        return f"ERROR: unknown built-in tool {name}"

    def _pick_second_model(self) -> str:
        if self.second_model:
            return self.second_model
        # Honest fallback: same family, different flash model when possible.
        if self.primary_model == "gemini/gemini-2.5-flash":
            return "gemini/gemini-2.0-flash"
        return self.primary_model

    async def _second_opinion(self, question: str, context: str) -> str:
        model = self._pick_second_model()
        if not question.strip():
            return "ERROR: second_opinion needs a question"
        messages = [
            {
                "role": "system",
                "content": (
                    "You are a second-opinion checker. Give a direct, honest opinion. "
                    "If you are unsure, say so. Do not pretend to have used tools you did not use."
                ),
            }
        ]
        user = question.strip()
        if context.strip():
            user = f"{user}\n\nContext:\n{context.strip()}"
        messages.append({"role": "user", "content": user})
        response = await self.completer(model=model, messages=messages)
        text = response.choices[0].message.content or ""
        return f"Second opinion from {model}:\n{text}"
