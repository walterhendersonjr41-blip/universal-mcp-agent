"""In-memory event bus for the live tool log on the dashboard."""

from __future__ import annotations

import asyncio
from collections import deque
from typing import Any

from .redact import redact_value


class EventBus:
    def __init__(self, history: int = 200) -> None:
        self._history: deque[dict[str, Any]] = deque(maxlen=history)
        self._subscribers: list[asyncio.Queue[dict[str, Any]]] = []

    def publish(self, event: dict[str, Any]) -> dict[str, Any]:
        clean = redact_value(event)
        self._history.append(clean)
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(clean)
            except asyncio.QueueFull:
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
                try:
                    queue.put_nowait(clean)
                except asyncio.QueueFull:
                    pass
        return clean

    def history(self) -> list[dict[str, Any]]:
        return list(self._history)

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
        self._subscribers.append(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        if queue in self._subscribers:
            self._subscribers.remove(queue)
