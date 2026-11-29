from pathlib import Path

from universal_mcp_agent.approvals import ApprovalGate
from universal_mcp_agent.browsers import BrowserHub, MemoryBackend
from universal_mcp_agent.config import POLICY_PATH
from universal_mcp_agent.sites import SiteHelpers
from tests.conftest import tool_reply, text_reply


async def test_two_screens_tabs_and_extension_install(tmp_path):
    hub = BrowserHub(tmp_path / "profiles", backend=MemoryBackend(), headless=True)
    assert "Started screen a" in await hub.start("a")
    assert "Started screen b" in await hub.start("b")
    await hub.navigate("https://example.com", screen="a")
    await hub.new_tab("a", "https://example.com/two")
    tabs = await hub.list_tabs("a")
    assert "example.com/two" in tabs and "(active)" in tabs
    await hub.switch_tab("a", 0)
    assert "example.com" in await hub.url("a")
    assert "example.com/two" not in (await hub.url("a"))
    ext = tmp_path / "my-ext"
    ext.mkdir()
    (ext / "manifest.json").write_text('{"name": "Demo", "version": "1.0", "manifest_version": 3}', encoding="utf-8")
    message = hub.install_extension(ext, name="demo")
    assert "Installed unpacked extension" in message
    assert (tmp_path / "profiles" / "extensions" / "demo" / "manifest.json").is_file()
    status = hub.status()
    assert status["screens"]["a"]["running"] and status["screens"]["b"]["running"]
    assert "demo" in status["extensions"]


async def test_youtube_and_marketplace_helpers_use_real_urls(tmp_path):
    hub = BrowserHub(tmp_path / "profiles", backend=MemoryBackend())
    sites = SiteHelpers(hub)
    result = await sites.youtube_search("lofi", screen="a")
    assert "youtube.com/results" in await hub.url("a")
    assert "lofi" in result.lower() or "lofi" in await hub.url("a")
    market = await sites.facebook_marketplace_search("chair", screen="b")
    assert "marketplace" in await hub.url("b")
    assert "chair" in market.lower() or "chair" in await hub.url("b")


def test_posts_and_uploads_require_approval(tmp_path):
    gate = ApprovalGate(POLICY_PATH, tmp_path / "approvals.json")
    assert gate.required_rule("facebook_post", {"text": "hi"}) is not None
    assert gate.required_rule("tiktok_post", {"text": "hi"}) is not None
    assert gate.required_rule("youtube_upload_video", {"file_note": "clip.mp4", "title": "Hi"}) is not None
    assert gate.required_rule("youtube_search", {"query": "cats"}) is None
    assert gate.required_rule("ytmusic_play", {"query": "song"}) is None


async def test_agent_holds_a_facebook_post(harness):
    llm = harness["llm"]
    llm.replies = [
        tool_reply("facebook_post", {"text": "Hello friends"}, "c1"),
        text_reply("Waiting for your approval before posting."),
    ]
    job = await harness["agent"].run("post hello on facebook")
    assert job.status == "needs_approval"
    assert harness["agent"].gate.pending()[0].rule_id == "post"
