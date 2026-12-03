# SIMMER MASTER PR02 — Evidence and release boundary

Candidate follows frozen V3.1 `8e0078ab90310c6bcb4ac3f9d722b2bad818f95b`. Treat the actual reviewed Git HEAD, not this document, as the build identity. The branch does not merge or alter the frozen roadmap.

Only four tool names are registered: `sm_get_health`, `sm_agent_status`, `sm_briefing`, and `sm_get_version_check`. The catalog is outside the frozen PR02 discovery allowlist. No mutations, paid fallback, wallet functions, ambient credential reuse, untrusted redirects, or SIM writes. The two account reads require a separate explicitly configured read credential and matching verified SIM agent; do not put credentials in the repository or comments. Raw provider text and unverified briefing blocks are not surfaced as evidence. Runtime evidence is a local observation, not an Atlas attestation.

## Reproduce

```bash
python -m pip install .
python -m unittest discover -s tests/fast -v
python -m unittest discover -s tests/hard -v
python -m unittest discover -s tests -p '*_test.py' -v
python scripts/pr02_public_health.py "$(git rev-parse HEAD)"
```

The public health smoke uses the Python MCP SDK against a real STDIO subprocess and an unauthenticated GET. It is not OpenClaw. Authenticated account parity, OpenClaw real roundtrip, event/publisher authentication, independent audit, systemd deployment and restart, source-pinned required checks and merge protection are **not certified**. The protected suite needs actual external evidence; do not map fixture checks to independent status checks. SIM mutations are not applicable by design.

## Atlas handoff

The PR comment should name the immutable remote SHA and ask the verified Atlas identity to independently run the OpenClaw client on that exact tree in an isolated environment, verify `tools/list` and `tools/call sm_get_health {}`, and compare with the public REST response. Run authenticated cases only with owner-approved dedicated read credentials. Publish in the same PR the SHA, environment/client versions, fixture versus real network, repetitions/percentiles where measured, expected/observed redacted results, PASS/FAIL/BLOCKED scope, and evidence digest. Do not claim a main-branch authorization or deploy H24. If SHA changes, report stale and repeat. No money or mutations are authorized.

[Local Atlas queue and trust boundaries](../../qa/atlas/README.md).
