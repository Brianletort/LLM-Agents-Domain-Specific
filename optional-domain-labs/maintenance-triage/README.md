# Maintenance triage worker

Delegated task: triage a simulated vibration event for cooling unit CU-17 and prepare an inspection work order.

Verified means the lab service returned a work-order receipt. It does not mean the unit was repaired. The worker has no shutdown, restart, or device-control tool.

Event id `vib-17-a` opens one task. Running it again does not open a second task. Event id `vib-17-b` may open a different task.

Readings in the seed file are fixtures, not operating limits.

Skill: `skill.yaml` in this folder. Seed records: `shared/fixtures/catalogs/maintenance.json`. Checkpoint `m2c3`, scenario `maint-cu17`.
