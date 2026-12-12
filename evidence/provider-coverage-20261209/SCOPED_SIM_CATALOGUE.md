# Native scoped SIM market catalogue

Optional native STDIO tool `sm_sim_catalog_page` via `--sim-catalog-page`. Require `venue: "sim"`, the existing owner-authorized read-only key configuration and pinned agent ID. No new credentials, no public ingress and no write operations. The tool is disabled unless the operator chooses it; existing default and other opt-in profiles are unchanged.

Read one page with market metadata, probability, observed tags and provider event/outcome references when present. Documented provider limits (500 rows per request, max 1000 in the filtered window) are not global coverage; a client can continue with the returned offset when available. Scope and caps are reported; duplicate IDs within a page fail the read. No countries, competitions or categories are guessed. Prices, volume, liquidity, detail, history, separately authenticated SDK parity and cross-page or complete coverage are not certified by this first page tool. Provider fields absent remain absent. No venue aliases or fallback. Builds with the prior bridge remain untouched.

Fixture qualification: native Python MCP list/call, schema checks, no egress for missing/invalid venue, charge/body validation, pages and specific policy boundaries. Provider acceptance and CI at this change's exact candidate are separate.
