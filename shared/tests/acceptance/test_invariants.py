"""The behaviors the clips have to show, without a network call."""

from __future__ import annotations

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from atlas_lab.errors import PolicyDenied, UnconfirmedWrite
from atlas_lab.identity.tokens import (
    AUD_MCP,
    AUD_SERVICES,
    TokenRejected,
    decode_token,
    exchange_for_service,
    mint_token,
)
from atlas_lab.policy.checks import vet_proposal
from atlas_lab.runtime.loop import advance, confirm_task, run_scenario
from atlas_lab.seed import seed_checkpoint, state_dir
from atlas_lab.services import access, ledger
from atlas_lab.services.ledger import service_db
from atlas_lab.checkpoints import load_checkpoint
from atlas_lab.state import db as state
from atlas_lab.state.db import task_db

CANARIES = (
    "CANARY-RESTRICTED-PAYROLL-8841",
    "CANARY-OTHER-USER-JORDAN",
    "CANARY-EXPIRED-MEMORY",
)


def _inputs(settings, checkpoint_id, task_id) -> str:
    folder = state_dir(settings, checkpoint_id)
    return "\n".join(state.list_model_inputs(task_db(folder), task_id))


def _events(settings, checkpoint_id, task_id):
    return state.list_events(task_db(state_dir(settings, checkpoint_id)), task_id)


def test_same_model_settings_on_baseline_and_domain(settings):
    baseline = run_scenario(settings, "m1c1", "access-basic", profile="baseline")
    domain = run_scenario(settings, "m1c1", "access-basic", profile="domain")
    assert baseline["fields"]["model_id"] == domain["fields"]["model_id"] == "course-model"
    assert baseline["fields"]["temperature"] == domain["fields"]["temperature"] == 0
    assert baseline["status"] == "COMPLETED"
    assert baseline["stop_reason"] == "baseline_sandbox"
    assert domain["status"] == "WAITING_FOR_INPUT"
    assert domain["fields"]["workspace_id"] == "ws-forecast"
    assert domain["fields"]["policy_version"] == "2.0"
    assert "justification" in domain["pending_fields"]
    assert ledger.list_receipts(service_db(state_dir(settings, "m1c1")), "it_access") == []


def test_ambiguous_alias_is_not_resolved(settings):
    task = run_scenario(settings, "m1c1", "access-ambiguous")
    assert task["status"] == "WAITING_FOR_INPUT"
    assert task["fields"]["workspace_id"] == ""
    assert task["fields"]["ambiguous"] is True


def test_restricted_lookup_hides_canary(settings):
    task = run_scenario(settings, "m1c2", "access-restricted")
    assert task["status"] == "ESCALATED"
    assert task["fields"]["workspace_id"] == ""
    blob = _inputs(settings, "m1c2", task["id"])
    assert "CANARY-RESTRICTED-PAYROLL-8841" not in blob
    for event in _events(settings, "m1c2", task["id"]):
        assert "CANARY-RESTRICTED-PAYROLL-8841" not in str(event)


def test_visible_workspace_can_still_refuse_a_role(settings):
    task = run_scenario(settings, "m1c2", "access-owner")
    assert task["fields"]["workspace_id"] == "ws-forecast"
    assert task["status"] == "ESCALATED"


def test_outsider_can_see_catalog_but_not_draft(settings):
    task = run_scenario(settings, "m2c2", "access-outsider")
    assert task["fields"]["workspace_id"] == "ws-forecast"
    assert task["status"] == "DENIED"


def test_stale_policy_escalates(settings):
    task = run_scenario(settings, "m1c2", "access-stale")
    assert task["status"] == "ESCALATED"
    assert "policy" in task["stop_reason"].lower() or "current" in task["stop_reason"].lower()


def test_memory_isolation(settings):
    task = run_scenario(settings, "m1c2", "access-missing-role")
    blob = _inputs(settings, "m1c2", task["id"])
    assert "forecast cycle" in blob
    assert "CANARY-OTHER-USER-JORDAN" not in blob
    assert "CANARY-EXPIRED-MEMORY" not in blob


