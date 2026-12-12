"""Generate the evidence baseline; this does not certify semantic equivalence."""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
import re
import sys

BASE = "https://docs.simmer.markets/"
EVIDENCE = Path("evidence/provider-coverage-20261209")
DIGEST = re.compile(r"[0-9a-f]{64}")
PAGE = re.compile(r"(?:[a-z0-9-]+/)*[a-z0-9-]+\.md")

def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))

def unique(rows, column):
    out = {}
    for row in rows:
        key = row[column]
        if not key or key in out:
            raise ValueError(f"Missing or duplicate {column}: {key!r}")
        out[key] = row
    return out

def resolve_file(root, relative):
    file = (root / relative).resolve(strict=True)
    if not file.is_relative_to(root) or not file.is_file():
        raise ValueError("Artifact leaves the selected repository")
    return file

def checked_bytes(root, path, digest):
    if not DIGEST.fullmatch(digest) or sha256(resolve_file(root, path).read_bytes()).hexdigest() != digest:
        raise ValueError(f"Archived bytes differ: {path}")

def reconcile_pages(root):
    root = root.resolve(strict=True)
    baseline = json.loads((root / EVIDENCE / "OFFICIAL_BASELINE.json").read_text(encoding="utf-8"))
    manifest = unique(read_csv(root / "DOCUMENTATION_MANIFEST.csv"), "url")
    pages = unique(read_csv(root / "DOCUMENTATION_PAGES.csv"), "url")
    paths = baseline["indexed_markdown_paths"]
    if not paths or len(paths) != len(set(paths)) or set(pages) != {BASE + p for p in paths}:
        raise ValueError("Page inventories do not reconcile")
    if baseline["failed"] or baseline["bundle_pages_missing"]:
        raise ValueError("The archived official baseline contains unresolved source failures")
    bundle = manifest[BASE + "llms-full.txt"]
    checked_bytes(root, bundle["verified_repo_path"], bundle["sha256"])
    out = []
    for path in sorted(paths):
        if not PAGE.fullmatch(path):
            raise ValueError("Unexpected official document path")
        url = BASE + path
        m, p = manifest[url], pages[url]
        original, snapshot = m["sha256"], baseline["documentation_sha256"][path]
        section = baseline["bundle_sections"][path]
        if not all(DIGEST.fullmatch(x) for x in (original, snapshot, section)) or original != p["provenance_sha256"]:
            raise ValueError(f"Source digest metadata disagree: {path}")
        stored = m["verified_repo_path"]
        if stored:
            if m["status"] != "BYTE_IDENTICAL":
                raise ValueError(f"Unexpected standalone status: {path}")
            checked_bytes(root, stored, original)
            mode = "STANDALONE_BYTES_VERIFIED"
        else:
            if m["status"] != "COLLISION_RECOVERED_SOURCE_NOT_REPUBLISHED":
                raise ValueError(f"Unresolved archive path: {path}")
            stored = bundle["verified_repo_path"]
            mode = "VERIFIED_SNAPSHOT_BUNDLE_SECTION_NO_STANDALONE"
        out.append({
            "source_id": "DOC-" + path, "source_url": url, "page_title": p["title"],
            "artifact_path": stored, "archive_mode": mode, "original_page_sha256": original,
            "last_checked_page_sha256": snapshot, "bundle_section_sha256": section,
            "drift_against_original": "UNCHANGED" if original == snapshot else "CHANGED_REVIEW_REQUIRED",
            "functional_mapping": "SECTION_BY_SECTION_REVIEW_REQUIRED"
        })
    return out

def seed_metrics(root):
    caps = unique(read_csv(root / "CANONICAL_CAPABILITIES.csv"), "capability_id")
    aliases = unique(read_csv(root / "MCP_EXTENSION_MATRIX.csv"), "id")
    links = Counter(row["ruolo_canonico"] for row in aliases.values())
    unknown_links = sorted({row["capability_canonica"] for row in aliases.values()
                            if row["capability_canonica"] and row["capability_canonica"] not in caps})
    if unknown_links:
        raise ValueError(f"Unknown capability links: {unknown_links}")
    return {"raw_inventory_rows": len(aliases), "candidate_groups_by_kind": dict(Counter(
        row["classe"] for row in caps.values())), "inventory_links_by_role": dict(links),
        "ecosystem_unique_feature_total": None, "semantically_deduplicated": False}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args()
    pages = reconcile_pages(args.root)
    if args.summary:
        print(json.dumps({"pages": len(pages), "storage_modes": dict(Counter(
            r["archive_mode"] for r in pages)), "page_changes": dict(Counter(
            r["drift_against_original"] for r in pages)), **seed_metrics(args.root)}, sort_keys=True))
    else:
        writer = csv.DictWriter(sys.stdout, fieldnames=list(pages[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(pages)

if __name__ == "__main__":
    main()
