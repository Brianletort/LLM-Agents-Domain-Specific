"""Preflight checks. A failed live check does not relabel the run as a fixture."""

from __future__ import annotations

import platform
import sys

import httpx

from atlas_lab.identity.tokens import ensure_keys, mint_token, AUD_MCP
from atlas_lab.settings import Settings


def run_doctor(settings: Settings, *, probe_live: bool = False) -> list[tuple[str, str, bool]]:
    checks: list[tuple[str, str, bool]] = []
    checks.append(("python", platform.python_version(), sys.version_info >= (3, 12)))
    checks.append(("mode", settings.mode_banner(), True))
    checks.append(("model_id", settings.public_view()["model_id"], True))
    checks.append(("embedding", settings.embedding_model, settings.embedding_model == "lab-hash-v1"))
    try:
        settings.state_root.mkdir(parents=True, exist_ok=True)
        probe = settings.state_root / ".doctor-write"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        checks.append(("state_root", str(settings.state_root), True))
    except OSError as exc:
        checks.append(("state_root", str(exc), False))
    try:
        ensure_keys(settings.state_root)
        token = mint_token(
            settings.state_root,
            subject="doctor",
            audience=AUD_MCP,
            scopes=["workspace:read"],
            ttl_seconds=60,
        )
        checks.append(("lab_issuer", f"minted {len(token)} chars", True))
    except Exception as exc:  # noqa: BLE001 - doctor should report, not crash
        checks.append(("lab_issuer", exc.__class__.__name__, False))

    live = probe_live or settings.run_mode == "live"
    if not live:
        checks.append(("live_model", "skipped (run mode is not live)", True))
        return checks
    checks.extend(_probe_model(settings))
    return checks


def _probe_model(settings: Settings) -> list[tuple[str, str, bool]]:
    if not settings.model_base_url or not settings.model_id:
        return [("live_model", "ATLAS_MODEL_BASE_URL and ATLAS_MODEL_ID are required", False)]
    headers = {"Content-Type": "application/json"}
    if settings.model_api_key:
        headers["Authorization"] = f"Bearer {settings.model_api_key}"
    results = []
    try:
        chat = httpx.post(
            f"{settings.model_base_url}/chat/completions",
            headers=headers,
            json={
                "model": settings.model_id,
                "temperature": 0,
                "messages": [{"role": "user", "content": "Reply with the single word pong."}],
            },
            timeout=settings.run_timeout_seconds,
        )
    except httpx.HTTPError as exc:
        return [("live_model", f"unreachable ({exc.__class__.__name__})", False)]
    ok = chat.status_code == 200
    results.append(("live_model", f"HTTP {chat.status_code}", ok))
    if not ok:
        return results
    try:
        tooled = httpx.post(
            f"{settings.model_base_url}/chat/completions",
            headers=headers,
            json={
                "model": settings.model_id,
                "temperature": 0,
                "messages": [{"role": "user", "content": "Call the ping tool."}],
                "tools": [
                    {
                        "type": "function",
                        "function": {
                            "name": "ping",
                            "description": "Health check.",
                            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
                        },
                    }
                ],
                "tool_choice": "auto",
            },
            timeout=settings.run_timeout_seconds,
        )
    except httpx.HTTPError as exc:
        results.append(("tool_calls", exc.__class__.__name__, False))
        return results
    if tooled.status_code != 200:
        results.append(("tool_calls", f"HTTP {tooled.status_code}", False))
        return results
    message = tooled.json().get("choices", [{}])[0].get("message", {})
    native = bool(message.get("tool_calls"))
    results.append(("tool_calls", "native" if native else "text-only response", True))
    return results
