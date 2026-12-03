"""Clip 2 — Configure knowledge, skills, and memory.

    uv run python "module-01-design-and-specialize/clip-02-knowledge-skills-memory/walkthrough.py"
"""

import os
import subprocess
import sys

from atlas_lab.paths import ROOT, SRC
from atlas_lab.reporting import show_task
from atlas_lab.runtime.loop import advance, run_scenario, supply_input
from atlas_lab.seed import reset_checkpoint, seed_checkpoint, state_dir
from atlas_lab.services.access import retrieve_policy
from atlas_lab.services.ledger import glossary_entry, service_db
from atlas_lab.settings import Settings
from atlas_lab.skills.loader import load_skill
from atlas_lab.state import db as state
from atlas_lab.checkpoints import load_checkpoint


def main() -> None:
    settings = Settings.from_env()
    checkpoint = load_checkpoint("m1c2")
    reset_checkpoint(settings, checkpoint.id)
    seed_checkpoint(settings, checkpoint)
    db = service_db(state_dir(settings, "m1c2"))

    # Step 1: Version and effective date come from the service, not the chat.
    print("Step 1 — Policy version, effective date, glossary")
    policy = retrieve_policy(db)
    print(f"{policy['id']} version {policy['version']} effective {policy['effective_on']}")
    print(policy["excerpt"])
    print("Bluebird:", glossary_entry(db, "Bluebird")["meaning"])
    print("Phoenix:", glossary_entry(db, "Phoenix")["meaning"])
    print()

    # Step 2: The skill names the procedure. It does not add a permission.
    print("Step 2 — Load the access skill and delegate a task missing the role")
    skill = load_skill("it_access")
    print(f"{skill['id']} {skill['version']} from {skill['path']}")
    print("permitted tools:", ", ".join(skill["permitted_tools"]))
    task = run_scenario(settings, "m1c2", "access-missing-role")
    print(show_task(settings, task))
    print()

    # Step 3: The draft is already a row. The role is still empty.
    print("Step 3 — Saved state and a pending input")
    print(f"draft: {task['fields']['draft_id']}")
    print(f"pending: {task['pending_fields']}")
    print(f"status: {task['status']}")
    print()

    # Step 4: A second process loads the same task id.
    print("Step 4 — Stop and start a new process on the same task id")
    env = os.environ.copy()
    env["ATLAS_STATE_ROOT"] = str(settings.state_root)
    env["ATLAS_RUN_MODE"] = settings.run_mode
    env["PYTHONPATH"] = str(SRC)
    completed = subprocess.run(
        [sys.executable, "-m", "atlas_lab", "resume", "--checkpoint", "m1c2", "--task", task["id"]],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    print(completed.stdout)
    if completed.returncode != 0:
        print(completed.stderr)
        raise SystemExit(completed.returncode)
    events = state.list_events(state.task_db(state_dir(settings, "m1c2")), task["id"])
    pids = [event["payload"]["pid"] for event in events if event["kind"] == "process"]
    print(f"process ids: {pids[0]} then {pids[-1]}")
    print()

    # Step 5: Read the model input the worker actually stored.
    print("Step 5 — Other-user memory and an expired entry stay out")
    body = "\n".join(state.list_model_inputs(state.task_db(state_dir(settings, "m1c2")), task["id"]))
    print("Maya's forecast-cycle note is in the model input:", "forecast cycle" in body)
    print("Jordan's private note is absent:", "CANARY-OTHER-USER-JORDAN" not in body)
    print("Expired note is absent:", "CANARY-EXPIRED-MEMORY" not in body)
    print()

    # Step 6: Supply the role. The goal is not retyped.
    print("Step 6 — Supply the role and continue the draft")
    supply_input(settings, "m1c2", task["id"], {"role": "contributor"})
    continued = advance(settings, "m1c2", task["id"])
    print(show_task(settings, continued))
    print()

    print("Step 7 — Policy can change while a task is paused (extension)")
    print("On resume the worker reads the current policy row again.")
    print("An old confirmation does not survive a new policy version. Clip 2 of module 2 shows that check on a write.")


if __name__ == "__main__":
    main()
