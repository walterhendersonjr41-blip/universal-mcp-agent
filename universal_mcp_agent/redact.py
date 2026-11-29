"""Strip secrets from text before it is logged or shown in the tool log."""

from __future__ import annotations

import re
from typing import Any

_PATTERNS = [
    re.compile(r"(?i)(api[_-]?key|secret|password|passwd|token|authorization)(\s*[=:]\s*)([^\s,;\"']+)", re.I),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]+=*"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{10,}"),
    re.compile(r"\bgho_[A-Za-z0-9]{20,}"),
    re.compile(r"\bxai-[A-Za-z0-9]{10,}"),
]


def redact_text(text: str) -> str:
    if not text:
        return text
    out = text
    out = _PATTERNS[0].sub(r"\1\2[REDACTED]", out)
    for pattern in _PATTERNS[1:]:
        out = pattern.sub("[REDACTED]", out)
    return out


def redact_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        redacted = {}
        for key, item in value.items():
            if re.search(r"(?i)(api[_-]?key|secret|password|passwd|token|authorization|bearer)", str(key)):
                redacted[key] = "[REDACTED]"
            else:
                redacted[key] = redact_value(item)
        return redacted
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    return value
