"""Start the dashboard and worker API, or run as an MCP stdio server."""

from __future__ import annotations

import argparse
import logging
import os
import secrets
import sys

import uvicorn

from .config import HOST, PORT, dashboard_token, ensure_dirs

log = logging.getLogger(__name__)


def _ensure_dashboard_token() -> None:
    if dashboard_token():
        return
    # A local one-run token so the dashboard is never wide open by accident.
    token = secrets.token_urlsafe(24)
    os.environ["DASHBOARD_TOKEN"] = token
    print(f"No DASHBOARD_TOKEN set. Using a one-run token:\n  {token}\n", file=sys.stderr)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Universal MCP Agent")
    parser.add_argument("command", nargs="?", default="serve", choices=["serve", "mcp"])
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    ensure_dirs()

    if args.command == "mcp":
        from .runtime import build_runtime
        import anyio

        async def run_mcp() -> None:
            runtime = await build_runtime()
            try:
                await runtime.mcp_server.run_stdio_async()
            finally:
                await runtime.close()

        anyio.run(run_mcp)
        return

    _ensure_dashboard_token()
    uvicorn.run(
        "universal_mcp_agent.app:app",
        host=args.host,
        port=args.port,
        factory=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()
