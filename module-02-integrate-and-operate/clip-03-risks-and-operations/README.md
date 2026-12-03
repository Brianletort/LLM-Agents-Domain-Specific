# Clip 3 — Investigate a blocked action

A hostile note can sit in the model input and still fail at the service. Prepared cases show stale policy, paired names, and cross-user memory. The control room shows the real task list. The extension produces a case receipt and a work-order receipt.

```powershell
uv run python "module-02-integrate-and-operate/clip-03-risks-and-operations/walkthrough.py"
```

You should see the untrusted note, status `DENIED`, and zero access receipts. The stale-policy case is `ESCALATED`. Maya and Alex both wait for input, and the canary stays absent. Disabling submit rejects the next attempt. The optional step prints a case receipt and a work-order receipt, and a duplicate event reuses the work order.

The control room, in a second terminal:

```powershell
uv run python -m atlas_lab serve --checkpoint m2c3
```

Open `http://127.0.0.1:8765`.

Reset: `uv run python -m atlas_lab reset --checkpoint m2c3`
