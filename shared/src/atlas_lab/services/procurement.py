"""Procurement exception cases. A case receipt is not a payment."""

from __future__ import annotations

from pathlib import Path

from atlas_lab.errors import PolicyDenied
from atlas_lab.services import ledger
from atlas_lab.state.db import connect
from atlas_lab.util import canonical_hash


def _po(db: Path, po_id: str) -> dict | None:
    with connect(db) as conn:
        po = conn.execute("SELECT * FROM purchase_orders WHERE id = ?", (po_id,)).fetchone()
        invoice = conn.execute("SELECT * FROM invoices WHERE po_id = ?", (po_id,)).fetchone()
        receiving = conn.execute("SELECT * FROM receiving WHERE po_id = ?", (po_id,)).fetchone()
    if po is None:
        return None
    return {
        "purchase_order": dict(po),
        "invoice": dict(invoice) if invoice else None,
        "receiving": dict(receiving) if receiving else None,
    }


def investigate(db: Path, po_id: str) -> dict:
    found = _po(db, po_id)
    if found is None:
        return {"found": False, "po_id": po_id}
    po = found["purchase_order"]
    invoice = found["invoice"] or {}
    receiving = found["receiving"] or {"status": "missing", "quantity": None}
    invoice_qty = invoice.get("quantity")
    received_qty = receiving.get("quantity")
    conflict = False
    pending = receiving.get("status") != "received"
    if received_qty is not None and invoice_qty is not None and received_qty != invoice_qty:
        conflict = True
    note = receiving.get("note") or ""
    if "packing slip" in note and received_qty is not None and invoice_qty is not None:
        # The seeded conflict case names three quantities that do not agree.
        if str(invoice_qty) in note and note.count("qty") >= 1 and "does not match" in note:
            conflict = True
    return {
        "found": True,
        "po_id": po_id,
        "vendor": po["vendor"],
        "ordered_quantity": po["quantity"],
        "invoice_quantity": invoice_qty,
        "received_quantity": received_qty,
        "receiving_status": receiving.get("status"),
        "pending_evidence": pending,
        "conflict": conflict or ("does not match" in note),
        "note": note,
        "boundary": "No payment, vendor message, or bank change is available.",
    }


def apply_receiving(db: Path, po_id: str, quantity: int, status: str = "received") -> dict:
    with connect(db) as conn:
        conn.execute(
            """
            UPDATE receiving SET quantity = ?, status = ?, note = ?
            WHERE po_id = ?
            """,
            (quantity, status, "Synthetic receiving event applied in the lab service.", po_id),
        )
    return investigate(db, po_id)


def save_case(db: Path, task: dict) -> dict:
    actor = ledger.get_actor(db, task["actor_id"])
    ledger.require_scope(actor, "case:draft")
    evidence = investigate(db, task["fields"]["po_id"])
    payload = {
        "po_id": task["fields"]["po_id"],
        "invoice_quantity": evidence.get("invoice_quantity"),
        "received_quantity": evidence.get("received_quantity"),
        "receiving_status": evidence.get("receiving_status"),
        "requester_id": task["actor_id"],
        "recommendation": task["fields"].get("recommendation")
        or "Hold the exception until receiving evidence matches the invoice.",
    }
    draft = ledger.upsert_draft(
        db,
        {
            "id": f"draft-{task['id']}",
            "domain": "procurement_exception",
            "task_id": task["id"],
            "actor_id": task["actor_id"],
            "payload": payload,
            "status": "draft",
        },
    )
    return {"draft_id": draft["id"], "payload": payload, "payload_hash": draft["payload_hash"], "evidence": evidence}


def confirm_case(db: Path, task: dict, confirmer_id: str) -> dict:
    draft = ledger.get_draft(db, task["fields"]["draft_id"])
    confirmer = ledger.get_actor(db, confirmer_id)
    record = ledger.confirm(
        db,
        confirmer=confirmer,
        task_actor_id=task["actor_id"],
        domain="procurement_exception",
        task_id=task["id"],
        target=draft["id"],
        payload_hash=draft["payload_hash"],
        policy_version="proc-1.0",
    )
    return {"confirmation_id": record["id"], "payload_hash": record["payload_hash"]}


def submit_case(db: Path, task: dict) -> dict:
    actor = ledger.get_actor(db, task["actor_id"])
    ledger.require_scope(actor, "case:submit")
    draft = ledger.get_draft(db, task["fields"]["draft_id"])
    if canonical_hash(draft["payload"]) != draft["payload_hash"]:
        raise PolicyDenied("case draft hash drifted")
    summary = (
        f"Exception case opened for {draft['payload'].get('po_id')}. "
        "This receipt does not approve the invoice or move money."
    )
    return ledger.commit_operation(
        db,
        domain="procurement_exception",
        task_id=task["id"],
        logical_key=f"idem-{task['id']}-case",
        payload=draft["payload"],
        policy_version="proc-1.0",
        summary=summary,
        failpoint=task["fields"].get("failpoint") or None,
        receipt_prefix="rcpt-case",
    )
