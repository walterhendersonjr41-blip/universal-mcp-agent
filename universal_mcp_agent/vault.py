"""Encrypted password vault. Fernet + a master passphrase. Secrets never go in git."""

from __future__ import annotations

import base64
import json
import os
import secrets
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

KDF_ITERATIONS = 400_000


def _derive_key(passphrase: str, salt: bytes) -> bytes:
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=KDF_ITERATIONS)
    return base64.urlsafe_b64encode(kdf.derive(passphrase.encode("utf-8")))


class Vault:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fernet: Fernet | None = None

    @property
    def unlocked(self) -> bool:
        return self._fernet is not None

    def status(self) -> dict[str, Any]:
        return {
            "unlocked": self.unlocked,
            "exists": self.path.is_file(),
            "entries": len(self.list_names()) if self.unlocked else None,
        }

    def unlock(self, passphrase: str) -> str:
        if not passphrase:
            return "ERROR: a master passphrase is required"
        if self.path.is_file():
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            key = _derive_key(passphrase, base64.b64decode(payload["salt"]))
            fernet = Fernet(key)
            try:
                fernet.decrypt(payload["data"].encode("ascii"))
            except InvalidToken:
                return "ERROR: wrong master passphrase"
            self._fernet = fernet
            return "Vault unlocked."
        salt = secrets.token_bytes(16)
        key = _derive_key(passphrase, salt)
        fernet = Fernet(key)
        blob = fernet.encrypt(json.dumps({"entries": {}}).encode("utf-8"))
        self.path.write_text(
            json.dumps({"salt": base64.b64encode(salt).decode("ascii"), "data": blob.decode("ascii")}) + "\n",
            encoding="utf-8",
        )
        self._fernet = fernet
        return "New vault created and unlocked."

    def try_env_unlock(self) -> str | None:
        passphrase = os.getenv("VAULT_PASSPHRASE", "").strip()
        if not passphrase:
            return None
        return self.unlock(passphrase)

    def lock(self) -> str:
        self._fernet = None
        return "Vault locked."

    def _load(self) -> dict[str, Any]:
        if self._fernet is None:
            raise RuntimeError("vault is locked")
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        raw = self._fernet.decrypt(payload["data"].encode("ascii"))
        return json.loads(raw.decode("utf-8"))

    def _save(self, data: dict[str, Any]) -> None:
        if self._fernet is None:
            raise RuntimeError("vault is locked")
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        blob = self._fernet.encrypt(json.dumps(data).encode("utf-8"))
        payload["data"] = blob.decode("ascii")
        self.path.write_text(json.dumps(payload) + "\n", encoding="utf-8")

    def list_names(self) -> list[str]:
        if not self.unlocked:
            return []
        data = self._load()
        return sorted(data.get("entries", {}))

    def put(self, name: str, secret: str, kind: str = "password", note: str = "") -> str:
        if self._fernet is None:
            return "ERROR: vault is locked. Unlock it first."
        name = name.strip()
        if not name:
            return "ERROR: name is required"
        data = self._load()
        data.setdefault("entries", {})[name] = {"secret": secret, "kind": kind, "note": note}
        self._save(data)
        return f"Stored vault entry '{name}' ({kind}). The secret is not shown here."

    def get(self, name: str) -> str:
        if self._fernet is None:
            return "ERROR: vault is locked. Unlock it first."
        data = self._load()
        entry = data.get("entries", {}).get(name)
        if entry is None:
            return f"ERROR: no vault entry named '{name}'"
        # The secret is returned to the running agent so it can fill a form.
        # Callers must not write it into the action log.
        return entry["secret"]

    def get_entry(self, name: str) -> dict[str, str] | None:
        if self._fernet is None:
            return None
        return self._load().get("entries", {}).get(name)

    def delete(self, name: str) -> str:
        if self._fernet is None:
            return "ERROR: vault is locked. Unlock it first."
        data = self._load()
        if name not in data.get("entries", {}):
            return f"ERROR: no vault entry named '{name}'"
        del data["entries"][name]
        self._save(data)
        return f"Deleted vault entry '{name}'."
