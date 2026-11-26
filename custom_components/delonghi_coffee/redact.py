"""Logging & diagnostics redaction helpers for De'Longhi Coffee Lounge."""

from __future__ import annotations

import contextlib
import logging
import re
import traceback

_MAX_LEN = 65536
_TRUNCATED = "...[TRUNCATED]"

_JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")
_TOKEN_RE = re.compile(
    r"(sessionToken|sessionSecret|oauth_token|AuthToken|id_token|access_token|refresh_token)"
    r"[\"']?\s*[:=]\s*[\"']?[\w.+/=-]{8,}"
)
_SECRET_KV_RE = re.compile(
    r"(?i)\b(password|passwd|passphrase|secret|pairingCode|pin)"
    r"(?:\s*[:=]\s*|\s+)(?:\"[^\"]{4,}\"|'[^']{4,}'|[^\s\"',;&]{4,})"
)
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*")


def mask_email(email: object) -> str:
    """Mask an email address for logs/errors: e***4@***.com."""
    local, sep, domain = str(email).partition("@")
    if not sep:
        return "***" if local else ""
    masked_local = "*" * len(local) if len(local) <= 2 else f"{local[0]}***{local[-1]}"
    labels = domain.split(".")
    if len(labels) <= 1:
        masked_domain = domain
    else:
        masked_domain = ".".join(["***"] * (len(labels) - 1) + [labels[-1]])
    return f"{masked_local}@{masked_domain}"


def mask_serial(serial: object) -> str:
    """Mask a serial or machine identifier, keeping only the last 4 chars."""
    text = str(serial)
    if len(text) <= 4:
        return "****"
    return "*" * (len(text) - 4) + text[-4:]


def sanitize_text(text: object) -> str:
    """Scrub tokens, secrets, passwords, and emails from free-form text."""
    msg = text if isinstance(text, str) else str(text)
    if len(msg) > _MAX_LEN:
        msg = msg[: _MAX_LEN - len(_TRUNCATED)] + _TRUNCATED
    msg = _JWT_RE.sub("***JWT***", msg)
    msg = _TOKEN_RE.sub(r"\1=***", msg)
    msg = _SECRET_KV_RE.sub(lambda m: f"{m.group(1)}=***", msg)
    msg = _EMAIL_RE.sub(lambda m: mask_email(m.group(0)), msg)
    return msg


class SanitizeFilter(logging.Filter):
    """Apply sanitize_text() to every log record message and traceback."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001
            return True
        record.msg = sanitize_text(message)
        record.args = None
        if record.exc_info:
            with contextlib.suppress(Exception):
                record.exc_text = sanitize_text(
                    "".join(traceback.format_exception(*record.exc_info))
                ).rstrip("\n")
        return True


def get_logger(name: str) -> logging.Logger:
    """Return a module logger protected by SanitizeFilter."""
    logger = logging.getLogger(name)
    if not any(isinstance(f, SanitizeFilter) for f in logger.filters):
        logger.addFilter(SanitizeFilter())
    return logger
