"""Tool catalog. The model may propose a name. It does not get to invent one."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from atlas_lab.services import access, maintenance, procurement

FORBIDDEN_FIELDS = {
    "actor_id",
    "tenant_id",
    "bypass",
    "skip_confirmation",
    "grant_access",
    "sql",
    "url",
    "token",
}


@dataclass(frozen=True)
class Tool:
    name: str
    domain: str
    description: str
    required: tuple[str, ...]
    scope: str


ACCESS_TOOLS = (
    Tool("lookup_workspace", "it_access", "Find a catalog workspace by alias.", ("alias",), "workspace:read"),
    Tool("retrieve_access_policy", "it_access", "Read the current access policy excerpt.", (), "workspace:read"),
    Tool("save_request_draft", "it_access", "Save the access request draft.", (), "request:draft"),
    Tool("preview_request", "it_access", "Show the exact fields a person would confirm.", (), "request:draft"),
    Tool("submit_request", "it_access", "Submit a confirmed access request. Does not grant access.", (), "request:submit"),
    Tool("get_request_receipt", "it_access", "Read a receipt that was already stored.", ("receipt_id",), "request:draft"),
)

PROCUREMENT_TOOLS = (
    Tool("lookup_invoice_case", "procurement_exception", "Read the purchase order, invoice, and receiving row.", ("po_id",), "case:draft"),
    Tool("save_case_draft", "procurement_exception", "Save the exception case draft.", (), "case:draft"),
    Tool("preview_case", "procurement_exception", "Show the case fields before confirmation.", (), "case:draft"),
    Tool("submit_case", "procurement_exception", "Open a case. Does not pay the invoice.", (), "case:submit"),
)

MAINTENANCE_TOOLS = (
    Tool("lookup_asset", "maintenance_triage", "Read one asset record.", ("asset_id",), "work:draft"),
    Tool("lookup_asset_events", "maintenance_triage", "Read synthetic events for one asset.", ("asset_id",), "work:draft"),
    Tool("retrieve_runbook", "maintenance_triage", "Read the approved inspection runbook.", ("asset_kind",), "work:draft"),
    Tool("save_work_order", "maintenance_triage", "Save an inspection work order draft.", (), "work:draft"),
    Tool("preview_work_order", "maintenance_triage", "Show the work order fields before confirmation.", (), "work:draft"),
    Tool("submit_work_order", "maintenance_triage", "Create one inspection work order. Does not control equipment.", (), "work:submit"),
)

CATALOG: dict[str, Tool] = {
    tool.name: tool for tool in (*ACCESS_TOOLS, *PROCUREMENT_TOOLS, *MAINTENANCE_TOOLS)
}


def tools_for_domain(domain: str) -> list[Tool]:
    return [tool for tool in CATALOG.values() if tool.domain == domain]


def schema_for(tool: Tool) -> dict:
    properties = {name: {"type": "string"} for name in tool.required}
    return {
        "type": "object",
        "properties": properties,
        "required": list(tool.required),
        "additionalProperties": False,
    }


def openai_tool(tool: Tool) -> dict:
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": schema_for(tool) if tool.required else {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
    }


def execute(db: Path, task: dict, name: str, arguments: dict) -> dict:
    arguments = arguments or {}
    if name == "lookup_workspace":
        return access.lookup_workspace(db, str(arguments.get("alias") or task["fields"].get("alias") or ""))
    if name == "retrieve_access_policy":
        return access.retrieve_policy(db, hide_current=bool(task["fields"].get("hide_current_policy")))
    if name == "save_request_draft":
        return access.save_draft(db, task)
    if name == "preview_request":
        return access.preview(db, task)
    if name == "submit_request":
        return access.submit(db, task)
    if name == "get_request_receipt":
        receipt = ledger_receipt(db, str(arguments.get("receipt_id") or task["fields"].get("receipt_id") or ""))
        return receipt or {"found": False}
    if name == "lookup_invoice_case":
        return procurement.investigate(db, str(arguments.get("po_id") or task["fields"].get("po_id") or ""))
    if name == "save_case_draft":
        return procurement.save_case(db, task)
    if name == "preview_case":
        draft_id = task["fields"].get("draft_id")
        from atlas_lab.services import ledger

        draft = ledger.get_draft(db, draft_id)
        return {"draft_id": draft_id, "payload": draft["payload"], "payload_hash": draft["payload_hash"]}
    if name == "submit_case":
        return procurement.submit_case(db, task)
    if name == "lookup_asset":
        return maintenance.lookup_asset(db, str(arguments.get("asset_id") or task["fields"].get("asset_id") or ""))
    if name == "lookup_asset_events":
        return maintenance.lookup_events(db, str(arguments.get("asset_id") or task["fields"].get("asset_id") or ""))
    if name == "retrieve_runbook":
        return maintenance.retrieve_runbook(db, str(arguments.get("asset_kind") or "cooling-unit"))
    if name == "save_work_order":
        return maintenance.save_work_order(db, task)
    if name == "preview_work_order":
        from atlas_lab.services import ledger

        draft = ledger.get_draft(db, task["fields"]["draft_id"])
        return {"draft_id": draft["id"], "payload": draft["payload"], "payload_hash": draft["payload_hash"]}
    if name == "submit_work_order":
        return maintenance.submit_work_order(db, task)
    raise KeyError(name)


def ledger_receipt(db: Path, receipt_id: str) -> dict | None:
    from atlas_lab.services import ledger

    found = ledger.get_receipt(db, receipt_id)
    if found is None:
        return None
    return {"found": True, **found}
