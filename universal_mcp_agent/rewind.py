"""Undo/rewind log: snapshot a file before changing it, then restore on request."""

from __future__ import annotations

import json
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path


class RewindLog:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.index_path = root / "index.json"

    def _index(self) -> list[dict]:
        if not self.index_path.is_file():
            return []
        try:
            return json.loads(self.index_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []

    def _save(self, rows: list[dict]) -> None:
        self.index_path.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")

    def snapshot(self, path: Path, action: str) -> str | None:
        path = path.resolve()
        if not path.is_file():
            return None
        entry_id = str(uuid.uuid4())
        dest = self.root / f"{entry_id}{path.suffix or '.bak'}"
        shutil.copy2(path, dest)
        rows = self._index()
        rows.append(
            {
                "id": entry_id,
                "action": action,
                "path": str(path),
                "backup": str(dest),
                "ts": datetime.now(timezone.utc).isoformat(),
            }
        )
        self._save(rows)
        return entry_id

    def list_entries(self) -> list[dict]:
        return list(reversed(self._index()))

    def describe(self) -> str:
        rows = self.list_entries()
        if not rows:
            return "No rewind snapshots yet."
        return "\n".join(f"{row['id'][:8]} · {row['action']} · {row['path']} · {row['ts']}" for row in rows[:30])

    def undo(self, entry_id: str | None = None) -> str:
        rows = self._index()
        if not rows:
            return "ERROR: there is nothing to undo."
        if entry_id:
            match = next((row for row in rows if row["id"] == entry_id or row["id"].startswith(entry_id)), None)
        else:
            match = rows[-1]
        if match is None:
            return f"ERROR: no rewind entry matches '{entry_id}'"
        backup = Path(match["backup"])
        target = Path(match["path"])
        if not backup.is_file():
            return f"ERROR: backup file is missing for {match['id']}"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(backup, target)
        return f"Restored {target} from rewind snapshot {match['id'][:8]} ({match['action']})."
