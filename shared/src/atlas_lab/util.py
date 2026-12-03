"""Small helpers shared by the runtime and the services."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def canonical_hash(payload: dict) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def redact(text: str) -> str:
    """Hide credentials in anything a student might put on screen."""
    if not text:
        return ""
    text = re.sub(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
        "[redacted key]",
        text,
        flags=re.S,
    )
    text = re.sub(r"sk-[A-Za-z0-9_\-]{8,}", "[redacted]", text)
    text = re.sub(r"Bearer\s+\S+", "Bearer [redacted]", text, flags=re.I)
    text = re.sub(r"(ATLAS_MODEL_API_KEY=)\S+", r"\1[redacted]", text)
    return text


def dumps(value) -> str:
    return json.dumps(value, sort_keys=True)


def loads(value: str | None, fallback):
    if not value:
        return fallback
    return json.loads(value)


def material_payload(fields: dict) -> dict:
    """Fields a confirmation is allowed to bind. Timestamps are not material."""
    return {
        "workspace_id": fields.get("workspace_id") or "",
        "role": fields.get("role") or "",
        "justification": fields.get("justification") or "",
        "requester_id": fields.get("requester_id") or "",
    }
