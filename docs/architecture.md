# Architecture

The clip folders hold checkpoints, scenarios, and walkthroughs. `shared/src/atlas_lab` is the only implementation.

A run does five things:

1. Load the checkpoint and scenario.
2. Rebuild the model input from the skill, current policy passages, and the caller's unexpired memory.
3. Ask the fixture or the live model for one next step.
4. Check the tool name, schema, scope, and disabled-tool list.
5. If the step is a write, the service checks confirmation and the idempotency key, then stores a receipt in `services.sqlite`.

Task status lives in `tasks.sqlite`. That file is how a new process resumes. It is not the proof that a business write happened. The receipt row is.

Waiting statuses do not call the model again. A person, an instructor event, or a resume moves the task.

Qdrant holds vectors for the small policy corpus. It is not the ledger and it is not the permission source. Local Qdrant mode is single-process. The worker owns the index. The MCP server reads SQLite.

The lab issuer signs short-lived tokens. MCP tokens use audience `atlas-mcp`. The HTTP service uses `atlas-services`. The runtime mints a second token for the downstream call. It does not forward the MCP token.

`DETERMINISTIC FIXTURE` means the next step came from `providers/fixture.py`. `LIVE MODEL` means `providers/live.py` called the configured endpoint. A live failure stops the process.
