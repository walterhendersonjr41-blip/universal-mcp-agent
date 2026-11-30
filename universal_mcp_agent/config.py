"""Paths and settings. Secrets come from the environment, never from git."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data")).resolve()
OUTBOX_DIR = Path(os.getenv("OUTBOX_DIR", ROOT / "outbox")).resolve()
WORKSPACE_DIR = Path(os.getenv("WORKSPACE_DIR", ROOT / "workspace")).resolve()
MCP_SERVERS_PATH = Path(os.getenv("MCP_SERVERS_PATH", ROOT / "mcp_servers.json")).resolve()
POLICY_PATH = Path(os.getenv("APPROVAL_POLICY_PATH", ROOT / "approval_policy.yaml")).resolve()
ACTION_LOG_PATH = Path(os.getenv("ACTION_LOG_PATH", DATA_DIR / "actions.jsonl")).resolve()
REVOKED_KEYS_PATH = Path(os.getenv("REVOKED_KEYS_PATH", DATA_DIR / "revoked_keys.json")).resolve()
APPROVALS_PATH = Path(os.getenv("APPROVALS_PATH", DATA_DIR / "approvals.json")).resolve()
CONVERSATIONS_DIR = Path(os.getenv("CONVERSATIONS_DIR", DATA_DIR / "conversations")).resolve()
VAULT_PATH = Path(os.getenv("VAULT_PATH", DATA_DIR / "vault.enc")).resolve()
SIGNATURES_DIR = Path(os.getenv("SIGNATURES_DIR", DATA_DIR / "signatures")).resolve()

DEFAULT_MODEL = os.getenv("LLM_MODEL", "gemini/gemini-2.5-flash")
IMAGE_MODEL = os.getenv("IMAGE_MODEL", "openrouter/google/gemini-2.5-flash-image")
SECOND_OPINION_MODEL = os.getenv("SECOND_OPINION_MODEL", "").strip()
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8080"))
MAX_CONTROLLERS = int(os.getenv("MAX_CONTROLLERS", "2"))
MAX_TOOL_ROUNDS = int(os.getenv("MAX_TOOL_ROUNDS", "12"))

# Common LiteLLM model strings shown in the dashboard picker.
KNOWN_MODELS = [
    "gemini/gemini-2.5-flash",
    "gemini/gemini-2.0-flash",
    "openai/gpt-4o-mini",
    "anthropic/claude-sonnet-4-5",
    "xai/grok-4-fast",
    "openrouter/qwen/qwen-2.5-72b-instruct",
]


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
    WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
    CONVERSATIONS_DIR.mkdir(parents=True, exist_ok=True)
    SIGNATURES_DIR.mkdir(parents=True, exist_ok=True)


def worker_api_keys_from_env() -> list[str]:
    raw = os.getenv("WORKER_API_KEYS", "").strip()
    if not raw:
        single = os.getenv("WORKER_API_KEY", "").strip()
        raw = single
    keys = [part.strip() for part in raw.split(",") if part.strip()]
    # Preserve order, drop duplicates.
    seen: set[str] = set()
    unique: list[str] = []
    for key in keys:
        if key not in seen:
            seen.add(key)
            unique.append(key)
    return unique


def dashboard_token() -> str:
    return os.getenv("DASHBOARD_TOKEN", "").strip()
