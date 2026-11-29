from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from universal_mcp_agent.approvals import ApprovalGate
from universal_mcp_agent.config import POLICY_PATH
from universal_mcp_agent.grants import GrantFinder
from universal_mcp_agent.jobs import JobBoard, SSDI_NOTICE
from universal_mcp_agent.kraken_api import KrakenClient
from universal_mcp_agent.outbox import Outbox
from universal_mcp_agent.phone_bridge import PhoneBridge
from universal_mcp_agent.round_d_tools import RoundDTools


def test_job_search_draft_and_accept(tmp_path: Path):
    arbeitnow = {
        "data": [
            {
                "title": "Python backend developer",
                "company_name": "Acme Labs",
                "url": "https://example.com/jobs/python",
                "description": "Build APIs.",
                "remote": True,
                "tags": ["python", "backend"],
            }
        ]
    }
    remotive = {"jobs": []}

    def fetcher(url, headers):
        if "arbeitnow" in url:
            return 200, json.dumps(arbeitnow)
        return 200, json.dumps(remotive)

    board = JobBoard(tmp_path / "jobs.json", fetcher=fetcher)
    found = board.search("python", limit=5)
    assert "Python backend developer" in found
    assert "Acme Labs" in found
    assert "SSDI" in found
    job_id = board.list_items()[0]["id"]
    outbox = Outbox(tmp_path / "outbox")
    drafted = board.draft_application(job_id[:8], "I have built similar APIs.", outbox)
    assert "outbox" in drafted
    assert "has not been sent" in drafted
    names = [item["name"] for item in outbox.list_items()]
    assert any(name.startswith("job-application-") for name in names)
    accepted = board.accept(job_id[:8])
    assert "accepted" in accepted.lower()
    assert board.get(job_id)["status"] == "accepted"


def test_phone_bridge_webhook_and_off(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("PHONE_BRIDGE_WEBHOOK_URL", raising=False)
    monkeypatch.delenv("PHONE_BRIDGE_BACKEND", raising=False)
    monkeypatch.delenv("PHONE_BRIDGE_ALLOW_TWILIO", raising=False)
    monkeypatch.delenv("TWILIO_ACCOUNT_SID", raising=False)
    off = PhoneBridge()
    assert off.status()["enabled"] is False
    assert "off" in off.send_text("+15551212", "hi").lower()

    posts = []

    def poster(url, headers, payload):
        posts.append((url, headers, payload))
        return 200, "ok"

    monkeypatch.setenv("PHONE_BRIDGE_WEBHOOK_URL", "https://phone.example/bridge")
    monkeypatch.setenv("PHONE_BRIDGE_WEBHOOK_TOKEN", "bridge-secret")
    monkeypatch.setenv("PHONE_BRIDGE_BACKEND", "webhook")
    bridge = PhoneBridge(poster=poster)
    text = bridge.send_text("+15551234567", "Hello from the agent")
    assert "handed to your phone" in text.lower()
    assert "Twilio" in text  # mentions it did not use Twilio
    assert posts[0][0] == "https://phone.example/bridge"
    assert posts[0][1]["Authorization"] == "Bearer bridge-secret"
    assert posts[0][2]["action"] == "send_text"
    call = bridge.place_call("+15551234567")
    assert "Call request handed to your phone" in call
    assert posts[1][2]["action"] == "place_call"

    # Twilio stays unused in auto mode even if credentials are present.
    posts.clear()
    monkeypatch.setenv("PHONE_BRIDGE_BACKEND", "auto")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "ACxxxx")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "secret")
    monkeypatch.setenv("TWILIO_FROM", "+15550001111")
    auto = PhoneBridge(poster=poster)
    assert auto.status()["backend"] == "webhook"
    auto.send_text("+15551234567", "still webhook")
    assert "twilio.com" not in posts[0][0]


def test_phone_bridge_kdeconnect(monkeypatch):
    calls = []

    def runner(cmd, timeout=30):
        calls.append(cmd)
        return SimpleNamespace(returncode=0, stdout="sent", stderr="")

    monkeypatch.delenv("PHONE_BRIDGE_WEBHOOK_URL", raising=False)
    monkeypatch.setenv("PHONE_BRIDGE_BACKEND", "kdeconnect")
    monkeypatch.setenv("KDECONNECT_DEVICE", "phone-id")
    bridge = PhoneBridge(runner=runner)
    text = bridge.send_text("+15551234567", "Hi")
    assert "KDE Connect" in text
    assert calls[0][:3] == ["kdeconnect-cli", "--send-sms", "Hi"]
    assert "cannot reliably" in bridge.place_call("+15551234567").lower()


