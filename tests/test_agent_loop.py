from universal_mcp_agent.prompt import TRUTH_SYSTEM_PROMPT
from tests.conftest import text_reply, tool_reply


async def test_tool_loop_with_mock_mcp(harness):
    agent = harness["agent"]
    llm = harness["llm"]
    mcp = harness["mcp"]
    llm.replies = [
        tool_reply("filesystem__read_file", {"path": "notes.txt"}, "c1"),
        text_reply("The notes file says mock-result. I only repeated the tool output."),
    ]
    job = await agent.run("read notes.txt", source="dashboard")
    assert job.status == "done"
    assert mcp.calls == [("filesystem__read_file", {"path": "notes.txt"})]
    assert "mock-result" in job.final_text or "notes" in job.final_text.lower()
    # The first message is the truth-rule prompt.
    assert job.messages[0]["content"] == TRUTH_SYSTEM_PROMPT
    assert "typos" in TRUTH_SYSTEM_PROMPT
    assert "I don't know" in TRUTH_SYSTEM_PROMPT or "I do not know" in TRUTH_SYSTEM_PROMPT


async def test_builtin_outbox_delivery(harness):
    agent = harness["agent"]
    llm = harness["llm"]
    llm.replies = [
        tool_reply("deliver_to_outbox", {"filename": "done.md", "content": "finished work"}, "c1"),
        text_reply("The file is in the outbox."),
    ]
    job = await agent.run("put the result in the outbox")
    assert job.status == "done"
    items = harness["outbox"].list_items()
    assert items[0]["name"] == "done.md"
    assert harness["outbox"].get("done.md").read_text(encoding="utf-8") == "finished work"


async def test_browser_takeover_blocks_browser_tools(harness):
    agent = harness["agent"]
    llm = harness["llm"]
    mcp = harness["mcp"]
    agent.take_over_browser()
    llm.replies = [
        tool_reply("playwright__browser_navigate", {"url": "https://example.com"}, "c1"),
        text_reply("I waited because you have the browser."),
    ]
    job = await agent.run("open example.com")
    assert mcp.calls == []
    assert job.status == "done"
    assert "browser" in job.final_text.lower() or "waited" in job.final_text.lower()


async def test_honest_error_when_model_fails(harness):
    agent = harness["agent"]
    llm = harness["llm"]

    async def boom(**kwargs):
        raise RuntimeError("model offline")

    agent.completer = boom
    job = await agent.run("hello")
    assert job.status == "error"
    assert "model offline" in job.final_text
    assert job.final_text.startswith("That didn't work")
