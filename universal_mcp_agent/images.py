"""Make pictures from a text description, using an OpenRouter image model.

The finished picture lands in the outbox, like any other finished work.
The model is IMAGE_MODEL (default openrouter/google/gemini-2.5-flash-image);
it needs OPENROUTER_API_KEY in the environment, which LiteLLM reads itself.
"""

from __future__ import annotations

import base64
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import httpx

from .config import IMAGE_MODEL
from .outbox import Outbox

SAFE_NAME = re.compile(r"^[A-Za-z0-9._-][A-Za-z0-9._ -]{0,120}$")
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"


def _default_image_fn(model: str, prompt: str) -> bytes:
    """Call the image model through LiteLLM and return raw image bytes."""
    from litellm import image_generation

    response = image_generation(model=model, prompt=prompt)
    data = response.data[0]
    b64 = getattr(data, "b64_json", None)
    if b64:
        return base64.b64decode(b64)
    url = getattr(data, "url", None)
    if url:
        with httpx.Client(timeout=120) as client:
            reply = client.get(url)
            reply.raise_for_status()
            return reply.content
    raise ValueError("image model returned neither image data nor a URL")


class Images:
    def __init__(
        self,
        workspace: Path,
        outbox: Outbox | None = None,
        *,
        model: str | None = None,
        image_fn: Callable[[str, str], bytes] | None = None,
    ) -> None:
        self.workspace = Path(workspace)
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.outbox = outbox
        self.model = (model or IMAGE_MODEL).strip()
        self.image_fn = image_fn or _default_image_fn

    def _filename(self, filename: str | None) -> str:
        raw = (filename or "").strip()
        if not raw:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            return f"picture-{stamp}.png"
        name = Path(raw).name
        if not SAFE_NAME.match(name) or name in {".", ".."}:
            raise ValueError("unsafe picture filename")
        if "." not in name:
            name += ".png"
        return name

    @staticmethod
    def _fix_extension(name: str, raw: bytes) -> str:
        stem, _, ext = name.rpartition(".")
        if raw.startswith(JPEG_MAGIC) and ext.lower() == "png":
            return f"{stem}.jpg"
        if raw.startswith(PNG_MAGIC) and ext.lower() in {"jpg", "jpeg"}:
            return f"{stem}.png"
        return name

    def generate(self, prompt: str, filename: str | None = None) -> str:
        prompt = (prompt or "").strip()
        if not prompt:
            return "ERROR: describe the picture you want first"
        try:
            name = self._filename(filename)
        except ValueError as exc:
            return f"ERROR: {exc}"
        raw = self.image_fn(self.model, prompt)
        if not raw:
            return "ERROR: the image model returned an empty picture"
        name = self._fix_extension(name, raw)
        tmp = self.workspace / name
        tmp.write_bytes(raw)
        if self.outbox is not None:
            meta = self.outbox.deliver_file(tmp, name)
            return f"Saved picture to the outbox: {meta['name']} ({meta['size']} bytes)"
        return f"Saved picture: {tmp}"