def test_kraken_readonly_default_and_gated_trade(monkeypatch):
    requests = []

    def poster(url, headers, payload, method):
        requests.append((url, headers, payload, method))
        if "Ticker" in url:
            return 200, json.dumps({"error": [], "result": {"XXBTZUSD": {"c": ["100"], "b": ["99"], "a": ["101"]}}})
        if url.endswith("/0/private/Balance"):
            return 200, json.dumps({"error": [], "result": {"XXBT": "0.5", "ZUSD": "0.0"}})
        if url.endswith("/0/private/AddOrder"):
            return 200, json.dumps({"error": [], "result": {"txid": ["ABCD-1"]}})
        return 404, "{}"

    monkeypatch.delenv("KRAKEN_API_KEY", raising=False)
    monkeypatch.delenv("KRAKEN_API_SECRET", raising=False)
    monkeypatch.delenv("KRAKEN_ALLOW_TRADES", raising=False)
    off = KrakenClient(poster=poster)
    assert off.status()["enabled"] is False
    assert "off" in off.balances().lower()

    # Valid-looking dummy secret (base64). Not a real key.
    monkeypatch.setenv("KRAKEN_API_KEY", "key-for-tests")
    monkeypatch.setenv("KRAKEN_API_SECRET", "c2VjcmV0c2VjcmV0c2VjcmV0c2VjcmV0c2VjcmV0c2VjcmV0c2VjcmV0c2U=")
    client = KrakenClient(poster=poster)
    assert client.status()["mode"] == "read-only"
    ticker = client.ticker("XBTUSD")
    assert "last 100" in ticker
    balances = client.balances()
    assert "XXBT: 0.5" in balances
    blocked = client.trade("XBTUSD", "buy", "0.01")
    assert "KRAKEN_ALLOW_TRADES" in blocked
    assert not any(item[0].endswith("/0/private/AddOrder") for item in requests)

    monkeypatch.setenv("KRAKEN_ALLOW_TRADES", "true")
    allowed = KrakenClient(poster=poster)
    result = allowed.trade("XBTUSD", "buy", "0.01")
    assert "ABCD-1" in result
    assert any(item[0].endswith("/0/private/AddOrder") for item in requests)


def test_grant_search_and_draft(tmp_path: Path):
    payload = {
        "oppHits": [
            {
                "id": "123456",
                "opportunityTitle": "Community invention fund",
                "agencyName": "Example Agency",
                "synopsis": "Support for inventors.",
            }
        ]
    }

    def fetcher(url, headers, body):
        assert "grants.gov" in url
        return 200, json.dumps(payload)

    finder = GrantFinder(tmp_path / "grants.json", fetcher=fetcher)
    found = finder.search("invention")
    assert "Community invention fund" in found
    grant_id = finder._items[0]["id"]
    outbox = Outbox(tmp_path / "outbox")
    drafted = finder.draft_application(grant_id[:8], "Our project builds tools for inventors.", outbox)
    assert "has not been submitted" in drafted
    text = (tmp_path / "outbox" / f"grant-application-{grant_id[:8]}.md").read_text(encoding="utf-8")
    assert "draft only" in text.lower()


def test_round_d_approvals(tmp_path: Path):
    gate = ApprovalGate(POLICY_PATH, tmp_path / "approvals.json")
    assert gate.required_rule("send_text", {"to": "+1555", "body": "hi"}) is not None
    assert gate.required_rule("place_call", {"to": "+1555"}) is not None
    assert gate.required_rule("accept_job", {"id": "abc"}) is not None
    assert gate.required_rule("kraken_trade", {"pair": "XBTUSD", "side": "buy", "amount": "0.01"}) is not None
    assert gate.required_rule("jobs_search", {"query": "python"}) is None
    assert gate.required_rule("jobs_draft_application", {"id": "abc"}) is None
    assert gate.required_rule("grant_draft_application", {"id": "abc"}) is None
    assert gate.required_rule("kraken_balances", {}) is None


@pytest.mark.asyncio
async def test_round_d_tools_status_off(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("PHONE_BRIDGE_WEBHOOK_URL", raising=False)
    monkeypatch.delenv("PHONE_BRIDGE_BACKEND", raising=False)
    monkeypatch.delenv("KRAKEN_API_KEY", raising=False)
    tools = RoundDTools(
        jobs=JobBoard(tmp_path / "jobs.json", fetcher=lambda url, headers: (200, '{"data":[]}')),
        phone=PhoneBridge(),
        kraken=KrakenClient(),
        grants=GrantFinder(tmp_path / "g.json", fetcher=lambda url, headers, body: (200, '{"oppHits":[]}')),
        outbox=Outbox(tmp_path / "out"),
    )
    phone = await tools.call("phone_status", {})
    assert "off" in phone.lower()
    kraken = await tools.call("kraken_status", {})
    assert "off" in kraken.lower()
    jobs = await tools.call("jobs_search", {"query": "none"})
    assert SSDI_NOTICE.split(":")[0] in jobs or "SSDI" in jobs
