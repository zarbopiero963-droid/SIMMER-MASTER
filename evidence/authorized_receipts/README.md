# PR26 — Non-executing, local review and receipt

Official-source review: [Wallet relay](https://docs.simmer.markets/openapi.json#/paths/~1api~1sdk~1wallet~1broadcast-tx/post),
[Python SDK](https://docs.simmer.markets/sdk/overview), pinned upstream 0.27.3.
The deprecated SDK prepare_real_trade method is named as if a preview, but has a
live-wallet guard and sends execute=true. It is not safe to invoke as a local or
paper preview. The wallet relay accepts signed EVM approval and redemption
transactions. OWS send signs and broadcasts. All three are non-executable in
this build; no raw transaction, signer, target URL, account ID, or arbitrary route
is accepted. No claim is made that Simmer provides a safe sandbox for these
specific operations. Provider auth remains BLOCKED_AUTHORIZATION.

This is an isolated review ledger for local fixture evidence, not an MCP
registration or grant. A trusted local SIM profile, agent, ledger, action, opaque
request ref and 1–300s absolute deadline bind each intent. One receipt per
intent, replay and stale/context-mismatched operations rejected, readback after
forced exit without resubmit. An accepted receipt never changes a wallet or
implies an effect or permission. Public tool names remain denied under PR13.

Rollback: restore the previous development code. Keep the fixture review DB as
local-only evidence; never replay it as a financial command. No deployment.
Tests use isolated profiles and no credentials. OpenClaw/provider tests and
certification are DEFERRED; all 24 HARD_REAL_MCP remain NOT_RUN.
