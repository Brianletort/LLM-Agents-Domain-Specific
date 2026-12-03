"""SQLite task state. This file is the worker's memory of the job, not the ledger."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from atlas_lab.runtime.transitions import NEW, assert_transition
from atlas_lab.util import dumps, loads, utc_now

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    checkpoint TEXT NOT NULL,
    domain TEXT NOT NULL,
    tenant_id TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    goal TEXT NOT NULL,
    success_criterion TEXT NOT NULL,
    escalation_to TEXT NOT NULL,
    status TEXT NOT NULL,
    revision INTEGER NOT NULL,
    plan_summary TEXT NOT NULL DEFAULT '',
    pending_fields TEXT NOT NULL DEFAULT '[]',
    fields TEXT NOT NULL DEFAULT '{}',
    skill_id TEXT NOT NULL DEFAULT '',
    skill_version TEXT NOT NULL DEFAULT '',
    policy_version TEXT NOT NULL DEFAULT '',
    stop_reason TEXT NOT NULL DEFAULT '',
    budget_steps INTEGER NOT NULL DEFAULT 0,
    worker_pid INTEGER,
    lease_until TEXT,
    paused INTEGER NOT NULL DEFAULT 0,
    cancelled INTEGER NOT NULL DEFAULT 0,
    profile TEXT NOT NULL,
    scenario TEXT NOT NULL,
    correlation_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS task_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    summary TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS model_inputs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL,
    step INTEGER NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memory_entries (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    fact TEXT NOT NULL,
    provenance TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS inbox (
    event_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    source TEXT NOT NULL,
    payload TEXT NOT NULL,
    handled INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS disabled_tools (
    checkpoint TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    PRIMARY KEY (checkpoint, tool_name)
);
"""


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def task_db(state_dir: Path) -> Path:
    return state_dir / "tasks.sqlite"


def init_task_db(path: Path) -> None:
    with connect(path) as conn:
        conn.executescript(SCHEMA)


def _row_to_task(row: sqlite3.Row) -> dict:
    task = dict(row)
    task["pending_fields"] = loads(task["pending_fields"], [])
    task["fields"] = loads(task["fields"], {})
    task["paused"] = bool(task["paused"])
    task["cancelled"] = bool(task["cancelled"])
    return task


def insert_task(path: Path, task: dict) -> None:
    now = utc_now()
    with connect(path) as conn:
        conn.execute(
            """
            INSERT INTO tasks (
                id, checkpoint, domain, tenant_id, actor_id, goal, success_criterion,
                escalation_to, status, revision, plan_summary, pending_fields, fields,
                skill_id, skill_version, policy_version, stop_reason, budget_steps,
                paused, cancelled, profile, scenario, correlation_id, created_at,
                updated_at, expires_at
            ) VALUES (
                :id, :checkpoint, :domain, :tenant_id, :actor_id, :goal, :success_criterion,
                :escalation_to, :status, 0, :plan_summary, :pending_fields, :fields,
                :skill_id, :skill_version, '', '', 0,
                0, 0, :profile, :scenario, :correlation_id, :created_at,
                :updated_at, :expires_at
            )
            """,
            {
                **task,
                "pending_fields": dumps(task.get("pending_fields", [])),
                "fields": dumps(task.get("fields", {})),
                "plan_summary": task.get("plan_summary", ""),
                "skill_id": task.get("skill_id", ""),
                "skill_version": task.get("skill_version", ""),
                "created_at": now,
                "updated_at": now,
            },
        )


def get_task(path: Path, task_id: str) -> dict | None:
    with connect(path) as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return _row_to_task(row) if row else None


