from tests.conftest import text_reply


async def test_second_opinion_calls_a_second_model(harness):
    agent = harness["agent"]
    llm = harness["llm"]
    from tests.conftest import tool_reply

    llm.replies = [
        tool_reply("second_opinion", {"question": "Is this plan sound?"}, "c1"),
        text_reply("I asked a second model and it had doubts."),
    ]
    # The builtin uses the same completer, so the second_opinion tool will
    # consume the next scripted reply. Insert the opinion before the final answer.
    llm.replies = [
        tool_reply("second_opinion", {"question": "Is this plan sound?"}, "c1"),
        text_reply("I would be careful."),
        text_reply("I asked a second model and it had doubts."),
    ]
    job = await agent.run("get a second opinion on this plan")
    assert job.status == "done"
    assert len(llm.calls) == 3
    # The second_opinion call itself should not include tools.
    opinion_call = llm.calls[1]
    assert "tools" not in opinion_call
    assert "second opinion" in opinion_call["messages"][0]["content"].lower() or "second-opinion" in opinion_call["messages"][0]["content"].lower()
    tool_msg = next(m for m in job.messages if m.get("role") == "tool")
    assert "I would be careful." in tool_msg["content"]
    assert "gemini/" in tool_msg["content"] or "Second opinion" in tool_msg["content"]
