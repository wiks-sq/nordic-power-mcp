# Nordic Power Prices: MCP server for Finland and Baltic electricity spot prices

[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-wiks-sq-nordic-power-mcp-8e33ed0c/badge.svg)](https://www.tensorblock.co/mcp/servers/github-wiks-sq-nordic-power-mcp-8e33ed0c)

Ask your AI assistant what electricity costs right now in Finland, Estonia, Latvia or Lithuania, and when the cheapest hours are. Data: day-ahead spot prices from the public Elering API (Nord Pool).

**Endpoint (streamable HTTP):** `https://nordicpower.marginnotes.me/mcp` · [Website](https://nordicpower.marginnotes.me/) · free, no account

```bash
claude mcp add --transport http nordic-power https://nordicpower.marginnotes.me/mcp
```

Cursor (`mcp.json`): `{"mcpServers":{"nordic-power":{"url":"https://nordicpower.marginnotes.me/mcp"}}}`

| Tool | What it does |
|---|---|
| `price_now` | current spot price in a zone |
| `prices_for_day` | hourly prices for a day |
| `cheapest_hours` | cheapest N hours (for scheduling a sauna, EV charging, dishwasher) |
| `cost_estimate` | cost of a load of X kWh over a given time window |

Args: `zone` (`fi`, `ee`, `lv`, `lt`; default `fi`), `include_vat` (default true).

Stdlib Python, no dependencies: `python3 server.py`. MIT license. Not financial advice; prices are informational.

Free to use. If it saves you money you can [buy me a coffee](https://buymeacoffee.com/wikssq).
