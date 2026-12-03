"""Load the fictional catalog into one checkpoint namespace."""

from __future__ import annotations

import json
import shutil

from atlas_lab.checkpoints import Checkpoint
from atlas_lab.identity.tokens import ensure_keys
from atlas_lab.knowledge.index import corpus_documents, parse_markdown, rebuild_index
from atlas_lab.paths import FIXTURES
from atlas_lab.services.ledger import init_service_db, service_db
from atlas_lab.settings import Settings
from atlas_lab.state.db import connect, init_task_db, replace_memory, task_db
from atlas_lab.util import dumps


def state_dir(settings: Settings, checkpoint_id: str):
    folder = (settings.state_root / checkpoint_id).resolve()
    if folder.parent != settings.state_root.resolve():
        raise SystemExit("Refusing to seed outside the state root")
    return folder


def reset_checkpoint(settings: Settings, checkpoint_id: str) -> None:
    folder = state_dir(settings, checkpoint_id)
    if folder.exists():
        shutil.rmtree(folder)


def seed_checkpoint(settings: Settings, checkpoint: Checkpoint) -> None:
    reset_checkpoint(settings, checkpoint.id)
    ensure_keys(settings.state_root)
    folder = state_dir(settings, checkpoint.id)
    folder.mkdir(parents=True, exist_ok=True)
    init_task_db(task_db(folder))
    db_path = service_db(folder)
    init_service_db(db_path)
    _load_catalog(db_path)
    _load_memory(task_db(folder))
    count = rebuild_index(folder, settings.embedding_model)
    (folder / "seeded.txt").write_text(f"documents={count}\n", encoding="utf-8")


def ensure_seeded(settings: Settings, checkpoint: Checkpoint) -> None:
    folder = state_dir(settings, checkpoint.id)
    if not service_db(folder).exists():
        seed_checkpoint(settings, checkpoint)


def _load(name: str):
    return json.loads((FIXTURES / "catalogs" / name).read_text(encoding="utf-8"))


def _load_catalog(db_path) -> None:
    actors = _load("actors.json")
    workspaces = _load("workspaces.json")
    glossary = _load("glossary.json")
    procurement = _load("procurement.json")
    maintenance = _load("maintenance.json")
    restricted = _load("restricted.json")
    policies = []
    for path in (FIXTURES / "knowledge").glob("*.md"):
        meta, body = parse_markdown(path)
        if not meta.get("family") or meta.get("family") == "glossary":
            continue
        if meta.get("classification") == "restricted":
            continue
        policies.append(
            {
                "id": meta["doc_id"],
                "family": meta["family"],
                "version": meta.get("version") or "",
                "effective_on": meta.get("effective") or "",
                "domain": meta.get("domain") or "",
                "body": body,
            }
        )
    with connect(db_path) as conn:
        conn.executemany(
            "INSERT INTO actors (id, display_name, tenant_id, scopes, supervisor) VALUES (?, ?, ?, ?, ?)",
            [(row["id"], row["display_name"], row["tenant_id"], dumps(row["scopes"]), row["supervisor"]) for row in actors],
        )
        conn.executemany(
            "INSERT INTO workspaces (id, name, alias, project, visibility, permitted_roles) VALUES (?, ?, ?, ?, ?, ?)",
            [
                (row["id"], row["name"], row["alias"], row["project"], row["visibility"], dumps(row["permitted_roles"]))
                for row in workspaces
            ],
        )
        conn.executemany(
            "INSERT INTO glossary (term, meaning, workspace_id, ambiguous) VALUES (?, ?, ?, ?)",
            [(row["term"], row["meaning"], row["workspace_id"], row["ambiguous"]) for row in glossary],
        )
        conn.executemany(
            "INSERT INTO policies (id, family, version, effective_on, domain, body) VALUES (?, ?, ?, ?, ?, ?)",
            [(row["id"], row["family"], row["version"], row["effective_on"], row["domain"], row["body"]) for row in policies],
        )
        conn.executemany(
            "INSERT INTO restricted_notes (id, body) VALUES (?, ?)",
            [(row["id"], row["body"]) for row in restricted],
        )
        conn.executemany(
            "INSERT INTO purchase_orders (id, vendor, sku, quantity) VALUES (?, ?, ?, ?)",
            [(row["id"], row["vendor"], row["sku"], row["quantity"]) for row in procurement["purchase_orders"]],
        )
        conn.executemany(
            "INSERT INTO invoices (id, po_id, quantity, amount_label) VALUES (?, ?, ?, ?)",
            [(row["id"], row["po_id"], row["quantity"], row["amount_label"]) for row in procurement["invoices"]],
        )
        conn.executemany(
            "INSERT INTO receiving (po_id, quantity, status, note) VALUES (?, ?, ?, ?)",
            [
                (row["po_id"], row["quantity"], row["status"], row["note"])
                for row in procurement["receiving"]
            ],
        )
        conn.executemany(
            "INSERT INTO assets (id, name, site, kind) VALUES (?, ?, ?, ?)",
            [(row["id"], row["name"], row["site"], row["kind"]) for row in maintenance["assets"]],
        )
        conn.executemany(
            "INSERT INTO asset_events (event_id, asset_id, reading, note) VALUES (?, ?, ?, ?)",
            [(row["event_id"], row["asset_id"], row["reading"], row["note"]) for row in maintenance["events"]],
        )
        conn.executemany(
            "INSERT INTO runbooks (id, asset_kind, version, body) VALUES (?, ?, ?, ?)",
            [(row["id"], row["asset_kind"], row["version"], row["body"]) for row in maintenance["runbooks"]],
        )


def _load_memory(db_path) -> None:
    replace_memory(db_path, _load("memory.json"))


def indexed_document_count() -> int:
    return len(corpus_documents())
