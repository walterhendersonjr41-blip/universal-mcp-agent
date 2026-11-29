"""Simple live chat for a buyer or visitor. Off until LIVE_CHAT_TOKEN is set."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class LiveChat:
    def __init__(self, path: Path, token: str | None = None) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.token = (token if token is not None else os.getenv("LIVE_CHAT_TOKEN", "")).strip()

    def enabled(self) -> bool:
        return bool(self.token)

    def status(self) -> dict[str, Any]:
        if not self.enabled():
            return {"enabled": False, "reason": "Live chat is off until LIVE_CHAT_TOKEN is set."}
        return {"enabled": True, "messages": len(self.messages())}

    def messages(self, limit: int = 100) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        rows = []
        for line in self.path.read_text(encoding="utf-8").splitlines()[-limit:]:
            if line.strip():
                rows.append(json.loads(line))
        return rows

    def add(self, author: str, text: str) -> dict[str, Any]:
        if not self.enabled():
            raise RuntimeError("Live chat is off until LIVE_CHAT_TOKEN is set.")
        text = (text or "").strip()
        if not text:
            raise ValueError("message is empty")
        row = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "author": (author or "guest").strip()[:40],
            "text": text[:4000],
        }
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        return row
