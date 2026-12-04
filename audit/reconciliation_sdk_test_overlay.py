"""Verify the curated SDK client proof overlay and shared test-file cues."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re
import subprocess

from reconciliation_rest import BASE, ROOT
from reconciliation_mcp_handlers import read

DIR=ROOT/"evidence/reconciliation-0010/sdk-test-mapping"


def main(out):
    subprocess.run(["git","diff","--exit-code",BASE,"HEAD","--",
                    "src","tests","contracts/mcp","FULL_COVERAGE_MATRIX.csv"],cwd=ROOT,check=True)
    ledger=read(ROOT/"evidence/reconciliation-0010/runtime/job-145174156070-methods.csv")
    relative={x["test_path"] for x in ledger}
    exact={x["test_path"]+":"+x["class_method"] for x in ledger}
    frozen=[r for r in read(ROOT/"FULL_COVERAGE_MATRIX.csv") if r["record_kind"]=="INVENTORY"]
    client={r["id"] for r in frozen if r["id"].startswith("SDK-simmer_sdk/client.py:SimmerClient.")}
    rest={r["id"]:r for r in read(ROOT/"evidence/reconciliation-0010/acceptance-planning/REST_TEST_REVIEW.tsv","\t")}
    parent=read(DIR/"client-test-groups.tsv","\t")
    rows={}
    for g in parent:
        if not all(g.values()):
            raise ValueError("Incomplete SDK review")
        ref=g["reference_or_rest_id"]
        if ref not in exact and ref not in rest:
            raise ValueError(f"Unknown SDK review reference {ref}")
        for fn in g["methods"].split(","):
            key="SDK-simmer_sdk/client.py:SimmerClient."+fn
            if key in rows:
                raise ValueError(f"Duplicate SDK review: {key}")
            rows[key]=g
    if len(client)!=63 or rows.keys()!=client:
        raise ValueError("SDK client coverage denominator drift")
    out.mkdir(parents=True,exist_ok=True)
    with (out/"SDK_CLIENT_TEST_OVERLAY.csv").open("w",newline="",encoding="utf-8") as file:
        w=csv.writer(file,lineterminator="\n")
        w.writerow(("audited_sha","inventory_id","provenance","review_reference","existing_exact_test_reference",
                    "assertion_scope","authentic_evidence"))
        for key,g in sorted(rows.items()):
            ref=g["reference_or_rest_id"]
            test_ref=rest[ref]["exact_test_or_none"] if ref in rest else ref
            w.writerow((BASE,key,g["status"],ref,test_ref,g["proof_boundary"],"NOT_RUN"))
    family=[r for p in sorted((ROOT/"evidence/reconciliation-0010/sdk-semantics").glob("SDK_FAMILIES_*.tsv"))
            for r in read(p,"\t")]
    extra=read(ROOT/"evidence/reconciliation-0010/mcp-handlers/OTHER_INVENTORY_REVIEW.tsv","\t")
    counts=Counter()
    broken=set()
    with (out/"RELATED_TEST_FILE_CUES.csv").open("w",newline="",encoding="utf-8") as file:
        w=csv.writer(file,lineterminator="\n")
        w.writerow(("kind","inventory_id","source_review_state","existing_reviewed_test_files",
                    "resolution_scope","closure_criterion","authentic_evidence"))
        for kind,subset in (("SDK_FAMILY",family),("OTHER_INVENTORY",extra)):
            for r in subset:
                field="existing_test_scope_NOT_CERTIFICATION" if kind=="SDK_FAMILY" else "evidence_or_test"
                references=set(re.findall(r"tests/[A-Za-z0-9_./-]+\.py",r[field]))
                # A fixture file can exist without being among the 258 declaration files.
                unresolved=references-relative
                broken|=unresolved
                if any(not (ROOT/x).is_file() for x in unresolved):
                    raise ValueError(f"Missing test reference: {sorted(unresolved)}")
                cue="FILE_CUE_ONLY_NEEDS_ASSERTION_MATCH" if references else "NO_EXISTING_TEST_FILE_CONFIRMED"
                counts[f"{kind}:{cue}"]+=1
                w.writerow((kind,r.get("inventory_id") or r["id"],r.get("desk_classification") or r["implementation_disposition"],
                            ";".join(sorted(references)),cue,r.get("closure") or r["next_criterion"],"NOT_RUN"))
    summary={"audited_sha":BASE,"sdk_client_rows":len(rows),
             "sdk_client_proof_levels":dict(Counter(r["status"] for r in rows.values())),
             "related_cues":dict(counts),"cued_files_outside_ci_declaration_ledger":sorted(broken),
             "authentic_pass":0,"remaining_pr_count":None}
    (out/"sdk_test_overlay_summary.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n",encoding="utf-8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    main(p.parse_args().out)
