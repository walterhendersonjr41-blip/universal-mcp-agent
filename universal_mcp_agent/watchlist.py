"""Low-data watch list: light HTTP checks with ETags, not full page scrapes."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import httpx

Fetcher = Callable[[str, dict[str, str]], httpx.Response]


class WatchList:
    def __init__(self, path: Path, fetcher: Fetcher | None = None) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fetcher = fetcher or _fetch
        self._items: list[dict[str, Any]] = self._load()

    def _load(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []

    def _save(self) -> None:
        self.path.write_text(json.dumps(self._items, indent=2) + "\n", encoding="utf-8")

    def add(self, url: str, name: str = "") -> str:
        url = url.strip()
        if not url.startswith(("http://", "https://")):
            return "ERROR: watch list items must be http(s) URLs"
        item = {
            "id": str(uuid.uuid4()),
            "name": name or url,
            "url": url,
            "etag": None,
            "last_modified": None,
            "digest": None,
            "last_status": None,
            "last_checked": None,
            "changed_at": None,
            "last_change": None,
        }
        self._items.append(item)
        self._save()
        return f"Watching {item['name']} ({url})"

    def remove(self, item_id: str) -> str:
        before = len(self._items)
        self._items = [item for item in self._items if item["id"] != item_id and item.get("name") != item_id]
        self._save()
        if len(self._items) == before:
            return f"ERROR: no watch item matches '{item_id}'"
        return f"Removed watch item {item_id}"

    def list_items(self) -> list[dict[str, Any]]:
        return list(self._items)

    def describe(self) -> str:
        if not self._items:
            return "The watch list is empty."
        lines = []
        for item in self._items:
            change = item.get("last_change") or "no change recorded yet"
            lines.append(f"{item['id'][:8]} · {item['name']} · {item['url']} · {change}")
        return "\n".join(lines)

    def check_all(self) -> str:
        if not self._items:
            return "The watch list is empty."
        reports = []
        for item in self._items:
            reports.append(self._check(item))
        self._save()
        return "\n".join(reports)

    def _check(self, item: dict[str, Any]) -> str:
        headers = {"User-Agent": "universal-mcp-agent/0.1 (low-data watch)"}
        if item.get("etag"):
            headers["If-None-Match"] = item["etag"]
        if item.get("last_modified"):
            headers["If-Modified-Since"] = item["last_modified"]
        try:
            response = self.fetcher(item["url"], headers)
        except Exception as exc:  # noqa: BLE001
            item["last_status"] = "error"
            item["last_checked"] = datetime.now(timezone.utc).isoformat()
            return f"{item['name']}: request failed ({type(exc).__name__}: {exc})"
        item["last_checked"] = datetime.now(timezone.utc).isoformat()
        item["last_status"] = response.status_code
        if response.status_code == 304:
            return f"{item['name']}: unchanged (304)"
        if response.status_code >= 400:
            return f"{item['name']}: HTTP {response.status_code}"
        # Low data: only hash the first 8 KB, plus any ETag the server sent.
        body = response.content[:8192]
        digest = hashlib.sha256(body).hexdigest()
        etag = response.headers.get("ETag")
        modified = response.headers.get("Last-Modified")
        changed = digest != item.get("digest")
        item["etag"] = etag or item.get("etag")
        item["last_modified"] = modified or item.get("last_modified")
        item["digest"] = digest
        if changed:
            item["changed_at"] = item["last_checked"]
            item["last_change"] = f"changed at {item['changed_at']} (HTTP {response.status_code})"
            return f"{item['name']}: CHANGED (HTTP {response.status_code}, {len(response.content)} bytes fetched)"
        return f"{item['name']}: unchanged (content hash matches)"


def _fetch(url: str, headers: dict[str, str]) -> httpx.Response:
    with httpx.Client(follow_redirects=True, timeout=20.0) as client:
        # Prefer a cheap HEAD when we already have an ETag; fall back to a bounded GET.
        if "If-None-Match" in headers or "If-Modified-Since" in headers:
            try:
                head = client.head(url, headers=headers)
                if head.status_code in {304, 200} and "etag" in {k.lower() for k in head.headers}:
                    if head.status_code == 304 or not head.content:
                        return head
            except httpx.HTTPError:
                pass
        headers = {**headers, "Range": "bytes=0-8191"}
        return client.get(url, headers=headers)
