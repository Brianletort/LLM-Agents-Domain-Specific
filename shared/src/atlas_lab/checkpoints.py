"""Each clip points at one checkpoint file. Students do not copy the runtime."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from atlas_lab.paths import MODULE_GLOBS, ROOT


@dataclass(frozen=True)
class Checkpoint:
    id: str
    title: str
    directory: Path
    data: dict

    def tools_for(self, domain: str) -> list[str]:
        tools = self.data.get("tools") or {}
        return list(tools.get(domain) or [])

    def features(self) -> dict:
        return dict(self.data.get("features") or {})


def discover() -> dict[str, Checkpoint]:
    found: dict[str, Checkpoint] = {}
    for pattern in MODULE_GLOBS:
        for path in ROOT.glob(pattern):
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            checkpoint_id = str(data.get("id") or "")
            if not checkpoint_id:
                continue
            found[checkpoint_id] = Checkpoint(
                id=checkpoint_id,
                title=str(data.get("title") or checkpoint_id),
                directory=path.parent,
                data=data,
            )
    return found


def load_checkpoint(checkpoint_id: str) -> Checkpoint:
    found = discover()
    if checkpoint_id not in found:
        known = ", ".join(sorted(found)) or "(none)"
        raise SystemExit(f"Unknown checkpoint {checkpoint_id}. Known: {known}")
    return found[checkpoint_id]
