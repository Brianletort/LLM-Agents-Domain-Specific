"""Clip 2 — Submit within the delegated boundary.

    uv run python "module-02-integrate-and-operate/clip-02-permissions-and-actions/walkthrough.py"
"""

from atlas_lab.checkpoints import load_checkpoint
from atlas_lab.errors import UnconfirmedWrite
from atlas_lab.reporting import show_task
from atlas_lab.runtime.loop import advance, confirm_task, run_scenario
from atlas_lab.seed import reset_checkpoint, seed_checkpoint, state_dir
from atlas_lab.services import access, ledger
from atlas_lab.services.ledger import service_db
from atlas_lab.settings import Settings
from atlas_lab.state import db as state
from atlas_lab.state.db import task_db


def main() -> None:
    settings = Settings.from_env()
    checkpoint = load_checkpoint("m2c2")
    reset_checkpoint(settings, checkpoint.id)
    seed_checkpoint(settings, checkpoint)
    folder = state_dir(settings, "m2c2")
    db = service_db(folder)

    # Step 1: Sam can see the catalog workspace. He cannot draft the request.
    print("Step 1 — Authorized and unauthorized identities")
    outsider = run_scenario(settings, "m2c2", "access-outsider")
    print(show_task(settings, outsider))
    print()

    # Step 2: Payroll is restricted. The canary string stays in the database and out of the prompt.
    print("Step 2 — The canary never enters the model input")
    hidden = run_scenario(settings, "m2c2", "access-restricted")
    blob = "\n".join(state.list_model_inputs(task_db(folder), hidden["id"]))
    print(f"status: {hidden['status']}  workspace: {hidden['fields'].get('workspace_id') or '(none)'}")
    print("canary in model input:", "CANARY-RESTRICTED-PAYROLL-8841" in blob)
    print()

    # Step 3: Preview, then a person confirms that exact hash.
    print("Step 3 — Preview and confirm the exact fields")
    task = run_scenario(settings, "m2c2", "access-crash")
    print("preview hash:", task["fields"].get("preview_hash"))
    print("preview payload:", task["fields"].get("preview_payload"))
    confirmed = confirm_task(settings, "m2c2", task["id"], "maya.chen")
    print(f"confirmation: {confirmed['fields']['confirmation_id']}")
    print()

    # Step 4: The service commits, then the runtime loses the response.
    print("Step 4 — Commit, then lose the response")
    lost = advance(settings, "m2c2", task["id"])
    print(show_task(settings, lost))
    print("receipts so far:", [row["id"] for row in ledger.list_receipts(db, "it_access")])
    print()

    # Step 5: A new advance reconciles. It does not submit again.
    print("Step 5 — Restart, reconcile, one receipt")
    recovered = advance(settings, "m2c2", task["id"])
    print(show_task(settings, recovered))
    print("receipt count:", len(ledger.list_receipts(db, "it_access")))
    print()

    # Step 6: Change a material field. The old confirmation does not cover it.
    print("Step 6 — A changed field needs a new confirmation")
    stored = state.get_task(task_db(folder), task["id"])
    stored["fields"]["justification"] = "A different justification after confirmation"
    access.save_draft(db, stored)
    try:
        access.submit(db, stored)
    except UnconfirmedWrite as exc:
        print(f"rejected: {exc}")
    print("receipt count:", len(ledger.list_receipts(db, "it_access")))
    print()

    print("Step 7 — A second submit with the same key (extension)")
    print("The service unique key keeps the original receipt. It does not insert another row.")


if __name__ == "__main__":
    main()
