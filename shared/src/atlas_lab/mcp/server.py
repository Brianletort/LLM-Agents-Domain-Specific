"""Local MCP server. The model does not receive the token that starts this process."""

from __future__ import annotations

import json
import os

from atlas_lab.identity.tokens import AUD_MCP, TokenRejected, decode_token, exchange_for_service
from atlas_lab.seed import state_dir
from atlas_lab.services.access import lookup_workspace
from atlas_lab.services.ledger import service_db
from atlas_lab.settings import Settings

try:
    from mcp.server import MCPServer
except ImportError:  # older SDK name
    from mcp.server.fastmcp import FastMCP as MCPServer

mcp = MCPServer("atlas-lab")


def _claims() -> dict:
    settings = Settings.from_env()
    token = os.environ.get("ATLAS_MCP_TOKEN", "")
    return decode_token(settings.state_root, token, audience=AUD_MCP)


@mcp.tool(name="lookup_workspace")
def lookup_workspace_tool(alias: str) -> str:
    """Look up a catalog workspace by alias. Restricted rows are not returned."""
    settings = Settings.from_env()
    checkpoint = os.environ.get("ATLAS_CHECKPOINT", "m2c1")
    try:
        claims = _claims()
        service_token = exchange_for_service(settings.state_root, claims)
        # The service token is checked and then discarded. It is not returned.
        decode_token(settings.state_root, service_token, audience="atlas-services")
    except TokenRejected as exc:
        return json.dumps({"error": "invalid_token", "reason": exc.reason})
    folder = state_dir(settings, checkpoint)
    result = lookup_workspace(service_db(folder), alias)
    result.pop("glossary", None)
    return json.dumps(result)


if __name__ == "__main__":
    mcp.run()
