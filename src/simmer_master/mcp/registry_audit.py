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
