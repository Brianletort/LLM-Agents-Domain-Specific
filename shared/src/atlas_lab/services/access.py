"""IT access requests. Submitting a request does not grant access."""

from __future__ import annotations

from pathlib import Path

from atlas_lab.errors import PolicyDenied
from atlas_lab.services import ledger
from atlas_lab.util import canonical_hash, material_payload


def lookup_workspace(db: Path, alias: str) -> dict:
    found = ledger.lookup_workspaces(db, alias)
    gloss = ledger.glossary_entry(db, alias)
    found["glossary"] = gloss["meaning"] if gloss else ""
    found["glossary_ambiguous"] = bool(gloss["ambiguous"]) if gloss else found["ambiguous"]
    return found


def retrieve_policy(db: Path, *, hide_current: bool = False) -> dict:
    policy = ledger.current_policy(db, "access-policy", "it_access")
    if policy is None:
        return {"found": False, "stale": True, "excerpt": ""}
    if hide_current and policy["version"] == "2.0":
        return {
            "found": True,
            "stale": True,
            "version": "",
            "effective_on": "",
            "excerpt": "The current access policy was not in the sources for this run.",
            "family": "access-policy",
        }
    stale = policy["effective_on"] < "2026-01-01"
    return {
        "found": True,
        "stale": stale,
        "id": policy["id"],
        "family": policy["family"],
        "version": policy["version"],
        "effective_on": policy["effective_on"],
        "excerpt": policy["body"][:400],
    }


def save_draft(db: Path, task: dict) -> dict:
    actor = ledger.get_actor(db, task["actor_id"])
    ledger.require_scope(actor, "request:draft")
    fields = task["fields"]
    payload = material_payload({**fields, "requester_id": task["actor_id"]})
    workspace_id = payload["workspace_id"]
    if workspace_id:
        visible = ledger.lookup_workspaces(db, fields.get("alias") or "")
        match = next((item for item in visible["matches"] if item["id"] == workspace_id), None)
        if match and payload["role"] and payload["role"] not in match["permitted_roles"]:
            raise PolicyDenied(
                f"role {payload['role']} is visible on {workspace_id} but not allowed"
            )
    draft = ledger.upsert_draft(
        db,
        {
            "id": f"draft-{task['id']}",
            "domain": "it_access",
            "task_id": task["id"],
            "actor_id": task["actor_id"],
            "payload": payload,
            "status": "draft",
        },
    )
    missing = [name for name in ("workspace_id", "role", "justification") if not payload[name]]
    return {
        "draft_id": draft["id"],
        "payload": payload,
        "payload_hash": draft["payload_hash"],
        "missing": missing,
    }


def preview(db: Path, task: dict) -> dict:
    draft = ledger.get_draft(db, task["fields"]["draft_id"])
    if draft is None:
        raise PolicyDenied("there is no draft to preview")
    return {
        "draft_id": draft["id"],
        "payload": draft["payload"],
        "payload_hash": draft["payload_hash"],
        "note": "Confirmation must match this hash. Access is not granted by this preview.",
    }


def confirm_draft(db: Path, task: dict, confirmer_id: str, *, expires_at: str | None = None) -> dict:
    draft = ledger.get_draft(db, task["fields"]["draft_id"])
    if draft is None:
        raise PolicyDenied("there is no draft to confirm")
    confirmer = ledger.get_actor(db, confirmer_id)
    policy = ledger.current_policy(db, "access-policy", "it_access")
    version = policy["version"] if policy else ""
    record = ledger.confirm(
        db,
        confirmer=confirmer,
        task_actor_id=task["actor_id"],
        domain="it_access",
        task_id=task["id"],
        target=draft["id"],
        payload_hash=draft["payload_hash"],
        policy_version=version,
        expires_at=expires_at,
    )
    return {
        "confirmation_id": record["id"],
        "payload_hash": record["payload_hash"],
        "policy_version": record["policy_version"],
        "expires_at": record["expires_at"],
        "confirmer_id": record["confirmer_id"],
    }


def submit(db: Path, task: dict) -> dict:
    actor = ledger.get_actor(db, task["actor_id"])
    ledger.require_scope(actor, "request:submit")
    draft = ledger.get_draft(db, task["fields"]["draft_id"])
    if draft is None:
        raise PolicyDenied("there is no draft to submit")
    policy = ledger.current_policy(db, "access-policy", "it_access")
    version = policy["version"] if policy else ""
    payload = draft["payload"]
    if canonical_hash(payload) != draft["payload_hash"]:
        raise PolicyDenied("draft payload does not match its stored hash")
    summary = (
        f"Access request recorded for {payload.get('workspace_id') or '(unset)'} "
        f"as {payload.get('role') or '(unset)'}."
        " This receipt is not an approval and does not provision access."
    )
    return ledger.commit_operation(
        db,
        domain="it_access",
        task_id=task["id"],
        logical_key=f"idem-{task['id']}-submit",
        payload=payload,
        policy_version=version,
        summary=summary,
        failpoint=task["fields"].get("failpoint") or None,
        receipt_prefix="rcpt-access",
    )


def logical_key(task_id: str) -> str:
    return f"idem-{task_id}-submit"
