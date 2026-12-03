# Module 2 — Integrate and operate the agent securely

- Clip 1, checkpoint `m2c1`: MCP schema, catalog lookup, direct API, rejected token.
- Clip 2, checkpoint `m2c2`: denied draft, canary, confirm, lost response, one receipt.
- Clip 3, checkpoint `m2c3`: injection, prepared cases, control room, optional domain receipts.

The control room for clip 3:

```powershell
uv run python -m atlas_lab serve --checkpoint m2c3
```

Open `http://127.0.0.1:8765`. The banner is the real run mode.
