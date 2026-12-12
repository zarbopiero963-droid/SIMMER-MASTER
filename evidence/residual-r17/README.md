# R17: per-grant private MCP scope

Base: R16 `0d02833910693d31d046d7aff8cc3ea735916e8e`. Dependencies R01/R02/R05.
Reference: [MCP 2025-11-25 authorization](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization)
and the existing [deployment plan](../../DEPLOYMENT_PLAN.md).
Each loopback HTTP instance uses one trusted local grant. Its immutable
allowlist is a nonempty subset of the four PR02 read tools. It controls
discovery, dispatch and manifest fingerprint together. The local CLI keeps
the PR16 default and accepts repeated `--allow-tool` to narrow it; the OAuth
grant defaults to health only. Untrusted introspection claims cannot widen
it. Existing runtime tool gates still apply, and STDIO is unchanged.

A Python MCP client verifies initialize, filtered discovery, manifest,
authorized fixture health and denial before upstream I/O. Revoking the
in-memory introspection result denies a subsequent request even after prior
initialization. No HTTP session or credential is carried into MCP callbacks.
Forwarded identity is not authentication.

CI checks the wheel includes the gateway entry points and modules without
publishing a distribution. This is a loopback resource-server test, not
an OAuth authorization server, TLS deployment, SSO or remote client proof.
Private HTTPS ingress, trusted issuer/client configuration, Atlas/OpenClaw
and ChatGPT remain separate gates; no public bind or forwarded proxy
trust is enabled. No provider network, credentials or SIM/LIVE mutation.
