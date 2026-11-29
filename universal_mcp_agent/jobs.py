"""Find paid tech jobs on public boards and draft applications. Accepting a job waits for approval."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote_plus

import httpx

Fetcher = Callable[[str, dict[str, str]], tuple[int, str]]

SSDI_NOTICE = (
    "SSDI notice: money this agent helps you earn can count as income. "
    "If you receive SSDI or other disability benefits, talk to your benefits helper "
    "before you accept a paid job or the first payment lands."
)


class JobBoard:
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
        found: list[dict[str, Any]] = []
        sources: list[str] = []
        for source, rows in (
            ("Arbeitnow", self._arbeitnow(query, limit)),
            ("Remotive", self._remotive(query, limit)),
        ):
            if rows:
                sources.append(source)
                found.extend(rows)
        # De-duplicate by URL.
        unique: list[dict[str, Any]] = []
        seen: set[str] = set()
        for row in found:
            key = (row.get("url") or row.get("title") or "").lower()
            if key and key not in seen:
                seen.add(key)
                unique.append(row)
        unique = unique[:limit]
        for row in unique:
            existing = next((item for item in self._items if item.get("url") == row.get("url")), None)
            if existing:
                row["id"] = existing["id"]
                existing.update({k: v for k, v in row.items() if k != "status"})
            else:
                row["id"] = str(uuid.uuid4())
                row["status"] = "found"
                row["saved_at"] = datetime.now(timezone.utc).isoformat()
                self._items.append(row)
        self._save()
        if not unique:
            return (
                f"No public listings matched '{query}' from Arbeitnow or Remotive. "
                f"{SSDI_NOTICE}"
            )
        lines = [
            f"Found {len(unique)} paid/tech listing(s) for '{query}' via {', '.join(sources) or 'public boards'}.",
            "Applications can be drafted automatically. Accepting a job or taking pay waits for approval.",
            SSDI_NOTICE,
            "",
        ]
        for row in unique:
            pay = f" · {row['pay']}" if row.get("pay") else ""
            lines.append(f"- {row['id'][:8]} · {row.get('title')} · {row.get('company')}{pay} · {row.get('url')}")
        return "\n".join(lines)

    def _arbeitnow(self, query: str, limit: int) -> list[dict[str, Any]]:
        url = "https://www.arbeitnow.com/api/job-board-api"
        try:
            status, text = self.fetcher(url, {"User-Agent": "universal-mcp-agent/0.1", "Accept": "application/json"})
        except Exception:
            return []
        if status >= 400:
            return []
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return []
        rows = data.get("data") or data.get("jobs") or []
        needle = query.lower()
        matches = []
        for item in rows:
            blob = " ".join(
                str(item.get(key) or "")
                for key in ("title", "company_name", "description", "location", "tags")
            ).lower()
            tags = item.get("tags") or []
            if isinstance(tags, list):
                blob += " " + " ".join(str(tag) for tag in tags).lower()
            if needle not in blob:
                continue
            matches.append(
                {
                    "title": item.get("title") or "",
                    "company": item.get("company_name") or "",
                    "url": item.get("url") or item.get("slug") or "",
                    "location": item.get("location") or ("remote" if item.get("remote") else ""),
                    "pay": "",
                    "source": "Arbeitnow",
                    "summary": _clip(item.get("description") or ""),
                }
            )
            if len(matches) >= limit:
                break
        return matches

    def _remotive(self, query: str, limit: int) -> list[dict[str, Any]]:
        url = f"https://remotive.com/api/remote-jobs?search={quote_plus(query)}&limit={limit}"
        try:
            status, text = self.fetcher(url, {"User-Agent": "universal-mcp-agent/0.1", "Accept": "application/json"})
        except Exception:
            return []
        if status >= 400:
            return []
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return []
        rows = data.get("jobs") or data.get("results") or []
        matches = []
        for item in rows[:limit]:
            matches.append(
                {
                    "title": item.get("title") or "",
                    "company": item.get("company_name") or item.get("company") or "",
                    "url": item.get("url") or item.get("job_url") or "",
                    "location": item.get("candidate_required_location") or "remote",
                    "pay": item.get("salary") or "",
                    "source": "Remotive",
                    "summary": _clip(item.get("description") or ""),
                }
            )
        return matches

    def list_items(self) -> list:
        return list(self._items)

    def list_saved(self) -> str:
        if not self._items:
            return "No job listings have been saved yet."
        lines = [SSDI_NOTICE, ""]
        for row in self._items[-30:]:
            lines.append(
                f"{row['id'][:8]} · {row.get('status')} · {row.get('title')} · {row.get('company')} · {row.get('url')}"
            )
        return "\n".join(lines)

    def get(self, job_id: str) -> dict[str, Any] | None:
        return next((row for row in self._items if row["id"] == job_id or row["id"].startswith(job_id)), None)

    def draft_application(self, job_id: str, notes: str, outbox) -> str:
        job = self.get(job_id)
        if job is None:
            return f"ERROR: no saved job matches '{job_id}'. Search first."
        body = _application_text(job, notes)
        name = f"job-application-{job['id'][:8]}.md"
        outbox.deliver_text(name, body)
        job["status"] = "drafted"
        job["draft"] = name
        self._save()
        return (
            f"Wrote {name} to the outbox for '{job.get('title')}' at {job.get('company')}. "
            f"It has not been sent or submitted. {SSDI_NOTICE}"
        )

    def accept(self, job_id: str) -> str:
        """Mark a job accepted. Call only after the approval gate has passed."""
        job = self.get(job_id)
        if job is None:
            return f"ERROR: no saved job matches '{job_id}'."
        job["status"] = "accepted"
        job["accepted_at"] = datetime.now(timezone.utc).isoformat()
        self._save()
        return (
            f"Marked job {job['id'][:8]} ('{job.get('title')}' at {job.get('company')}) as accepted. "
            f"{SSDI_NOTICE}"
        )


def _application_text(job: dict[str, Any], notes: str) -> str:
    notes = (notes or "").strip() or "(No extra notes were provided.)"
    return "\n".join(
        [
            f"# Application draft — {job.get('title') or 'Untitled role'}",
            "",
            f"Company: {job.get('company') or '(unknown)'}",
            f"Listing: {job.get('url') or ''}",
            f"Location: {job.get('location') or ''}",
            f"Pay (as listed): {job.get('pay') or 'not listed'}",
            f"Source: {job.get('source') or ''}",
            "",
            SSDI_NOTICE,
            "",
            "This is a draft only. It has not been sent.",
            "",
            "## Role summary (from the listing)",
            job.get("summary") or "(no summary saved)",
            "",
            "## Draft message",
            "Hello,",
            "",
            f"I am writing to apply for the {job.get('title') or 'listed'} role"
            f"{' at ' + job['company'] if job.get('company') else ''}.",
            "",
            notes,
            "",
            "Thank you for your time.",
            "",
        ]
    )


def _clip(text: str, limit: int = 800) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > limit:
        return text[: limit - 1] + "…"
    return text


def _fetch(url: str, headers: dict[str, str]) -> tuple[int, str]:
    with httpx.Client(follow_redirects=True, timeout=20.0) as client:
        response = client.get(url, headers=headers)
        return response.status_code, response.text
