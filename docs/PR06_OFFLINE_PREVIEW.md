# PR06 — Static, offline synthetic preview

> **Ritirato il 28/12/2026.** Il provider Simmer è stato eliminato dal progetto (#262, #263, #264). Questa pagina resta come fonte storica: comandi, moduli e procedure descritti qui possono non esistere più. Vedi il [registro di ritiro](../evidence/total-reconciliation-20261218/SIMMER_RETIREMENT_20261228.md).

Base 031e9ac; validate the shape of the frozen `sm_sim_order` V3.1 example, only in a local fixture. No MCP registration, automatic dispatch, authorization grant, provider quote, import, SDK client, account, wallet, network or order. The module cannot submit a trade. SIM provider execution and live trading are both unavailable here.

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src \
  python -m unittest discover -s tests -p 'pr06_sim_preview_test.py' -v
```

The schema compatibility check requires `jsonschema` in the test environment; if absent, that case explicitly skips and cannot certify the gate. The adapter itself is standard library only. Runtime restriction is narrower than the proposed future tool contract: synthetic identifiers and explicit `venue="sim"`, `dry_run=true` only. BUY/SELL and YES/NO are validated, amount and shares are mutually exclusive, quantities are decimal strings with no float conversion. The fingerprint is scoped and deterministic for fixture analysis, not a persistence or provider idempotency guarantee.

| Gate | State and evidence |
|---|---|
| Input and expected output V3.1 shape | Fixture only: expected output has no receipt, quote, fill, reconciliation or inferred position. |
| Provider dry-run | NOT_RUN; BLOCKED_AUTHORIZATION until a scoped, approved integration and independent account observation exist. |
| Actual SIM order, provider receipt and reconciliation | NOT_RUN; BLOCKED_AUTHORIZATION. Requires closure of PR03–05, entitlement and provider contract evidence, separately approved one-shot scope, journal and independent portfolio/trade readback. The fixture cannot satisfy any of these gates. |
| OpenClaw real invocation | NOT_RUN; no registered tool or deployment. |
| Live trading | OUT_OF_SCOPE; no fallback. |

If an eventual authorized provider submission times out after dispatch, replay and compensating action stay forbidden until independently reconciled; this fixture never dispatches, so it cannot produce or recover an ambiguous commit. Removing the local slice is sufficient rollback; no external state changed.
