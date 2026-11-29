#!/usr/bin/env bash
# One command to start the Universal MCP Agent.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -d .venv ]; then
  python3 -m venv .venv
  .venv/bin/pip install -r requirements.txt
fi

exec .venv/bin/python -m universal_mcp_agent "$@"
