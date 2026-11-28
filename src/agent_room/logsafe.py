"""Keep secrets out of every log line.

Why: the old UI sent the room token as ?token=..., and uvicorn's access log
wrote it into the journal. This filter cleans each record before any handler
formats it, so a token cannot be logged no matter where it comes from.
"""

from __future__ import annotations

import logging
import re

from agent_room.redact import BEARER_IN_TEXT, REDACTED

# A query parameter whose name looks secret, like ?token=..., &api_key=..., &auth=...
SECRET_QUERY_PARAM = re.compile(
    r"([?&][^=&\s\"]*(?:token|key|secret|password|passwd|auth)[^=&\s\"]*=)[^&\s\"]*",
    re.IGNORECASE,
)

# Plain text like "token: abc" or "password=abc". Stops at & so a URL keeps its other params.
SECRET_ASSIGN = re.compile(
    r"(?i)((?:token|secret|password|passwd|authorization)\s*[=:]\s*)([^\s,&\"']+)"
)

PROTECTED_LOGGERS = ("uvicorn", "uvicorn.access", "uvicorn.error", "agent_room", "fastapi")


def clean(text: str, secrets: tuple[str, ...]) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, REDACTED)
    text = SECRET_QUERY_PARAM.sub(lambda m: m.group(1) + REDACTED, text)
    text = BEARER_IN_TEXT.sub(lambda m: m.group(1) + REDACTED, text)
    return SECRET_ASSIGN.sub(lambda m: m.group(1) + REDACTED, text)


class SecretLogFilter(logging.Filter):
    def __init__(self, secrets: tuple[str, ...]) -> None:
        super().__init__()
        self.secrets = tuple(s for s in secrets if s)

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = clean(record.msg, self.secrets)
        if isinstance(record.args, tuple):
            record.args = tuple(
                clean(arg, self.secrets) if isinstance(arg, str) else arg for arg in record.args
            )
        elif isinstance(record.args, dict):
            record.args = {
                k: clean(v, self.secrets) if isinstance(v, str) else v for k, v in record.args.items()
            }
        return True


def install_log_filters(*secrets: str) -> None:
    """Attach one SecretLogFilter to each server logger, replacing any older one."""
    for name in PROTECTED_LOGGERS:
        logger = logging.getLogger(name)
        for old in [f for f in logger.filters if isinstance(f, SecretLogFilter)]:
            logger.removeFilter(old)
        logger.addFilter(SecretLogFilter(secrets))
