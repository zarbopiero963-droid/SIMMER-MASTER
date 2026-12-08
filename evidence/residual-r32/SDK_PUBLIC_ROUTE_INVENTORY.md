# R32 · Python SDK 0.27.3 coverage for the seven observed MCP reads

Static audit on the [official PyPI sdist](https://pypi.org/project/simmer-sdk/0.27.3/#files),
SHA-256 `28890f7244afed4444f98fe05822924d00483b0d1a91591953334305bbaefdf0`.
No package import, client initialization, provider request or deployment.
Scope: inspect Python sources inside `simmer_sdk/` for the route literals
and examine the matching call sites. Absence of a matching literal and
call site does not prove a provider route is unavailable.

| Previously observed MCP → REST route | Static SDK result |
|---|---|
| `/api/sdk/version-check` with `sdk_version` | `simmer_sdk/version_check.py:22,25–59`. An explicit-session helper sends this query but returns no response body. The separate offline fixture covers this helper, not provider parity. |
| `/api/sdk/health` | `simmer_sdk/backtest/replay/server.py:155–157` defines a local inbound replay route, not a provider SDK client call. |
| `/api/sdk/skills?category=weather` | `simmer_sdk/client.py:897–1007` uses bare `/api/sdk/skills` inside the private skill-integrity check. No weather filter; looks up a skill hash and has a separate ClawHub request branch. Not equivalent and not an allowed parity harness. |
| `/api/leaderboard/all` | No matching Python SDK wrapper identified in this source scan. |
| `/api/leaderboard/polymarket` with agent filter | No matching Python SDK wrapper identified in this source scan. |
| `/api/leaderboard/sdk-agents` | No matching Python SDK wrapper identified in this source scan. |
| `/api/sdk/skills/featured?category=weather` | No matching Python SDK wrapper identified in this source scan. |

To reproduce, verify the sdist hash first. Read its Python members using
`tarfile.extractfile` without extracting or importing package code;
search for `version-check`, `leaderboard`, `/api/sdk/skills`
and `/api/sdk/health`, then use `ast.parse` on the three matched
modules and distinguish inbound routes from client outbound calls.
Compare to the [seven authentic MCP/REST observations](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2#issuecomment-7497589901).
A custom REST GET or a replay route must not be reported as a native SDK
invocation. There is still no new authentic SDK, account-private, SIM or
WebSocket evidence. HARD_REAL_MCP remains 0/24; LIVE OFF.
