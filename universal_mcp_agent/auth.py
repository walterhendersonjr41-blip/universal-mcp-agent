"""API keys for AI controllers, plus a revoke list. At most two controllers are active."""

from __future__ import annotations

import json
from pathlib import Path

from .config import MAX_CONTROLLERS, REVOKED_KEYS_PATH, worker_api_keys_from_env


class AuthStore:
    def __init__(
        self,
        keys: list[str] | None = None,
        revoked_path: Path | None = None,
        max_controllers: int = MAX_CONTROLLERS,
    ) -> None:
        self._configured = list(keys if keys is not None else worker_api_keys_from_env())
        self.revoked_path = revoked_path or REVOKED_KEYS_PATH
        self.max_controllers = max_controllers
        self.revoked_path.parent.mkdir(parents=True, exist_ok=True)

    def _revoked(self) -> set[str]:
        if not self.revoked_path.exists():
            return set()
        try:
            data = json.loads(self.revoked_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return set()
        if isinstance(data, list):
            return {str(item) for item in data}
        if isinstance(data, dict):
            return {str(item) for item in data.get("revoked", [])}
        return set()

    def _write_revoked(self, revoked: set[str]) -> None:
        self.revoked_path.write_text(
            json.dumps(sorted(revoked), indent=2) + "\n",
            encoding="utf-8",
        )

    def active_keys(self) -> list[str]:
        revoked = self._revoked()
        active = [key for key in self._configured if key not in revoked]
        return active[: self.max_controllers]

    def authenticate(self, token: str | None) -> str | None:
        """Return a short controller label if the token is an active key, else None."""
        if not token:
            return None
        active = self.active_keys()
        if token in active:
            return f"controller-{active.index(token) + 1}"
        return None

    def revoke(self, key: str) -> None:
        revoked = self._revoked()
        revoked.add(key)
        self._write_revoked(revoked)

    def status(self) -> dict[str, int]:
        revoked = self._revoked()
        configured = len(self._configured)
        active = len(self.active_keys())
        return {
            "configured": configured,
            "revoked": len(revoked & set(self._configured)),
            "active": active,
            "max": self.max_controllers,
            "ignored_extras": max(0, configured - len(revoked & set(self._configured)) - active),
        }
