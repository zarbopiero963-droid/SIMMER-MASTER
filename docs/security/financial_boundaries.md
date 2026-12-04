# Financial boundary of the SIM runtime (PR13)

Scope: V3.1 plus [owner decision SM-DEC-0001](https://github.com/zarbopiero963-droid/SIMMER-MASTER/blob/75081511224bc521471d83acc7fb03d4d4da7d3f/MASTER_DECISIONI_DEL_PROPRIETARIO.md). This is a gate, not a financial feature, release, credential workflow, endorsement of venue eligibility or order approval. All 115 future evidence rows preserve their PR19–26 ownership. No alteration to the frozen inputs.

## Trust boundary

- **No financial routes or tools in this SIM build** beyond the already scoped SIM paths. The MCP client, message/tool arguments, remote response, schema discovery, environment flags, fixture booleans and local accounting records are not financial authorities. The transport must apply its independent exact-read allowlist. The registry prevents financial tool discovery and invocation even if the build table accidentally includes the candidate name. The shipped STDIO process refuses reserved LIVE/signing/wallet environment configuration before it creates evidence. This is not a general-purpose secret scanner or a sandbox for arbitrary third-party code.
- **Owner** authorizes prospective stage, account and scope separately; operator maintains the isolated SIM build but cannot grant live authority; agents and strategies use only authorized SIM scope. Future permitted reads must prove tenant/agent/wallet binding and least privilege. Signing, submission and any personal financial actions follow separate owner-controlled procedures; review records can never be transformed into operational permissions.
- **Release and evidence**: tied to a verified build SHA and isolated profile. Quotes, venue/legal eligibility, account ownership, provider contract and entitlements verified independently when authorized. Missing identity is not a plan denial; an observed plan shortfall is `BLOCKED_PLAN`, and an unavailable verified protocol is `BLOCKED_PROVIDER_CONTRACT`. Fixture tests exercise these branches but always produce nonexecutable results. This build remains default-deny even if all fixture observations are true.
- **Isolation**: target profile Pro plus Simmer-managed shared wallet, SIM default, LIVE OFF. Local reserves and per-agent P&L are bookkeeping, not physically separate funds or permission to custody. No external, private or dedicated wallet, autonomous signer, or Elite-only execution is activated. Free/Pro/Elite 0/19/49 USD per month is a documentary baseline, not an actual account status or permission to spend. No new subscription, deposit, fee or provider write.

## Threats and controls

| Threat | Control in the SIM release |
|---|---|
| A fixture or a prompt claims permission to trade | Review is nonexecutable; no generic dispatch or live fallback. |
| A copied schema adds an experimental tool | Frozen 40-name deny list, discovery and call guards; unexpected/unregistered names still fail the allowlist. |
| A financial API is added as an ordinary read | Financial namespaces fail before transport, including wallet, claim, cross-venue and copytrade routes. Exact route matching still applies elsewhere. |
| Secrets or activation toggles appear in the process configuration | STDIO stops with fixed generic error; no secret values in stdout, stderr or evidence. |
| Account or wallet scope swaps across agents | No provider calls in this tranche; future PRs must bind owner, scoped account/agent/venue and immutable intent at an independent authorization boundary. |
| A timeout or crash encourages repeated requests | There is no financial write to retry. Later adapters must retain ambiguity, reconcile only via authorized reads and never infer a fill or automate a reversal. |

## Ownership and staged verification

| Owner PR | Capability category | Current SIM status |
|---|---|---|
| PR19 | Wallet identity/agent registry | Denied |
| PR20 | Link, import, profile and credentials | Denied |
| PR21 | Allowance, signature, wrapping | Denied |
| PR22 | Wallet positions, P&L and rewards | Denied |
| PR23 | Settlement/redemption | Denied |
| PR24 | Combo and prerequisite orders | Denied |
| PR25 | Venue-specific financial routes | Denied |
| PR26 | Financial preview/receipt, submission and reconciliation boundary | Denied |

See [exact assignments](../../FUTURE_CAPABILITY_ASSIGNMENTS.csv). Internal guard only: no new MCP tool, native SDK/REST action, real SIM mutation, Atlas call or OpenClaw integration is applicable for this boundary; SDK/REST/MCP suite regression and local actual STDIO refusal are applicable. Authentic financial proof is not a test requirement and is not authorized. Final independent audit remains deferred. No financial request was sent.

Rollback means stop the development candidate and restore the prior qualified SIM-only release; do not retain undocumented toggles or transplant secret files. Verify denial and fixture isolation again. This tranche generates no real receipt or state to compensate.
