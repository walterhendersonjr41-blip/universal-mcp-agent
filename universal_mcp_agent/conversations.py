"""Multi-AI back-and-forth talks, with a real log of what each model actually said."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Awaitable

from .config import DEFAULT_MODEL, SECOND_OPINION_MODEL

Completer = Callable[..., Awaitable[Any]]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ConversationStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, conv_id: str) -> Path:
        if not conv_id or any(ch in conv_id for ch in "/\\.."):
            raise ValueError("bad conversation id")
        return self.root / f"{conv_id}.jsonl"

    def start(self, topic: str, models: list[str]) -> str:
        conv_id = str(uuid.uuid4())
        event = {
            "ts": _now(),
            "event": "start",
            "id": conv_id,
            "topic": topic,
            "models": models,
        }
        self._path(conv_id).write_text(json.dumps(event, ensure_ascii=False) + "\n", encoding="utf-8")
        return conv_id

    def append(self, conv_id: str, event: dict[str, Any]) -> None:
        event = {"ts": _now(), **event}
        with self._path(conv_id).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False) + "\n")

    def read(self, conv_id: str) -> list[dict[str, Any]]:
        path = self._path(conv_id)
        if not path.is_file():
            raise FileNotFoundError(conv_id)
        rows = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
        return rows

    def list_all(self) -> list[dict[str, Any]]:
        items = []
        for path in sorted(self.root.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True):
            rows = self.read(path.stem)
            start = rows[0] if rows else {}
            turns = [row for row in rows if row.get("event") == "turn"]
            items.append(
                {
                    "id": path.stem,
                    "topic": start.get("topic", ""),
                    "models": start.get("models", []),
                    "turns": len(turns),
                    "updated": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(),
                }
            )
        return items


class MultiAI:
    def __init__(
        self,
        store: ConversationStore,
        completer: Completer,
        default_models: list[str] | None = None,
    ) -> None:
        self.store = store
        self.completer = completer
        self.default_models = default_models or default_model_list()

    async def run(self, topic: str, models: list[str] | None = None, rounds: int = 1) -> str:
        models = [m.strip() for m in (models or self.default_models) if m and m.strip()]
        if len(models) < 2:
            return "ERROR: a back-and-forth needs at least two models"
        rounds = max(1, min(int(rounds), 6))
        conv_id = self.store.start(topic, models)
        transcript: list[dict[str, str]] = []
        for round_no in range(1, rounds + 1):
            for model in models:
                try:
                    text = await self._ask(model, topic, transcript)
                except Exception as exc:  # noqa: BLE001 — log the real failure, invent nothing
                    self.store.append(
                        conv_id,
                        {"event": "error", "round": round_no, "model": model, "error": f"{type(exc).__name__}: {exc}"},
                    )
                    continue
                self.store.append(
                    conv_id,
                    {"event": "turn", "round": round_no, "model": model, "text": text},
                )
                transcript.append({"model": model, "text": text})
        return self.format(conv_id)

    async def continue_talk(self, conv_id: str, instruction: str = "", rounds: int = 1) -> str:
        rows = self.store.read(conv_id)
        start = rows[0]
        models = list(start.get("models") or [])
        topic = start.get("topic") or ""
        if instruction:
            topic = f"{topic}\n\nFollow-up: {instruction}"
            self.store.append(conv_id, {"event": "follow_up", "text": instruction})
        transcript = [{"model": row["model"], "text": row["text"]} for row in rows if row.get("event") == "turn"]
        rounds = max(1, min(int(rounds), 6))
        last_round = max((row.get("round") or 0) for row in rows) if rows else 0
        for offset in range(1, rounds + 1):
            round_no = last_round + offset
            for model in models:
                try:
                    text = await self._ask(model, topic, transcript)
                except Exception as exc:  # noqa: BLE001
                    self.store.append(
                        conv_id,
                        {"event": "error", "round": round_no, "model": model, "error": f"{type(exc).__name__}: {exc}"},
                    )
                    continue
                self.store.append(conv_id, {"event": "turn", "round": round_no, "model": model, "text": text})
                transcript.append({"model": model, "text": text})
        return self.format(conv_id)

    async def _ask(self, model: str, topic: str, transcript: list[dict[str, str]]) -> str:
        history = "\n\n".join(f"{item['model']}:\n{item['text']}" for item in transcript) or "(no earlier turns)"
        messages = [
            {
                "role": "system",
                "content": (
                    "You are taking part in a recorded discussion with other AI models. "
                    "Reply in your own words. Do not invent tool use or facts you were not given. "
                    "If you are unsure, say so."
                ),
            },
            {
                "role": "user",
                "content": f"Topic:\n{topic}\n\nWhat has been said so far:\n{history}\n\nNow give your reply.",
            },
        ]
        response = await self.completer(model=model, messages=messages)
        return (response.choices[0].message.content or "").strip()

    def format(self, conv_id: str) -> str:
        rows = self.store.read(conv_id)
        lines = [f"conversation_id={conv_id}"]
        for row in rows:
            if row.get("event") == "start":
                lines.append(f"Topic: {row.get('topic')}")
                lines.append("Models: " + ", ".join(row.get("models") or []))
            elif row.get("event") == "turn":
                lines.append(f"\n[{row.get('model')} · round {row.get('round')}]\n{row.get('text')}")
            elif row.get("event") == "error":
                lines.append(f"\n[{row.get('model')} · round {row.get('round')} FAILED]\n{row.get('error')}")
            elif row.get("event") == "follow_up":
                lines.append(f"\nFollow-up: {row.get('text')}")
        return "\n".join(lines).strip()


def default_model_list() -> list[str]:
    raw = (os_env_models() or "").strip()
    if raw:
        return [part.strip() for part in raw.split(",") if part.strip()]
    second = SECOND_OPINION_MODEL or (
        "gemini/gemini-2.0-flash" if DEFAULT_MODEL == "gemini/gemini-2.5-flash" else DEFAULT_MODEL
    )
    if second == DEFAULT_MODEL:
        second = "gemini/gemini-2.0-flash" if "gemini" in DEFAULT_MODEL else DEFAULT_MODEL
    models = [DEFAULT_MODEL]
    if second not in models:
        models.append(second)
    else:
        models.append(second)
    return models


def os_env_models() -> str:
    import os

    return os.getenv("MULTI_AI_MODELS", "")
