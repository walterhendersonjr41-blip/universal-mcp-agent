"""Headless daily routine for GitHub Actions or a local cron. Harmless until enabled."""

from __future__ import annotations

import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")


def routine_enabled() -> bool:
    return os.getenv("ROUTINE_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"}


def is_eastern_morning_hour(hour: int = 8) -> bool:
    return datetime.now(EASTERN).hour == hour


async def run_routine(task: str = "auto") -> int:
    event = os.getenv("GITHUB_EVENT_NAME", "")
    if not routine_enabled():
        print("Routine is off. Set the ROUTINE_ENABLED repository secret to true to enable it. Nothing was run.")
        return 0
    if event == "schedule" and not is_eastern_morning_hour(8):
        print(
            f"Skipping: local time in America/New_York is {datetime.now(EASTERN).isoformat()}, "
            "not 8 AM. The workflow uses two UTC crons so this stays at 8 AM ET through DST."
        )
        return 0
    webhook = os.getenv("ROUTINE_WEBHOOK_URL", "").strip()
    if webhook:
        import httpx

        token = os.getenv("ROUTINE_WEBHOOK_TOKEN") or os.getenv("DASHBOARD_TOKEN") or ""
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        with httpx.Client(timeout=60.0) as client:
            response = client.post(webhook, headers=headers, json={"task": task or "morning"})
            print(f"Woke the agent at ROUTINE_WEBHOOK_URL: HTTP {response.status_code} {response.text[:500]}")
            return 0 if response.status_code < 500 else 1

    from .runtime import build_runtime

    runtime = await build_runtime(start_mcp=False)
    try:
        bits = []
        if task in {"auto", "watch", "all"}:
            bits.append(runtime.watchlist.check_all())
        if task in {"auto", "morning", "all"}:
            bits.append(runtime.morning.write_to_outbox())
        if task in {"auto", "trends", "all"}:
            bits.append(runtime.trends.daily())
        print("\n\n".join(bits))
        return 0
    finally:
        await runtime.close()


def main(argv: list[str] | None = None) -> int:
    import anyio

    args = argv if argv is not None else sys.argv[1:]
    task = "auto"
    if args:
        task = args[0]
    return anyio.run(run_routine, task)
