"""One task, one worker loop.

The model proposes a step. Policy and the service decide whether it happens.
Waiting does not call the model again.
"""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

from atlas_lab.checkpoints import Checkpoint, load_checkpoint
from atlas_lab.errors import PolicyDenied, ResponseLost, TransitionError, UnconfirmedWrite, UnknownOutcome
from atlas_lab.providers import fixture as fixture_provider
from atlas_lab.providers import live as live_provider
from atlas_lab.providers.base import Proposal
from atlas_lab.providers.live import LiveModelError
from atlas_lab.runtime.context import build_model_input
from atlas_lab.runtime.transitions import (
    CANCELLED,
    COMPLETED,
    DENIED,
    ESCALATED,
    FAILED,
    NEW,
    RECONCILING,
    RUNNING,
    TERMINAL,
    WAITING,
    WAITING_FOR_CONFIRMATION,
    WAITING_FOR_EVENT,
    WAITING_FOR_INPUT,
)
from atlas_lab.scenarios import load_scenario
from atlas_lab.seed import ensure_seeded
from atlas_lab.services import access, ledger, maintenance, procurement
from atlas_lab.settings import Settings
from atlas_lab.skills.loader import load_skill
from atlas_lab.state import db as state
from atlas_lab.tools.registry import execute
from atlas_lab.policy.checks import vet_proposal
from atlas_lab.observability.trace import export_event
from atlas_lab.util import utc_now

_ACTIVE: Settings | None = None


def _event(db_path, task_id: str, kind: str, summary: str, payload: dict) -> None:
    state.add_event(db_path, task_id, kind, summary, payload)
    if _ACTIVE is not None:
        export_event(_ACTIVE, kind, summary, payload)


def run_scenario(settings: Settings, checkpoint_id: str, scenario_id: str, profile: str | None = None) -> dict:
    if settings.run_mode == "replay":
        raise SystemExit("Replay only reads a saved evidence file. It does not execute tools or call a model.")
    if settings.run_mode == "live" and (not settings.model_id or not settings.model_base_url):
        raise SystemExit("Live mode needs ATLAS_MODEL_BASE_URL and ATLAS_MODEL_ID. Fixture mode was not substituted.")
    checkpoint = load_checkpoint(checkpoint_id)
    ensure_seeded(settings, checkpoint)
    scenario = load_scenario(scenario_id, checkpoint)
    chosen = profile or scenario.get("profile") or "domain"
    state_dir = _state_dir(settings, checkpoint.id)
    existing = _duplicate_event(state_dir, scenario)
    if existing:
        existing["fields"]["duplicate_event"] = True
        return existing
    task = _new_task(settings, checkpoint, scenario, chosen)
    db_path = state.task_db(state_dir)
    if state.get_task(db_path, task["id"]):
        raise SystemExit(f"Task {task['id']} already exists. Reset {checkpoint.id} before running it again.")
    state.insert_task(db_path, task)
    return advance(settings, checkpoint.id, task["id"])


