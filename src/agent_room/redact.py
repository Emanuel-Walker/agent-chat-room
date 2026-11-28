"""Strip secrets before anything is stored in the audit log."""

from __future__ import annotations

import re
from typing import Any

SENSITIVE_KEY = re.compile(
    r"(token|key|secret|password|authorization|bearer|credential|passwd)",
    re.IGNORECASE,
)
BEARER_IN_TEXT = re.compile(r"(?i)(bearer\s+)([A-Za-z0-9\-._~+/=]+)")
KEY_ASSIGN = re.compile(
    r"(?i)((?:token|key|secret|password|authorization)\s*[=:]\s*)([^\s,]+)"
)

REDACTED = "[redacted]"


def redact(value: Any) -> Any:
    if value is None or isinstance(value, (int, float, bool)):
        return value
    if isinstance(value, str):
        return _redact_text(value)
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            if isinstance(key, str) and SENSITIVE_KEY.search(key):
                out[key] = REDACTED
            else:
                out[key] = redact(item)
        return out
    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value]
    return _redact_text(str(value))


def _redact_text(text: str) -> str:
    text = BEARER_IN_TEXT.sub(lambda m: m.group(1) + REDACTED, text)
    text = KEY_ASSIGN.sub(lambda m: m.group(1) + REDACTED, text)
    return text
