from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from universal_mcp_agent import app as appmod
from tests.conftest import text_reply, tool_reply


@pytest.fixture
async def client(harness, monkeypatch):
    monkeypatch.setenv("DASHBOARD_TOKEN", "dash-token")
    appmod.runtime = harness["runtime"]
    transport = ASGITransport(app=appmod.app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    appmod.runtime = None


async def test_worker_api_accepts_active_key(client, harness):
    harness["llm"].replies = [text_reply("The workspace is empty.")]
    response = await client.post(
        "/v1/command",
        headers={"Authorization": "Bearer key-one"},
        json={"prompt": "look around"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "done"
    assert body["source"] == "controller-1"
    assert "empty" in body["reply"]


async def test_worker_api_rejects_revoked_and_extra_keys(client, harness):
    missing = await client.post(
        "/v1/command",
        json={"prompt": "hello"},
    )
    assert missing.status_code == 401

    third = await client.post(
        "/v1/command",
        headers={"Authorization": "Bearer key-three"},
        json={"prompt": "hello"},
    )
    assert third.status_code == 401

    # Owner revokes key-one; key-one then fails.
    login_fail_without_cookie = await client.post(
        "/api/keys/revoke",
        json={"key": "key-one"},
    )
    assert login_fail_without_cookie.status_code == 401

    await client.post("/api/login", json={"token": "dash-token"})
    revoked = await client.post("/api/keys/revoke", json={"key": "key-one"})
    assert revoked.status_code == 200
    blocked = await client.post(
        "/v1/command",
        headers={"Authorization": "Bearer key-one"},
        json={"prompt": "hello"},
    )
    assert blocked.status_code == 401


async def test_dashboard_chat_and_outbox(client, harness):
    await client.post("/api/login", json={"token": "dash-token"})
    harness["llm"].replies = [
        tool_reply("deliver_to_outbox", {"filename": "note.txt", "content": "pickup"}, "c1"),
        text_reply("It's in the outbox."),
    ]
    chat = await client.post("/api/chat", json={"message": "leave a note in the outbox"})
    assert chat.status_code == 200
    assert chat.json()["status"] == "done"
    listing = await client.get("/api/outbox")
    assert listing.status_code == 200
    names = [item["name"] for item in listing.json()["items"]]
    assert "note.txt" in names
    download = await client.get("/api/outbox/note.txt")
    assert download.status_code == 200
    assert download.content == b"pickup"


async def test_take_over_browser_and_model_picker(client, harness):
    await client.post("/api/login", json={"token": "dash-token"})
    paused = await client.post("/api/browser/takeover")
    assert paused.json()["browser_paused"] is True
    assert harness["agent"].browser_paused is True
    released = await client.post("/api/browser/release")
    assert released.json()["browser_paused"] is False
    changed = await client.post("/api/model", json={"model": "openai/gpt-4o-mini"})
    assert changed.json()["model"] == "openai/gpt-4o-mini"
    assert harness["agent"].model == "openai/gpt-4o-mini"


async def test_approval_queue_from_controller(client, harness):
    harness["llm"].replies = [
        tool_reply("mailer__send_email", {"to_email": "buyer@example.com", "body": "hi"}, "c1"),
        text_reply("Sent after approval."),
    ]
    command = await client.post(
        "/v1/command",
        headers={"Authorization": "Bearer key-two"},
        json={"prompt": "email the buyer"},
    )
    assert command.json()["status"] == "needs_approval"
    await client.post("/api/login", json={"token": "dash-token"})
    queue = await client.get("/api/approvals")
    pending = [row for row in queue.json()["approvals"] if row["status"] == "pending"]
    assert pending[0]["source"] == "controller-2"
    approved = await client.post(f"/api/approvals/{pending[0]['id']}/approve")
    assert approved.status_code == 200
    assert approved.json()["job"]["status"] == "done"
