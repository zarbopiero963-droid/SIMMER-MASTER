"""Verify manual family dispositions against exact pinned SDK source traces."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import tempfile

from reconciliation_rest import BASE, ROOT
from reconciliation_sdk_client import CLIENT, run as client_trace
from reconciliation_sdk_sources import run as source_trace

DIR = ROOT/"evidence/reconciliation-0010/sdk-semantics"


def read(path, separator=","):
    with path.open(newline="",encoding="utf-8") as file:
        return list(csv.DictReader(file,delimiter=separator))


def run(sdist,out):
    client_trace(sdist,out)
    with tempfile.TemporaryDirectory() as temp:
        t=Path(temp)
        source_trace(sdist,t)
        src={r["inventory_id"]:r for r in read(t/"SDK_SOURCE_TRACE.csv")}
    others=[r for p in sorted(DIR.glob("SDK_FAMILIES_*.tsv")) for r in read(p,"\t")]
    client=read(out/"SDK_CLIENT_SEMANTICS.csv")
    if len(others)!=160 or len(client)!=63 or {r["inventory_id"] for r in others+client}!=src.keys():
        raise ValueError("Exact source/semantic partition mismatch")
    for r in others:
        source=src[r["inventory_id"]]
        if (source["archive_member"]==CLIENT or not r["sdist_member"].endswith("/"+source["archive_member"])
                or (r["symbol"],r["start_line"],r["end_line"])!=(source["symbol"],source["source_line"],source["end_line"])
                or not all(r.values())):
            raise ValueError(f"Unresolved SDK evidence: {r['inventory_id']}")
    atlas=read(DIR/"ATLAS_V32_REVIEW.tsv","\t")
    gaps={r["gap_id"]:r for r in read(ROOT/"MASTER_GAP_REGISTER.csv")}
    expected={f"V32-A{i}" for i in range(1,9)}
    if len(atlas)!=8 or {r["id"] for r in atlas}!=expected or not expected<=gaps.keys():
        raise ValueError("Atlas ledger denominator drift")
    for r in atlas:
        if not all(r.values()) or gaps[r["id"]]["status"]!=r["verified_status_scoped"]:
            raise ValueError("Atlas disposition mismatch")
    if any(r["authentic_evidence"]!="NOT_RUN" for r in client):
        raise ValueError("SDK source traces cannot certify a provider")
    summary={"audited_sha":BASE,"sdk_rows":len(src),"client_methods":len(client),
             "other_sdk_rows":len(others),"family_dispositions":dict(Counter(r["desk_classification"] for r in others)),
             "atlas_rows":len(atlas),"authentic_certification":"NOT_RUN"}
    (out/"sdk_review_summary.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n",encoding="utf-8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sdist",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    run(a.sdist,a.out)
