"""Send texts and place calls through the owner's own phone via a free bridge.

The default path is a webhook the phone already listens to (Tasker, MacroDroid,
HTTP Request Shortcuts, or an SMS-gateway app) or kdeconnect-cli on the same
network. Twilio is an optional paid backup and stays off until it is chosen
and its credentials are set. Every send or call must still pass the approval
gate before this module is invoked.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from typing import Any, Callable
from urllib.parse import urlparse

import httpx

Runner = Callable[..., subprocess.CompletedProcess]
Poster = Callable[[str, dict[str, str], dict[str, Any]], tuple[int, str]]


class PhoneBridge:
    def __init__(self, runner: Runner | None = None, poster: Poster | None = None) -> None:
        self.runner = runner or _run
        self.poster = poster or _post

    def status(self) -> dict[str, Any]:
        backend = self._backend()
        if backend == "webhook":
            return {
                "enabled": True,
                "backend": "webhook",
                "reason": (
                    "Calls and texts will go through the owner's phone via the "
                    "PHONE_BRIDGE_WEBHOOK_URL endpoint after approval."
                ),
            }
        if backend == "kdeconnect":
            device = os.getenv("KDECONNECT_DEVICE", "").strip() or "(default paired device)"
            return {
                "enabled": True,
                "backend": "kdeconnect",
                "reason": f"KDE Connect is available. Texts will be sent from the paired phone ({device}) after approval.",
            }
        if backend == "twilio":
            return {
                "enabled": True,
                "backend": "twilio",
                "reason": "Twilio backup is on (PHONE_BRIDGE_BACKEND=twilio). Calls and texts still wait for approval.",
            }
        return {
            "enabled": False,
            "backend": "off",
            "reason": (
                "The phone bridge is off. Pair your phone with a free bridge and set "
                "PHONE_BRIDGE_WEBHOOK_URL, or install KDE Connect (kdeconnect-cli). "
                "Twilio is an optional paid backup and stays off unless you set "
                "PHONE_BRIDGE_BACKEND=twilio and the Twilio credentials. "
                "See docs/PHONE_BRIDGE.md."
            ),
        }

    def _backend(self) -> str:
        chosen = os.getenv("PHONE_BRIDGE_BACKEND", "auto").strip().lower() or "auto"
        if chosen == "off":
            return "off"
        if chosen == "twilio":
            return "twilio" if _twilio_ready() else "off"
        if chosen in {"webhook", "auto"} and os.getenv("PHONE_BRIDGE_WEBHOOK_URL", "").strip():
            return "webhook"
        if chosen in {"kdeconnect", "kde", "auto"} and (
            self.runner is not _run or shutil.which("kdeconnect-cli")
        ):
            # In tests the runner is injected; still require an explicit backend or a dummy env?
            if chosen in {"kdeconnect", "kde"}:
                return "kdeconnect"
            if shutil.which("kdeconnect-cli"):
                return "kdeconnect"
        if chosen == "twilio" or (chosen == "auto" and _twilio_ready() and os.getenv("PHONE_BRIDGE_ALLOW_TWILIO", "").strip().lower() in {"1", "true", "yes", "on"}):
            return "twilio"
        return "off"

    def send_text(self, to: str, body: str) -> str:
        to = (to or "").strip()
        body = (body or "").strip()
        if not to or not body:
            return "ERROR: a phone number and a message body are required."
        backend = self._backend()
        if backend == "off":
            return "ERROR: " + self.status()["reason"]
        if backend == "webhook":
            return self._webhook("send_text", to=to, body=body)
        if backend == "kdeconnect":
            return self._kde_sms(to, body)
        if backend == "twilio":
            return self._twilio_sms(to, body)
        return f"ERROR: unknown phone backend {backend}"

    def place_call(self, to: str) -> str:
        to = (to or "").strip()
        if not to:
            return "ERROR: a phone number is required."
        backend = self._backend()
        if backend == "off":
            return "ERROR: " + self.status()["reason"]
        if backend == "webhook":
            return self._webhook("place_call", to=to)
        if backend == "kdeconnect":
            return (
                "ERROR: KDE Connect can send texts from this computer, but it cannot reliably "
                "place a voice call. Set PHONE_BRIDGE_WEBHOOK_URL to a phone app that can open "
                "the dialer (see docs/PHONE_BRIDGE.md)."
            )
        if backend == "twilio":
            return self._twilio_call(to)
        return f"ERROR: unknown phone backend {backend}"

    def _webhook(self, action: str, **payload: str) -> str:
        url = os.getenv("PHONE_BRIDGE_WEBHOOK_URL", "").strip()
        if not url:
            return "ERROR: PHONE_BRIDGE_WEBHOOK_URL is not set."
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            return "ERROR: PHONE_BRIDGE_WEBHOOK_URL must be an http(s) URL."
        token = os.getenv("PHONE_BRIDGE_WEBHOOK_TOKEN", "").strip()
        headers = {"Content-Type": "application/json", "User-Agent": "universal-mcp-agent/0.1"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        body = {"action": action, **payload}
        try:
            status, text = self.poster(url, headers, body)
        except Exception as exc:  # noqa: BLE001
            return f"ERROR: phone webhook failed ({type(exc).__name__}: {exc})"
        if status >= 400:
            return f"ERROR: phone webhook returned HTTP {status}: {text[:300]}"
        verb = "Text handed to your phone" if action == "send_text" else "Call request handed to your phone"
        return f"{verb} via the phone-bridge webhook (HTTP {status}). The agent did not use Twilio."

    def _kde_sms(self, to: str, body: str) -> str:
        device = os.getenv("KDECONNECT_DEVICE", "").strip()
        command = ["kdeconnect-cli", "--send-sms", body, "--destination", to]
        if device:
            command.extend(["-d", device])
        result = self.runner(command, timeout=30)
        if result.returncode != 0:
            return f"ERROR: kdeconnect-cli failed: {(result.stderr or result.stdout or 'no output')[-400:]}"
        return f"Text handed to your phone through KDE Connect, to {to}."

    def _twilio_sms(self, to: str, body: str) -> str:
        sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
        token = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
        source = os.getenv("TWILIO_FROM", "").strip()
        if not (sid and token and source):
            return "ERROR: Twilio backup is selected, but TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, or TWILIO_FROM is missing."
        url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
        # Basic auth is attached as a header by the default poster? We'll encode in URL userinfo-free via header.
        import base64

        headers = {
            "Authorization": "Basic " + base64.b64encode(f"{sid}:{token}".encode()).decode(),
            "Content-Type": "application/x-www-form-urlencoded",
        }
        payload = {"To": to, "From": source, "Body": body, "_form": "1"}
        try:
            status, text = self.poster(url, headers, payload)
        except Exception as exc:  # noqa: BLE001
            return f"ERROR: Twilio SMS failed ({type(exc).__name__}: {exc})"
        if status >= 400:
            return f"ERROR: Twilio SMS returned HTTP {status}: {text[:300]}"
        return f"Text sent with the Twilio backup to {to}."

    def _twilio_call(self, to: str) -> str:
        sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
        token = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
        source = os.getenv("TWILIO_FROM", "").strip()
        twiml = os.getenv("TWILIO_CALL_TWIML_URL", "").strip()
        if not (sid and token and source and twiml):
            return (
                "ERROR: Twilio voice needs TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM, "
                "and TWILIO_CALL_TWIML_URL (a URL that returns TwiML)."
            )
        import base64

        url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json"
        headers = {
            "Authorization": "Basic " + base64.b64encode(f"{sid}:{token}".encode()).decode(),
            "Content-Type": "application/x-www-form-urlencoded",
        }
        payload = {"To": to, "From": source, "Url": twiml, "_form": "1"}
        try:
            status, text = self.poster(url, headers, payload)
        except Exception as exc:  # noqa: BLE001
            return f"ERROR: Twilio call failed ({type(exc).__name__}: {exc})"
        if status >= 400:
            return f"ERROR: Twilio call returned HTTP {status}: {text[:300]}"
        return f"Call placed with the Twilio backup to {to}."


def _twilio_ready() -> bool:
    return bool(
        os.getenv("TWILIO_ACCOUNT_SID", "").strip()
        and os.getenv("TWILIO_AUTH_TOKEN", "").strip()
        and os.getenv("TWILIO_FROM", "").strip()
    )


def _run(command: list[str], timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)


def _post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, str]:
    with httpx.Client(follow_redirects=True, timeout=20.0) as client:
        if payload.get("_form") == "1" or headers.get("Content-Type", "").endswith("x-www-form-urlencoded"):
            data = {k: v for k, v in payload.items() if k != "_form"}
            response = client.post(url, headers=headers, data=data)
        else:
            response = client.post(url, headers=headers, json=payload)
        return response.status_code, response.text