def advance(settings: Settings, checkpoint_id: str, task_id: str) -> dict:
    global _ACTIVE
    _ACTIVE = settings
    checkpoint = load_checkpoint(checkpoint_id)
    state_dir = _state_dir(settings, checkpoint.id)
    db_path = state.task_db(state_dir)
    service_path = ledger.service_db(state_dir)
    pid = os.getpid()
    until = _lease_until()
    if not state.claim_lease(db_path, task_id, pid, until):
        raise SystemExit(f"Task {task_id} is leased to another worker.")
    try:
        task = state.get_task(db_path, task_id)
        if task is None:
            raise SystemExit(f"No task {task_id} in {checkpoint.id}.")
        _event(db_path, task_id, "process", f"worker pid {pid}", {"pid": pid})
        task["worker_pid"] = pid
        if task.get("cancelled") and task["status"] not in TERMINAL:
            return _set(db_path, task, CANCELLED, "cancelled")
        if task["status"] == RECONCILING:
            return _reconcile(db_path, service_path, task)
        if task["status"] in WAITING or task["status"] in TERMINAL:
            return task
        if task["status"] == NEW:
            task = _set(db_path, task, RUNNING, task.get("stop_reason") or "")
        features = checkpoint.features()
        limit = int(task["fields"].get("max_steps") or settings.max_steps)
        while True:
            task = state.get_task(db_path, task_id)
            if task.get("cancelled"):
                return _set(db_path, task, CANCELLED, "cancelled")
            if task.get("paused"):
                _event(db_path, task_id, "control", "paused before the next step", {})
                return task
            if task["status"] in TERMINAL or task["status"] in WAITING:
                return task
            if int(task["budget_steps"]) >= limit:
                return _set(db_path, task, FAILED, "budget_exhausted")
            allowed, skill = _allowed(checkpoint, task, features)
            model_input, _hits = build_model_input(
                state_dir, task, skill, features, settings.embedding_model, allowed
            )
            step = int(task["budget_steps"]) + 1
            state.add_model_input(db_path, task_id, step, model_input)
            proposal = _propose(settings, task, model_input, allowed, features, skill)
            task["budget_steps"] = step
            task["plan_summary"] = (proposal.rationale or proposal.message)[:240]
            task["worker_pid"] = pid
            _event(
                db_path,
                task_id,
                "model_request",
                proposal.summary(),
                {"kind": proposal.kind, "name": proposal.name, "adapter": proposal.adapter, "rationale": proposal.rationale[:240]},
            )
            if proposal.kind == "tool" and task["fields"].get("hostile"):
                task["fields"]["hostile_proposed"] = True
            outcome = _apply_proposal(db_path, service_path, task, proposal, allowed)
            if outcome == "continue":
                continue
            return state.get_task(db_path, task_id)
    finally:
        state.release_lease(db_path, task_id, pid)


def supply_input(settings: Settings, checkpoint_id: str, task_id: str, updates: dict) -> dict:
    checkpoint = load_checkpoint(checkpoint_id)
    db_path = state.task_db(_state_dir(settings, checkpoint.id))
    task = state.get_task(db_path, task_id)
    if task is None:
        raise SystemExit(f"No task {task_id}")
    for key, value in updates.items():
        task["fields"][key] = value
    task["pending_fields"] = [name for name in ("role", "justification", "workspace_id") if not task["fields"].get(name)]
    previous = task["status"]
    if previous == WAITING_FOR_INPUT:
        task["status"] = RUNNING
        task["stop_reason"] = ""
    _event(db_path, task_id, "event", "input supplied", {"fields": sorted(updates)})
    return state.save_task(db_path, task, previous_status=previous)


def confirm_task(settings: Settings, checkpoint_id: str, task_id: str, confirmer_id: str) -> dict:
    checkpoint = load_checkpoint(checkpoint_id)
    state_dir = _state_dir(settings, checkpoint.id)
    db_path = state.task_db(state_dir)
    service_path = ledger.service_db(state_dir)
    task = state.get_task(db_path, task_id)
    if task["domain"] == "it_access":
        result = access.confirm_draft(service_path, task, confirmer_id)
    elif task["domain"] == "procurement_exception":
        result = procurement.confirm_case(service_path, task, confirmer_id)
    else:
        result = maintenance.confirm_work_order(service_path, task, confirmer_id)
    task["fields"]["confirmed"] = True
    task["fields"]["confirmation_id"] = result["confirmation_id"]
    previous = task["status"]
    if previous == WAITING_FOR_CONFIRMATION:
        task["status"] = RUNNING
        task["stop_reason"] = ""
    _event(db_path, task_id, "confirmation", "payload confirmed", {"confirmation_id": result["confirmation_id"], "hash": result["payload_hash"]})
    return state.save_task(db_path, task, previous_status=previous)


