"""Scenario files are the task the worker is given. They are not hidden prompts."""

from __future__ import annotations

import json

from atlas_lab.checkpoints import Checkpoint
from atlas_lab.paths import FIXTURES


def load_scenario(scenario_id: str, checkpoint: Checkpoint | None = None) -> dict:
    if checkpoint is not None:
        primary = checkpoint.directory / "scenario.json"
        extra = checkpoint.directory / "scenarios" / f"{scenario_id}.json"
        for path in (extra, primary):
            if path.exists():
                data = json.loads(path.read_text(encoding="utf-8"))
                if data.get("id") == scenario_id:
                    return data
    bundle_path = FIXTURES / "scenarios.json"
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    if scenario_id not in bundle:
        raise SystemExit(f"Unknown scenario {scenario_id}")
    return bundle[scenario_id]
