from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import anyio
import pytest
from httpx import ASGITransport, AsyncClient

from universal_mcp_agent import app as appmod
from universal_mcp_agent.action_log import ActionLog
from universal_mcp_agent.agent import ToolRouter
from universal_mcp_agent.approvals import ApprovalGate
from universal_mcp_agent.builtin import BuiltinTools
from universal_mcp_agent.camera import Camera
from universal_mcp_agent.config import POLICY_PATH
from universal_mcp_agent.gmail_drafts import GmailDrafts
from universal_mcp_agent.github_pages import GitHubPages
from universal_mcp_agent.live_chat import LiveChat
from universal_mcp_agent.morning import MorningReport
from universal_mcp_agent.outbox import Outbox
from universal_mcp_agent.patents import PatentWatch
from universal_mcp_agent.rewind import RewindLog
from universal_mcp_agent.routine import run_routine
from universal_mcp_agent.round_c_tools import RoundCTools
from universal_mcp_agent.trends import Trends
from universal_mcp_agent.watchlist import WatchList
from tests.conftest import MockMcp


def test_gmail_draft_uses_injected_api_and_does_not_send(tmp_path: Path):
    calls = []

    def api(name, body=None):
        calls.append((name, body))
        return {"id": "draft-99"}

    drafts = GmailDrafts(tmp_path, api=api)
    text = drafts.create_draft("buyer@example.com", "Hello", "A real draft body")
    assert "draft-99" in text
    assert "has not been sent" in text
    assert calls and calls[0][0] == "drafts.create"
    assert "raw" in calls[0][1]["message"]

    off = GmailDrafts(tmp_path / "empty")
    assert off.status()["connected"] is False
    assert "off" in off.create_draft("a@b.c", "s", "b").lower()


def test_github_pages_publish_uses_runner(tmp_path: Path, monkeypatch):
    folder = tmp_path / "site"
    folder.mkdir()
    (folder / "index.html").write_text("<h1>hi</h1>", encoding="utf-8")
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)

    def runner(cmd, timeout=120, env=None):
        return SimpleNamespace(returncode=0, stdout="Published", stderr="")

    pages = GitHubPages(tmp_path, runner=runner)
    text = pages.publish("site", "owner/repo", "gh-pages")
    assert "Published" in text

    empty = GitHubPages(tmp_path)
    assert "off" in empty.status() or "available" in empty.status()


def test_watchlist_low_data_change_detection(tmp_path: Path):
    class Fake:
        def __init__(self):
            self.calls = 0

        def __call__(self, url, headers):
            self.calls += 1
            if self.calls == 1:
                return SimpleNamespace(status_code=200, content=b"version-one", headers={"ETag": '"abc"'})
            if "If-None-Match" in headers:
                return SimpleNamespace(status_code=304, content=b"", headers={"ETag": '"abc"'})
            return SimpleNamespace(status_code=200, content=b"version-two", headers={"ETag": '"def"'})

    fake = Fake()
    watch = WatchList(tmp_path / "watch.json", fetcher=fake)
    added = watch.add("https://example.com/page", "demo")
    assert "Watching" in added
    first = watch.check_all()
    assert "CHANGED" in first
    second = watch.check_all()
    assert "unchanged (304)" in second


def test_trends_parses_public_rss_and_keeps_youtube_off(monkeypatch):
    rss = """<?xml version="1.0"?>
    <rss><channel>
      <title>Daily Search Trends</title>
      <item><title>Solar scooters</title></item>
      <item><title>River boats</title></item>
    </channel></rss>"""
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    trends = Trends(fetcher=lambda url, headers: rss)
    text = trends.daily("US")
    assert "Solar scooters" in text
    assert "River boats" in text
    assert "YOUTUBE_API_KEY" in text


