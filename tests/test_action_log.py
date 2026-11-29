from pathlib import Path

from universal_mcp_agent.action_log import ActionLog


def test_secrets_are_redacted(tmp_path: Path):
    log = ActionLog(tmp_path / "actions.jsonl")
    log.record(
        "tool_call",
        message="Using key GEMINI_API_KEY=AIzaSyDaaaaaaaaaaaaaaaaaaaaaa and Bearer gho_abcdefghijklmnopqrstuv",
        arguments={"api_key": "sk-secret-value-123", "path": "notes.txt"},
        authorization="Bearer gho_abcdefghijklmnopqrstuv",
    )
    text = (tmp_path / "actions.jsonl").read_text(encoding="utf-8")
    assert "sk-secret-value-123" not in text
    assert "gho_abcdefghijklmnopqrstuv" not in text
    assert "AIzaSyDaaaaaaaaaaaaaaaaaaaaaa" not in text
    assert "[REDACTED]" in text
    assert "notes.txt" in text
    rows = log.read_tail()
    assert rows[0]["type"] == "tool_call"
    assert rows[0]["arguments"]["api_key"] == "[REDACTED]"
