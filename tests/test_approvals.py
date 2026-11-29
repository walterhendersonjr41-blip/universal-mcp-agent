from pathlib import Path

from universal_mcp_agent.approvals import ApprovalGate, load_policy
from universal_mcp_agent.config import POLICY_PATH
from tests.conftest import text_reply, tool_reply


def test_policy_gates_send_but_not_read(tmp_path: Path):
    gate = ApprovalGate(POLICY_PATH, tmp_path / "approvals.json")
    assert load_policy(POLICY_PATH)
    assert gate.required_rule("mailer__send_email", {"to_email": "a@b.com"}) is not None
    assert gate.required_rule("filesystem__read_file", {"path": "notes.txt"}) is None
    # "assign" or "design" must not trip the sign rule
    assert gate.required_rule("filesystem__assign_label", {"name": "design"}) is None


async def test_ai_issued_send_waits_for_approval(harness):
    agent = harness["agent"]
    llm = harness["llm"]
    mcp = harness["mcp"]
    llm.replies = [
        tool_reply("mailer__send_email", {"to_email": "buyer@example.com", "body": "hi"}, "c1"),
    ]
    job = await agent.run("email the buyer", source="controller-1")
    assert job.status == "needs_approval"
    assert mcp.calls == []
    pending = agent.gate.pending()
    assert len(pending) == 1
    assert pending[0].source == "controller-1"
    assert pending[0].rule_id == "send"


async def test_approve_then_executes_and_finishes(harness):
    agent = harness["agent"]
    llm = harness["llm"]
    mcp = harness["mcp"]
    llm.replies = [
        tool_reply("mailer__send_email", {"to_email": "buyer@example.com", "body": "hi"}, "c1"),
        text_reply("I sent the email after you approved it."),
    ]
    job = await agent.run("email the buyer", source="controller-1")
    approval_id = job.approval_ids[0]
    resumed = await agent.apply_approval(approval_id, "approved")
    assert mcp.calls == [("mailer__send_email", {"to_email": "buyer@example.com", "body": "hi"})]
    assert resumed.status == "done"
    assert "approved it" in resumed.final_text
    assert agent.gate.get(approval_id).status == "approved"


async def test_deny_does_not_run_the_tool(harness):
    agent = harness["agent"]
    llm = harness["llm"]
    mcp = harness["mcp"]
    llm.replies = [
        tool_reply("mailer__send_email", {"to_email": "buyer@example.com", "body": "hi"}, "c1"),
        text_reply("I did not send it because you denied it."),
    ]
    job = await agent.run("email the buyer", source="dashboard")
    await agent.apply_approval(job.approval_ids[0], "denied")
    assert mcp.calls == []
    assert job.status == "done"
    assert "denied" in job.final_text.lower()
