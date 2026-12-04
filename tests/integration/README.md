# Integration evidence

Integration software cases live in the FAST, HARD and cumulative root runs;
this directory is not a standalone discovery suite. Run the exact commands
defined in the [PR26 development workflow](../../.github/workflows/pr26-review-gateway.yml).
Those cases include local/fixture SDK, REST and MCP checks, not authentic
account tests. Actual provider and multi-client results require separately
authorized [HARD_REAL_MCP](../../roadmap/HARD_REAL_MCP.md) fixtures-free runs on
an exact SHA.
