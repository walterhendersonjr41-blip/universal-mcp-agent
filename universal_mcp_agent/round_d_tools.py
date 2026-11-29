"""Tools for jobs, the phone bridge, Kraken tracking, and grant applications."""

from __future__ import annotations

from typing import Any

from .grants import GrantFinder
from .jobs import JobBoard, SSDI_NOTICE
from .kraken_api import KrakenClient
from .phone_bridge import PhoneBridge


def _tool(name: str, description: str, properties: dict, required: list[str] | None = None) -> dict:
    params: dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        params["required"] = required
    return {"type": "function", "function": {"name": name, "description": description, "parameters": params}}


SPECS = [
    _tool("jobs_search", "Search public paid/tech job boards (Arbeitnow, Remotive) and save the listings.", {"query": {"type": "string"}, "limit": {"type": "integer"}}, ["query"]),
    _tool("jobs_saved", "List job listings already saved from a search.", {}),
    _tool("jobs_draft_application", "Draft a job application into the outbox. It is not sent.", {"id": {"type": "string"}, "notes": {"type": "string"}}, ["id"]),
    _tool("accept_job", "Accept a saved paid job. Waits for approval. May affect disability benefits.", {"id": {"type": "string"}}, ["id"]),
    _tool("phone_status", "Show whether texts and calls can go out through the owner's phone bridge.", {}),
    _tool("send_text", "Send a text from the owner's own phone after approval.", {"to": {"type": "string"}, "body": {"type": "string"}}, ["to", "body"]),
    _tool("place_call", "Place a call from the owner's own phone after approval.", {"to": {"type": "string"}}, ["to"]),
    _tool("kraken_status", "Show whether Kraken tracking is on, and whether it is read-only.", {}),
    _tool("kraken_balances", "Read Kraken account balances. Read-only. Does not trade.", {}),
    _tool("kraken_ticker", "Read a public Kraken ticker (for example XBTUSD).", {"pair": {"type": "string"}}),
    _tool("kraken_trade", "Place a Kraken trade. Waits for approval, and stays off until KRAKEN_ALLOW_TRADES is set.", {"pair": {"type": "string"}, "side": {"type": "string"}, "amount": {"type": "string"}, "price": {"type": "string"}}, ["pair", "side", "amount"]),
    _tool("grant_search", "Search Grants.gov for funding and save the listings privately.", {"query": {"type": "string"}, "limit": {"type": "integer"}}, ["query"]),
    _tool("grant_saved", "List saved grant listings.", {}),
    _tool("grant_draft_application", "Draft a grant application into the outbox. It is not submitted.", {"id": {"type": "string"}, "notes": {"type": "string"}}, ["id"]),
]


class RoundDTools:
    def __init__(self, *, jobs: JobBoard, phone: PhoneBridge, kraken: KrakenClient, grants: GrantFinder, outbox) -> None:
        self.jobs = jobs
        self.phone = phone
        self.kraken = kraken
        self.grants = grants
        self.outbox = outbox

    def openai_tools(self) -> list[dict[str, Any]]:
        return list(SPECS)

    def tool_names(self) -> set[str]:
        return {spec["function"]["name"] for spec in SPECS}

    def is_browser_tool(self, name: str) -> bool:
        return False

    async def call(self, name: str, arguments: dict[str, Any] | None) -> str:
        arguments = arguments or {}
        try:
            return await self._call(name, arguments)
        except Exception as exc:  # noqa: BLE001
            return f"ERROR: {type(exc).__name__}: {exc}"

    async def _call(self, name: str, arguments: dict[str, Any]) -> str:
        if name == "jobs_search":
            return self.jobs.search(arguments["query"], int(arguments.get("limit") or 8))
        if name == "jobs_saved":
            return self.jobs.list_saved()
        if name == "jobs_draft_application":
            return self.jobs.draft_application(arguments["id"], arguments.get("notes") or "", self.outbox)
        if name == "accept_job":
            return self.jobs.accept(arguments["id"])
        if name == "phone_status":
            return self.phone.status()["reason"]
        if name == "send_text":
            return self.phone.send_text(arguments["to"], arguments["body"])
        if name == "place_call":
            return self.phone.place_call(arguments["to"])
        if name == "kraken_status":
            return self.kraken.status()["reason"]
        if name == "kraken_balances":
            return self.kraken.balances()
        if name == "kraken_ticker":
            return self.kraken.ticker(arguments.get("pair") or "XBTUSD")
        if name == "kraken_trade":
            return self.kraken.trade(arguments["pair"], arguments["side"], arguments["amount"], arguments.get("price"))
        if name == "grant_search":
            return self.grants.search(arguments["query"], int(arguments.get("limit") or 8))
        if name == "grant_saved":
            return self.grants.list_saved()
        if name == "grant_draft_application":
            return self.grants.draft_application(arguments["id"], arguments.get("notes") or "", self.outbox)
        return f"ERROR: unknown tool {name}"


SSDI = SSDI_NOTICE
