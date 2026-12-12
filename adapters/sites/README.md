# R25 · Offline owner-private Sites adapter

The worker translates the managed Sites stateless MCP 2026-07-28
`server/discover`, `tools/list` and `tools/call` surface into a bounded call to
the separate Python gateway's MCP Streamable HTTP 2025-11-25 JSON profile.
It does not implement a provider, wallet, ledger, scheduler or trade path.
Only `sm_get_health` is exposed; SIM and LIVE are unavailable. A missing route
fails closed. Provider and fixture provenance are not interchangeable.

## Build and evidence

Run from the repository root with Node 22+:

```sh
node --test adapters/sites/worker/index.test.mjs
node adapters/sites/build.mjs /path/to/nonexistent/dist
```

The two files in the result are the offline Worker artifact. It is not
installed by uploading an arbitrary ZIP. The owner-private Site workflow
sets the actual project's `project_id` and associates its canonical plugin
only after authorized private publication. No id, hostname, read grant or
secret is committed or included in the offline package.

The Python HARD loopback test invokes the bundled Worker source via Node,
then reaches the real Python Streamable HTTP server with a test-only route,
read grant and upstream fixture. This is not a Sites, Android, OAuth issuer,
Simmer endpoint, or HRM-05 certification.

## Required before any private deployment

1. Confirm this exact account can privately publish a Sites MCP plugin; preserve
   owner-only sharing. Do not expose a raw Worker or forward forged identity
   headers. Only trusted Sites ingress may assert the exact Site-scoped owner ID
   configured in `SIMMER_R25_OWNER`.
2. Verify an approved private route can actually be provided to the Worker
   in this environment. `SIMMER_R25_ROUTE` is a server-side fetch binding
   contract and **not** a documented claim that Sites can provision an
   arbitrary private service binding. Its operator must enforce this fixed
   destination, TLS, no redirects and a read-only short-lived for-this-resource
   gateway grant. `SIMMER_R25_RESOURCE` is the canonical HTTPS `/mcp` resource.
   Never fall back to Internet fetch; do not expose the Python host or bypass
   plan or workspace permissions. No incoming credential/identity is
   forwarded and the provider key stays in Python alone.
3. After the owner authorizes publication, publish privately with MCP enabled.
   In ChatGPT choose Plugins → Personal → Created by you, install/connect the
   canonical plugin if needed; mention it in a fresh chat. Invoke
   `sm_get_health` and match the trace identifier in the real Python gateway
   to the authentic response. Separately repeat on Android if available.
   Record client version, SHA and provenance, and test denial/revocation.
   Keep HRM-05 **OPEN / NOT_RUN** until this happens.

## Documented clients (not verified product compatibility)

| Profile | Documented path to qualify | Current evidence |
|---|---|---|
| ChatGPT Plus | Private Sites-hosted plugin where account eligibility and approved routing exist. Not the direct custom MCP workflow. | Offline adapter only. Web/Android NOT_RUN. |
| ChatGPT Pro | Sites; direct custom MCP limited to read/fetch when available. | NOT_RUN. |
| Business, Enterprise/Edu | Full custom MCP workflows on web with proper role. Secure MCP Tunnel separately requires eligible workspace, association and permissions. Sites publishing has separate controls. | NOT_RUN; no entitlement or tunnel created. |
| Codex | Sites plugin on a supported surface; direct MCP configuration independently. | NOT_RUN. |
| OpenClaw | Native Streamable HTTP, separately authenticated; no Sites intermediary. | NOT_RUN. |
| Claude Code | Direct Streamable HTTP; exact distribution and version need qualification separately from Claude web. | NOT_RUN. |
| Hermes Agent | Native MCP Streamable HTTP and OAuth configuration; document preflight behavior. | NOT_RUN. |
| Standard MCP client | Separate R24 Python HTTPS/Streamable HTTP or the existing STDIO gateway; do not point these clients to the Sites 2026 route. | R24 loopback only; not an authentic remote connection. |

Official sources consulted 2026-12-05:
[Plugins plans and creation](https://help.openai.com/en/articles/20001256-plugins-in-chatgpt),
[Sites plugin lifecycle](https://help.openai.com/en/articles/20001547-hosting-a-plugin-with-chatgpt-sites),
[custom MCP limits](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt),
[secure tunnel prerequisites](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels),
[Codex MCP](https://developers.openai.com/codex/mcp),
[OpenClaw MCP](https://docs.openclaw.ai/tools/mcp),
[Claude Code MCP](https://code.claude.com/docs/en/mcp),
[Hermes Agent MCP](https://hermes-agent.nousresearch.com/docs/reference/mcp-config-reference).
