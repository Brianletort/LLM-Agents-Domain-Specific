# Troubleshooting

`Unknown checkpoint` means the clip's `checkpoint.yaml` is missing an `id`, or you are not in the repo root.

`Task ... already exists` means that scenario was already run. `reset --checkpoint` the clip and run it again.

`No knowledge index` means seed did not finish. Run `uv run python -m atlas_lab seed --checkpoint <id>`.

Live mode exits with `Fixture mode was not used` when the HTTP call fails. That is intentional. Fix the base URL, model id, or key, then run `doctor --live`.

Qdrant local mode can fail if two processes open the same checkpoint index. Run the worker and the MCP demo in sequence, not as two indexers. The MCP server reads SQLite and does not open Qdrant.

A 401 `wrong_audience` on `/api/workspaces` means the bearer token was minted for MCP. Mint one with audience `atlas-services`.

If `uv` is not recognized, install it with the command in `scripts/bootstrap.ps1` and open a new terminal.
