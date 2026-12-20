"""Offline B/C evidence crosswalk; never imported by the gateway."""
import csv
import re
from collections import defaultdict

_LABEL = re.compile(r"\bsm_[a-z0-9_]+\b")
_SURFACES = {
    "gateway Python (simmer_master.mcp_stdio)": "gateway",
    "bridge Node agent37-sim-chat (universal.mjs)": "cli",
    "server MCP PAPER (simmer_master.paper_mcp_stdio, entry point simmer-master-paper-mcp)": "paper",
    "server HTTP privato (simmer_master.mcp.http, simmer-private-strategy-fixture)": "fixture",
}


def _rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError("Duplicate evidence row ID")
    return rows


def compare(directory):
    """Report nominal links and every unmatched label, not a binding or proof."""
    surfaces, names, links = [], defaultdict(list), defaultdict(list)
    for row in _rows(directory / "C_MCP_UNIVERSAL_TOOLS.csv"):
        entry = {
            "id": row["id"], "name": row["strumento"], "surface": _SURFACES[row["superficie"]],
            "pack": row["pack"], "activation": row["abilitazione"], "handler": row["handler"],
            "status": row["stato"],
        }
        names[entry["name"]].append(entry)
        surfaces.append(entry)
    operations = []
    for row in _rows(directory / "B_PROVIDER_OPERATIONS.csv"):
        labels = sorted(set(_LABEL.findall(row["tool_mcp_omonimo"] + " " + row["strumento_non_omonimo"])))
        candidate_ids = sorted({entry["id"] for label in labels for entry in names[label]})
        for row_id in candidate_ids:
            links[row_id].append(row["id"])
        operations.append({
            "id": row["id"], "method": row["metodo"], "path": row["path"], "status": row["stato"],
            "test_authentic": row["autentico_DOC_FUNCTIONAL"], "nominal_surface_ids": candidate_ids,
            "unmatched_labels": [label for label in labels if not names[label]],
        })
    for entry in surfaces:
        entry["nominal_operation_ids"] = sorted(links[entry["id"]])
    return {"operations": operations, "surfaces": surfaces}

_PACK_SCOPES = dict(zip(
    ("pr02", "pr04", "pr05", "pr06", "pr07", "pr08", "pr09", "pr10", "pr11", "pr12", "pr14", "pr17"),
    ("base", "catalog", "journal", "sim_fixture", "portfolio", "score_preview",
     "fixture_orders", "risk", "events", "agents", "replay", "automation"),
    strict=True,
))
_INLINE_SCOPES = {
    "sm_sdk_adapter_status": "sdk_status",
    "sm_sim_catalog_page": "sim_catalog_page",
    "sm_sim_catalog_recover": "sim_catalog_recovery",
    "sm_sim_catalog_scan": "sim_catalog_scan",
    "sm_sim_market_history_local": "sim_history_archive",
    "sm_sim_market_observation": "sim_market_observation",
    "sm_sim_venue_book": "sim_venue_book",
    "sm_sim_venue_book_local": "sim_book_archive",
    "sm_public_featured_skill_weather": "http_explicit_catalog",
    "sm_public_sdk_agent_leaderboard": "http_explicit_catalog",
    "sm_public_venue_leaderboard": "http_explicit_catalog",
}
_VARIANTS = {
    "sm_sim_order": "sim_order",
    "sm_correct_score_catalog": "score_catalog",
}
_EXCLUSIONS = {
    "cli": "Separate Node CLI, not a gateway tools/list member.",
    "paper": "Separate PAPER MCP server, not a gateway tools/list member.",
    "fixture": "Separate private HTTP fixture, not a gateway tools/list member.",
}


def compare_profile(report, observed, active, *, explicit_scope=None):
    """Compare actual discovered name→activation pairs with applicable C rows.

    The caller specifies the expected profile independently of the observed
    registry. The comparison never influences construction or authorization.
    """
    rows, expected = [], {}
    for entry in report["surfaces"]:
        name = entry["name"]
        reason = _EXCLUSIONS.get(entry["surface"])
        if reason is None:
            tag = (_INLINE_SCOPES[name] if entry["pack"] == "inline"
                   else _PACK_SCOPES[entry["pack"]])
            variant = _VARIANTS.get(name)
            if variant in active:
                tag = variant
            if tag not in active:
                reason = "Activation not selected in this profile: " + tag
            elif explicit_scope is not None and name not in explicit_scope:
                reason = "Not in this trusted HTTP request scope."
            else:
                expected[name] = tag
        rows.append({"id": entry["id"], "name": name, "reason": reason,
                     "nominal_operation_ids": entry["nominal_operation_ids"]})
    return {
        "rows": rows,
        "missing": sorted(expected.keys() - observed.keys()),
        "unexpected": sorted(observed.keys() - expected.keys()),
        "scope_drift": sorted(name for name in expected.keys() & observed.keys()
                              if observed[name] != expected[name]),
    }
