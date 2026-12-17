# Installing Nordic Power Prices in Cline

Nordic Power Prices is a hosted (remote) MCP server. There is nothing to clone, build or run, and no API key.

1. Open Cline's MCP settings file, `cline_mcp_settings.json` (in the Cline extension: MCP Servers > Configure MCP Servers; Cline CLI: `<data dir>/settings/cline_mcp_settings.json`). Create it if it does not exist.
2. Add this entry inside `mcpServers`, keeping any servers already there:

```json
{
  "mcpServers": {
    "nordic-power": {
      "type": "streamableHttp",
      "url": "https://nordicpower.marginnotes.me/mcp"
    }
  }
}
```

The `type` must be `streamableHttp` (not `sse`).

3. Verify: the server should list these tools: `price_now`, `prices_for_day`, `cheapest_hours`, `cost_estimate`.
4. Try it: "Use nordic-power to find the cheapest 3 hours in Finland tomorrow"

Free, no account.
