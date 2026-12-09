# Native OpenClaw discovery and STDIO reconnect

Exact observed candidate `f612fd8eb60cfc578b4fd71892635beed03ff804`, tree `63e2f633355325267d0e0a6cbc5cf989ce885f47`. [Exact Linux CI](https://github.com/zarbopiero963-droid/SIMMER-MASTER/actions/runs/48341013980/job/148435152850) is separate from these Agent37 observations.

- [OpenClaw CLI discovery](HRM06_OPENCLAW_LOCAL_VERIFIED.json): native OpenClaw 2026.11.3 created a fresh local STDIO session and discovered five expected contract names, no diagnostics and two OpenClaw resource wrappers. Temporary isolated config, no credentials, model turn, tool invocation or provider traffic. The first configured launch was rejected by OpenClaw's startup policy for PYTHONPATH. Used its [documented explicit working directory](https://docs.openclaw.ai/tools/mcp), not an environment bypass; only the second launch succeeded. This does not certify external hosting, in-agent invocation or HRM-06 end-to-end.
- [STDIO reconnect on Agent37](HRM18_RECONNECT_AGENT37.json): two actual new sessions on the same scoped SIM account. Two identity preflights and two target portfolio GETs all HTTP 200, first transport closed explicitly, old context rejected, fresh handshake and distinct MCP requests, same projected fields, no forwarded call from the old session. No revocation, external remote client or simulated order. Scoped observation, not HRM-18 final PASS.

No credentials, account IDs, response values, or local paths are published. No write operation or infrastructure changes.
