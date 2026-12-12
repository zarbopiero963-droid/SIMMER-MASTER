# SIMMER MASTER · contract gap disposition and local SDK status

The named baseline [52-row register](MCP_NOT_ANNOUNCED_BASELINE.csv) was
reconciled against the exact earlier PR #87 head c5550f6 and nine historical
local discovery profiles. It is not a list of 52 capabilities to enable:

| Scope | Contracts |
| --- | ---: |
| Safety exclusions to preserve | 37 |
| Related public readers; canonical exposure not approved or proven | 3 |
| Internal, transport or client evidence, not callable tools | 5 |
| Provider writes outside current scope | 3 |
| Paid routes not authorized | 2 |
| Guarded read/diagnostic gaps | 2 |

The first implemented change is `sm_sdk_adapter_status`, a **local STDIO
diagnostic** (explicit `--sdk-adapter-status`, off by default). It reports
only whether the pinned SDK read adapter was initialized in this process
and the known SDK version. It does not expose a credential indicator, path,
account, agent ID, provider response, plan, or secret; the tool makes zero
network calls and writes no provider evidence. Strict request and response
schemas distinguish a local result from upstream execution/parity, both
NOT_RUN. The existing financial denial manifest remains byte-identical.
Nine historical profiles retain identical names and contract digests; the
separate opt-in lane can announce one more canonical name (86 distinct
including this opt-in versus 85 across the previously exercised profiles),
not another authenticated provider capability. Four focused schema/process
tests and ten STDIO/loopback regression tests passed locally.

## Existing account access

- The checked script `config/set-simmer-key.sh` is a setup script, not
  credential evidence. It expects an owner-only secret configuration and
  pins LIVE off. It was not run and no secret was created or rotated.
- The previous configured path and relevant environment-variable presence
  were checked without reading or emitting any secret on Agent37 and
  in this authorized cloud checkout. No usable key was found.
- Review of 74 versioned workflows found no concrete GitHub secret reference.
  Several workflows explicitly remove Simmer credentials for offline tests.
  This does not prove that the private repository settings contain none.
- PrimeClaws was not reachable through a connected, authorized execution
  surface. No new connection, sign-in or paid action was attempted.
- Actual account plan, wallet and identity remain unverified. No request
  to agents/me was sent without a known authorized key. A plan recollection
  is not an authoritative entitlement. No financial or registration calls,
  no new costs, LIVE OFF and HARD_REAL_MCP unchanged at 0/24.
