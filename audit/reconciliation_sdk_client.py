"""Join reviewed SimmerClient semantics to pinned symbols and exact test keys."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from reconciliation_rest import BASE, ROOT, SRC, definition
from reconciliation_sdk_sources import run as source_trace

REVIEW = ROOT/"evidence/reconciliation-0010/sdk-semantics/client-review.txt"
CLIENT = "simmer_sdk/client.py"


def run(sdist, out):
    subprocess.run(["git","diff","--exit-code",BASE,"HEAD","--",
                    "src","tests","contracts/mcp","FULL_COVERAGE_MATRIX.csv"],cwd=ROOT,check=True)
    with tempfile.TemporaryDirectory() as temp:
        t=Path(temp)
        source_trace(sdist,t)
        with (t/"SDK_SOURCE_TRACE.csv").open(newline="",encoding="utf-8") as file:
            source={r["symbol"]:r for r in csv.DictReader(file) if r["archive_member"]==CLIENT}
        subprocess.run([sys.executable,"audit/test_assertion_review.py","--out",temp],cwd=ROOT,check=True,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        with (t/"INVENTORY_TEST_CROSSWALK.csv").open(newline="",encoding="utf-8") as file:
            tests={r["key"]:r for r in csv.DictReader(file) if r["kind"]=="INVENTORY"}
    lines=[line.split("|") for line in REVIEW.read_text(encoding="utf-8").splitlines()]
    if len(lines)!=63 or {"SimmerClient."+row[0] for row in lines}!=source.keys():
        raise ValueError("SimmerClient review denominator drift")
    out.mkdir(parents=True,exist_ok=True)
    counts=Counter()
    with (out/"SDK_CLIENT_SEMANTICS.csv").open("w",newline="",encoding="utf-8") as file:
        w=csv.writer(file,lineterminator="\n")
        w.writerow(("audited_sha","inventory_id","sdk_archive_member","sdk_source_line",
                    "project_observation","related_project_symbols","limitation",
                    "assigned_software_test_count","coverage_semantics","authentic_evidence"))
        for method,status,refs,limits in lines:
            target=source["SimmerClient."+method]
            pointers=[]
            for ref in refs.split("; "):
                file,symbol=ref.split(":")
                full=SRC+file
                pointers.append(f"{full}:{definition(full,symbol)}:{symbol}")
            if not status or not limits or not pointers:
                raise ValueError(f"Incomplete source review: {method}")
            key=target["inventory_id"]
            test=tests[key]
            counts[status]+=1
            w.writerow((BASE,key,CLIENT,target["source_line"],status,"; ".join(pointers),limits,
                        test["explicit_link_count"],test["audit_state"],"NOT_RUN"))
    summary={"audited_sha":BASE,"sdk_methods":63,"sdk_total_inventory_rows":223,
             "other_sdk_rows_not_reviewed_here":160,"static_observations":dict(counts),
             "authenticated_calls":0,"authentic_certification":"NOT_RUN"}
    (out/"sdk_client_semantics_summary.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n",encoding="utf-8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sdist",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    run(a.sdist,a.out)
