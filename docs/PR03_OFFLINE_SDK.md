# PR03 · Pinned SDK offline capability and guard

> **Ritirato il 28/12/2026.** Il provider Simmer è stato eliminato dal progetto (#262, #263, #264). Questa pagina resta come fonte storica: comandi, moduli e procedure descritti qui possono non esistere più. Vedi il [registro di ritiro](../evidence/total-reconciliation-20261218/SIMMER_RETIREMENT_20261228.md).

Uses the [SDK 0.27.3 PyPI source release](https://pypi.org/project/simmer-sdk/0.27.3/) as a separately supplied artifact, SHA-256 `28890f7244afed4444f98fe05822924d00483b0d1a91591953334305bbaefdf0`. No package install, no import of the SDK package, no runtime gateway registration. Do not fetch through this code; pass the already available pinned archive path deliberately.

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src SIMMER_SDK_SDIST=/path/to/simmer_sdk-0.27.3.tar.gz \
  python -m unittest discover -s tests -p 'pr03_sdk_read_test.py' -v
```

With the archive variable missing, the targeted suite explicitly reports skips; skips do not satisfy the gate. A wrong supplied archive fails validation before extraction. No SDK code outside the two exact hash-verified method bodies is executed. The harness binds the bodies of `SimmerClient.readonly` and `get_briefing` to an offline constructor shim and in-memory GET-only briefing transport; no actual SDK constructor or network operation exists in this lane. Source-level invariants show that the SDK readonly abstraction permits market imports and conditionally runs compatibility checks in non-SIM venues. It is not a stand-alone egress or mutation fence. All runtime options are fixed; the fixture method never handles a real credential.

| Case | Lane | Acceptance |
|---|---|---|
| Archive and SDK wiring | Static / FAST | SHA-256 exact before member read; unexpected source contract fails closed. |
| Readonly wrapper and briefing | Fixture / HARD | Wrapper passes expected guard flags into shim, risk processing not invoked; GET /api/sdk/briefing only, exact allowed query. |
| REST and SDK briefing | Fixture parity / FAST | Same `since`, verb/path, SIM primitive and timestamp agree over independent fixture dispatch. Operational shape or real entitlement not established. |
| Denial and sensitive config | Fixture / HARD | Import, mutations, arbitrary targets, wallet and uncontrolled query refused; fixture output isolated and copy-safe; no ambient key/wallet/host permitted. |
| Full SDK import and constructor egress | NOT_RUN | Requires separately reviewed dependency lock and OS-level deny-by-default sandbox capturing all traffic before any guarded initialization. |
| Authenticated REST/SDK parity | BLOCKED_AUTHORIZATION | Requires approved key, SIM identity pin and per-host egress; no wallet env or selectors; establish provider mapping with independently redacted evidence in both lanes. |
| SDK SIM write/MCP client call | NOT_APPLICABLE | No new MCP tool or write path in PR03. |

Rollback: leave offline adapter unregistered and revert its commit; no worker queue or provider state must be reconciled.

## Development integration candidate

The PR03 inventory assigns exactly one callable upstream dependency to this PR:
`SimmerClient.readonly`, an internal helper, not a new public MCP tool.
`GuardedSdkBriefing` explicitly uses the full pinned SDK constructor and its
briefing method. Its private SDK client never receives a provider credential;
the PR02 REST adapter verifies the SIM identity and is the only egress path.
No SDK direct-network fallback, wallet access, risk-exit execution or mutation.
The SDK and direct REST routes use the same typed output projection.

CI verifies the published SHA-256 before installing the SDK without the
wallet/signing dependencies and exercises the real SDK code against in-memory
transport fixtures. This is runtime SDK execution, not authenticated Simmer
service certification; external REST/SDK/OpenClaw parity remains **DEFERRED**.
No new tool, SIM mutation or real-money operation is applicable to PR03.
Rollback is a revert on the development branch; no provider state was changed.
