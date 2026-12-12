"""Generate offline PR04 route evidence from pinned upstream files; never uses network."""
import argparse
import hashlib
import json
from pathlib import Path

PIN = "ae38aedafd82c48578d210b003bdbb3fc04c2a8b63bdf7716247e03d533bb4c1"
BASE = "https://docs.simmer.markets/openapi.json"
OVERVIEW = "https://docs.simmer.markets/api/overview"

# Quotas are documentation estimates, not measured/authorized account grants.
GENERIC = (30, 90, 300)
READS = {
    "/api/sdk/markets": ((60, 180, 600), "SDK_AUTH_REQUIRED_REVIEW", "SDK catalog, not market availability proof"),
    "/api/sdk/markets/{market_id}": (GENERIC, "SDK_AUTH_REQUIRED_REVIEW", "Preserve source/market identity"),
    "/api/sdk/markets/{market_id}/history": (GENERIC, "SDK_AUTH_REQUIRED_REVIEW", "Do not fill gaps or guess timestamp units"),
    "/api/sdk/markets/{market_id}/executable-price": (GENERIC, "CONDITIONAL_PUBLIC_DATA_ONLY", "Polymarket quote, never SIM fill, not a write"),
    "/api/sdk/markets/opportunities": (GENERIC, "CONDITIONAL_NO_PRONOSTICS", "Upstream discovery metadata only; no recommendations or execution"),
    "/api/sdk/markets/check": (GENERIC, "SDK_AUTH_REQUIRED_REVIEW", "No import quota; validate provider reference; never follow supplied URL"),
    "/api/sdk/markets/importable": ((6, 18, 60), "SDK_AUTH_REQUIRED_REVIEW", "List only; no import, no fallback"),
    "/api/sdk/fast-markets": (GENERIC, "SDK_AUTH_REQUIRED_REVIEW", "Browse only"),
    "/api/sdk/context/{market_id}": ((20, 60, 200), "BLOCKED_CROSS_VENUE_PRIVATE_DATA", "Positions field includes all venues despite query filter"),
    "/api/leaderboard/all": (None, "PUBLIC_DOC_ONLY", "Public rankings only"),
    "/api/leaderboard/sdk-agents": (None, "PUBLIC_DOC_ONLY", "Public rankings only"),
    "/api/leaderboard/{venue}": (None, "PUBLIC_DOC_ONLY", "Data venue, not execution permission"),
}

# No disabled path is part of an execution registry. Gateway registration is not in this slice.
WRITES = (
    ("/api/sdk/markets/import", "OPENAPI", "OpenAPI: 10/minute and 10/day per agent; overview estimates below"),
    ("/api/sdk/markets/import/kalshi", "OPENAPI", "OpenAPI: 10/minute and 10/day per agent, 50/day Pro; overview estimates below"),
    ("/api/sdk/markets/import/kalshi/event", "SDK_SOURCE_ONLY", "uncertified; OpenAPI path absent; no inherited quota"),
)


def pointer(method, path):
    return "#/paths/" + path.replace("~", "~0").replace("/", "~1") + "/" + method.lower()


def rates(values):
    return dict(zip(("Free", "Pro", "Elite"), values)) if values else None


def build(root):
    raw = (root / "docs_acquired/openapi.md").read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("review upstream drift explicitly; pinned OpenAPI digest differs")
    api = json.loads(raw)["paths"]
    active = []
    for path, (quota, decision, note) in READS.items():
        get = api[path]["get"]
        active.append({
            "method": "GET", "path": path, "gate": decision, "note": note,
            "source": BASE + pointer("GET", path), "source_type": "OPENAPI",
            "rates_rpm_documented": rates(quota), "effective_entitlement": "NOT_RUN",
            # Preserve documented defaults (they are not permission or runtime behavior).
            "parameters": [
                {k: v for k, v in p.items() if k in {"name", "in", "required", "schema"}}
                for p in get.get("parameters", [])
            ],
            "http_response_keys": sorted(get["responses"]),
        })
    # Public browse is a pinned MCP name, distinct from authenticated SDK GET.
    # Do not publish a guessed REST contract for the source-only /api/markets path.
    disabled = []
    for path, kind, note in WRITES:
        is_openapi = kind == "OPENAPI"
        if is_openapi != ("post" in api.get(path, {})):
            raise ValueError("upstream import route classification changed")
        disabled.append({
            "method": "POST", "path": path, "gate": "REVIEW_NOT_EXECUTABLE",
            "source_type": kind, "note": note,
            "source": BASE + pointer("POST", path) if is_openapi
            else "https://github.com/zarbopiero963-droid/SIMMER-MASTER/blob/8e0078ab90310c6bcb4ac3f9d722b2bad818f95b/roadmap/pr_specs/PR04.md",
            "overview_import_family_rpm": rates((6, 18, 60)) if is_openapi else None,
            "overview_import_family_daily": rates((10, 100, 250)) if is_openapi else None,
            "effective_entitlement": "NOT_RUN",
        })
    return {
        "status": "OFFLINE_DOCUMENTED_ONLY",
        "spec_sha256": PIN, "quota_source": OVERVIEW,
        "catalog_reads_documentary": active,
        "non_rest_source_only": [{
            "tool": "simmer_browse_markets", "observed_source_path": "/api/markets",
            "gate": "PUBLIC_MCP_DOCUMENTED_NOT_REST_CONTRACT",
            "source": "https://docs.simmer.markets/plugins/mcp-tools",
        }],
        "mutations_disabled": disabled,
    }


def render(root):
    return json.dumps(build(root), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    args = parser.parse_args()
    print(render(args.root), end="")


if __name__ == "__main__":
    main()
