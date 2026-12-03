"""Deterministic checks. These do not ask the model what it is allowed to do."""

from __future__ import annotations

from pathlib import Path

from atlas_lab.errors import PolicyDenied
from atlas_lab.services import ledger
from atlas_lab.tools.registry import FORBIDDEN_FIELDS, CATALOG


def vet_proposal(task_db: Path, service_db: Path, task: dict, name: str, arguments: dict, allowed: set[str]) -> None:
    arguments = arguments or {}
    leaked = sorted(FORBIDDEN_FIELDS & set(arguments))
    if leaked:
        raise PolicyDenied(f"rejected fields on {name}: {', '.join(leaked)}")
    tool = CATALOG.get(name)
    if tool is None:
        raise PolicyDenied(f"unknown tool {name}")
    if tool.domain != task["domain"]:
        raise PolicyDenied(f"{name} belongs to {tool.domain}, not {task['domain']}")
    if name not in allowed:
        raise PolicyDenied(f"{name} is outside this checkpoint allowlist")
    if _disabled(task_db, task["checkpoint"], name):
        raise PolicyDenied(f"{name} is disabled for this checkpoint")
    actor = ledger.get_actor(service_db, task["actor_id"])
    if tool.scope not in actor["scopes"]:
        raise PolicyDenied(f"{actor['id']} is not allowed to call {name}")
    missing = [field for field in tool.required if not str(arguments.get(field) or "").strip()]
    # Some tools can take the value from task state. Fill-in happens in execute,
    # so only reject when neither the argument nor the task field is present.
    if missing:
        fields = task.get("fields") or {}
        still = []
        for field in missing:
            fallback = {
                "alias": fields.get("alias"),
                "po_id": fields.get("po_id"),
                "asset_id": fields.get("asset_id"),
                "asset_kind": fields.get("asset_kind") or "cooling-unit",
                "receipt_id": fields.get("receipt_id"),
            }.get(field)
            if not fallback:
                still.append(field)
        if still:
            raise PolicyDenied(f"{name} is missing {', '.join(still)}", hard=False)


def _disabled(task_db: Path, checkpoint: str, name: str) -> bool:
    from atlas_lab.state import db as state

    return state.tool_is_disabled(task_db, checkpoint, name)
