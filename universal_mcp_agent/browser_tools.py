"""Tools for two Chrome screens, site helpers, and the ffmpeg video maker."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .browsers import BrowserHub
from .paths import resolve_under
from .sites import SiteHelpers
from .video import VideoMaker


def _tool(name: str, description: str, properties: dict, required: list[str] | None = None) -> dict:
    params: dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        params["required"] = required
    return {"type": "function", "function": {"name": name, "description": description, "parameters": params}}


SPECS = [
    _tool("browser_start", "Start a persistent Chrome screen (a or b). Sign-ins and extensions are kept in that screen's profile.", {"screen": {"type": "string"}}, []),
    _tool("browser_stop", "Stop a Chrome screen. The profile is kept.", {"screen": {"type": "string"}}),
    _tool("browser_status", "Show both Chrome screens, open tabs, and installed extensions.", {}),
    _tool("browser_new_tab", "Open a new tab on a screen, optionally to a URL.", {"screen": {"type": "string"}, "url": {"type": "string"}}),
    _tool("browser_tabs", "List tabs on a screen.", {"screen": {"type": "string"}}),
    _tool("browser_switch_tab", "Switch to a tab by index (0-based).", {"screen": {"type": "string"}, "index": {"type": "integer"}}, ["index"]),
    _tool("browser_open", "Open a URL in the active tab of a screen.", {"url": {"type": "string"}, "screen": {"type": "string"}}, ["url"]),
    _tool("browser_install_extension", "Install an unpacked Chrome extension folder (must contain manifest.json) into the persistent profile.", {"path": {"type": "string"}}, ["path"]),
    _tool("youtube_search", "Search YouTube in the browser.", {"query": {"type": "string"}, "screen": {"type": "string"}}, ["query"]),
    _tool("youtube_play", "Search YouTube and try to play the first result.", {"query": {"type": "string"}, "screen": {"type": "string"}}, ["query"]),
    _tool("youtube_upload_video", "Open YouTube upload after approval. Needs a signed-in persistent profile.", {"file_note": {"type": "string"}, "title": {"type": "string"}, "screen": {"type": "string"}}, ["file_note", "title"]),
    _tool("ytmusic_search", "Search YouTube Music.", {"query": {"type": "string"}, "screen": {"type": "string"}}, ["query"]),
    _tool("ytmusic_play", "Search YouTube Music and try to play the first result.", {"query": {"type": "string"}, "screen": {"type": "string"}}, ["query"]),
    _tool("tiktok_search", "Search TikTok.", {"query": {"type": "string"}, "screen": {"type": "string"}}, ["query"]),
    _tool("tiktok_post", "Post on TikTok after approval.", {"text": {"type": "string"}, "screen": {"type": "string"}}, ["text"]),
    _tool("facebook_open", "Open Facebook in the browser.", {"screen": {"type": "string"}}),
    _tool("facebook_marketplace_search", "Search Facebook Marketplace.", {"query": {"type": "string"}, "screen": {"type": "string"}}, ["query"]),
    _tool("facebook_post", "Publish a Facebook post after approval.", {"text": {"type": "string"}, "screen": {"type": "string"}}, ["text"]),
    _tool(
        "compose_video",
        "Join moving video clips with ffmpeg (real motion, not a slideshow of stills). Optional music bed. Max 4 minutes.",
        {
            "inputs": {"type": "string", "description": "Comma-separated video file names in the workspace"},
            "output": {"type": "string"},
            "music": {"type": "string", "description": "Optional music bed file in the workspace"},
            "max_seconds": {"type": "integer"},
        },
        ["inputs", "output"],
    ),
    _tool("add_music_bed", "Mix a music bed under an existing video with ffmpeg.", {"video": {"type": "string"}, "music": {"type": "string"}, "output": {"type": "string"}}, ["video", "music", "output"]),
    _tool("fetch_stock_clip", "Download a free moving stock video from Pexels. Off until PEXELS_API_KEY is set.", {"query": {"type": "string"}, "filename": {"type": "string"}}, ["query"]),
]


class BrowserVideoTools:
    def __init__(self, hub: BrowserHub, sites: SiteHelpers, video: VideoMaker, workspace: Path) -> None:
        self.hub = hub
        self.sites = sites
        self.video = video
        self.workspace = workspace

    def openai_tools(self) -> list[dict[str, Any]]:
        return list(SPECS)

    def tool_names(self) -> set[str]:
        return {spec["function"]["name"] for spec in SPECS}

    def is_browser_tool(self, name: str) -> bool:
        if name in {"compose_video", "add_music_bed", "fetch_stock_clip"}:
            return False
        return name.startswith("browser_") or name.startswith(("youtube_", "ytmusic_", "tiktok_", "facebook_"))

    async def call(self, name: str, arguments: dict[str, Any] | None) -> str:
        arguments = arguments or {}
        screen = arguments.get("screen") or "a"
        try:
            if name == "browser_start":
                return await self.hub.start(screen)
            if name == "browser_stop":
                return await self.hub.stop(screen)
            if name == "browser_status":
                tabs_a = await self._tabs_safe("a")
                tabs_b = await self._tabs_safe("b")
                status = self.hub.status()
                return (
                    f"Screen a: {'running' if status['screens']['a']['running'] else 'stopped'}\n{tabs_a}\n"
                    f"Screen b: {'running' if status['screens']['b']['running'] else 'stopped'}\n{tabs_b}\n"
                    f"Extensions: {', '.join(status['extensions']) or '(none)'}"
                )
            if name == "browser_new_tab":
                if not self.hub.backend.running(screen):
                    started = await self.hub.start(screen)
                    if started.startswith("ERROR"):
                        return started
                return await self.hub.new_tab(screen, arguments.get("url") or None)
            if name == "browser_tabs":
                return await self.hub.list_tabs(screen)
            if name == "browser_switch_tab":
                return await self.hub.switch_tab(screen, int(arguments["index"]))
            if name == "browser_open":
                if not self.hub.backend.running(screen):
                    started = await self.hub.start(screen)
                    if started.startswith("ERROR"):
                        return started
                return await self.hub.navigate(arguments["url"], screen=screen)
            if name == "browser_install_extension":
                source = resolve_under(self.workspace, arguments["path"]) if not Path(arguments["path"]).is_absolute() else Path(arguments["path"])
                return self.hub.install_extension(source)
            if name == "youtube_search":
                return await self.sites.youtube_search(arguments["query"], screen)
            if name == "youtube_play":
                return await self.sites.youtube_play(arguments["query"], screen)
            if name == "youtube_upload_video":
                return await self.sites.youtube_upload(arguments["file_note"], arguments["title"], screen)
            if name == "ytmusic_search":
                return await self.sites.ytmusic_search(arguments["query"], screen)
            if name == "ytmusic_play":
                return await self.sites.ytmusic_play(arguments["query"], screen)
            if name == "tiktok_search":
                return await self.sites.tiktok_search(arguments["query"], screen)
            if name == "tiktok_post":
                return await self.sites.tiktok_post(arguments["text"], screen)
            if name == "facebook_open":
                return await self.sites.facebook_open(screen)
            if name == "facebook_marketplace_search":
                return await self.sites.facebook_marketplace_search(arguments["query"], screen)
            if name == "facebook_post":
                return await self.sites.facebook_post(arguments["text"], screen)
            if name == "compose_video":
                inputs = [part.strip() for part in str(arguments["inputs"]).split(",") if part.strip()]
                return self.video.compose(
                    inputs,
                    arguments["output"],
                    music=arguments.get("music") or None,
                    max_seconds=int(arguments.get("max_seconds") or 240),
                )
            if name == "add_music_bed":
                dest = self.video.resolve(arguments["output"])
                return self.video.add_music_bed(
                    self.video.resolve(arguments["video"]),
                    self.video.resolve(arguments["music"]),
                    dest,
                )
            if name == "fetch_stock_clip":
                return self.video.fetch_stock_clip(arguments["query"], arguments.get("filename") or "stock.mp4")
        except Exception as exc:  # noqa: BLE001
            return f"ERROR: {type(exc).__name__}: {exc}"
        return f"ERROR: unknown tool {name}"

    async def _tabs_safe(self, screen: str) -> str:
        if not self.hub.backend.running(screen):
            return "(not running)"
        return await self.hub.list_tabs(screen)
