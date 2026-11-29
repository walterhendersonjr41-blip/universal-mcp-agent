"""Gmail drafts through the official Gmail API. Off until OAuth is connected."""

from __future__ import annotations

import base64
import json
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Callable


SCOPES = ["https://www.googleapis.com/auth/gmail.compose"]


class GmailDrafts:
    def __init__(self, data_dir: Path, api: Callable[..., Any] | None = None) -> None:
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.creds_path = data_dir / "gmail-client.json"
        self.token_path = data_dir / "gmail-token.json"
        self.api = api  # injectable for tests: api("drafts.create", body=...)

    def status(self) -> dict[str, Any]:
        if self.api is not None:
            return {"connected": True, "reason": "using a test or injected Gmail client"}
        if self.token_path.is_file():
            return {"connected": True, "reason": "OAuth token is saved. Drafts can be created."}
        if self.creds_path.is_file():
            return {
                "connected": False,
                "reason": "Gmail OAuth client is present, but no token yet. Run gmail_connect and finish the Google sign-in.",
            }
        return {
            "connected": False,
            "reason": (
                "Gmail drafts are off. Save a Google OAuth desktop client JSON as data/gmail-client.json "
                "(from Google Cloud Console, Gmail API, compose scope), then run gmail_connect."
            ),
        }

    def connect_instructions(self) -> str:
        status = self.status()
        if status["connected"] and self.api is None and self.token_path.is_file():
            return "Gmail is already connected."
        if not self.creds_path.is_file() and self.api is None:
            return status["reason"]
        try:
            from google_auth_oauthlib.flow import InstalledAppFlow
        except ImportError:
            return "ERROR: install google-auth-oauthlib and google-api-python-client to connect Gmail."
        flow = InstalledAppFlow.from_client_secrets_file(str(self.creds_path), SCOPES)
        creds = flow.run_local_server(port=0, open_browser=False)
        self.token_path.write_text(creds.to_json(), encoding="utf-8")
        return "Gmail connected. The token is saved privately in the data folder, not in git."

    def _service(self):
        if self.api is not None:
            return None
        if not self.token_path.is_file():
            raise RuntimeError(self.status()["reason"])
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        creds = Credentials.from_authorized_user_file(str(self.token_path), SCOPES)
        return build("gmail", "v1", credentials=creds, cache_discovery=False)

    def create_draft(self, to: str, subject: str, body: str, sender: str | None = None) -> str:
        if not self.status()["connected"]:
            return "ERROR: " + self.status()["reason"]
        message = EmailMessage()
        message["To"] = to
        message["Subject"] = subject
        if sender:
            message["From"] = sender
        message.set_content(body)
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
        payload = {"message": {"raw": raw}}
        if self.api is not None:
            result = self.api("drafts.create", body=payload)
        else:
            service = self._service()
            result = service.users().drafts().create(userId="me", body=payload).execute()
        draft_id = (result or {}).get("id") or ""
        return f"Created Gmail draft {draft_id or '(id not returned)'} to {to} with subject '{subject}'. It has not been sent."
