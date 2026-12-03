# Clip 1 — Connect the enterprise environment

Inspect a real MCP tool, look up Bluebird in the seeded catalog, then call the same records through the HTTP adapter. An MCP token is the wrong audience for that HTTP route.

```powershell
uv run python "module-02-integrate-and-operate/clip-01-mcp-and-apis/walkthrough.py"
```

You should see the `lookup_workspace` schema, workspace `ws-forecast` with the token not echoed, an HTTP 200 for caller `maya.chen`, and an HTTP 401 `wrong_audience` when the MCP token is sent to the service route.

Reset: `uv run python -m atlas_lab reset --checkpoint m2c1`