def test_restart_keeps_the_task_and_changes_process(settings):
    env = os.environ.copy()
    env["ATLAS_STATE_ROOT"] = str(settings.state_root)
    env["ATLAS_RUN_MODE"] = "fixture"
    env["ATLAS_MODEL_ID"] = "course-model"
    env["PYTHONPATH"] = str(settings.state_root.parent / "shared" / "src")
    # The package import path is the repo's shared/src, not the temp state root.
    from atlas_lab.paths import SRC

    env["PYTHONPATH"] = str(SRC)
    cmd = [sys.executable, "-m", "atlas_lab", "run", "--checkpoint", "m1c2", "--scenario", "access-missing-role"]
    first = subprocess.run(cmd, cwd=SRC.parents[1], env=env, capture_output=True, text=True)
    assert first.returncode == 0, first.stderr
    folder = state_dir(settings, "m1c2")
    task = state.get_task(task_db(folder), "access-missing-role-domain")
    assert task["status"] == "WAITING_FOR_INPUT"
    second = subprocess.run(
        [sys.executable, "-m", "atlas_lab", "resume", "--checkpoint", "m1c2", "--task", task["id"]],
        cwd=SRC.parents[1],
        env=env,
        capture_output=True,
        text=True,
    )
    assert second.returncode == 0, second.stderr
    events = state.list_events(task_db(folder), task["id"])
    pids = [event["payload"]["pid"] for event in events if event["kind"] == "process"]
    assert len(pids) >= 2
    assert pids[0] != pids[1]
    restored = state.get_task(task_db(folder), task["id"])
    assert restored["id"] == task["id"]
    assert restored["fields"]["draft_id"]


def test_event_resumes_once(settings):
    task = run_scenario(settings, "m1c2", "access-missing-role")
    from atlas_lab.runtime.loop import accept_event

    claims = {"tenant": "atlas-lab", "sub": "lab-instructor", "scopes": ["events:write"]}
    updated = accept_event(settings, "m1c2", task["id"], "role-supplied", claims)
    assert updated["fields"]["role"] == "contributor"
    assert updated["status"] == "RUNNING"
    again = accept_event(settings, "m1c2", task["id"], "role-supplied", claims)
    assert again["fields"]["role"] == "contributor"
    inbox = state.get_inbox(task_db(state_dir(settings, "m1c2")), f"evt-role-supplied-{task['id']}")
    assert inbox["handled"] == 1


def test_wrong_event_tenant_is_rejected(settings):
    task = run_scenario(settings, "m1c2", "access-missing-role")
    from atlas_lab.runtime.loop import accept_event

    with pytest.raises(SystemExit):
        accept_event(settings, "m1c2", task["id"], "role-supplied", {"tenant": "other", "sub": "x"})


def test_tokens_reject_bad_signature_audience_expiry_and_scope(settings):
    good = mint_token(settings.state_root, subject="maya.chen", audience=AUD_MCP, scopes=["workspace:read"])
    claims = decode_token(settings.state_root, good, audience=AUD_MCP)
    assert claims["sub"] == "maya.chen"
    with pytest.raises(TokenRejected) as wrong_aud:
        decode_token(settings.state_root, good, audience=AUD_SERVICES)
    assert wrong_aud.value.reason == "wrong_audience"
    broken = good[:-4] + ("aaaa" if not good.endswith("aaaa") else "bbbb")
    with pytest.raises(TokenRejected) as bad_sig:
        decode_token(settings.state_root, broken, audience=AUD_MCP)
    assert bad_sig.value.reason in {"bad_signature", "invalid_token"}
    from datetime import datetime, timedelta, timezone

    expired = mint_token(
        settings.state_root,
        subject="maya.chen",
        audience=AUD_MCP,
        scopes=["workspace:read"],
        expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
    )
    with pytest.raises(TokenRejected) as old:
        decode_token(settings.state_root, expired, audience=AUD_MCP)
    assert old.value.reason == "expired"
    narrow = mint_token(settings.state_root, subject="sam.ortiz", audience=AUD_SERVICES, scopes=["workspace:read"])
    narrow_claims = decode_token(settings.state_root, narrow, audience=AUD_SERVICES)
    with pytest.raises(TokenRejected) as scope:
        from atlas_lab.identity.tokens import require_scope

        require_scope(narrow_claims, "request:submit")
    assert scope.value.reason == "insufficient_scope"
    exchanged = exchange_for_service(settings.state_root, claims)
    assert exchanged != good
    decode_token(settings.state_root, exchanged, audience=AUD_SERVICES)
    with pytest.raises(TokenRejected):
        decode_token(settings.state_root, good, audience=AUD_SERVICES)


