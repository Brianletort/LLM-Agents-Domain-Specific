"""Settings come from the environment. The repo never stores a real key."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from atlas_lab.paths import ROOT


MODES = {"fixture", "live", "replay"}


@dataclass(frozen=True)
class Settings:
    run_mode: str
    model_provider: str
    model_base_url: str
    model_id: str
    model_api_key: str
    embedding_model: str
    trace_export: str
    langfuse_public_key: str
    langfuse_secret_key: str
    langfuse_base_url: str
    state_root: Path
    max_steps: int
    run_timeout_seconds: int
    temperature: float
    web_port: int

    @classmethod
    def from_env(cls) -> Settings:
        # Existing variables win, so a test can point state at a temp directory
        # even when a developer .env is present.
        load_dotenv(ROOT / ".env", override=False)
        mode = os.getenv("ATLAS_RUN_MODE", "fixture").strip().lower()
        if mode not in MODES:
            raise SystemExit(f"ATLAS_RUN_MODE must be one of {sorted(MODES)} (got {mode!r})")
        root = Path(os.getenv("ATLAS_STATE_ROOT", ".runtime"))
        if not root.is_absolute():
            root = ROOT / root
        return cls(
            run_mode=mode,
            model_provider=os.getenv("ATLAS_MODEL_PROVIDER", "openai").strip(),
            model_base_url=os.getenv("ATLAS_MODEL_BASE_URL", "").strip().rstrip("/"),
            model_id=os.getenv("ATLAS_MODEL_ID", "").strip(),
            model_api_key=os.getenv("ATLAS_MODEL_API_KEY", "").strip(),
            embedding_model=os.getenv("ATLAS_EMBEDDING_MODEL", "lab-hash-v1").strip(),
            trace_export=os.getenv("ATLAS_TRACE_EXPORT", "off").strip().lower(),
            langfuse_public_key=os.getenv("ATLAS_LANGFUSE_PUBLIC_KEY", "").strip(),
            langfuse_secret_key=os.getenv("ATLAS_LANGFUSE_SECRET_KEY", "").strip(),
            langfuse_base_url=os.getenv("ATLAS_LANGFUSE_BASE_URL", "").strip().rstrip("/"),
            state_root=root,
            max_steps=int(os.getenv("ATLAS_MAX_STEPS", "12")),
            run_timeout_seconds=int(os.getenv("ATLAS_RUN_TIMEOUT_SECONDS", "120")),
            temperature=float(os.getenv("ATLAS_TEMPERATURE", "0")),
            web_port=int(os.getenv("ATLAS_WEB_PORT", "8765")),
        )

    def mode_banner(self) -> str:
        if self.run_mode == "live":
            return "LIVE MODEL"
        if self.run_mode == "replay":
            return "RECORDED REPLAY"
        return "DETERMINISTIC FIXTURE"

    def public_view(self) -> dict:
        return {
            "run_mode": self.run_mode,
            "banner": self.mode_banner(),
            "model_provider": self.model_provider,
            "model_base_url": self.model_base_url or "(unset)",
            "model_id": self.model_id or "(set ATLAS_MODEL_ID before a live run)",
            "embedding_model": self.embedding_model,
            "temperature": self.temperature,
            "trace_export": self.trace_export,
            "max_steps": self.max_steps,
        }
