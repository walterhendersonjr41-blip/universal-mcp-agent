"""Kraken cash/crypto tracking. Read-only by default; trades wait for approval and an explicit allow flag."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import time
import urllib.parse
from typing import Any, Callable

import httpx

Poster = Callable[[str, dict[str, str], dict[str, Any] | None, str], tuple[int, str]]


class KrakenClient:
    def __init__(self, poster: Poster | None = None) -> None:
        self.poster = poster or _request

    def status(self) -> dict[str, Any]:
        if not self._keys():
            return {
                "enabled": False,
                "mode": "off",
                "reason": (
                    "Kraken is off until KRAKEN_API_KEY and KRAKEN_API_SECRET are set. "
                    "With keys, the default is read-only (balances and tickers). "
                    "Trades also need approval and KRAKEN_ALLOW_TRADES=true."
                ),
            }
        if self.trades_allowed():
            return {
                "enabled": True,
                "mode": "trades-allowed",
                "reason": "Kraken keys are set and KRAKEN_ALLOW_TRADES is on. Every trade still waits for approval.",
            }
        return {
            "enabled": True,
            "mode": "read-only",
            "reason": "Kraken keys are set. Tracking is read-only. Trades stay off until KRAKEN_ALLOW_TRADES=true, and still need approval.",
        }

    def trades_allowed(self) -> bool:
        return os.getenv("KRAKEN_ALLOW_TRADES", "").strip().lower() in {"1", "true", "yes", "on"}

    def _keys(self) -> tuple[str, str] | None:
        key = os.getenv("KRAKEN_API_KEY", "").strip()
        secret = os.getenv("KRAKEN_API_SECRET", "").strip()
        if key and secret:
            return key, secret
        return None

    def ticker(self, pair: str = "XBTUSD") -> str:
        pair = (pair or "XBTUSD").strip().upper()
        status, text = self.poster(
            f"https://api.kraken.com/0/public/Ticker?pair={urllib.parse.quote(pair)}",
            {"User-Agent": "universal-mcp-agent/0.1"},
            None,
            "GET",
        )
        data = _parse(text)
        if status >= 400 or data.get("error"):
            return f"ERROR: Kraken ticker failed: {data.get('error') or text[:300]}"
        result = data.get("result") or {}
        if not result:
            return f"Kraken returned no ticker data for {pair}."
        lines = [f"Kraken ticker ({pair}):"]
        for name, row in result.items():
            last = (row.get("c") or [None])[0]
            bid = (row.get("b") or [None])[0]
            ask = (row.get("a") or [None])[0]
            lines.append(f"- {name}: last {last}, bid {bid}, ask {ask}")
        return "\n".join(lines)

    def balances(self) -> str:
        keys = self._keys()
        if not keys:
            return "ERROR: " + self.status()["reason"]
        data = self._private("/0/private/Balance", {})
        if data.get("error"):
            return f"ERROR: Kraken balance request failed: {data['error']}"
        result = data.get("result") or {}
        if not result:
            return "Kraken returned no balances (the account may be empty, or the key may lack the query permission)."
        lines = ["Kraken balances (read-only):"]
        for asset, amount in sorted(result.items()):
            try:
                value = float(amount)
            except (TypeError, ValueError):
                lines.append(f"- {asset}: {amount}")
                continue
            if value == 0:
                continue
            lines.append(f"- {asset}: {amount}")
        if len(lines) == 1:
            return "Kraken balances are all zero."
        return "\n".join(lines)

    def trade(self, pair: str, side: str, amount: str, price: str | None = None) -> str:
        """Place a trade. Call only after approval, and only when trades are allowed."""
        if not self._keys():
            return "ERROR: " + self.status()["reason"]
        if not self.trades_allowed():
            return "ERROR: Kraken trades are off. Set KRAKEN_ALLOW_TRADES=true after you understand the risk. Tracking stays read-only."
        pair = (pair or "").strip().upper()
        side = (side or "").strip().lower()
        amount = (amount or "").strip()
        if side not in {"buy", "sell"} or not pair or not amount:
            return "ERROR: trade needs a pair (for example XBTUSD), a side (buy or sell), and an amount."
        payload: dict[str, Any] = {"pair": pair, "type": side, "ordertype": "market", "volume": amount}
        if price:
            payload["ordertype"] = "limit"
            payload["price"] = price
        data = self._private("/0/private/AddOrder", payload)
        if data.get("error"):
            return f"ERROR: Kraken trade failed: {data['error']}"
        result = data.get("result") or {}
        txid = result.get("txid") or result.get("descr") or result
        return f"Kraken {payload['ordertype']} {side} of {amount} {pair} was submitted. Result: {txid}"

    def _private(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        keys = self._keys()
        if not keys:
            return {"error": ["missing keys"]}
        key, secret = keys
        nonce = str(int(time.time() * 1000))
        body = {"nonce": nonce, **payload}
        headers = {
            "API-Key": key,
            "API-Sign": _sign(path, body, secret, nonce),
            "User-Agent": "universal-mcp-agent/0.1",
        }
        try:
            status, text = self.poster("https://api.kraken.com" + path, headers, body, "POST")
        except Exception as exc:  # noqa: BLE001
            return {"error": [f"{type(exc).__name__}: {exc}"]}
        data = _parse(text)
        if status >= 400 and not data.get("error"):
            data["error"] = [f"HTTP {status}: {text[:200]}"]
        return data


def _sign(path: str, body: dict[str, Any], secret: str, nonce: str) -> str:
    postdata = urllib.parse.urlencode(body)
    encoded = (nonce + postdata).encode()
    message = path.encode() + hashlib.sha256(encoded).digest()
    mac = hmac.new(base64.b64decode(secret), message, hashlib.sha512)
    return base64.b64encode(mac.digest()).decode()


def _parse(text: str) -> dict[str, Any]:
    import json

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {"error": [text[:300]]}
    if not isinstance(data, dict):
        return {"error": ["unexpected Kraken payload"]}
    errors = data.get("error") or []
    if errors:
        data["error"] = errors
    return data


def _request(url: str, headers: dict[str, str], payload: dict[str, Any] | None, method: str) -> tuple[int, str]:
    with httpx.Client(follow_redirects=True, timeout=20.0) as client:
        if method.upper() == "GET":
            response = client.get(url, headers=headers)
        else:
            response = client.post(url, headers=headers, data=payload or {})
        return response.status_code, response.text
