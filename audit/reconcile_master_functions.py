"""Validate SIMMER MASTER's distinct feature and interface-evidence keys."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path
import re

E = Path("evidence/provider-coverage-20261209")
FEATURE_ID = re.compile(r"CAP-[A-Z0-9][A-Z0-9-]*\Z")
CARD = re.compile(r"PR-[0-9]{2,3}\Z")
RELATIONS = {"EXACT_WIRE", "SEMANTIC_ONLY", "SUPPORT_CONTEXT",
             "NO_EXECUTABLE_MAPPING", "UNRESOLVED"}
SURFACES = {"REST", "SDK", "MCP", "DOCUMENTATION", "PYTHON_ENGINE"}
ORIGINS = {"NATIVE_SIMMER", "PROJECT_COMPOSED", "PROJECT_INTERNAL"}

def rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))

def key_unique(registry, column):
    indexed = {}
    for row in registry:
        key = row[column]
        if key in indexed or not FEATURE_ID.fullmatch(key):
            raise ValueError(f"Invalid or duplicate semantic ID: {key}")
        indexed[key] = row
    return indexed

def verify(root, interface_csv, extra_registry=None, assignments=None):
    root = root.resolve(strict=True)
    evidence = (root / E).resolve(strict=True)
    if not evidence.is_relative_to(root):
        raise ValueError("Evidence directory must be under the checkout")
    known = key_unique(rows(root / "CANONICAL_CAPABILITIES.csv"), "capability_id")
    if extra_registry:
        extras = key_unique(rows(extra_registry), "feature_id")
        if set(known).intersection(extras):
            raise ValueError("New IDs may not replace existing IDs")
        for key, row in extras.items():
            if row["origin"] not in ORIGINS or not row["definition"].strip():
                raise ValueError(f"New capability requires origin and definition: {key}")
        known.update(extras)
    source_ids = {row["source_id"] for row in rows(evidence / "MASTER_DOCUMENT_SOURCES.csv")}
    assigned = {}
    if assignments:
        for record in rows(assignments):
            key, card = record["feature_id"], record["owner_card"]
            if key not in known or key in assigned or not CARD.fullmatch(card):
                raise ValueError(f"Invalid or duplicate feature ownership: {key}, {card}")
            assigned[key] = card
    scopes, origins, covered = set(), {}, {}
    for row in rows(interface_csv):
        key, surface, relation = row["feature_id"], row["surface"], row["relation"]
        origin, interface = row["origin"], row["interface"].strip()
        claim = row["document_claim"]
        if key not in known or origin not in ORIGINS or surface not in SURFACES or relation not in RELATIONS:
            raise ValueError(f"Invalid feature or surface relation: {key}, {surface}, {relation}")
        if origins.setdefault(key, origin) != origin:
            raise ValueError(f"Conflicting origins for feature: {key}")
        claims = [part.strip() for part in claim.split(" | ")]
        if len(claims) != len(set(claims)):
            raise ValueError(f"Duplicate document claim: {claim}")
        for reference in claims:
            page_id, anchor = reference.split("#", 1) if "#" in reference else (reference, "")
            if page_id not in source_ids or (relation == "EXACT_WIRE" and not anchor):
                raise ValueError(f"Unknown source or missing technical anchor: {reference}")
        if relation in {"EXACT_WIRE", "SEMANTIC_ONLY"} and not interface:
            raise ValueError(f"Executable mapping needs an interface: {key}, {surface}")
        scope = row.get("scope_key", "").strip()
        # Cite multiple documents on one scoped interface row, not duplicate proof rows.
        uniqueness = key, surface, interface, scope
        if uniqueness in scopes:
            raise ValueError(f"Duplicate evidence surface: {uniqueness}")
        scopes.add(uniqueness)
        state, receipt = row["observed_status"].strip(), row["scope_receipt"].strip()
        if not state:
            raise ValueError(f"Missing evidence state: {uniqueness}")
        if state.startswith(("AUTHENTIC_", "CERTIFIED_", "EXACT_METHOD_")):
            artifact = (evidence / receipt).resolve()
            if not receipt or not artifact.is_relative_to(evidence) or not artifact.is_file():
                raise ValueError(f"Observed claim must reference a local receipt: {uniqueness}")
        covered.setdefault(key, Counter())[surface] += 1
    return {"seed_unique_capabilities": len(covered), "interface_evidence_rows": len(scopes),
            "surface_rows": dict(Counter(s for _,s,_,_ in scopes)),
            "seed_with_owner_card": len(set(assigned).intersection(covered)),
            "project_function_denominator": None,
            "note": "Mechanical integrity check only; not semantic equivalence, implementation or certification."}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--interfaces", type=Path)
    parser.add_argument("--new-capabilities", type=Path)
    parser.add_argument("--assignments", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.root, args.interfaces or args.root / E / "MASTER_FUNCTIONS_SEED.csv",
                            args.new_capabilities, args.assignments), sort_keys=True))
if __name__ == "__main__":
    main()
