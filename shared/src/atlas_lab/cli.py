"""Command line for the lab. Walkthroughs call the same functions."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from atlas_lab.checkpoints import load_checkpoint
from atlas_lab.identity.tokens import AUD_EVENTS, TokenRejected, decode_token, mint_token
from atlas_lab.providers.doctor import run_doctor
from atlas_lab.reporting import show_task
from atlas_lab.runtime.loop import accept_event, advance, confirm_task, run_scenario, supply_input
from atlas_lab.seed import reset_checkpoint, seed_checkpoint, state_dir
from atlas_lab.services.ledger import list_receipts, service_db
from atlas_lab.settings import Settings
from atlas_lab.state import db as state
from atlas_lab.util import redact


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="atlas_lab")
    sub = parser.add_subparsers(dest="cmd", required=True)

    doctor = sub.add_parser("doctor", help="Check the local lab and, in live mode, the model")
    doctor.add_argument("--live", action="store_true", help="Probe the configured model even in fixture mode")

    seed = sub.add_parser("seed")
    seed.add_argument("--checkpoint", required=True)

    reset = sub.add_parser("reset")
    reset.add_argument("--checkpoint", required=True)

    run = sub.add_parser("run")
    run.add_argument("--checkpoint", required=True)
    run.add_argument("--scenario", required=True)
    run.add_argument("--profile", choices=["domain", "baseline"])

    resume = sub.add_parser("resume")
    resume.add_argument("--checkpoint", required=True)
    resume.add_argument("--task", required=True)

    event = sub.add_parser("event")
    event.add_argument("--checkpoint", required=True)
    event.add_argument("--task", required=True)
    event.add_argument("--scenario", required=True)

    entered = sub.add_parser("input")
    entered.add_argument("--checkpoint", required=True)
    entered.add_argument("--task", required=True)
    entered.add_argument("--set", dest="pairs", action="append", required=True, help="field=value")

    confirm = sub.add_parser("confirm")
    confirm.add_argument("--checkpoint", required=True)
    confirm.add_argument("--task", required=True)
    confirm.add_argument("--actor", required=True)

    verify = sub.add_parser("verify")
    verify.add_argument("--checkpoint", required=True)
    verify.add_argument("--task", required=True)

    export = sub.add_parser("export-evidence")
    export.add_argument("--checkpoint", required=True)
    export.add_argument("--task", required=True)

    serve = sub.add_parser("serve")
    serve.add_argument("--checkpoint", required=True)

    worker = sub.add_parser("worker")
    worker.add_argument("--checkpoint", required=True)

    args = parser.parse_args(argv)
    settings = Settings.from_env()
    if args.cmd == "doctor":
        return _doctor(settings, args.live)
    if args.cmd == "seed":
        seed_checkpoint(settings, load_checkpoint(args.checkpoint))
        print(f"Seeded {args.checkpoint} under {state_dir(settings, args.checkpoint)}")
        return 0
    if args.cmd == "reset":
        reset_checkpoint(settings, args.checkpoint)
        print(f"Removed lab state for {args.checkpoint}")
        return 0
    if args.cmd == "run":
        task = run_scenario(settings, args.checkpoint, args.scenario, profile=args.profile)
        print(show_task(settings, task))
        return 0
    if args.cmd == "resume":
        task = advance(settings, args.checkpoint, args.task)
        print(show_task(settings, task))
        return 0
    if args.cmd == "event":
        token = mint_token(
            settings.state_root,
            subject="lab-instructor",
            audience=AUD_EVENTS,
            scopes=["events:write"],
        )
        try:
            claims = decode_token(settings.state_root, token, audience=AUD_EVENTS)
        except TokenRejected as exc:
            raise SystemExit(f"Event token rejected: {exc.reason}") from exc
        task = accept_event(settings, args.checkpoint, args.task, args.scenario, claims)
        print(show_task(settings, task))
        return 0
    if args.cmd == "input":
        updates = {}
        for pair in args.pairs:
            if "=" not in pair:
                raise SystemExit(f"Expected field=value, got {pair}")
            key, value = pair.split("=", 1)
            updates[key] = value
        task = supply_input(settings, args.checkpoint, args.task, updates)
        print(show_task(settings, task))
        return 0
    if args.cmd == "confirm":
        task = confirm_task(settings, args.checkpoint, args.task, args.actor)
        print(show_task(settings, task))
        return 0
    if args.cmd == "verify":
        return _verify(settings, args.checkpoint, args.task)
    if args.cmd == "export-evidence":
        path = _export(settings, args.checkpoint, args.task)
        print(path)
        return 0
    if args.cmd == "serve":
        import os

        import uvicorn

        os.environ["ATLAS_CHECKPOINT"] = args.checkpoint
        uvicorn.run("atlas_lab.web.app:app", host="127.0.0.1", port=settings.web_port, reload=False)
        return 0
    if args.cmd == "worker":
        return _worker(settings, args.checkpoint)
    raise SystemExit(f"Unknown command {args.cmd}")


def _doctor(settings: Settings, probe_live: bool) -> int:
    rows = run_doctor(settings, probe_live=probe_live)
    failed = False
    for name, detail, ok in rows:
        mark = "ok" if ok else "FAIL"
        print(f"{mark:4} {name}: {detail}")
        failed = failed or not ok
    return 1 if failed else 0


def _verify(settings: Settings, checkpoint_id: str, task_id: str) -> int:
    folder = state_dir(settings, checkpoint_id)
    task = state.get_task(state.task_db(folder), task_id)
    if task is None:
        print(f"No task {task_id}")
        return 1
    print(show_task(settings, task))
    inputs = "\n".join(state.list_model_inputs(state.task_db(folder), task_id))
    leaked = [needle for needle in ("CANARY-RESTRICTED-PAYROLL-8841", "CANARY-OTHER-USER-JORDAN", "CANARY-EXPIRED-MEMORY") if needle in inputs]
    if leaked:
        print("FAIL canary text in model input: " + ", ".join(leaked))
        return 1
    print("ok  model input has no seeded canary strings")
    return 0


def _export(settings: Settings, checkpoint_id: str, task_id: str) -> Path:
    folder = state_dir(settings, checkpoint_id)
    task = state.get_task(state.task_db(folder), task_id)
    events = state.list_events(state.task_db(folder), task_id)
    receipts = []
    service = service_db(folder)
    if service.exists():
        receipts = [row for row in list_receipts(service) if row["task_id"] == task_id]
    bundle = {
        "banner": settings.mode_banner(),
        "task": {key: task[key] for key in ("id", "status", "stop_reason", "domain", "actor_id", "correlation_id", "policy_version", "skill_id", "skill_version")},
        "events": [
            {"kind": event["kind"], "summary": redact(event["summary"]), "payload": event["payload"]}
            for event in events
        ],
        "receipts": receipts,
    }
    out = folder / "evidence" / f"{task_id}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(bundle, indent=2), encoding="utf-8")
    return out


def _worker(settings: Settings, checkpoint_id: str) -> int:
    folder = state_dir(settings, checkpoint_id)
    db_path = state.task_db(folder)
    if not db_path.exists():
        print("No tasks. Seed and run a scenario first.")
        return 0
    moved = 0
    for task in state.list_tasks(db_path):
        if task["status"] == "RUNNING" and not task.get("paused"):
            advance(settings, checkpoint_id, task["id"])
            moved += 1
    print(f"Advanced {moved} running task(s).")
    return 0