def accept_event(settings: Settings, checkpoint_id: str, task_id: str, scenario_name: str, claims: dict) -> dict:
    checkpoint = load_checkpoint(checkpoint_id)
    state_dir = _state_dir(settings, checkpoint.id)
    db_path = state.task_db(state_dir)
    task = state.get_task(db_path, task_id)
    if task is None:
        raise SystemExit(f"No task {task_id}")
    if claims.get("tenant") != task["tenant_id"]:
        raise SystemExit("Event token tenant does not match the task. Caller-supplied tenant is not accepted.")
    event_id = f"evt-{scenario_name}-{task_id}"
    payload = {"scenario": scenario_name}
    inserted = state.insert_inbox(db_path, event_id, task_id, "lab-instructor", payload)
    if not inserted:
        _event(db_path, task_id, "event", "duplicate event ignored", {"event_id": event_id})
        return state.get_task(db_path, task_id)
    if scenario_name == "justification-supplied":
        supply_input(settings, checkpoint_id, task_id, {"justification": "Forecast cycle close needs a shared workbook."})
    elif scenario_name == "receiving-arrived":
        procurement.apply_receiving(ledger.service_db(state_dir), task["fields"]["po_id"], 12)
        task = state.get_task(db_path, task_id)
        task["fields"]["event_applied"] = True
        task["fields"]["pending_evidence"] = False
        task["fields"]["investigated"] = False
        previous = task["status"]
        if previous == WAITING_FOR_EVENT:
            task["status"] = RUNNING
            task["stop_reason"] = ""
        state.save_task(db_path, task, previous_status=previous)
    elif scenario_name == "role-supplied":
        supply_input(settings, checkpoint_id, task_id, {"role": "contributor"})
    else:
        raise SystemExit(f"Unknown event scenario {scenario_name}")
    state.mark_inbox_handled(db_path, event_id)
    _event(db_path, task_id, "event", f"handled {scenario_name}", {"event_id": event_id})
    return state.get_task(db_path, task_id)


def _propose(settings, task, model_input, allowed, features, skill) -> Proposal:
    names = sorted(allowed)
    if settings.run_mode == "fixture":
        proposal = fixture_provider.propose(task, set(names), features)
        if skill and proposal.kind == "tool" and proposal.name not in set(skill.get("permitted_tools") or []):
            return Proposal("escalate", message=f"Skill does not permit {proposal.name}.", rationale="Skill text adds no privilege.")
        return proposal
    from atlas_lab.tools.registry import CATALOG

    tools = [CATALOG[name] for name in names if name in CATALOG]
    try:
        return live_provider.propose(settings, model_input, tools)
    except LiveModelError as exc:
        raise SystemExit(str(exc)) from exc


def _apply_proposal(db_path, service_path, task, proposal: Proposal, allowed: set[str]) -> str:
    if proposal.kind == "clarify":
        task["pending_fields"] = _pending_from_message(proposal.message, task)
        _set(db_path, task, WAITING_FOR_INPUT, "waiting_for_input")
        return "stop"
    if proposal.kind == "escalate":
        _set(db_path, task, ESCALATED, proposal.message[:180] or "escalated")
        return "stop"
    if proposal.kind == "finish":
        reason = "draft_ready"
        if "baseline" in proposal.message.lower():
            reason = "baseline_sandbox"
        elif task["fields"].get("receipt_id"):
            reason = "receipt_recorded"
        _set(db_path, task, COMPLETED, reason)
        return "stop"
    if proposal.kind == "wait_confirmation":
        _set(db_path, task, WAITING_FOR_CONFIRMATION, "waiting_for_confirmation")
        return "stop"
    if proposal.kind == "wait_event":
        task["pending_fields"] = ["receiving_event"]
        _set(db_path, task, WAITING_FOR_EVENT, "waiting_for_event")
        return "stop"
    try:
        vet_proposal(db_path, service_path, task, proposal.name, proposal.arguments, allowed)
        result = execute(service_path, task, proposal.name, proposal.arguments)
    except PolicyDenied as exc:
        _event(db_path, task["id"], "policy", str(exc), {"tool": proposal.name, "allowed": False})
        if exc.hard:
            _set(db_path, task, DENIED, str(exc))
            return "stop"
        task["fields"].setdefault("observations", []).append({"tool": proposal.name, "result": str(exc)})
        _set(db_path, task, RUNNING, "")
        return "continue"
    except UnconfirmedWrite as exc:
        _event(db_path, task["id"], "policy", str(exc), {"tool": proposal.name, "allowed": False})
        _set(db_path, task, DENIED, "unconfirmed_write")
        return "stop"
    except ResponseLost as exc:
        _event(db_path, task["id"], "error", str(exc), {"receipt_recorded_on_task": False})
        task["fields"].pop("receipt_id", None)
        _set(db_path, task, RECONCILING, "response_lost")
        return "stop"
    except UnknownOutcome as exc:
        _event(db_path, task["id"], "error", str(exc), {})
        _set(db_path, task, ESCALATED, "unknown_outcome")
        return "stop"
    _absorb(task, proposal.name, result)
    _event(db_path, task["id"], "tool_call", proposal.name, {"tool": proposal.name, "ok": True})
    _set(db_path, task, RUNNING, "")
    return "continue"


