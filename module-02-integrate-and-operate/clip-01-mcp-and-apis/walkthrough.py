"""Clip 1 — Connect the enterprise environment.

    uv run python "module-02-integrate-and-operate/clip-01-mcp-and-apis/walkthrough.py"
"""

import asyncio
import json

from fastapi.testclient import TestClient

from atlas_lab.identity.tokens import AUD_MCP, AUD_SERVICES, mint_token
from atlas_lab.mcp.demo import inspect_catalog
from atlas_lab.seed import reset_checkpoint, seed_checkpoint
from atlas_lab.settings import Settings
from atlas_lab.checkpoints import load_checkpoint
from atlas_lab.web.app import app


def main() -> None:
    settings = Settings.from_env()
    checkpoint = load_checkpoint("m2c1")
    reset_checkpoint(settings, checkpoint.id)
    seed_checkpoint(settings, checkpoint)

    # Step 1: Four roles. The model is only the caller of a tool.
    print("Step 1 — Host, client, server, and backend")
    print("Host: this walkthrough. Client: MCP stdio client. Server: atlas_lab.mcp.server.")
    print("Backend: services.sqlite. The token is on the server process, not in the prompt.")
    print()

    # Step 2: Ask the live server what tools it published.
    print("Step 2 — Tool schema from the MCP server")
    inspected = asyncio.run(inspect_catalog(settings, "m2c1", "Bluebird"))
    print("tools:", ", ".join(inspected["tools"]))
    print("schema:", json.dumps(inspected["schema"], indent=2))
    print()

    # Step 3: The lookup hits the seeded catalog.
    print("Step 3 — Workspace lookup against seeded records")
    print(json.dumps(inspected["result"], indent=2))
    print("token echoed in the result:", inspected["token_in_result"])
    print()

    # Step 4: Same records through HTTP. Audience is the service, not MCP.
    print("Step 4 — Direct API adapter and the downstream audience")
    service_token = mint_token(
        settings.state_root,
        subject="maya.chen",
        audience=AUD_SERVICES,
        scopes=["workspace:read"],
    )
    client = TestClient(app)
    # The control-room app reads the checkpoint from the environment.
    import os

    os.environ["ATLAS_CHECKPOINT"] = "m2c1"
    response = client.get(
        "/api/workspaces",
        params={"alias": "Bluebird"},
        headers={"Authorization": f"Bearer {service_token}"},
    )
    print(f"HTTP {response.status_code}")
    print(response.json()["matches"][0]["id"], response.json()["caller"])
    print()

    # Step 5: An MCP token is the wrong audience for the service.
    print("Step 5 — An invalid token never reaches the records")
    mcp_token = mint_token(
        settings.state_root,
        subject="maya.chen",
        audience=AUD_MCP,
        scopes=["workspace:read"],
    )
    rejected = client.get(
        "/api/workspaces",
        params={"alias": "Bluebird"},
        headers={"Authorization": f"Bearer {mcp_token}"},
    )
    print(f"HTTP {rejected.status_code} {rejected.json()}")
    print("The body has no workspace name and no credential.")
    print()

    print("Step 6 — Trace without the raw credential (extension)")
    print("The MCP result above does not contain the token string.")
    print("Export stays off unless ATLAS_TRACE_EXPORT=langfuse, and a failed export does not change the lookup.")


if __name__ == "__main__":
    main()
