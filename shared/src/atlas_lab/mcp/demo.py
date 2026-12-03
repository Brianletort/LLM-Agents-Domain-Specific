"""Call the local MCP server over stdio and return the tool list plus one lookup."""

from __future__ import annotations

import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from atlas_lab.identity.tokens import AUD_MCP, mint_token
from atlas_lab.paths import SRC
from atlas_lab.settings import Settings


async def inspect_catalog(settings: Settings, checkpoint_id: str, alias: str, *, token: str | None = None) -> dict:
    if token is None:
        token = mint_token(
            settings.state_root,
            subject="maya.chen",
            audience=AUD_MCP,
            scopes=["workspace:read", "request:draft"],
        )
    env = os.environ.copy()
    env["ATLAS_MCP_TOKEN"] = token
    env["ATLAS_CHECKPOINT"] = checkpoint_id
    env["ATLAS_STATE_ROOT"] = str(settings.state_root)
    env["ATLAS_RUN_MODE"] = settings.run_mode
    env["PYTHONPATH"] = str(SRC) + os.pathsep + env.get("PYTHONPATH", "")
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "atlas_lab.mcp.server"],
        env=env,
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            tools = getattr(listed, "tools", listed)
            names = []
            schema = None
            for tool in tools:
                name = getattr(tool, "name", None) or (tool.get("name") if isinstance(tool, dict) else "")
                names.append(name)
                if name == "lookup_workspace":
                    schema = getattr(tool, "inputSchema", None) or getattr(tool, "input_schema", None)
            result = await session.call_tool("lookup_workspace", arguments={"alias": alias})
    text = _tool_text(result)
    return {"tools": names, "schema": schema, "result": json.loads(text), "token_in_result": token in text}


def _tool_text(result) -> str:
    content = getattr(result, "content", None)
    if content:
        first = content[0]
        return getattr(first, "text", str(first))
    if isinstance(result, dict):
        return json.dumps(result)
    return str(result)
