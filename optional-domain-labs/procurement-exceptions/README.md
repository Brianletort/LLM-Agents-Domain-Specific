# Procurement exception investigator

Delegated task: investigate invoice exception PO-1042 and prepare a case. The invoice quantity does not match a receiving row that is still pending. After a synthetic receiving event, the worker revises the draft and, once a person confirms it, the service returns a case receipt.

That receipt does not approve the invoice, pay it, or change a bank account.

The conflicting order PO-1048 escalates instead of being forced to match.

Skill: `skill.yaml` in this folder. Seed records: `shared/fixtures/catalogs/procurement.json`. The worker is started with checkpoint `m2c3` and scenario `proc-1042`.
