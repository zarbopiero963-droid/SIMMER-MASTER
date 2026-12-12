# PAPER local MCP inspection

`simmer-master-paper-mcp` is a private STDIO process, separate from the SIM SERVER
MCP and any future LIVE runtime. It inspects only an existing PAPER ledger. It
does not initialize balances, import data, fetch prices, load credentials,
register with a provider, accept orders or open network services.

Launch example (these selectors must match the existing local ledger):

```sh
simmer-master-paper-mcp --operating-mode PAPER --paper-root /private/paper-root \
  --paper-account local-account --opening-cash 10 --modeled-fee-rate 0.1 --freshness-ms 5000
```

The root and ledger must be private and owner-controlled. The selector and
stored ledger policy are rechecked on each request. The inspect process opens
SQLite read-only and refuses WAL mode; it is not a network account, grant,
recovery procedure, or restore mechanism. Scope is set by the launcher,
not the MCP client. The launch options identify existing state; they do not
set new funding, modeled fees, or trading policy. Unset, SIM, and LIVE modes
are rejected rather than defaulted.

| Tool | Exact arguments | Result |
| --- | --- | --- |
| `paper_state` | `{"mode":"PAPER"}` | Exact signed/rational text balances and positions |
| `paper_audit` | `{"mode":"PAPER"}` | Local receipt-chain/cash/realized basis reconciliation |
| `paper_receipt` | `{"mode":"PAPER","sequence":1}` | Local simulated receipt without the idempotency key |

All three return `source: LOCAL_PAPER_NOT_PROVIDER`. A successful receipt lookup
is not an independent custody attestation; use `paper_audit` to reconcile the
local ledger. Outputs are PAPER units, not $SIM or provider receipts.

No PAPER order tool is available. To expose one later, the runtime needs a
server-controlled, fresh WS/REST concordance input bound to the exact public
market and token, current market state and fee policy, and a trustworthy clock.
A client must not supply a book, timestamp, market state, fee rule, network URL
or file path as order evidence. Read checks here do not certify authentic
Simmer DEMO or imply that public depth would produce a real fill.
