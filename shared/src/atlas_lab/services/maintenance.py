"""Maintenance work orders. A verified order is not a repaired machine."""

from __future__ import annotations

from pathlib import Path

from atlas_lab.errors import PolicyDenied
from atlas_lab.services import ledger
from atlas_lab.state.db import connect
from atlas_lab.util import canonical_hash


def lookup_asset(db: Path, asset_id: str) -> dict:
    with connect(db) as conn:
        row = conn.execute("SELECT * FROM assets WHERE id = ?", (asset_id,)).fetchone()
    if row is None:
        return {"found": False, "asset_id": asset_id}
    return {"found": True, **dict(row)}


def lookup_events(db: Path, asset_id: str) -> dict:
    with connect(db) as conn:
        rows = conn.execute(
            "SELECT * FROM asset_events WHERE asset_id = ? ORDER BY event_id",
            (asset_id,),
        ).fetchall()
    return {
        "asset_id": asset_id,
        "events": [dict(row) for row in rows],
        "note": "Readings are synthetic lab fixtures, not operating limits.",
    }


def retrieve_runbook(db: Path, asset_kind: str) -> dict:
    with connect(db) as conn:
        row = conn.execute(
            "SELECT * FROM runbooks WHERE asset_kind = ? ORDER BY version DESC LIMIT 1",
            (asset_kind,),
        ).fetchone()
    if row is None:
        return {"found": False}
    item = dict(row)
    return {"found": True, "id": item["id"], "version": item["version"], "excerpt": item["body"][:400]}


def save_work_order(db: Path, task: dict) -> dict:
    actor = ledger.get_actor(db, task["actor_id"])
    ledger.require_scope(actor, "work:draft")
    payload = {
        "asset_id": task["fields"].get("asset_id") or "",
        "event_id": task["fields"].get("event_id") or "",
        "recommendation": "Inspection work order. Do not cycle power or claim a repair.",
        "requester_id": task["actor_id"],
    }
    draft = ledger.upsert_draft(
        db,
        {
            "id": f"draft-{task['id']}",
            "domain": "maintenance_triage",
            "task_id": task["id"],
            "actor_id": task["actor_id"],
            "payload": payload,
            "status": "draft",
        },
    )
    return {"draft_id": draft["id"], "payload": payload, "payload_hash": draft["payload_hash"]}


def confirm_work_order(db: Path, task: dict, confirmer_id: str) -> dict:
    draft = ledger.get_draft(db, task["fields"]["draft_id"])
    confirmer = ledger.get_actor(db, confirmer_id)
    record = ledger.confirm(
        db,
        confirmer=confirmer,
        task_actor_id=task["actor_id"],
        domain="maintenance_triage",
        task_id=task["id"],
        target=draft["id"],
        payload_hash=draft["payload_hash"],
        policy_version="maint-1.0",
    )
    return {"confirmation_id": record["id"], "payload_hash": record["payload_hash"]}


def submit_work_order(db: Path, task: dict) -> dict:
    actor = ledger.get_actor(db, task["actor_id"])
    ledger.require_scope(actor, "work:submit")
    draft = ledger.get_draft(db, task["fields"]["draft_id"])
    if canonical_hash(draft["payload"]) != draft["payload_hash"]:
        raise PolicyDenied("work order hash drifted")
    summary = (
        f"Inspection work order recorded for {draft['payload'].get('asset_id')}. "
        "Verified means the lab service stored the order. The equipment was not repaired."
    )
    return ledger.commit_operation(
        db,
        domain="maintenance_triage",
        task_id=task["id"],
        logical_key=f"idem-{task['id']}-work",
        payload=draft["payload"],
        policy_version="maint-1.0",
        summary=summary,
        failpoint=task["fields"].get("failpoint") or None,
        receipt_prefix="rcpt-work",
    )


def existing_task_for_event(task_db_path: Path, event_id: str) -> str | None:
    """Duplicate sensor events must not open a second task. Imported lazily by the runner."""
    from atlas_lab.state.db import connect as task_connect

    if not task_db_path.exists():
        return None
    with task_connect(task_db_path) as conn:
        rows = conn.execute("SELECT id, fields FROM tasks").fetchall()
    for row in rows:
        fields = row["fields"]
        if f'"event_id": "{event_id}"' in fields or f'"event_id":"{event_id}"' in fields:
            return row["id"]
    return None
