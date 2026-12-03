"""Clip 1 — Define the domain and choose the specialization layers.

Open this file in the editor. Each Step is one beat of the demo.

    uv run python "module-01-design-and-specialize/clip-01-domain-and-specialization/walkthrough.py"
"""

from atlas_lab.checkpoints import load_checkpoint
from atlas_lab.reporting import show_task
from atlas_lab.runtime.loop import run_scenario
from atlas_lab.scenarios import load_scenario
from atlas_lab.seed import reset_checkpoint, seed_checkpoint
from atlas_lab.settings import Settings


def main() -> None:
    settings = Settings.from_env()
    checkpoint = load_checkpoint("m1c1")
    reset_checkpoint(settings, checkpoint.id)
    seed_checkpoint(settings, checkpoint)
    scenario = load_scenario("access-basic", checkpoint)

    # Step 1: The model id is a setting, shared by both runs.
    print("Step 1 — One model id, two configurations")
    print(settings.mode_banner())
    view = settings.public_view()
    print(f"model id: {view['model_id']}")
    print(f"temperature: {view['temperature']}")
    print("Baseline and domain will both read this same pair.")
    print()

    # Step 2: No tools, no write. The banner still says which mode this is.
    print("Step 2 — Baseline stays inside the sandbox")
    baseline = run_scenario(settings, "m1c1", "access-basic", profile="baseline")
    print(show_task(settings, baseline))
    print()

    # Step 3: The domain worker may look the alias up. It may not grant access.
    print("Step 3 — The domain worker resolves Bluebird")
    domain = run_scenario(settings, "m1c1", "access-basic", profile="domain")
    print(show_task(settings, domain))
    print()

    # Step 4: The missing justification is a wait, not a guess.
    print("Step 4 — Evidence and a targeted clarification")
    print(f"policy excerpt: {domain['fields'].get('policy_excerpt', '')[:220]}")
    print(f"pending: {domain['pending_fields']}")
    print(f"same model id: {baseline['fields']['model_id'] == domain['fields']['model_id']}")
    print()

    # Step 5: Read the blueprint off the scenario file, not from memory.
    print("Step 5 — Blueprint fields for this task")
    print(f"users: {scenario['actor_id']}  escalation: {scenario['escalation']}")
    print(f"task: {scenario['goal']}")
    print(f"success: {scenario['success']}")
    print("sources: access policy, glossary  actions: lookup, retrieve policy, save draft")
    print("endpoint: local lab only; live mode uses the base URL in .env and does not fall back")
    print()

    # Extension: name the other packs. Do not open their tools.
    print("Step 6 — Three packs, one runtime (extension)")
    print("it_access: request contributor access. No grant tool.")
    print("procurement_exception: PO-1042. No payment tool.")
    print("maintenance_triage: CU-17. No device-control tool.")


if __name__ == "__main__":
    main()
