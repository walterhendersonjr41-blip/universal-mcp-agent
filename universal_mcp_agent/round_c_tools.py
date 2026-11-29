"""Tools for Gmail drafts, GitHub Pages, watches, trends, patents, rewind, reports, camera, and live chat."""

from __future__ import annotations

from typing import Any

from .camera import Camera
from .gmail_drafts import GmailDrafts
from .github_pages import GitHubPages
from .live_chat import LiveChat
from .morning import MorningReport
from .patents import PatentWatch
from .rewind import RewindLog
from .trends import Trends
from .watchlist import WatchList


def _tool(name: str, description: str, properties: dict, required: list[str] | None = None) -> dict:
    params: dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        params["required"] = required
    return {"type": "function", "function": {"name": name, "description": description, "parameters": params}}


SPECS = [
    _tool("gmail_status", "Show whether Gmail OAuth is connected.", {}),
    _tool("gmail_connect", "Start or finish Gmail OAuth (off until a client JSON is saved in the data folder).", {}),
    _tool("gmail_create_draft", "Create a Gmail draft. It is not sent.", {"to": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"}}, ["to", "subject", "body"]),
    _tool("publish_github_pages", "Publish a workspace folder to GitHub Pages. Waits for approval. Off until gh or GITHUB_TOKEN is available.", {"folder": {"type": "string"}, "repo": {"type": "string", "description": "owner/repo"}, "branch": {"type": "string"}}, ["folder", "repo"]),
    _tool("watch_add", "Watch a URL with low-data HTTP checks (ETag / short GET).", {"url": {"type": "string"}, "name": {"type": "string"}}, ["url"]),
    _tool("watch_list", "List watched URLs.", {}),
    _tool("watch_check", "Check watched URLs for changes using low-data requests.", {}),
    _tool("watch_remove", "Stop watching an item by id or name.", {"id": {"type": "string"}}, ["id"]),
    _tool("trend_spot", "Read today's Google Trends (public RSS) and optional YouTube popular videos.", {"geo": {"type": "string"}}),
    _tool("patent_search", "Search USPTO or Google Patents and save the results privately.", {"query": {"type": "string"}, "limit": {"type": "integer"}}, ["query"]),
    _tool("patent_saved", "List privately saved patent search files.", {}),
    _tool("rewind_list", "List undo snapshots of files changed by the agent.", {}),
    _tool("rewind_undo", "Restore a file from a rewind snapshot. Omit id to undo the latest change.", {"id": {"type": "string"}}),
    _tool("morning_report", "Write a morning report of real overnight activity to the outbox.", {"hours": {"type": "integer"}}),
    _tool("repair_tools", "Restart MCP tool servers after a failure.", {}),
    _tool("camera_record", "Record a short clip from a connected camera.", {"filename": {"type": "string"}, "seconds": {"type": "integer"}}),
    _tool("camera_go_live", "Go live from the camera after approval. Needs CAMERA_STREAM_URL.", {"stream_url": {"type": "string"}}),
    _tool("live_chat_status", "Show whether visitor live chat is on.", {}),
    _tool("live_chat_read", "Read recent live chat messages.", {}),
    _tool("live_chat_reply", "Reply in the live chat as the agent or owner.", {"text": {"type": "string"}}, ["text"]),
]


class RoundCTools:
    def __init__(
        self,
        *,
        gmail: GmailDrafts,
        pages: GitHubPages,
        watchlist: WatchList,
        trends: Trends,
        patents: PatentWatch,
        rewind: RewindLog,
        camera: Camera,
        live_chat: LiveChat,
        morning: MorningReport,
        router=None,
    ) -> None:
        self.gmail = gmail
        self.pages = pages
        self.watchlist = watchlist
        self.trends = trends
        self.patents = patents
        self.rewind = rewind
        self.camera = camera
        self.live_chat = live_chat
        self.morning = morning
        self.router = router

    def openai_tools(self) -> list[dict[str, Any]]:
        return list(SPECS)

    def tool_names(self) -> set[str]:
        return {spec["function"]["name"] for spec in SPECS}

    def is_browser_tool(self, name: str) -> bool:
        return False

    async def call(self, name: str, arguments: dict[str, Any] | None) -> str:
        arguments = arguments or {}
        try:
            return await self._call(name, arguments)
        except Exception as exc:  # noqa: BLE001
            return f"ERROR: {type(exc).__name__}: {exc}"

    async def _call(self, name: str, arguments: dict[str, Any]) -> str:
        if name == "gmail_status":
            status = self.gmail.status()
            return status["reason"]
        if name == "gmail_connect":
            return self.gmail.connect_instructions()
        if name == "gmail_create_draft":
            return self.gmail.create_draft(arguments["to"], arguments["subject"], arguments["body"])
        if name == "publish_github_pages":
            return self.pages.publish(arguments["folder"], arguments["repo"], arguments.get("branch") or "gh-pages")
        if name == "watch_add":
            return self.watchlist.add(arguments["url"], arguments.get("name") or "")
        if name == "watch_list":
            return self.watchlist.describe()
        if name == "watch_check":
            return self.watchlist.check_all()
        if name == "watch_remove":
            return self.watchlist.remove(arguments["id"])
        if name == "trend_spot":
            return self.trends.daily(arguments.get("geo") or "US")
        if name == "patent_search":
            return self.patents.search(arguments["query"], int(arguments.get("limit") or 5))
        if name == "patent_saved":
            return self.patents.list_saved()
        if name == "rewind_list":
            return self.rewind.describe()
        if name == "rewind_undo":
            return self.rewind.undo(arguments.get("id") or None)
        if name == "morning_report":
            return self.morning.write_to_outbox(int(arguments.get("hours") or 12))
        if name == "repair_tools":
            if self.router is None or not hasattr(self.router, "repair"):
                return "ERROR: the tool router cannot restart MCP servers."
            result = await self.router.repair("repair_tools", "manual")
            return result or "No MCP host is available to restart."
        if name == "camera_record":
            return self.camera.record(arguments.get("filename") or "camera.mp4", int(arguments.get("seconds") or 5))
        if name == "camera_go_live":
            return self.camera.go_live(arguments.get("stream_url") or None)
        if name == "live_chat_status":
            status = self.live_chat.status()
            return status.get("reason") or f"Live chat is on. {status.get('messages', 0)} message(s)."
        if name == "live_chat_read":
            if not self.live_chat.enabled():
                return "Live chat is off until LIVE_CHAT_TOKEN is set."
            rows = self.live_chat.messages()
            if not rows:
                return "Live chat has no messages yet."
            return "\n".join(f"{row['ts']} · {row['author']}: {row['text']}" for row in rows)
        if name == "live_chat_reply":
            if not self.live_chat.enabled():
                return "Live chat is off until LIVE_CHAT_TOKEN is set."
            row = self.live_chat.add("agent", arguments["text"])
            return f"Posted a live chat reply at {row['ts']}."
        return f"ERROR: unknown tool {name}"
