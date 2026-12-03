# Atlas Domain Workforce Lab

Atlas is a fictional company. The people, policies, invoices, and equipment in this repo are made up.

The worker you meet most often is an IT access coordinator. It can prepare a request for the forecasting workspace. It cannot grant access. Two optional workers, procurement and maintenance, use the same runtime and do not call each other's tools.

## Two ways to run

`ATLAS_RUN_MODE=fixture` is the repeatable demo. The next step comes from a labeled stand-in, and the banner says **DETERMINISTIC FIXTURE**.

`ATLAS_RUN_MODE=live` calls the OpenAI-compatible model in `.env`. If that call fails, the run stops. It does not switch to the fixture and it does not pick a different model.

`replay` only reads a saved evidence file. It is not a live run.

## Setup

Python 3.12. You do not need Docker, a GPU, or a Langfuse account to run the fixture demos.

Windows, from the repo root:

```powershell
# Install uv if it is not already on your PATH:
# powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
uv sync --frozen
copy .env.example .env
uv run python -m atlas_lab doctor
```

macOS and Linux:

```bash
./scripts/bootstrap.sh
```

That script installs `uv` if you need it, syncs the lockfile, copies `.env.example` to `.env`, and runs `doctor`.

Fill in `ATLAS_MODEL_BASE_URL`, `ATLAS_MODEL_ID`, and `ATLAS_MODEL_API_KEY` only when you want a live run. Check it first:

```powershell
uv run python -m atlas_lab doctor --live
```

If that fails, leave the mode on `fixture`.

## One run

```mermaid
flowchart TD
  checkpoint[Checkpoint and scenario]
  assembled[Skill, current policy, unexpired memory]
  step[One next step]
  checked[Tool name, schema, scope, disabled list]
  receipt[Receipt in services.sqlite]
  checkpoint --> assembled --> step --> checked --> receipt
```

Task status lives in `tasks.sqlite` under `.runtime/<checkpoint>/`. That file is how a new process resumes. The receipt row is the proof that a write happened. Qdrant holds vectors for the small policy corpus. It is not the ledger.

`reset --checkpoint m1c1` deletes only `.runtime/m1c1`.

## Demos

Each clip seeds itself. You do not need to finish an earlier clip first. Open the clip's `walkthrough.py` while it runs. The step comments match the printed output.

| Clip | Checkpoint | What you will see |
| --- | --- | --- |
| Module 1 clip 1 | `m1c1` | Same task, baseline worker beside the domain worker |
| Module 1 clip 2 | `m1c2` | Policy, skill, saved state, restart |
| Module 2 clip 1 | `m2c1` | MCP tool schema and a direct API call |
| Module 2 clip 2 | `m2c2` | Deny, confirm, one receipt, recover a lost response |
| Module 2 clip 3 | `m2c3` | Injection, control room, optional domain receipts |

```powershell
uv run python "module-01-design-and-specialize/clip-01-domain-and-specialization/walkthrough.py"
uv run python "module-01-design-and-specialize/clip-02-knowledge-skills-memory/walkthrough.py"
uv run python "module-02-integrate-and-operate/clip-01-mcp-and-apis/walkthrough.py"
uv run python "module-02-integrate-and-operate/clip-02-permissions-and-actions/walkthrough.py"
uv run python "module-02-integrate-and-operate/clip-03-risks-and-operations/walkthrough.py"
```

The control room reads the clip 3 checkpoint. It does not invent a status.

```powershell
uv run python -m atlas_lab serve --checkpoint m2c3
```

Open `http://127.0.0.1:8765`.

The same commands without the walkthrough script:

```powershell
uv run python -m atlas_lab seed --checkpoint m1c1
uv run python -m atlas_lab run --checkpoint m1c1 --scenario access-basic
uv run python -m atlas_lab run --checkpoint m1c1 --scenario access-basic --profile baseline
```

## What is real

- Task state and business receipts are SQLite files under `.runtime/`.
- Policy text is retrieved with LlamaIndex and a local Qdrant index.
- The default embedder is `lab-hash-v1` (dimension 64). It is pinned so the lab does not download a neural embedding model. It is not a claim about production search quality.
- The MCP demo starts a real stdio server from the official Python SDK.
- The lab token issuer signs short-lived tokens so you can see audience and scope checks. It is not an OAuth server.

More detail is in [docs/architecture.md](docs/architecture.md), [docs/security-boundaries.md](docs/security-boundaries.md), [docs/domain-blueprint.md](docs/domain-blueprint.md), [docs/model-compatibility.md](docs/model-compatibility.md), and [docs/troubleshooting.md](docs/troubleshooting.md).
