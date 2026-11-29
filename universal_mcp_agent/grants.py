"""Find grants and funding on Grants.gov (free API) and draft applications to the outbox."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import httpx

Fetcher = Callable[[str, dict[str, str], dict[str, Any] | None], tuple[int, str]]


class GrantFinder:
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

    def search(self, query: str, limit: int = 8) -> str:
        query = query.strip()
        if not query:
            return "ERROR: a search query is required"
        limit = max(1, min(int(limit), 15))
        rows = self._grants_gov(query, limit)
        for row in rows:
            existing = next((item for item in self._items if item.get("number") and item["number"] == row.get("number")), None)
            if existing:
                row["id"] = existing["id"]
                existing.update(row)
            else:
                row["id"] = str(uuid.uuid4())
                row["status"] = "found"
                row["saved_at"] = datetime.now(timezone.utc).isoformat()
                self._items.append(row)
        self._save()
        if not rows:
            return f"No Grants.gov listings matched '{query}'. Nothing was invented to fill the gap."
        lines = [
            f"Found {len(rows)} funding listing(s) for '{query}' on Grants.gov (free public API).",
            "Applications can be drafted to the outbox. They are not submitted.",
            "",
        ]
        for row in rows:
            lines.append(
                f"- {row['id'][:8]} · {row.get('number') or ''} · {row.get('title')} · {row.get('agency') or ''} · {row.get('url') or ''}"
            )
        return "\n".join(lines)

    def _grants_gov(self, query: str, limit: int) -> list[dict[str, Any]]:
        url = "https://api.grants.gov/v1/api/search2"
        payload = {"keyword": query, "rows": limit, "startRecordNum": 0}
        try:
            status, text = self.fetcher(
                url,
                {"User-Agent": "universal-mcp-agent/0.1", "Content-Type": "application/json", "Accept": "application/json"},
                payload,
            )
        except Exception:
            return []
        if status >= 400:
            return []
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return []
        hits = _extract_hits(data)
        rows = []
        for item in hits[:limit]:
            number = str(item.get("id") or item.get("opportunityId") or item.get("number") or item.get("oppNum") or "")
            title = str(item.get("title") or item.get("opportunityTitle") or item.get("oppTitle") or "")
            agency = str(item.get("agency") or item.get("agencyName") or item.get("agencyCode") or "")
            url_hit = str(item.get("url") or "")
            if number and not url_hit:
                url_hit = f"https://www.grants.gov/search-results-detail/{number}"
            rows.append(
                {
                    "number": number,
                    "title": title,
                    "agency": agency,
                    "url": url_hit,
                    "source": "Grants.gov",
                    "summary": _clip(str(item.get("description") or item.get("synopsis") or item.get("oppStatus") or "")),
                    "raw": {k: item.get(k) for k in ("closeDate", "openDate", "oppStatus", "cfdaList") if item.get(k) is not None},
                }
            )
        return rows

    def list_saved(self) -> str:
        if not self._items:
            return "No grant listings have been saved yet."
        return "\n".join(
            f"{row['id'][:8]} · {row.get('status')} · {row.get('number') or ''} · {row.get('title')}"
            for row in self._items[-30:]
        )

    def get(self, grant_id: str) -> dict[str, Any] | None:
        return next(
            (
                row
                for row in self._items
                if row["id"] == grant_id or row["id"].startswith(grant_id) or row.get("number") == grant_id
            ),
            None,
        )

    def draft_application(self, grant_id: str, notes: str, outbox) -> str:
        grant = self.get(grant_id)
        if grant is None:
            return f"ERROR: no saved grant matches '{grant_id}'. Search first."
        notes = (notes or "").strip() or "(No extra notes were provided.)"
        body = "\n".join(
            [
                f"# Grant application draft — {grant.get('title') or 'Untitled'}",
                "",
                f"Opportunity number: {grant.get('number') or ''}",
                f"Agency: {grant.get('agency') or ''}",
                f"Listing: {grant.get('url') or ''}",
                f"Source: {grant.get('source') or 'Grants.gov'}",
                "",
                "This is a draft only. It has not been submitted on Grants.gov or anywhere else.",
                "",
                "## Opportunity notes",
                grant.get("summary") or "(no synopsis saved)",
                "",
                "## Draft narrative",
                notes,
                "",
            ]
        )
        name = f"grant-application-{grant['id'][:8]}.md"
        outbox.deliver_text(name, body)
        grant["status"] = "drafted"
        grant["draft"] = name
        self._save()
        return f"Wrote {name} to the outbox for '{grant.get('title')}'. It has not been submitted."


def _extract_hits(data: dict[str, Any]) -> list[dict[str, Any]]:
    for key in ("oppHits", "opportunityHits", "hits", "data", "opportunities"):
        rows = data.get(key)
        if isinstance(rows, list):
            return [row for row in rows if isinstance(row, dict)]
    inner = data.get("data") or data.get("response") or data
    if isinstance(inner, dict):
        for key in ("oppHits", "opportunityHits", "hits", "results"):
            rows = inner.get(key)
            if isinstance(rows, list):
                return [row for row in rows if isinstance(row, dict)]
    return []


def _clip(text: str, limit: int = 800) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) > limit:
        return text[: limit - 1] + "…"
    return text


def _fetch(url: str, headers: dict[str, str], payload: dict[str, Any] | None) -> tuple[int, str]:
    with httpx.Client(follow_redirects=True, timeout=20.0) as client:
        if payload is None:
            response = client.get(url, headers=headers)
        else:
            response = client.post(url, headers=headers, json=payload)
        return response.status_code, response.text
