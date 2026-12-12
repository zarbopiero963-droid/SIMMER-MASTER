# PR02 Atlas local handoff plane

This reference worker is not deployed. It never uses GitHub or Simmer, never checks out code, and never starts OpenClaw or a subprocess. Inputs are signed typed facts, not commands or prose. GitHub/requester/runner producers and independent audit publisher are external integration points and must be configured and qualified separately. Do not equate any test fixture with a network or environment observation.

## Operations

Use Python 3.10+ and a local Linux filesystem that supports SQLite WAL. The operator provisions one installation/repository/PR/base allowlist per SQLite database, with a restricted root-owned configuration. Required config fields: `database` (absolute path in protected state directory), `repository`, `pull_request`, `installation`, and `base_ref`. The worker or credential broker has distinct 32-byte random per-role keys; restrict each producer to its own key and never pass keys in command-line arguments. Rotate only on explicit operator action, and quiesce claims and revalidate current scope during rotation. The verification worker can validate all keys but has no GitHub/check publisher privileges.

```text
python3 -m qa.atlas.queue_worker --config /trusted/config.json --key-dir /trusted/keys ingest < signed-envelope.json
python3 -m qa.atlas.queue_worker --config /trusted/config.json claim
python3 -m qa.atlas.queue_worker --config /trusted/config.json status
```

Only the trusted harness may invoke **claim**; its stdout contains a lease secret and is not included in evidence. Place executable modules under an administrator-managed immutable directory. Untrusted builds or runners must not have filesystem access to the database, keys, this service account, or release token. Job runner artifacts and transcripts remain sanitized, and enrollment is orthogonal to the project’s eventual public GitHub publisher. A service may use the template `ops/atlas.service` only after review; no install or start is part of PR02 handoff testing. The protected inbox accepts atomic file delivery from an authorized mechanism; sort names so fresh snapshot precedes matching requests, or send via sequential CLI ingest. Labeled or commented GitHub events are triggers for an authorized producer to re-read the PR, never evidence or instructions.

## Wire contract (local signed intake, not MCP and not a GitHub App)

Strict envelope keys: version `atlas-pr02-v1`, kind `snapshot|request|evidence`, role, integer issued_at in UTC epoch seconds, body, mac. The MAC is HMAC-SHA256 with the corresponding binary role key over UTF-8 bytes from sorted compact ASCII-escaped JSON of all other fields. Prefix the hex digest with `sha256:`. No duplicate fields, floats, non-JSON values or arbitrary extensions. The producer sequence is monotonically persisted; a lower sequence is rejected. Freshness is 300 seconds; longer clock outage causes blocking, never PASS. Explicitly pin the repo, destination PR, installation, base ref, head, base and merge commit SHA, and independently confirmed artifact digest. When GitHub merge SHA is absent, revalidation blocks until an authentic value is obtainable, never fill it in from the head as a guess.

| Kind / expected producer | Exact fields in addition to scope/target above |
|---|---|
| snapshot / github-source | head_repository, positive sequence, observed_at; independently verify current GitHub PR and artifact digest before signing, reject fork/redirection/closed or ineligible refs upstream |
| request / requester | suite (`pr02-health-stdio` only), nonce (24–96 permitted chars), expires; one identical target/suite accepted |
| evidence / runner | suite, nonce, lease, protocol (`2025-11-25`), client (`OpenClaw`), client_version, started_at, finished_at, cases. Exactly one `mcp-health` case, with outcome, discovery/transcript digest, HTTP status, duration_ms, tool name, transport, source and typed redacted MCP projection (discovered_tool, arguments, request_id, response_id, is_error, up). |

A projection must hash to the signed transcript digest; verify the full manifest and original discovery artifact separately during publisher onboarding. The worker's `ATLAS_PASS` is a validated runner attestation, **not** a publication, formal independent audit, or proof of authentic upstream traffic without a qualified runner. Only evidence signed by the expected runner on a valid lease and current SHA can reach that state; even a signed mock cannot claim PASS with a fixture source. Producer compromise remains out of scope of HMAC, and key separation, independently qualified runner provenance and GitHub source locking are mandatory before release. Do not forward the untrusted branch onto a host that can access keys; keep trusted producer/harness and sandbox separated.

Changing head, base, test-merge SHA or artifact digest marks older jobs stale. A stale snapshot or expired job never yields current PASS. An abandoned or expired job becomes BLOCKED and is not automatically executed again on the same target. This conservative policy avoids duplicate effects; controlled new attempts require segregated explicit review outside this version. Back up the DB using a SQLite-consistent backup, not by copying a live WAL database. Restore tests use fixture storage only.

The adapter for GitHub evidence publishing remains **NOT_RUN**; this code never grants merge/audit approval. The freshly authenticated GitHub head/test merge candidate must still be re-read before counting any check. See `tests/openclaw/GITHUB_HANDOFF_SPEC.md` and `MERGE_PROTECTION_PR02.md`.

## Network boundary (PR02)

`simmer-atlas.service` is only the local queue worker. It uses AF_UNIX for
systemd watchdog notifications and must never access the network; Internet
address families are disabled and the unit denies IP traffic. The existing
isolated OpenClaw runner launches the MCP STDIO process separately when it
performs its authorized keyless HTTPS smoke test. Do not place that runner
inside this unit, add IP address families here, or add a new service just for
PR02. `IPAddressAllow=` accepts IP addresses/prefixes and defined symbolic
values, not DNS names. Do not pin a transient provider DNS result to this unit.

Systemd parsing and local queue tests are not proof that the service was
installed, restarted under systemd or used by an independently verified actor.
