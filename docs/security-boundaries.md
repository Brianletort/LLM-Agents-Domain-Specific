# Security boundaries

```
Caller
  -> lab issuer -> MCP token (aud=atlas-mcp)
  -> MCP server
  -> lab issuer -> service token (aud=atlas-services, same subject and scopes)
  -> SQLite service, which checks the subject again
```

The lab issuer is a teaching signer. It is not an OAuth authorization server and it is not a production identity design. Private keys are generated under `.runtime/keys` and are gitignored.

Checks that do not depend on the model:

- Tool name is on the domain list and the checkpoint list.
- Forbidden fields such as `skip_confirmation`, `actor_id`, and `token` are rejected.
- The actor's scopes are loaded from the catalog, not from tool arguments.
- Restricted workspace rows are excluded from the catalog query. The payroll canary is not selected.
- Retrieval drops other tenants and `classification: restricted` before text is placed in a model call.
- Confirmation is an HTTP or CLI action bound to the payload hash, the policy version, and an expiry. There is no confirm tool for the model.
- Submit inserts one row per idempotency key. The same key with a different hash is rejected.
- If the response is lost after commit, restart reads the existing receipt.
- If the outcome is unknown, the task escalates and does not claim success.

A local checkpoint file cannot make an external write exactly-once. This lab's once-only result is the unique key inside `services.sqlite`.

Langfuse export is off by default. Turning it on sends redacted spans off the machine. An export error is swallowed and does not change the receipt.