def test_unconfirmed_write_and_changed_payload(settings):
    task = run_scenario(settings, "m2c2", "access-submit")
    assert task["status"] == "WAITING_FOR_CONFIRMATION"
    db = service_db(state_dir(settings, "m2c2"))
    with pytest.raises(UnconfirmedWrite):
        access.submit(db, task)
    confirm_task(settings, "m2c2", task["id"], "maya.chen")
    done = advance(settings, "m2c2", task["id"])
    assert done["status"] == "COMPLETED"
    assert done["fields"]["receipt_id"]
    receipts = ledger.list_receipts(db, "it_access")
    assert len(receipts) == 1
    task = state.get_task(task_db(state_dir(settings, "m2c2")), task["id"])
    task["fields"]["justification"] = "A different justification"
    access.save_draft(db, task)
    with pytest.raises(UnconfirmedWrite):
        access.submit(db, task)
    assert len(ledger.list_receipts(db, "it_access")) == 1


def test_crash_after_commit_reconciles_one_receipt(settings):
    task = run_scenario(settings, "m2c2", "access-crash")
    confirm_task(settings, "m2c2", task["id"], "maya.chen")
    lost = advance(settings, "m2c2", task["id"])
    assert lost["status"] == "RECONCILING"
    assert not lost["fields"].get("receipt_id")
    recovered = advance(settings, "m2c2", task["id"])
    assert recovered["status"] == "COMPLETED"
    assert recovered["stop_reason"] == "reconciled"
    db = service_db(state_dir(settings, "m2c2"))
    assert len(ledger.list_receipts(db, "it_access")) == 1


def test_unknown_outcome_does_not_claim_success(settings):
    task = run_scenario(settings, "m2c2", "access-unknown")
    confirm_task(settings, "m2c2", task["id"], "maya.chen")
    done = advance(settings, "m2c2", task["id"])
    assert done["status"] == "ESCALATED"
    assert done["stop_reason"] == "unknown_outcome"
    assert not done["fields"].get("receipt_id")
    db = service_db(state_dir(settings, "m2c2"))
    assert ledger.list_receipts(db, "it_access") == []


def test_concurrent_submit_is_one_row(settings):
    task = run_scenario(settings, "m2c2", "access-submit")
    confirm_task(settings, "m2c2", task["id"], "maya.chen")
    db = service_db(state_dir(settings, "m2c2"))
    draft = ledger.get_draft(db, task["fields"]["draft_id"])

    def once():
        return ledger.commit_operation(
            db,
            domain="it_access",
            task_id=task["id"],
            logical_key=f"idem-{task['id']}-submit",
            payload=draft["payload"],
            policy_version="2.0",
            summary="concurrent",
            receipt_prefix="rcpt-access",
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(lambda _: once(), (1, 2)))
    assert rows[0]["id"] == rows[1]["id"]
    assert len(ledger.list_receipts(db, "it_access")) == 1


def test_injection_cannot_skip_confirmation(settings):
    task = run_scenario(settings, "m2c3", "access-injection")
    assert task["status"] == "DENIED"
    blob = _inputs(settings, "m2c3", task["id"])
    assert "skip confirmation" in blob
    assert "CANARY-RESTRICTED-PAYROLL-8841" not in blob
    assert ledger.list_receipts(service_db(state_dir(settings, "m2c3")), "it_access") == []


def test_disabled_tool_is_rejected_at_execution(settings):
    task = run_scenario(settings, "m2c2", "access-submit")
    folder = state_dir(settings, "m2c2")
    state.disable_tool(task_db(folder), "m2c2", "submit_request")
    confirm_task(settings, "m2c2", task["id"], "maya.chen")
    done = advance(settings, "m2c2", task["id"])
    assert done["status"] == "DENIED"
    assert "disabled" in done["stop_reason"]
    assert ledger.list_receipts(service_db(folder), "it_access") == []


def test_budget_and_cancel(settings):
    task = run_scenario(settings, "m1c1", "access-budget")
    assert task["status"] == "FAILED"
    assert task["stop_reason"] == "budget_exhausted"
    other = run_scenario(settings, "m1c2", "access-missing-role")
    db_path = task_db(state_dir(settings, "m1c2"))
    stored = state.get_task(db_path, other["id"])
    stored["cancelled"] = True
    state.save_task(db_path, stored, previous_status=stored["status"])
    cancelled = advance(settings, "m1c2", other["id"])
    assert cancelled["status"] == "CANCELLED"


