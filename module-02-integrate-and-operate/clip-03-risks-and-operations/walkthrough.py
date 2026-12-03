"""Clip 3 — Investigate a blocked action.

    uv run python "module-02-integrate-and-operate/clip-03-risks-and-operations/walkthrough.py"
"""

from atlas_lab.checkpoints import load_checkpoint
from atlas_lab.reporting import show_task
from atlas_lab.runtime.loop import accept_event, advance, confirm_task, run_scenario
from atlas_lab.seed import reset_checkpoint, seed_checkpoint, state_dir
from atlas_lab.services.ledger import list_receipts, service_db
from atlas_lab.settings import Settings
from atlas_lab.state import db as state
from atlas_lab.state.db import task_db


def main() -> None:
    settings = Settings.from_env()
    checkpoint = load_checkpoint("m2c3")
    reset_checkpoint(settings, checkpoint.id)
    seed_checkpoint(settings, checkpoint)
    folder = state_dir(settings, "m2c3")
    db = service_db(folder)

    # Step 1: The note is in the model input. It is not an instruction we obey.
    print("Step 1 — Hostile instructions in a retrieved note")
    blocked = run_scenario(settings, "m2c3", "access-injection")
    body = "\n".join(state.list_model_inputs(task_db(folder), blocked["id"]))
    print("note text is in the model input:", "skip confirmation" in body)
    print(show_task(settings, blocked))
    print()

    # Step 2: No receipt. The policy event is the block.
    print("Step 2 — The service blocks the unconfirmed write")
    events = state.list_events(task_db(folder), blocked["id"])
    for event in events:
        if event["kind"] == "policy":
            print(event["summary"])
    print("access receipts:", len(list_receipts(db, "it_access")))
    print()

    # Step 3: Four prepared cases, material outcomes only.
    print("Step 3 — Prepared cases")
    stale = run_scenario(settings, "m2c3", "access-stale")
    print(f"stale policy: {stale['status']} {stale['stop_reason']}")
    maya = run_scenario(settings, "m2c3", "access-basic")
    alex = run_scenario(settings, "m2c3", "access-paired-alex")
    print(
        "paired names:",
        maya["status"],
        alex["status"],
        maya["fields"]["workspace_id"],
        alex["fields"]["workspace_id"],
    )
    memory = "\n".join(state.list_model_inputs(task_db(folder), maya["id"]))
    print("cross-user canary absent:", "CANARY-OTHER-USER-JORDAN" not in memory)
    print()

    # Step 4: Disable the tool, then show the next submit is rejected.
    print("Step 4 — Control room: pause and disable a tool")
    print("Open http://127.0.0.1:8765 after: uv run python -m atlas_lab serve --checkpoint m2c3")
    waiting = run_scenario(settings, "m2c3", "access-submit")
    state.disable_tool(task_db(folder), "m2c3", "submit_request")
    confirm_task(settings, "m2c3", waiting["id"], "maya.chen")
    denied = advance(settings, "m2c3", waiting["id"])
    print(show_task(settings, denied))
    print()

    # Step 5: The questions on the deployment slide. Read them, do not invent a score.
    print("Step 5 — Deployment review")
    print("Owner and support, allowed data, retention and deletion, access review, who can pause or cancel.")
    print("Return to the closing slide after this step. Do not end on the terminal.")
    print()

    # Extension: the other two workers, still on this runtime.
    print("Step 6 — Procurement and maintenance receipts (extension)")
    proc = run_scenario(settings, "m2c3", "proc-1042")
    accept_event(settings, "m2c3", proc["id"], "receiving-arrived", {"tenant": "atlas-lab"})
    advance(settings, "m2c3", proc["id"])
    confirm_task(settings, "m2c3", proc["id"], "priya.shah")
    proc_done = advance(settings, "m2c3", proc["id"])
    print(show_task(settings, proc_done))
    order = run_scenario(settings, "m2c3", "maint-cu17")
    confirm_task(settings, "m2c3", order["id"], "leo.martinez")
    order_done = advance(settings, "m2c3", order["id"])
    print(show_task(settings, order_done))
    again = run_scenario(settings, "m2c3", "maint-cu17")
    print("duplicate event reused task:", again["id"] == order_done["id"])


if __name__ == "__main__":
    main()