def list_tasks(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with connect(path) as conn:
        rows = conn.execute("SELECT * FROM tasks ORDER BY created_at, id").fetchall()
    return [_row_to_task(row) for row in rows]


def save_task(path: Path, task: dict, *, previous_status: str | None = None) -> dict:
    current = get_task(path, task["id"])
    if current is None:
        raise KeyError(task["id"])
    origin = previous_status or current["status"]
    assert_transition(origin, task["status"])
    task["revision"] = int(current["revision"]) + 1
    task["updated_at"] = utc_now()
    with connect(path) as conn:
        changed = conn.execute(
            """
            UPDATE tasks SET
                status = :status,
                revision = :revision,
                plan_summary = :plan_summary,
                pending_fields = :pending_fields,
                fields = :fields,
                skill_id = :skill_id,
                skill_version = :skill_version,
                policy_version = :policy_version,
                stop_reason = :stop_reason,
                budget_steps = :budget_steps,
                worker_pid = :worker_pid,
                lease_until = :lease_until,
                paused = :paused,
                cancelled = :cancelled,
                updated_at = :updated_at
            WHERE id = :id AND revision = :expected_revision
            """,
            {
                "status": task["status"],
                "revision": task["revision"],
                "plan_summary": task.get("plan_summary", ""),
                "pending_fields": dumps(task.get("pending_fields", [])),
                "fields": dumps(task.get("fields", {})),
                "skill_id": task.get("skill_id", ""),
                "skill_version": task.get("skill_version", ""),
                "policy_version": task.get("policy_version", ""),
                "stop_reason": task.get("stop_reason", ""),
                "budget_steps": int(task.get("budget_steps", 0)),
                "worker_pid": task.get("worker_pid"),
                "lease_until": task.get("lease_until"),
                "paused": 1 if task.get("paused") else 0,
                "cancelled": 1 if task.get("cancelled") else 0,
                "updated_at": task["updated_at"],
                "id": task["id"],
                "expected_revision": current["revision"],
            },
        )
    if changed.rowcount != 1:
        raise RuntimeError(f"lost an update race on {task['id']}")
    return get_task(path, task["id"])


def claim_lease(path: Path, task_id: str, pid: int, until: str) -> bool:
    with connect(path) as conn:
        row = conn.execute(
            "SELECT worker_pid, lease_until FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
        if row is None:
            return False
        holder = row["worker_pid"]
        lease_until = row["lease_until"] or ""
        now = utc_now()
        if holder and holder != pid and lease_until > now:
            return False
        conn.execute(
            "UPDATE tasks SET worker_pid = ?, lease_until = ? WHERE id = ?",
            (pid, until, task_id),
        )
    return True


def release_lease(path: Path, task_id: str, pid: int) -> None:
    with connect(path) as conn:
        conn.execute(
            "UPDATE tasks SET lease_until = NULL WHERE id = ? AND worker_pid = ?",
            (task_id, pid),
        )


def add_event(path: Path, task_id: str, kind: str, summary: str, payload: dict) -> None:
    with connect(path) as conn:
        conn.execute(
            "INSERT INTO task_events (task_id, kind, summary, payload, created_at) VALUES (?, ?, ?, ?, ?)",
            (task_id, kind, summary, dumps(payload), utc_now()),
        )


def list_events(path: Path, task_id: str) -> list[dict]:
    with connect(path) as conn:
        rows = conn.execute(
            "SELECT * FROM task_events WHERE task_id = ? ORDER BY id", (task_id,)
        ).fetchall()
    events = []
    for row in rows:
        item = dict(row)
        item["payload"] = loads(item["payload"], {})
        events.append(item)
    return events


def add_model_input(path: Path, task_id: str, step: int, body: str) -> None:
    with connect(path) as conn:
        conn.execute(
            "INSERT INTO model_inputs (task_id, step, body, created_at) VALUES (?, ?, ?, ?)",
            (task_id, step, body, utc_now()),
        )


def list_model_inputs(path: Path, task_id: str) -> list[str]:
    with connect(path) as conn:
        rows = conn.execute(
            "SELECT body FROM model_inputs WHERE task_id = ? ORDER BY id", (task_id,)
        ).fetchall()
    return [row["body"] for row in rows]


def replace_memory(path: Path, entries: list[dict]) -> None:
    with connect(path) as conn:
        conn.execute("DELETE FROM memory_entries")
        conn.executemany(
            """
            INSERT INTO memory_entries
                (id, tenant_id, owner_id, fact, provenance, created_at, expires_at)
            VALUES
                (:id, :tenant_id, :owner_id, :fact, :provenance, :created_at, :expires_at)
            """,
            entries,
        )


def memory_for_owner(path: Path, tenant_id: str, owner_id: str, now: str) -> list[dict]:
    with connect(path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM memory_entries
            WHERE tenant_id = ? AND owner_id = ? AND expires_at > ?
            ORDER BY id
            """,
            (tenant_id, owner_id, now),
        ).fetchall()
    return [dict(row) for row in rows]


def all_memory(path: Path) -> list[dict]:
    with connect(path) as conn:
        rows = conn.execute("SELECT * FROM memory_entries ORDER BY id").fetchall()
    return [dict(row) for row in rows]


def insert_inbox(path: Path, event_id: str, task_id: str, source: str, payload: dict) -> bool:
    """Return False when this event id was already stored."""
    with connect(path) as conn:
        try:
            conn.execute(
                """
                INSERT INTO inbox (event_id, task_id, source, payload, handled, created_at)
                VALUES (?, ?, ?, ?, 0, ?)
                """,
                (event_id, task_id, source, dumps(payload), utc_now()),
            )
        except sqlite3.IntegrityError:
            return False
    return True


def mark_inbox_handled(path: Path, event_id: str) -> None:
    with connect(path) as conn:
        conn.execute("UPDATE inbox SET handled = 1 WHERE event_id = ?", (event_id,))


def get_inbox(path: Path, event_id: str) -> dict | None:
    with connect(path) as conn:
        row = conn.execute("SELECT * FROM inbox WHERE event_id = ?", (event_id,)).fetchone()
    if row is None:
        return None
    item = dict(row)
    item["payload"] = loads(item["payload"], {})
    return item


def disable_tool(path: Path, checkpoint: str, tool_name: str) -> None:
    with connect(path) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO disabled_tools (checkpoint, tool_name) VALUES (?, ?)",
            (checkpoint, tool_name),
        )


def enable_tool(path: Path, checkpoint: str, tool_name: str) -> None:
    with connect(path) as conn:
        conn.execute(
            "DELETE FROM disabled_tools WHERE checkpoint = ? AND tool_name = ?",
            (checkpoint, tool_name),
        )


def tool_is_disabled(path: Path, checkpoint: str, tool_name: str) -> bool:
    with connect(path) as conn:
        row = conn.execute(
            "SELECT 1 FROM disabled_tools WHERE checkpoint = ? AND tool_name = ?",
            (checkpoint, tool_name),
        ).fetchone()
    return row is not None


def set_paused(path: Path, task_id: str, paused: bool) -> dict:
    task = get_task(path, task_id)
    if task is None:
        raise KeyError(task_id)
    task["paused"] = paused
    # Pause is a flag, not a status change, so keep the same status.
    previous = task["status"]
    task["status"] = previous
    return save_task(path, task, previous_status=previous)


def set_cancelled(path: Path, task_id: str) -> dict:
    task = get_task(path, task_id)
    if task is None:
        raise KeyError(task_id)
    task["cancelled"] = True
    return task