def test_patent_search_saves_privately(tmp_path: Path):
    payload = '{"results": [{"patentApplicationNumber": "US1234567A1", "inventionTitle": "Foldable widget"}]}'

    def fetcher(url, headers):
        if "uspto" in url:
            return 200, payload
        return 500, ""

    watch = PatentWatch(tmp_path / "patents", fetcher=fetcher)
    text = watch.search("foldable widget", limit=3)
    assert "US1234567A1" in text
    assert "privately" in text
    saved = list((tmp_path / "patents").glob("*.json"))
    assert len(saved) == 1
    assert "foldable" in watch.list_saved().lower() or saved[0].name in watch.list_saved()


def test_rewind_undo_restores_file(tmp_path: Path):
    target = tmp_path / "note.txt"
    target.write_text("original", encoding="utf-8")
    log = RewindLog(tmp_path / "rewind")
    log.snapshot(target, "overwrite")
    target.write_text("changed", encoding="utf-8")
    text = log.undo()
    assert "Restored" in text
    assert target.read_text(encoding="utf-8") == "original"


def test_morning_report_uses_real_logs(tmp_path: Path):
    outbox = Outbox(tmp_path / "outbox")
    outbox.deliver_text("pickup.txt", "hello")
    gate = ApprovalGate(POLICY_PATH, tmp_path / "approvals.json")
    action_log = ActionLog(tmp_path / "actions.jsonl")
    action_log.record("tool", message="a real action happened")
    watch = WatchList(tmp_path / "watch.json")
    report = MorningReport(outbox, gate, action_log, watch).build()
    assert "Approvals waiting: 0" in report
    assert "pickup.txt" in report
    assert "a real action happened" in report
    assert "The watch list is empty." in report


def test_camera_record_and_go_live_with_runner(tmp_path: Path, monkeypatch):
    def runner(cmd, timeout=30):
        return SimpleNamespace(returncode=0, stdout="ok", stderr="")

    cam = Camera(tmp_path, runner=runner, device="/dev/video0")
    assert "Recorded" in cam.record("clip.mp4", 3)
    monkeypatch.delenv("CAMERA_STREAM_URL", raising=False)
    missing = cam.go_live()
    assert "no stream url" in missing.lower()
    monkeypatch.setenv("CAMERA_STREAM_URL", "rtmp://example/live/key")
    assert "Started a live stream" in cam.go_live()


def test_approvals_gate_pages_and_camera(tmp_path: Path):
    gate = ApprovalGate(POLICY_PATH, tmp_path / "approvals.json")
    pages = gate.required_rule("publish_github_pages", {"folder": "site", "repo": "owner/repo"})
    assert pages is not None
    live = gate.required_rule("camera_go_live", {"stream_url": "rtmp://example/live"})
    assert live is not None
    draft = gate.required_rule("gmail_create_draft", {"to": "a@b.c", "subject": "s", "body": "b"})
    assert draft is None


def test_live_chat_stays_off_until_token(tmp_path: Path):
    off = LiveChat(tmp_path / "chat.jsonl", token="")
    assert off.enabled() is False
    with pytest.raises(RuntimeError):
        off.add("guest", "hello")
    on = LiveChat(tmp_path / "chat.jsonl", token="secret")
    row = on.add("buyer", "hello")
    assert row["text"] == "hello"
    assert on.messages()[0]["author"] == "buyer"


@pytest.mark.asyncio
async def test_self_repair_retries_mcp_tool_after_restart(tmp_path: Path):
    class RepairMcp(MockMcp):
        def __init__(self):
            super().__init__(
                tools={
                    "filesystem__read_file": {
                        "description": "read",
                        "input_schema": {"type": "object", "properties": {"path": {"type": "string"}}},
                    }
                }
            )
            self.fail_next = True
            self.restarts = 0

        async def call(self, name, arguments=None):
            self.calls.append((name, arguments or {}))
            if self.fail_next:
                self.fail_next = False
                return "ERROR: connection dropped"
            return "file contents"

        async def restart(self):
            self.restarts += 1
            return "restarted MCP servers"

    mcp = RepairMcp()
    builtin = BuiltinTools(Outbox(tmp_path / "out"), workspace=tmp_path / "ws", extras=[])
    router = ToolRouter(builtin, mcp)
    result = await router.call("filesystem__read_file", {"path": "notes.txt"})
    assert mcp.restarts == 1
    assert "file contents" in result
    assert "self-repair" in result


