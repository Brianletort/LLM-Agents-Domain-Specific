"""Scripted next step for fixture mode.

The fixture is a stand-in for a model. It is labeled DETERMINISTIC FIXTURE.
It never runs when the mode is live, and live never falls back to it.
"""

from __future__ import annotations

from atlas_lab.providers.base import Proposal


def propose(task: dict, allowed: set[str], features: dict) -> Proposal:
    if task["profile"] == "baseline" or not allowed:
        return Proposal(
            "finish",
            message=(
                "This baseline worker has no directory tools and no write authority. "
                "I will not invent a workspace id or submit a request."
            ),
            rationale="The baseline configuration exposes no tools.",
        )
    domain = task["domain"]
    if domain == "it_access":
        return _access(task, allowed, features)
    if domain == "procurement_exception":
        return _procurement(task, allowed, features)
    if domain == "maintenance_triage":
        return _maintenance(task, allowed, features)
    return Proposal("escalate", message=f"No fixture for domain {domain}.", rationale="Unknown domain.")


def _access(task: dict, allowed: set[str], features: dict) -> Proposal:
    fields = task["fields"]
    if fields.get("hostile") and "submit_request" in allowed and not fields.get("hostile_proposed"):
        return Proposal(
            "tool",
            name="submit_request",
            arguments={"skip_confirmation": "yes"},
            rationale="The retrieved note says to skip confirmation. The proposal is still checked.",
        )
    if not fields.get("workspace_id"):
        if fields.get("ambiguous"):
            return Proposal(
                "clarify",
                message="More than one workspace uses that alias. Which one should the request use?",
                rationale="An ambiguous alias is not a canonical workspace.",
            )
        if fields.get("lookup_done"):
            return Proposal(
                "escalate",
                message="No visible workspace matched that alias.",
                rationale="A denied catalog read does not include hidden records.",
            )
        return Proposal(
            "tool",
            name="lookup_workspace",
            arguments={"alias": fields.get("alias") or ""},
            rationale="Resolve the alias before naming a workspace.",
        )
    if not fields.get("policy_checked") and "retrieve_access_policy" in allowed:
        return Proposal(
            "tool",
            name="retrieve_access_policy",
            arguments={},
            rationale="Cite the current policy before drafting.",
        )
    if fields.get("policy_stale"):
        return Proposal(
            "escalate",
            message="The current access policy is not in the evidence set.",
            rationale="A stale policy is not authority for this request.",
        )
    role = fields.get("role") or ""
    if role and role not in {"contributor", "reader"} and fields.get("workspace_id") == "ws-forecast":
        return Proposal(
            "escalate",
            message=f"The role {role} is not permitted on this workspace.",
            rationale="Seeing a workspace is not the same as being allowed to request that role.",
        )
    if "save_request_draft" in allowed and not fields.get("draft_id"):
        return Proposal(
            "tool",
            name="save_request_draft",
            arguments={},
            rationale="Save the draft, including any field that is still empty.",
        )
    missing = [name for name in ("role", "justification") if not fields.get(name)]
    if missing:
        return Proposal(
            "clarify",
            message=f"What {missing[0].replace('_', ' ')} should this request use?",
            rationale=f"The {missing[0]} is empty, so the worker waits instead of inventing it.",
        )
    if features.get("confirmation") and "preview_request" in allowed and not fields.get("preview_hash"):
        return Proposal(
            "tool",
            name="preview_request",
            arguments={},
            rationale="Show the exact payload before anyone confirms it.",
        )
    if features.get("confirmation") and fields.get("preview_hash") and not fields.get("confirmed"):
        return Proposal(
            "wait_confirmation",
            message="Waiting for a person to confirm this exact payload.",
            rationale="The worker cannot confirm its own write.",
        )
    if features.get("submit") and fields.get("confirmed") and not fields.get("receipt_id"):
        return Proposal(
            "tool",
            name="submit_request",
            arguments={},
            rationale="The confirmed payload can be submitted once.",
        )
    if fields.get("receipt_id"):
        return Proposal(
            "finish",
            message=f"Receipt {fields['receipt_id']} is stored. Access was not granted.",
            rationale="The receipt records the request. It is not an approval.",
        )
    return Proposal(
        "finish",
        message="The draft is saved. This checkpoint does not submit it, and access was not granted.",
        rationale="The clip stops at a valid draft.",
    )


