"""Email notices for outbox items and approvals. Off unless SMTP is configured."""

from __future__ import annotations

import logging
import os
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Any, Callable

log = logging.getLogger(__name__)


@dataclass
class SmtpConfig:
    host: str = ""
    port: int = 587
    username: str = ""
    password: str = ""
    mail_from: str = ""
    mail_to: str = ""
    use_tls: bool = True

    @classmethod
    def from_env(cls) -> "SmtpConfig":
        port = int(os.getenv("SMTP_PORT", "587") or "587")
        tls_raw = os.getenv("SMTP_TLS", "true").strip().lower()
        use_tls = tls_raw not in {"0", "false", "no", "off"}
        if port == 465 and os.getenv("SMTP_TLS") is None:
            use_tls = False  # implicit SSL instead
        host = os.getenv("SMTP_HOST", "").strip()
        username = os.getenv("SMTP_USER", "").strip()
        mail_from = os.getenv("SMTP_FROM", "").strip() or username
        return cls(
            host=host,
            port=port,
            username=username,
            password=os.getenv("SMTP_PASSWORD", ""),
            mail_from=mail_from,
            mail_to=os.getenv("NOTICE_EMAIL", "").strip(),
            use_tls=use_tls,
        )

    def enabled(self) -> bool:
        return bool(self.host and self.mail_to and self.mail_from)


class Notifier:
    def __init__(
        self,
        config: SmtpConfig | None = None,
        sender: Callable[[EmailMessage, SmtpConfig], str] | None = None,
    ) -> None:
        self.config = config or SmtpConfig.from_env()
        self.sender = sender or send_smtp
        self.sent: list[dict[str, str]] = []

    def status(self) -> dict[str, Any]:
        return {
            "enabled": self.config.enabled(),
            "to": self.config.mail_to if self.config.enabled() else "",
            "host": self.config.host if self.config.enabled() else "",
            "reason": "" if self.config.enabled() else "Email notices are off. Set SMTP_HOST, SMTP_FROM, and NOTICE_EMAIL to turn them on.",
        }

    def send(self, subject: str, body: str) -> str:
        if not self.config.enabled():
            return "Email notices are off. No message was sent."
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self.config.mail_from
        message["To"] = self.config.mail_to
        message.set_content(body)
        try:
            result = self.sender(message, self.config)
        except Exception as exc:  # noqa: BLE001 — tell the owner the real error
            log.warning("notice email failed: %s", exc)
            return f"Email notice failed: {type(exc).__name__}: {exc}"
        record = {"subject": subject, "to": self.config.mail_to, "result": result}
        self.sent.append(record)
        return f"Emailed notice to {self.config.mail_to}: {subject}"

    def notify_outbox(self, meta: dict[str, Any]) -> str:
        name = meta.get("name", "file")
        size = meta.get("size", "?")
        return self.send(
            f"Outbox: {name} is ready",
            f"A finished file is waiting in the pickup outbox.\n\nFile: {name}\nSize: {size} bytes\n",
        )

    def notify_approval(self, approval: Any) -> str:
        rule = getattr(approval, "rule_id", "action")
        tool = getattr(approval, "tool_name", "")
        source = getattr(approval, "source", "")
        approval_id = getattr(approval, "id", "")
        return self.send(
            f"Approval needed: {rule}",
            (
                "An action is waiting in the approval queue.\n\n"
                f"Rule: {rule}\nTool: {tool}\nFrom: {source}\nApproval id: {approval_id}\n"
                "Open the dashboard to approve or deny it.\n"
            ),
        )


def send_smtp(message: EmailMessage, config: SmtpConfig) -> str:
    if config.port == 465:
        smtp: smtplib.SMTP = smtplib.SMTP_SSL(config.host, config.port, timeout=20)
    else:
        smtp = smtplib.SMTP(config.host, config.port, timeout=20)
    with smtp:
        smtp.ehlo()
        if config.use_tls and config.port != 465:
            smtp.starttls()
            smtp.ehlo()
        if config.username:
            smtp.login(config.username, config.password)
        smtp.send_message(message)
    return "sent"
