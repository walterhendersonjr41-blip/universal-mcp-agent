from universal_mcp_agent.conversations import ConversationStore, MultiAI
from tests.conftest import ScriptedLLM, text_reply


async def test_multi_ai_logs_what_each_model_actually_said(tmp_path):
    llm = ScriptedLLM(
        [
            text_reply("I am Gemini and I think we should wait."),
            text_reply("I am Grok and I agree we should wait."),
        ]
    )
    multi = MultiAI(
        ConversationStore(tmp_path / "conversations"),
        completer=llm,
        default_models=["gemini/gemini-2.5-flash", "xai/grok-4-fast"],
    )
    report = await multi.run("Should we wait?", rounds=1)
    assert "I am Gemini and I think we should wait." in report
    assert "I am Grok and I agree we should wait." in report
    conv_id = report.split("conversation_id=", 1)[1].splitlines()[0].strip()
    log = multi.store.read(conv_id)
    turns = [row for row in log if row["event"] == "turn"]
    assert turns[0]["model"] == "gemini/gemini-2.5-flash"
    assert turns[0]["text"] == "I am Gemini and I think we should wait."
    assert turns[1]["model"] == "xai/grok-4-fast"
    assert turns[1]["text"] == "I am Grok and I agree we should wait."
    assert llm.calls[0]["model"] == "gemini/gemini-2.5-flash"
    assert llm.calls[1]["model"] == "xai/grok-4-fast"


async def test_multi_ai_records_a_failed_model_instead_of_inventing_a_reply(tmp_path):
    class Flaky:
        def __init__(self):
            self.n = 0

        async def __call__(self, **kwargs):
            self.n += 1
            if kwargs["model"] == "openai/gpt-4o-mini":
                raise RuntimeError("quota exceeded")
            return text_reply("Gemini only said this.")

    multi = MultiAI(
        ConversationStore(tmp_path / "conversations"),
        completer=Flaky(),
        default_models=["gemini/gemini-2.5-flash", "openai/gpt-4o-mini"],
    )
    report = await multi.run("Check this plan")
    assert "Gemini only said this." in report
    assert "quota exceeded" in report
    assert "gpt-4o-mini" in report
    # Nothing invented for the failed model.
    assert "I am GPT" not in report
