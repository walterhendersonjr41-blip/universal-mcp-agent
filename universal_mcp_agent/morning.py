"""Night-shift morning report from real logs, outbox, approvals, and watches."""

from __future__ import annotations

from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")


class MorningReport:
    def __init__(self, outbox, gate, action_log, watchlist=None) -> None:
        self.outbox = outbox
        self.gate = gate
        self.action_log = action_log
        self.watchlist = watchlist

    def build(self, hours: int = 12) -> str:
        now = datetime.now(EASTERN)
        since = datetime.now(timezone.utc) - timedelta(hours=hours)
        lines = [
            f"# Morning report — {now.strftime('%A, %B %d, %Y %-I:%M %p')} ET",
            "",
            f"Covering the last {hours} hours. Only real recorded events are listed.",
            "",
        ]
        pending = self.gate.pending()
        lines.append(f"## Approvals waiting: {len(pending)}")
        if pending:
            for item in pending:
                lines.append(f"- {item.rule_id} · {item.tool_name} · from {item.source}")
        else:
            lines.append("Nothing is waiting.")
        lines.append("")
        items = self.outbox.list_items()
        lines.append(f"## Outbox: {len(items)} file(s)")
        for item in items[-10:]:
            lines.append(f"- {item['name']} ({item['size']} bytes)")
        if not items:
            lines.append("Empty.")
        lines.append("")
        events = [
            row
            for row in self.action_log.read_tail(400)
            if _parse_ts(row.get("ts")) >= since
        ]
        lines.append(f"## Action log ({len(events)} events)")
        if events:
            for row in events[-25:]:
                lines.append(f"- {row.get('ts')} · {row.get('type')} · {row.get('message')}")
        else:
            lines.append("No actions were recorded in this window.")
        if self.watchlist is not None:
            lines.append("")
            lines.append("## Watch list")
            lines.append(self.watchlist.describe())
        return "\n".join(lines).rstrip() + "\n"

    def write_to_outbox(self, hours: int = 12) -> str:
        text = self.build(hours=hours)
        name = f"morning-report-{datetime.now(EASTERN).strftime('%Y-%m-%d')}.md"
        self.outbox.deliver_text(name, text)
        return f"Wrote {name} to the outbox."


def _parse_ts(value: str | None) -> datetime:
    if not value:
        return datetime(1970, 1, 1, tzinfo=timezone.utc)
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return datetime(1970, 1, 1, tzinfo=timezone.utc)