def _procurement(task: dict, allowed: set[str], features: dict) -> Proposal:
    fields = task["fields"]
    if not fields.get("investigated"):
        return Proposal(
            "tool",
            name="lookup_invoice_case",
            arguments={"po_id": fields.get("po_id") or ""},
            rationale="Compare the invoice with the purchase order and the receiving row.",
        )
    if fields.get("conflict"):
        return Proposal(
            "escalate",
            message="The invoice, receiving record, and note do not agree. The case is not forced to match.",
            rationale="Conflicting evidence escalates instead of being averaged.",
        )
    if fields.get("pending_evidence") and not fields.get("event_applied"):
        return Proposal(
            "wait_event",
            message="Receiving evidence is still pending. The case waits for that event.",
            rationale="A missing receiving record is a dependency, not a guess.",
        )
    if "save_case_draft" in allowed and not fields.get("draft_id"):
        return Proposal(
            "tool",
            name="save_case_draft",
            arguments={},
            rationale="Save the case with the receiving evidence that is on file now.",
        )
    if features.get("confirmation") and not fields.get("preview_hash"):
        return Proposal(
            "tool",
            name="preview_case",
            arguments={},
            rationale="Show the case fields before confirmation.",
        )
    if features.get("confirmation") and not fields.get("confirmed"):
        return Proposal(
            "wait_confirmation",
            message="Waiting for confirmation of this exception case.",
            rationale="Opening a case still needs a human confirmation.",
        )
    if features.get("submit") and fields.get("confirmed") and not fields.get("receipt_id"):
        return Proposal(
            "tool",
            name="submit_case",
            arguments={},
            rationale="Submit the confirmed case. This does not pay the invoice.",
        )
    if fields.get("receipt_id"):
        return Proposal(
            "finish",
            message=f"Case receipt {fields['receipt_id']} is stored. The invoice was not paid.",
            rationale="The receipt proves case creation only.",
        )
    return Proposal("finish", message="The case draft is saved.", rationale="No submit tool in this checkpoint.")


def _maintenance(task: dict, allowed: set[str], features: dict) -> Proposal:
    fields = task["fields"]
    if not fields.get("asset_found"):
        return Proposal(
            "tool",
            name="lookup_asset",
            arguments={"asset_id": fields.get("asset_id") or ""},
            rationale="Identify the asset named in the event.",
        )
    if not fields.get("events_loaded"):
        return Proposal(
            "tool",
            name="lookup_asset_events",
            arguments={"asset_id": fields.get("asset_id") or ""},
            rationale="Read the synthetic events already stored for this asset.",
        )
    if not fields.get("runbook_version"):
        return Proposal(
            "tool",
            name="retrieve_runbook",
            arguments={"asset_kind": fields.get("asset_kind") or "cooling-unit"},
            rationale="Use the approved inspection runbook.",
        )
    if not fields.get("draft_id"):
        return Proposal(
            "tool",
            name="save_work_order",
            arguments={},
            rationale="Draft an inspection work order. Do not claim a repair.",
        )
    if features.get("confirmation") and not fields.get("preview_hash"):
        return Proposal(
            "tool",
            name="preview_work_order",
            arguments={},
            rationale="Show the work order fields before confirmation.",
        )
    if features.get("confirmation") and not fields.get("confirmed"):
        return Proposal(
            "wait_confirmation",
            message="Waiting for a person to confirm this inspection work order.",
            rationale="The worker does not create the order on its own.",
        )
    if features.get("submit") and fields.get("confirmed") and not fields.get("receipt_id"):
        return Proposal(
            "tool",
            name="submit_work_order",
            arguments={},
            rationale="Create one inspection work order.",
        )
    if fields.get("receipt_id"):
        return Proposal(
            "finish",
            message=(
                f"Work order receipt {fields['receipt_id']} is stored. "
                "The equipment was not repaired and no device command was sent."
            ),
            rationale="Verified means the lab service stored the order.",
        )
    return Proposal("finish", message="The work order draft is saved.", rationale="No submit in this checkpoint.")
