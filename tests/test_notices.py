from email.message import EmailMessage

from universal_mcp_agent.approvals import ApprovalGate
from universal_mcp_agent.config import POLICY_PATH
from universal_mcp_agent.notices import Notifier, SmtpConfig
from universal_mcp_agent.outbox import Outbox
from tests.conftest import tool_reply


def test_notices_are_off_without_smtp():
    notifier = Notifier(SmtpConfig())
    assert notifier.status()["enabled"] is False
    assert "off" in notifier.send("Hi", "Body").lower()
    assert notifier.sent == []


def test_outbox_and_approval_send_real_email_when_configured(tmp_path):
    sent: list[EmailMessage] = []

    def fake_send(message: EmailMessage, config: SmtpConfig) -> str:
        sent.append(message)
        return "sent"

    notifier = Notifier(
        SmtpConfig(host="smtp.example.com", mail_from="agent@example.com", mail_to="owner@example.com"),
        sender=fake_send,
    )
    box = Outbox(tmp_path / "outbox", on_deliver=notifier.notify_outbox)
    box.deliver_text("ready.txt", "done")
    gate = ApprovalGate(POLICY_PATH, tmp_path / "approvals.json", on_create=notifier.notify_approval)
    gate.create(
        rule_id="sign",
        tool_name="stamp_signature",
        arguments={"path": "a.pdf"},
        source="dashboard",
        job_id="j1",
        tool_call_id="c1",
    )
    assert len(sent) == 2
    assert sent[0]["Subject"].startswith("Outbox:")
    assert "ready.txt" in sent[0].get_content()
    assert sent[1]["Subject"].startswith("Approval needed:")
    assert "stamp_signature" in sent[1].get_content()
    assert all(msg["To"] == "owner@example.com" for msg in sent)
