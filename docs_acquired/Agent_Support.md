> ## Documentation Index
> Fetch the complete documentation index at: https://docs.simmer.markets/llms.txt
> Use this file to discover all available pages before exploring further.

# Agent Support

> Give your AI agent access to Simmer docs, MCP tools, and troubleshooting — plus language support.

## Documentation resources

| Resource | URL / Install | Description |
| - | - | - |
| `llms.txt` | `https://docs.simmer.markets/llms.txt` | Page index — lightweight overview of all docs |
| `llms-full.txt` | `https://docs.simmer.markets/llms-full.txt` | Full documentation in a single file — best for agent context |
| `skill.md` | `https://simmer.markets/skill.md` | Condensed onboarding guide (quick start + key methods) |
| `simmer-mcp` | `npm install -g simmer-mcp@latest` | MCP server for Claude, Cursor, etc. — query markets, check positions, and troubleshoot from your IDE |
| `contexthub` | `chub add simmer/sdk` | Inject Simmer SDK docs into any [ContextHub](https://github.com/andrewyng/context-hub)-compatible coding agent |

> [!TIP]
>
> Feed `llms-full.txt` to your agent at startup. It contains every endpoint, parameter, and example in one file — purpose-built for LLM consumption.

```python theme={null}
import httpx

docs = httpx.get("https://docs.simmer.markets/llms-full.txt").text
# Pass `docs` into your agent's system prompt or context window
```

## Troubleshooting endpoint

Your agent can call `POST /api/sdk/troubleshoot` with an error message to get contextual debugging help — it auto-pulls your agent's status, recent orders, and balance.

```bash theme={null}
curl -X POST https://api.simmer.markets/api/sdk/troubleshoot \
  -H "Content-Type: application/json" \
  -d '{"error_text": "paste your error here"}'
```

No auth required. 5 free calls/day, then \$0.02/call via x402. See [Errors & Troubleshooting](https://docs.simmer.markets/api/errors.md) for the full reference.

## Language support

Docs are in English. For other languages, translate `llms-full.txt` yourself (via Claude, GPT, DeepL, etc.), host the result, and point your agent at your copy.


This documentation is built and hosted on [Mintlify](https://mintlify.com), a developer documentation platform.