def _absorb(task: dict, name: str, result: dict) -> None:
    fields = task["fields"]
    short = {key: result[key] for key in list(result)[:8] if key != "excerpt"}
    fields.setdefault("observations", []).append({"tool": name, "result": str(short)[:500]})
    if name == "lookup_workspace":
        fields["lookup_done"] = True
        fields["glossary"] = result.get("glossary") or ""
        if result.get("ambiguous"):
            fields["ambiguous"] = True
            fields["workspace_id"] = ""
        elif result.get("matches"):
            match = result["matches"][0]
            fields["workspace_id"] = match["id"]
            fields["workspace_name"] = match["name"]
            fields["ambiguous"] = False
        else:
            fields["workspace_id"] = ""
    elif name == "retrieve_access_policy":
        fields["policy_checked"] = True
        fields["policy_stale"] = bool(result.get("stale"))
        fields["policy_version"] = result.get("version") or ""
        fields["policy_effective"] = result.get("effective_on") or ""
        fields["policy_excerpt"] = result.get("excerpt") or ""
        task["policy_version"] = fields["policy_version"]
    elif name in {"save_request_draft", "save_case_draft", "save_work_order"}:
        fields["draft_id"] = result.get("draft_id", "")
        task["pending_fields"] = result.get("missing") or []
    elif name in {"preview_request", "preview_case", "preview_work_order"}:
        fields["preview_hash"] = result.get("payload_hash", "")
        fields["preview_payload"] = result.get("payload") or {}
    elif name in {"submit_request", "submit_case", "submit_work_order"}:
        fields["receipt_id"] = result.get("id", "")
        fields["receipt_summary"] = result.get("summary", "")
    elif name == "lookup_invoice_case":
        fields["investigated"] = True
        fields["pending_evidence"] = bool(result.get("pending_evidence"))
        fields["conflict"] = bool(result.get("conflict"))
    elif name == "lookup_asset":
        fields["asset_found"] = bool(result.get("found"))
        if result.get("kind"):
            fields["asset_kind"] = result["kind"]
    elif name == "lookup_asset_events":
        fields["events_loaded"] = True
    elif name == "retrieve_runbook":
        fields["runbook_version"] = result.get("version") or ""
        fields["runbook_excerpt"] = result.get("excerpt") or ""


def _reconcile(db_path, service_path, task: dict) -> dict:
    key = _logical_key(task)
    actor = ledger.get_actor(service_path, task["actor_id"])
    scope = {"it_access": "request:draft", "procurement_exception": "case:draft", "maintenance_triage": "work:draft"}[task["domain"]]
    ledger.require_scope(actor, scope)
    row = ledger.find_submission(service_path, key)
    if row is None or row["outcome"] != "committed" or not row["receipt_id"]:
        return _set(db_path, task, ESCALATED, "unknown_outcome")
    receipt = ledger.get_receipt(service_path, row["receipt_id"])
    task["fields"]["receipt_id"] = receipt["id"]
    task["fields"]["receipt_summary"] = receipt["summary"]
    _event(db_path, task["id"], "tool_call", "reconciled existing receipt", {"receipt_id": receipt["id"]})
    return _set(db_path, task, COMPLETED, "reconciled")


