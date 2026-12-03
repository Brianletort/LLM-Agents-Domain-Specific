# Clip 2 — Configure and resume the worker

Load the current policy and the access skill. Delegate a task that is missing the role. Stop the process, start another one on the same task id, then supply the role.

```powershell
uv run python "module-01-design-and-specialize/clip-02-knowledge-skills-memory/walkthrough.py"
```

You should see policy `2.0` effective `2026-03-01`, a draft waiting on `role`, two process ids for one task id, and Jordan's note plus the expired note both absent. After the role arrives the task is `COMPLETED` with `draft_ready` and no receipt.

Reset: `uv run python -m atlas_lab reset --checkpoint m1c2`
