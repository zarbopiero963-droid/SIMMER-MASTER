# HARD software

Run `python -m unittest discover -s tests/hard -v` from the repository root with
the project and its dependencies installed. At PR26: 49 cases, including MCP
client/transport, mock provider, concurrency and process-recovery checks.
`SIMMER_PR17_REQUIRE_NOTIFY=1` requires a usable local notify socket, as in CI.
These are not the 24 [HARD_REAL_MCP](../../roadmap/HARD_REAL_MCP.md) cases and
not proof of provider access, Pro entitlement or LIVE behavior.
