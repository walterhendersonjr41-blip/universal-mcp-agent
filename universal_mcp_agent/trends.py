"""Trend spotting from public Google Trends RSS and optional YouTube Data API."""

from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from typing import Callable

import httpx

Fetcher = Callable[[str, dict[str, str]], str]


class Trends:
    def __init__(self, fetcher: Fetcher | None = None) -> None:
        self.fetcher = fetcher or _fetch_text

    def daily(self, geo: str = "US") -> str:
        geo = (geo or "US").upper()
        url = f"https://trends.google.com/trends/trendingsearches/daily/rss?geo={geo}"
        try:
            xml_text = self.fetcher(url, {"User-Agent": "universal-mcp-agent/0.1"})
        except Exception as exc:  # noqa: BLE001
            return f"ERROR: Google Trends request failed: {type(exc).__name__}: {exc}"
        items = _parse_rss(xml_text)
        youtube = self.youtube_popular(geo)
        lines = [f"Google Trends daily ({geo}):"]
        if not items:
            lines.append("(no items parsed from the public RSS feed)")
        for item in items[:15]:
            lines.append(f"- {item}")
        lines.append("")
        lines.append(youtube)
        return "\n".join(lines)

    def youtube_popular(self, region: str = "US") -> str:
        key = os.getenv("YOUTUBE_API_KEY", "").strip()
        if not key:
            return (
                "YouTube popular videos are off until YOUTUBE_API_KEY is set "
                "(free quota at https://console.cloud.google.com/)."
            )
        url = (
            "https://www.googleapis.com/youtube/v3/videos"
            f"?part=snippet,statistics&chart=mostPopular&regionCode={region}&maxResults=8&key={key}"
        )
        try:
            payload = self.fetcher(url, {"User-Agent": "universal-mcp-agent/0.1"})
        except Exception as exc:  # noqa: BLE001
            return f"YouTube popular request failed: {type(exc).__name__}: {exc}"
        try:
            import json

            data = json.loads(payload)
        except json.JSONDecodeError:
            return "YouTube API did not return JSON."
        if data.get("error"):
            return f"YouTube API error: {data['error']}"
        lines = [f"YouTube most popular ({region}):"]
        for item in data.get("items") or []:
            snippet = item.get("snippet") or {}
            title = snippet.get("title") or "(no title)"
            channel = snippet.get("channelTitle") or ""
            video_id = (item.get("id") or "")
            lines.append(f"- {title} — {channel} https://youtu.be/{video_id}")
        if len(lines) == 1:
            return "YouTube API returned no popular videos."
        return "\n".join(lines)


def _parse_rss(xml_text: str) -> list[str]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    titles = []
    for item in root.iter():
        tag = item.tag.split("}", 1)[-1]
        if tag == "title" and item.text and item.text.strip() not in {"Daily Search Trends", "Trending searches"}:
            # The channel title is first; skip it later if needed.
            titles.append(item.text.strip())
    # Drop the feed title if it is the first element.
    if titles and "trend" in titles[0].lower():
        titles = titles[1:]
    # De-duplicate while preserving order.
    seen = set()
    unique = []
    for title in titles:
        if title not in seen:
            seen.add(title)
            unique.append(title)
    return unique


def _fetch_text(url: str, headers: dict[str, str]) -> str:
    with httpx.Client(follow_redirects=True, timeout=20.0) as client:
        response = client.get(url, headers=headers)
        response.raise_for_status()
        return response.text
