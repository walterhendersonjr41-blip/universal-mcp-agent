"""Pickup outbox: finished work the owner (or an AI) can collect."""

from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

SAFE_NAME = re.compile(r"^[A-Za-z0-9._-][A-Za-z0-9._ -]{0,120}$")


class Outbox:
    def __init__(self, root: Path, on_deliver=None) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.on_deliver = on_deliver

    def _safe(self, name: str) -> Path:
        name = Path(name).name
        if not SAFE_NAME.match(name) or name in {".", ".."}:
            raise ValueError("unsafe outbox filename")
        path = (self.root / name).resolve()
        if self.root.resolve() not in path.parents and path != self.root.resolve():
            raise ValueError("outbox path escaped the outbox folder")
        return path

    def deliver_text(self, filename: str, content: str) -> dict:
        path = self._safe(filename)
        path.write_text(content, encoding="utf-8")
        return self._delivered(path)

    def deliver_file(self, source: Path, filename: str | None = None) -> dict:
        source = source.resolve()
        name = filename or source.name
        dest = self._safe(name)
        if not source.is_file():
            raise FileNotFoundError(str(source))
        shutil.copy2(source, dest)
        return self._delivered(dest)

    def list_items(self) -> list[dict]:
        items = []
        for path in sorted(self.root.iterdir()):
            if path.name.startswith("."):
                continue
            if path.is_file():
                items.append(self._meta(path))
        return items

    def get(self, filename: str) -> Path:
        path = self._safe(filename)
        if not path.is_file():
            raise FileNotFoundError(filename)
        return path

    def _delivered(self, path: Path) -> dict:
        meta = self._meta(path)
        if self.on_deliver is not None:
            try:
                self.on_deliver(meta)
            except Exception:
                # A failed notice must not block the outbox delivery itself.
                pass
        return meta

    def _meta(self, path: Path) -> dict:
        stat = path.stat()
        return {
            "name": path.name,
            "size": stat.st_size,
            "modified": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
            "path": str(path),
        }

    def snapshot_json(self) -> str:
        return json.dumps(self.list_items(), indent=2)
