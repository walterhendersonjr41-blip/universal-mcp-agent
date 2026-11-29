from mcp import Client

from tests.conftest import text_reply
from universal_mcp_agent.mcp_server import build_mcp_server


async def test_agent_is_exposed_as_mcp_tools(harness):
    agent = harness["agent"]
    outbox = harness["outbox"]
    harness["llm"].replies = [text_reply("Task complete.")]
    server = build_mcp_server(agent, outbox)
    async with Client(server) as client:
        listing = await client.list_tools()
        names = {tool.name for tool in listing.tools}
        assert {"run_task", "get_task", "list_outbox", "status"} <= names
        result = await client.call_tool("run_task", {"prompt": "do the work"})
        text = "\n".join(block.text for block in result.content if getattr(block, "text", None))
        assert "Task complete." in text
        assert "status=done" in text
        empty = await client.call_tool("list_outbox", {})
        empty_text = "\n".join(block.text for block in empty.content if getattr(block, "text", None))
        assert "empty" in empty_text.lower()