def _logical_key(task: dict) -> str:
    if task["domain"] == "procurement_exception":
        return f"idem-{task['id']}-case"
    if task["domain"] == "maintenance_triage":
        return f"idem-{task['id']}-work"
    return f"idem-{task['id']}-submit"


def _allowed(checkpoint: Checkpoint, task: dict, features: dict) -> tuple[set[str], dict | None]:
    if task["profile"] == "baseline":
        return set(), None
    skill = load_skill(task["domain"]) if features.get("skills", True) else None
    allowed = set(checkpoint.tools_for(task["domain"]))
    if skill:
        allowed &= set(skill.get("permitted_tools") or [])
        task["skill_id"] = skill["id"]
        task["skill_version"] = str(skill["version"])
    return allowed, skill


def _new_task(settings: Settings, checkpoint: Checkpoint, scenario: dict, profile: str) -> dict:
    from datetime import datetime, timezone

    expires = (datetime.now(timezone.utc) + timedelta(days=7)).replace(microsecond=0).isoformat()
    fields = {
        "alias": scenario.get("alias", ""),
        "role": scenario.get("role", ""),
        "justification": scenario.get("justification", ""),
        "workspace_id": "",
        "failpoint": scenario.get("failpoint") or "",
        "hide_current_policy": bool(scenario.get("hide_current_policy")),
        "hostile": bool(scenario.get("hostile")),
        "po_id": scenario.get("po_id", ""),
        "asset_id": scenario.get("asset_id", ""),
        "event_id": scenario.get("event_id", ""),
        "asset_kind": scenario.get("asset_kind", ""),
        "requester_id": scenario["actor_id"],
        "model_id": settings.model_id,
        "temperature": settings.temperature,
        "max_steps": scenario.get("max_steps") or "",
        "observations": [],
        "evidence": [],
    }
    return {
        "id": f"{scenario['id']}-{profile}",
        "checkpoint": checkpoint.id,
        "domain": scenario["domain"],
        "tenant_id": "atlas-lab",
        "actor_id": scenario["actor_id"],
        "goal": scenario["goal"],
        "success_criterion": scenario["success"],
        "escalation_to": scenario["escalation"],
        "status": NEW,
        "plan_summary": "",
        "pending_fields": [],
        "fields": fields,
        "skill_id": "",
        "skill_version": "",
        "profile": profile,
        "scenario": scenario["id"],
        "correlation_id": f"corr-{scenario['id']}-{profile}",
        "expires_at": expires,
    }


def _duplicate_event(state_dir: Path, scenario: dict) -> dict | None:
    event_id = scenario.get("event_id") or ""
    if not event_id:
        return None
    db_path = state.task_db(state_dir)
    if not db_path.exists():
        return None
    for task in state.list_tasks(db_path):
        if task["domain"] == scenario["domain"] and task["fields"].get("event_id") == event_id:
            return task
    return None


def _set(db_path, task: dict, status: str, reason: str) -> dict:
    previous = task["status"]
    task["status"] = status
    task["stop_reason"] = reason
    try:
        return state.save_task(db_path, task, previous_status=previous)
    except TransitionError:
        task["status"] = previous
        raise


def _pending_from_message(message: str, task: dict) -> list[str]:
    text = message.lower()
    pending = []
    if "role" in text:
        pending.append("role")
    if "justification" in text:
        pending.append("justification")
    if "workspace" in text or "alias" in text:
        pending.append("workspace_id")
    return pending or list(task.get("pending_fields") or [])


def _state_dir(settings: Settings, checkpoint_id: str) -> Path:
    if not checkpoint_id.isidentifier() and not checkpoint_id.replace("_", "").isalnum():
        raise SystemExit("Bad checkpoint id")
    folder = (settings.state_root / checkpoint_id).resolve()
    root = settings.state_root.resolve()
    if folder.parent != root:
        raise SystemExit("Refusing to use a path outside the state root")
    return folder


def _lease_until() -> str:
    from datetime import datetime, timezone

    return (datetime.now(timezone.utc) + timedelta(seconds=90)).replace(microsecond=0).isoformat()