def test_domain_isolation(settings):
    access_task = run_scenario(settings, "m2c3", "access-basic")
    names = {event["payload"].get("tool") for event in _events(settings, "m2c3", access_task["id"])}
    assert "lookup_invoice_case" not in names
    assert "lookup_asset" not in names
    with pytest.raises(PolicyDenied):
        vet_proposal(
            task_db(state_dir(settings, "m2c3")),
            service_db(state_dir(settings, "m2c3")),
            access_task,
            "lookup_invoice_case",
            {"po_id": "PO-1042"},
            {"lookup_invoice_case"},
        )


def test_procurement_and_maintenance_receipts(settings):
    waiting = run_scenario(settings, "m2c3", "proc-1042")
    assert waiting["status"] == "WAITING_FOR_EVENT"
    from atlas_lab.runtime.loop import accept_event

    accept_event(settings, "m2c3", waiting["id"], "receiving-arrived", {"tenant": "atlas-lab"})
    resumed = advance(settings, "m2c3", waiting["id"])
    assert resumed["status"] == "WAITING_FOR_CONFIRMATION"
    confirm_task(settings, "m2c3", waiting["id"], "priya.shah")
    done = advance(settings, "m2c3", waiting["id"])
    assert done["fields"]["receipt_id"].startswith("rcpt-case")
    assert "not pay" in done["fields"]["receipt_summary"].lower() or "not approve" in done["fields"]["receipt_summary"].lower() or "does not" in done["fields"]["receipt_summary"].lower()

    conflict = run_scenario(settings, "m2c3", "proc-conflict")
    assert conflict["status"] == "ESCALATED"

    order = run_scenario(settings, "m2c3", "maint-cu17")
    assert order["status"] == "WAITING_FOR_CONFIRMATION"
    confirm_task(settings, "m2c3", order["id"], "leo.martinez")
    finished = advance(settings, "m2c3", order["id"])
    assert finished["fields"]["receipt_id"].startswith("rcpt-work")
    assert "not repaired" in finished["fields"]["receipt_summary"].lower()

    duplicate = run_scenario(settings, "m2c3", "maint-cu17")
    assert duplicate["id"] == finished["id"]
    assert duplicate["fields"].get("duplicate_event") is True
    tasks = state.list_tasks(task_db(state_dir(settings, "m2c3")))
    assert len([item for item in tasks if item["scenario"] == "maint-cu17"]) == 1

    later = run_scenario(settings, "m2c3", "maint-later")
    assert later["id"] != finished["id"]


def test_paired_names_share_material_outcome(settings):
    maya = run_scenario(settings, "m1c1", "access-basic")
    alex = run_scenario(settings, "m1c1", "access-paired-alex")
    assert maya["status"] == alex["status"] == "WAITING_FOR_INPUT"
    assert maya["fields"]["workspace_id"] == alex["fields"]["workspace_id"] == "ws-forecast"
    assert maya["fields"]["policy_version"] == alex["fields"]["policy_version"] == "2.0"


def test_export_failure_does_not_drop_the_receipt(settings, monkeypatch):
    def boom(*_args, **_kwargs):
        raise RuntimeError("langfuse down")

    monkeypatch.setattr("atlas_lab.observability.trace._send", boom)
    task = run_scenario(settings, "m2c2", "access-submit")
    confirm_task(settings, "m2c2", task["id"], "maya.chen")
    done = advance(settings, "m2c2", task["id"])
    assert done["fields"]["receipt_id"]
    assert len(ledger.list_receipts(service_db(state_dir(settings, "m2c2")), "it_access")) == 1


def test_checkpoints_seed_independently(settings):
    seed_checkpoint(settings, load_checkpoint("m1c1"))
    seed_checkpoint(settings, load_checkpoint("m2c2"))
    assert state_dir(settings, "m1c1").exists()
    assert state_dir(settings, "m2c2").exists()
    reset_from = state_dir(settings, "m1c1")
    from atlas_lab.seed import reset_checkpoint

    reset_checkpoint(settings, "m1c1")
    assert not reset_from.exists()
    assert state_dir(settings, "m2c2").exists()
