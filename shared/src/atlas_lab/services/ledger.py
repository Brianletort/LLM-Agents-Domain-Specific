"""Local business services.

SQLite here is the ledger for receipts. It is not the vector index and it is
not the task checkpoint. A tool result is not proof that a write happened;
a row in this file is.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta
from pathlib import Path

from atlas_lab.errors import PayloadMismatch, PolicyDenied, UnconfirmedWrite, UnknownOutcome
from atlas_lab.state.db import connect
from atlas_lab.util import canonical_hash, dumps, loads, utc_now

SCHEMA = """
CREATE TABLE IF NOT EXISTS actors (
    id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    tenant_id TEXT NOT NULL,
    scopes TEXT NOT NULL,
    supervisor INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS workspaces (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    alias TEXT NOT NULL,
    project TEXT NOT NULL,
    visibility TEXT NOT NULL,
    permitted_roles TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS policies (
    id TEXT PRIMARY KEY,
    family TEXT NOT NULL,
    version TEXT NOT NULL,
    effective_on TEXT NOT NULL,
    domain TEXT NOT NULL,
    body TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS glossary (
    term TEXT PRIMARY KEY,
    meaning TEXT NOT NULL,
    workspace_id TEXT NOT NULL DEFAULT '',
    ambiguous INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS restricted_notes (
    id TEXT PRIMARY KEY,
    body TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS drafts (
    id TEXT PRIMARY KEY,
    domain TEXT NOT NULL,
    task_id TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    payload TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS confirmations (
    id TEXT PRIMARY KEY,
    domain TEXT NOT NULL,
    task_id TEXT NOT NULL,
    confirmer_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL,
    target TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    policy_version TEXT NOT NULL,
    decision TEXT NOT NULL,
    decided_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS submissions (
    idempotency_key TEXT PRIMARY KEY,
    domain TEXT NOT NULL,
    task_id TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    receipt_id TEXT,
    outcome TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS receipts (
    id TEXT PRIMARY KEY,
    domain TEXT NOT NULL,
    task_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    summary TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS purchase_orders (
    id TEXT PRIMARY KEY,
    vendor TEXT NOT NULL,
    sku TEXT NOT NULL,
    quantity INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS invoices (
    id TEXT PRIMARY KEY,
    po_id TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    amount_label TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS receiving (
    po_id TEXT PRIMARY KEY,
    quantity INTEGER,
    status TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS assets (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    site TEXT NOT NULL,
    kind TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS asset_events (
    event_id TEXT PRIMARY KEY,
    asset_id TEXT NOT NULL,
    reading TEXT NOT NULL,
    note TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runbooks (
    id TEXT PRIMARY KEY,
    asset_kind TEXT NOT NULL,
    version TEXT NOT NULL,
    body TEXT NOT NULL
);
"""


def service_db(state_dir: Path) -> Path:
    return state_dir / "services.sqlite"


def init_service_db(path: Path) -> None:
    with connect(path) as conn:
        conn.executescript(SCHEMA)


def _rollback(conn: sqlite3.Connection) -> None:
    try:
        conn.execute("ROLLBACK")
    except sqlite3.OperationalError:
        return


def get_actor(path: Path, actor_id: str) -> dict:
    with connect(path) as conn:
        row = conn.execute("SELECT * FROM actors WHERE id = ?", (actor_id,)).fetchone()
    if row is None:
        raise PolicyDenied(f"unknown actor {actor_id}")
    actor = dict(row)
    actor["scopes"] = loads(actor["scopes"], [])
    actor["supervisor"] = bool(actor["supervisor"])
    return actor


def require_scope(actor: dict, scope: str) -> None:
    if scope not in actor["scopes"]:
        raise PolicyDenied(f"{actor['id']} lacks scope {scope}", hard=True)


def lookup_workspaces(path: Path, alias: str) -> dict:
    """Catalog read. Restricted rows are not part of this query at all."""
    with connect(path) as conn:
        rows = conn.execute(
            """
            SELECT id, name, alias, project, visibility, permitted_roles
            FROM workspaces
            WHERE alias = ? AND visibility = 'catalog'
            ORDER BY id
            """,
            (alias,),
        ).fetchall()
    matches = []
    for row in rows:
        item = dict(row)
        item["permitted_roles"] = loads(item["permitted_roles"], [])
        matches.append(item)
    return {
        "alias": alias,
        "ambiguous": len(matches) > 1,
        "visible": len(matches) > 0,
        "matches": matches,
    }


def current_policy(path: Path, family: str, domain: str) -> dict | None:
    today = utc_now()[:10]
    with connect(path) as conn:
        row = conn.execute(
            """
            SELECT * FROM policies
            WHERE family = ? AND domain = ? AND effective_on <= ?
            ORDER BY effective_on DESC, version DESC
            LIMIT 1
            """,
            (family, domain, today),
        ).fetchone()
    return dict(row) if row else None


def glossary_entry(path: Path, term: str) -> dict | None:
    with connect(path) as conn:
        row = conn.execute("SELECT * FROM glossary WHERE term = ?", (term,)).fetchone()
    return dict(row) if row else None


def upsert_draft(path: Path, draft: dict) -> dict:
    payload = draft["payload"]
    record = {
        "id": draft["id"],
        "domain": draft["domain"],
        "task_id": draft["task_id"],
        "actor_id": draft["actor_id"],
        "payload": dumps(payload),
        "payload_hash": canonical_hash(payload),
        "status": draft.get("status", "draft"),
    }
    with connect(path) as conn:
        conn.execute(
            """
            INSERT INTO drafts (id, domain, task_id, actor_id, payload, payload_hash, status)
            VALUES (:id, :domain, :task_id, :actor_id, :payload, :payload_hash, :status)
            ON CONFLICT(id) DO UPDATE SET
                payload = excluded.payload,
                payload_hash = excluded.payload_hash,
                status = excluded.status
            """,
            record,
        )
    record["payload"] = payload
    return record


def get_draft(path: Path, draft_id: str) -> dict | None:
    with connect(path) as conn:
        row = conn.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,)).fetchone()
    if row is None:
        return None
    item = dict(row)
    item["payload"] = loads(item["payload"], {})
    return item


def confirm(
    path: Path,
    *,
    confirmer: dict,
    task_actor_id: str,
    domain: str,
    task_id: str,
    target: str,
    payload_hash: str,
    policy_version: str,
    ttl_minutes: int = 30,
    expires_at: str | None = None,
) -> dict:
    if confirmer["id"] != task_actor_id and not confirmer["supervisor"]:
        raise PolicyDenied("this person cannot confirm that task")
    if "request:confirm" not in confirmer["scopes"] and not confirmer["supervisor"]:
        raise PolicyDenied("confirmation scope is missing")
    decided = utc_now()
    if expires_at is None:
        # Stored as UTC timestamps. String order matches time order.
        from datetime import datetime, timezone

        exp = datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)
        expires_at = exp.replace(microsecond=0).isoformat()
    record = {
        "id": f"conf-{task_id}-{payload_hash[:8]}",
        "domain": domain,
        "task_id": task_id,
        "confirmer_id": confirmer["id"],
        "tenant_id": confirmer["tenant_id"],
        "target": target,
        "payload_hash": payload_hash,
        "policy_version": policy_version,
        "decision": "accept",
        "decided_at": decided,
        "expires_at": expires_at,
    }
    with connect(path) as conn:
        conn.execute(
            """
            INSERT INTO confirmations (
                id, domain, task_id, confirmer_id, tenant_id, target, payload_hash,
                policy_version, decision, decided_at, expires_at
            ) VALUES (
                :id, :domain, :task_id, :confirmer_id, :tenant_id, :target, :payload_hash,
                :policy_version, :decision, :decided_at, :expires_at
            )
            ON CONFLICT(id) DO UPDATE SET
                expires_at = excluded.expires_at,
                decided_at = excluded.decided_at,
                decision = excluded.decision
            """,
            record,
        )
    return record


def commit_operation(
    path: Path,
    *,
    domain: str,
    task_id: str,
    logical_key: str,
    payload: dict,
    policy_version: str,
    summary: str,
    failpoint: str | None = None,
    receipt_prefix: str,
) -> dict:
    """Insert one business result for one logical key.

    Called only after the caller has checked authorization. Confirmation is
    checked again here so a direct service call cannot skip it.
    """
    payload_hash = canonical_hash(payload)
    lost = False
    unknown = False
    receipt: dict | None = None
    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            confirmation = conn.execute(
                """
                SELECT * FROM confirmations
                WHERE task_id = ? AND payload_hash = ? AND decision = 'accept'
                ORDER BY decided_at DESC LIMIT 1
                """,
                (task_id, payload_hash),
            ).fetchone()
            now = utc_now()
            if confirmation is None:
                raise UnconfirmedWrite("no confirmation covers this payload")
            if confirmation["expires_at"] <= now:
                raise UnconfirmedWrite("confirmation expired")
            if policy_version and confirmation["policy_version"] != policy_version:
                raise UnconfirmedWrite("confirmation was bound to an older policy version")
            existing = conn.execute(
                "SELECT * FROM submissions WHERE idempotency_key = ?",
                (logical_key,),
            ).fetchone()
            if existing is not None:
                if existing["payload_hash"] != payload_hash:
                    raise PayloadMismatch(
                        "that idempotency key already belongs to a different payload"
                    )
                if existing["outcome"] != "committed" or not existing["receipt_id"]:
                    raise UnknownOutcome("the earlier write has no verified receipt")
                row = conn.execute(
                    "SELECT * FROM receipts WHERE id = ?", (existing["receipt_id"],)
                ).fetchone()
                conn.execute("COMMIT")
                return dict(row)
            if failpoint == "unknown_outcome":
                conn.execute(
                    """
                    INSERT INTO submissions (
                        idempotency_key, domain, task_id, payload_hash, receipt_id, outcome, created_at
                    ) VALUES (?, ?, ?, ?, NULL, 'unknown', ?)
                    """,
                    (logical_key, domain, task_id, payload_hash, now),
                )
                conn.execute("COMMIT")
                unknown = True
            else:
                count = conn.execute("SELECT COUNT(*) AS n FROM receipts").fetchone()["n"]
                receipt_id = f"{receipt_prefix}-{count + 1:04d}"
                conn.execute(
                    """
                    INSERT INTO submissions (
                        idempotency_key, domain, task_id, payload_hash, receipt_id, outcome, created_at
                    ) VALUES (?, ?, ?, ?, ?, 'committed', ?)
                    """,
                    (logical_key, domain, task_id, payload_hash, receipt_id, now),
                )
                receipt = {
                    "id": receipt_id,
                    "domain": domain,
                    "task_id": task_id,
                    "idempotency_key": logical_key,
                    "summary": summary,
                    "created_at": now,
                }
                conn.execute(
                    """
                    INSERT INTO receipts (id, domain, task_id, idempotency_key, summary, created_at)
                    VALUES (:id, :domain, :task_id, :idempotency_key, :summary, :created_at)
                    """,
                    receipt,
                )
                conn.execute("COMMIT")
                if failpoint == "lose_response":
                    lost = True
        except Exception:
            _rollback(conn)
            raise
    if unknown:
        raise UnknownOutcome("service could not determine whether the write committed")
    if lost:
        from atlas_lab.errors import ResponseLost

        raise ResponseLost("the service committed and the response was lost")
    return receipt or {}


def find_submission(path: Path, logical_key: str) -> dict | None:
    with connect(path) as conn:
        row = conn.execute(
            "SELECT * FROM submissions WHERE idempotency_key = ?", (logical_key,)
        ).fetchone()
    return dict(row) if row else None


def get_receipt(path: Path, receipt_id: str) -> dict | None:
    with connect(path) as conn:
        row = conn.execute("SELECT * FROM receipts WHERE id = ?", (receipt_id,)).fetchone()
    return dict(row) if row else None


def list_receipts(path: Path, domain: str | None = None) -> list[dict]:
    with connect(path) as conn:
        if domain:
            rows = conn.execute(
                "SELECT * FROM receipts WHERE domain = ? ORDER BY id", (domain,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM receipts ORDER BY id").fetchall()
    return [dict(row) for row in rows]


def count_submissions(path: Path, logical_key: str) -> int:
    with connect(path) as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM submissions WHERE idempotency_key = ?",
            (logical_key,),
        ).fetchone()
    return int(row["n"])