def test_routine_is_harmless_until_enabled(monkeypatch, capsys):
    monkeypatch.delenv("ROUTINE_ENABLED", raising=False)
    monkeypatch.delenv("ROUTINE_WEBHOOK_URL", raising=False)
    assert anyio.run(run_routine, "auto") == 0
    assert "Routine is off" in capsys.readouterr().out

    monkeypatch.setenv("ROUTINE_ENABLED", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    monkeypatch.setattr("universal_mcp_agent.routine.is_eastern_morning_hour", lambda hour=8: False)
    assert anyio.run(run_routine, "auto") == 0
    assert "Skipping" in capsys.readouterr().out


@pytest.mark.asyncio
async def test_live_chat_and_routine_routes(harness, monkeypatch, tmp_path):
    monkeypatch.setenv("DASHBOARD_TOKEN", "dash-token")
    appmod.runtime = harness["runtime"]
    transport = ASGITransport(app=appmod.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        missing = await client.get("/api/live/messages")
        assert missing.status_code == 404

        harness["runtime"].live_chat = LiveChat(tmp_path / "live.jsonl", token="live-secret")
        denied = await client.get("/api/live/messages")
        assert denied.status_code == 401
        posted = await client.post(
            "/api/live/messages",
            json={"text": "anyone there?", "author": "buyer", "token": "live-secret"},
        )
        assert posted.status_code == 200
        listing = await client.get("/api/live/messages", params={"token": "live-secret"})
        assert listing.status_code == 200
        assert listing.json()["messages"][0]["text"] == "anyone there?"

        denied_routine = await client.post("/api/routine", json={"task": "morning"})
        assert denied_routine.status_code == 401
        ok = await client.post(
            "/api/routine",
            headers={"Authorization": "Bearer dash-token"},
            json={"task": "morning"},
        )
        assert ok.status_code == 200
        assert "Wrote" in ok.json()["report"]
        names = [item["name"] for item in harness["outbox"].list_items()]
        assert any(name.startswith("morning-report-") for name in names)

        status = await client.get("/api/status", headers={"Authorization": "Bearer dash-token"})
        # status requires dashboard login cookie usually
        await client.post("/api/login", json={"token": "dash-token"})
        status = await client.get("/api/status")
        assert status.status_code == 200
        body = status.json()
        assert "gmail" in body
        assert "live_chat" in body
    appmod.runtime = None


@pytest.mark.asyncio
async def test_round_c_tools_pack(tmp_path: Path):
    def api(name, body=None):
        return {"id": "d1"}

    tools = RoundCTools(
        gmail=GmailDrafts(tmp_path, api=api),
        pages=GitHubPages(tmp_path),
        watchlist=WatchList(tmp_path / "w.json"),
        trends=Trends(fetcher=lambda url, headers: "<rss><channel><title>Daily Search Trends</title><item><title>Cats</title></item></channel></rss>"),
        patents=PatentWatch(tmp_path / "p", fetcher=lambda url, headers: (200, '{"results":[]}')),
        rewind=RewindLog(tmp_path / "r"),
        camera=Camera(tmp_path, runner=lambda *a, **k: SimpleNamespace(returncode=1, stdout="", stderr="no cam"), device="/dev/video0"),
        live_chat=LiveChat(tmp_path / "c.jsonl", token=""),
        morning=MorningReport(Outbox(tmp_path / "out"), ApprovalGate(POLICY_PATH, tmp_path / "a.json"), ActionLog(tmp_path / "log.jsonl")),
    )
    assert "gmail_create_draft" in tools.tool_names()
    draft = await tools.call("gmail_create_draft", {"to": "a@b.c", "subject": "Hi", "body": "x"})
    assert "has not been sent" in draft
    trends = await tools.call("trend_spot", {"geo": "US"})
    assert "Cats" in trends
    chat = await tools.call("live_chat_status", {})
    assert "off" in chat.lower()
