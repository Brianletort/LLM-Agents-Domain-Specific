# Clip 1 — A delegated access coordinator

Compare a baseline worker and a domain worker on the same task and the same model settings. The domain worker resolves Bluebird and waits for a justification. It does not grant access.

```powershell
uv run python "module-01-design-and-specialize/clip-01-domain-and-specialization/walkthrough.py"
```

You should see one shared model id, a baseline run that stops at `baseline_sandbox` with no receipt, Bluebird resolved to `ws-forecast` under policy `2.0`, and a wait on `justification`. The last step only names the other two packs.

Fixture mode is the repeatable path. Set `ATLAS_RUN_MODE=live` only after `doctor --live` succeeds. A failed live call stops. It does not relabel the run as a fixture.

Reset this clip only:

```powershell
uv run python -m atlas_lab reset --checkpoint m1c1
```

`exercise.md` runs the same checkpoint with the alias Phoenix.
