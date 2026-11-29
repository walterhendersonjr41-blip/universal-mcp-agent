from __future__ import annotations

import json
from pathlib import Path

import pytest

from universal_mcp_agent.action_log import ActionLog
from universal_mcp_agent.approvals import ApprovalGate
from universal_mcp_agent.auth import AuthStore
from universal_mcp_agent.config import POLICY_PATH
from universal_mcp_agent.outbox import Outbox
from universal_mcp_agent.runtime import build_runtime


class Obj:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


def text_reply(text: str) -> Obj:
    return Obj(choices=[Obj(message=Obj(content=text, tool_calls=None))])


def tool_reply(name: str, arguments: dict, call_id: str = "call-1") -> Obj:
    function = Obj(name=name, arguments=json.dumps(arguments))
    return Obj(choices=[Obj(message=Obj(content="", tool_calls=[Obj(id=call_id, function=function)]))])


class ScriptedLLM:
    def __init__(self, replies: list[Obj]):
        self.replies = list(replies)
        self.calls: list[dict] = []

    async def __call__(self, **kwargs):
        self.calls.append(kwargs)
        if not self.replies:
            raise AssertionError("the fake model was asked for more replies than the test prepared")
        return self.replies.pop(0)


class MockMcp:
    def __init__(self, tools: dict[str, dict] | None = None, results: dict[str, str] | None = None):
        self._tools = tools or {
            "filesystem__read_file": {
                "description": "[filesystem] Read a file",
                "input_schema": {
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": ["path"],
                },
            },
            "mailer__send_email": {
                "description": "[mailer] Send an email",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "to_email": {"type": "string"},
                        "body": {"type": "string"},
                    },
                    "required": ["to_email", "body"],
                },
            },
            "playwright__browser_navigate": {
                "description": "[playwright] Open a web page",
                "input_schema": {
                    "type": "object",
                    "properties": {"url": {"type": "string"}},
                    "required": ["url"],
                },
            },
        }
        self.results = results or {}
        self.calls: list[tuple[str, dict]] = []
        self.failed: dict[str, str] = {}

    def openai_tools(self):
        return [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": meta["description"],
                    "parameters": meta["input_schema"],
                },
            }
            for name, meta in self._tools.items()
        ]

    def tool_names(self):
        return set(self._tools)

    def is_browser_tool(self, name: str) -> bool:
        return "playwright" in name or "browser" in name

    async def call(self, name: str, arguments: dict | None) -> str:
        arguments = arguments or {}
        self.calls.append((name, arguments))
        if name in self.results:
            return self.results[name]
        return f"mock-result:{name}:{json.dumps(arguments, sort_keys=True)}"


@pytest.fixture
def tmp_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("DASHBOARD_TOKEN", "dash-token")
    monkeypatch.setenv("WORKER_API_KEYS", "key-one,key-two,key-three")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    (tmp_path / "outbox").mkdir()
    (tmp_path / "workspace").mkdir()
    (tmp_path / "data").mkdir()
    return tmp_path


@pytest.fixture
async def harness(tmp_env: Path):
    outbox = Outbox(tmp_env / "outbox")
    mcp = MockMcp()
    llm = ScriptedLLM([])
    gate = ApprovalGate(POLICY_PATH, tmp_env / "data" / "approvals.json")
    action_log = ActionLog(tmp_env / "data" / "actions.jsonl")
    auth = AuthStore(
        keys=["key-one", "key-two", "key-three"],
        revoked_path=tmp_env / "data" / "revoked_keys.json",
    )
    runtime = await build_runtime(
        start_mcp=False,
        mcp_host=mcp,
        completer=llm,
        outbox=outbox,
        auth=auth,
        gate=gate,
        action_log=action_log,
        model="gemini/gemini-2.5-flash",
    )
    # build_runtime made its own agent; replace with the one we want to script,
    # or just use runtime and attach the same llm. Simpler: use runtime.agent
    # but we need the same ScriptedLLM already passed as completer.
    return {
        "path": tmp_env,
        "runtime": runtime,
        "agent": runtime.agent,
        "llm": llm,
        "mcp": runtime.mcp_host,
        "outbox": runtime.outbox,
        "auth": runtime.auth,
        "log": runtime.action_log,
    }
