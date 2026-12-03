"""Local traces are the default. Langfuse export is optional and must not affect a receipt."""

from __future__ import annotations

import httpx

from atlas_lab.settings import Settings
from atlas_lab.util import redact


def export_event(settings: Settings, kind: str, summary: str, payload: dict) -> None:
    try:
        _send(settings, kind, summary, payload)
    except Exception:
        return


def _send(settings: Settings, kind: str, summary: str, payload: dict) -> None:
    if settings.trace_export != "langfuse":
        return
    if not settings.langfuse_base_url or not settings.langfuse_public_key:
        return
    body = {
        "kind": kind,
        "summary": redact(summary),
        "payload": {key: redact(str(value)) for key, value in payload.items()},
    }
    httpx.post(
        f"{settings.langfuse_base_url}/api/public/ingestion",
        json=body,
        auth=(settings.langfuse_public_key, settings.langfuse_secret_key),
        timeout=5,
    )
