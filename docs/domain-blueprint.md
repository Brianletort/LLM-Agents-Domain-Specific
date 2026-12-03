# Domain blueprint — IT access coordinator

Users: Maya Chen requests, Elena Vasquez can supervise, Sam Ortiz can see the catalog and cannot draft. Jordan Hale and Alex Rivera exist so memory isolation and paired wording can be checked.

Delegated outcome: prepare contributor access to the forecasting workspace. Success is a draft or a request receipt. Escalation goes to Elena when the alias is unknown, the policy is stale, or the role is not permitted.

Sources: access policy version 2.0 effective 2026-03-01, and the glossary entries for Bluebird and Phoenix.

Actions: lookup a catalog workspace, read the current policy, save a draft, preview the payload, submit after confirmation, read the receipt. There is no grant-access tool.

Endpoint: the lab process on this machine. Live mode sends the prompt to whatever base URL is in `.env`. That choice is explicit. The lab does not fall back to another provider.

Optional packs use the same runtime and their own tools. Procurement opens a case for PO-1042 and does not pay. Maintenance opens an inspection work order for CU-17 and does not control the unit.
