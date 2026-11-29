"""Free patent search (USPTO / Google Patents). Results are stored privately, never published."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote_plus

import httpx

Fetcher = Callable[[str, dict[str, str]], tuple[int, str]]


class PatentWatch:
    def __init__(self, root: Path, fetcher: Fetcher | None = None) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.fetcher = fetcher or _fetch

    def search(self, query: str, limit: int = 5) -> str:
        query = query.strip()
        if not query:
            return "ERROR: a search query is required"
        results, source = self._search(query, max(1, min(int(limit), 10)))
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", query)[:40]
        dest = self.root / f"{stamp}_{safe}.json"
        dest.write_text(
            json.dumps({"query": query, "source": source, "saved_at": stamp, "results": results}, indent=2) + "\n",
            encoding="utf-8",
        )
        if not results:
            return f"No patent results for '{query}' from {source}. Nothing was invented to fill the gap. Saved an empty record at {dest.name} (private data folder)."
        lines = [f"Patent search for '{query}' via {source}. Saved privately as {dest.name} (not published)."]
        for row in results:
            lines.append(f"- {row.get('id') or ''} {row.get('title') or ''} ({row.get('url') or ''})".strip())
        return "\n".join(lines)

    def _search(self, query: str, limit: int) -> tuple[list[dict[str, Any]], str]:
        uspto_url = (
            "https://developer.uspto.gov/ibd-api/v1/application/publications"
            f"?searchText={quote_plus(query)}&start=0&rows={limit}"
        )
        try:
            status, text = self.fetcher(uspto_url, {"User-Agent": "universal-mcp-agent/0.1", "Accept": "application/json"})
            if status < 400:
                rows = _parse_uspto(text, limit)
                if rows:
                    return rows, "USPTO publications API"
        except Exception:
            pass
        google_url = f"https://patents.google.com/xhr/query?url=q%3D({quote_plus(query)})%26num%3D{limit}"
        try:
            status, text = self.fetcher(google_url, {"User-Agent": "universal-mcp-agent/0.1", "Accept": "application/json"})
            if status < 400:
                rows = _parse_google(text, limit)
                if rows:
                    return rows, "Google Patents"
        except Exception:
            pass
        return [], "USPTO and Google Patents (no results or both requests failed)"

    def list_saved(self) -> str:
        files = sorted(self.root.glob("*.json"), reverse=True)
        if not files:
            return "No private patent search results saved yet."
        return "\n".join(path.name for path in files[:20])


def _parse_uspto(text: str, limit: int) -> list[dict[str, Any]]:
    data = json.loads(text)
    rows = []
    results = data.get("results") or data.get("response") or data
    if isinstance(results, dict):
        results = results.get("docs") or results.get("results") or []
    if not isinstance(results, list):
        return []
    for item in results[:limit]:
        if not isinstance(item, dict):
            continue
        number = item.get("patentApplicationNumber") or item.get("publicationReferenceDocumentNumber") or item.get("documentId") or ""
        title = item.get("inventionTitle") or item.get("title") or ""
        rows.append(
            {
                "id": number,
                "title": title,
                "url": f"https://patents.google.com/patent/{number}" if number else "",
            }
        )
    return rows


def _parse_google(text: str, limit: int) -> list[dict[str, Any]]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return []
    results = data.get("results") or data.get("cluster") or []
    if isinstance(results, dict):
        results = results.get("cluster") or results.get("results") or []
    rows = []
    blob = json.dumps(data)
    # Fall back to patent numbers visible in the payload.
    numbers = re.findall(r"\b(?:US|EP|WO|CN|JP)[A-Z0-9,]{5,}\b", blob)
    titles = re.findall(r'"title"\s*:\s*"([^"]{8,200})"', blob)
    for index in range(min(limit, max(len(numbers), len(titles)))):
        number = numbers[index] if index < len(numbers) else ""
        title = titles[index] if index < len(titles) else ""
        if number or title:
            rows.append({"id": number, "title": title, "url": f"https://patents.google.com/patent/{number}" if number else ""})
    if rows:
        return rows[:limit]
    for item in results[:limit]:
        if isinstance(item, dict):
            number = str(item.get("patent_id") or item.get("id") or "")
            title = str(item.get("title") or "")
            rows.append({"id": number, "title": title, "url": f"https://patents.google.com/patent/{number}" if number else ""})
    return rows[:limit]


def _fetch(url: str, headers: dict[str, str]) -> tuple[int, str]:
    with httpx.Client(follow_redirects=True, timeout=20.0) as client:
        response = client.get(url, headers=headers)
        return response.status_code, response.text
