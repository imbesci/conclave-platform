from __future__ import annotations

import re
from typing import Any

SENSITIVE_KEY_RE = re.compile(
    r"(ciphertext|nonce|signing_secret|api_key|secret_key|control_key|password|private_key|broker_key|codec_key)",
    re.IGNORECASE,
)


_DSN_PASSWORD_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.\-]*://[^:\s/@]*:)[^@\s/]+(@)")


_WEBHOOK_PATH_RE = re.compile(r"(/(?:webhookb2|webhooks|IncomingWebhook|hooks))/[^\s\"'?#]+", re.IGNORECASE)


_URL_QUERY_IN_TEXT_RE = re.compile(r"(https?://[^\s\"'<>)}\]?#]+)\?[^\s\"'<>)}\]#]+")


_PG_DETAIL_LINE_RE = re.compile(r"(?im)((?:^|\\n)\s*(?:DETAIL|CONTEXT):\s*)[^\n\\]*")


_PG_KEY_DETAIL_RE = re.compile(r"(?i)(Key\s*)\([^)]*\)=\([^)]*\)")


_PG_FAILING_ROW_RE = re.compile(r"(?i)(Failing row contains\s*)\([^)]*\)")


_PYDANTIC_INPUT_RE = re.compile(r"(input_value=).*?(?=,\s*input_type=|\])", re.DOTALL)


SECRET_VALUE_RE = re.compile(
    r"(Bearer\s+[A-Za-z0-9._\-]{12,}|"
    r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}|"
    r"(?:AKIA|ASIA|AIDA|AROA)[0-9A-Z]{16}|"
    r"sk-or-v1-[A-Za-z0-9]{10,}|"
    r"sk-[A-Za-z0-9_\-]{20,}|"
    r"gh[pousr]_[A-Za-z0-9]{20,}|"
    r"xox[baprs]-[A-Za-z0-9\-]{10,}|"
    r"-----BEGIN [A-Z ]+PRIVATE KEY-----[\s\S]*?-----END [A-Z ]+PRIVATE KEY-----)"
)


def scrub_text(text: str) -> str:
    out = _DSN_PASSWORD_RE.sub(r"\1[REDACTED]\2", text)
    out = _WEBHOOK_PATH_RE.sub(r"\1/[REDACTED]", out)
    out = _URL_QUERY_IN_TEXT_RE.sub(r"\1?[REDACTED]", out)
    out = _PG_DETAIL_LINE_RE.sub(r"\1[REDACTED]", out)
    out = _PG_KEY_DETAIL_RE.sub(r"\1([REDACTED])=([REDACTED])", out)
    out = _PG_FAILING_ROW_RE.sub(r"\1([REDACTED])", out)
    out = _PYDANTIC_INPUT_RE.sub(r"\1[REDACTED]", out)
    return SECRET_VALUE_RE.sub("[REDACTED]", out)


def scrub_obj(obj: Any, key_hint: str = "") -> Any:
    if key_hint and SENSITIVE_KEY_RE.search(key_hint):
        return "[REDACTED]"
    if isinstance(obj, dict):
        return {k: scrub_obj(v, str(k)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [scrub_obj(v) for v in obj]
    if isinstance(obj, (bytes, bytearray, memoryview)):
        return f"<bytes:{len(obj)}>"
    if isinstance(obj, str):
        return scrub_text(obj)
    return obj
