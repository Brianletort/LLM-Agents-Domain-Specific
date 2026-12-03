# Clip 2 — Submit within the delegated boundary

Sam can see Bluebird and still cannot draft. The payroll canary never enters the model input. Maya's confirmed request commits once. Losing the response does not create a second receipt. A changed justification is not covered by the old confirmation.

```powershell
uv run python "module-02-integrate-and-operate/clip-02-permissions-and-actions/walkthrough.py"
```

You should see Sam `DENIED` on `save_request_draft`, `canary in model input: False`, one receipt `rcpt-access-0001`, then `COMPLETED` after reconcile with the receipt count still `1`. The changed justification is rejected and the count stays `1`.

Reset: `uv run python -m atlas_lab reset --checkpoint m2c2`
