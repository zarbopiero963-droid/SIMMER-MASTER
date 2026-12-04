"""Validate audited test references, candidate gap DAG and per-case plans."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from reconciliation_rest import BASE, ROOT

DIR=ROOT/"evidence/reconciliation-0010/closure-plan"


def read(path, separator=","):
    with path.open(newline="",encoding="utf-8") as file:
        return list(csv.DictReader(file,delimiter=separator))


def run(out):
    subprocess.run(["git","diff","--exit-code",BASE,"HEAD","--",
                    "src","tests","contracts/mcp","FULL_COVERAGE_MATRIX.csv"],cwd=ROOT,check=True)
    with tempfile.TemporaryDirectory() as temp:
        t=Path(temp)
        subprocess.run([sys.executable,"audit/test_assertion_review.py","--out",temp],
                       cwd=ROOT,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        links=read(t/"INVENTORY_TEST_CROSSWALK.csv")
    ledger=read(ROOT/"evidence/reconciliation-0010/runtime/job-145174156070-methods.csv")
    known={r["test_path"]+":"+r["class_method"] for r in ledger}
    unlinked={r["key"] for r in links if r["kind"]=="CANONICAL_MCP" and not int(r["explicit_link_count"])}
    exposed=read(DIR/"MCP_TEST_SUPPLEMENT.tsv","\t")
    absent=read(DIR/"MCP_TEST_NON_DISCOVERY.tsv","\t")
    rows=exposed+absent
    if len(exposed)!=47 or len(absent)!=28 or {r["key"][2:] for r in rows}!=unlinked:
        raise ValueError("Exact unmatched canonical key partition drift")
    for r in rows:
        if r["audited_sha"]!=BASE or not r["key"].startswith("C:") or not r["assertion_scope"] or not r["does_not_prove"]:
            raise ValueError("Invalid supplemental review trace")
        for field in ("exact_test_or_discovery","generic_wire_test"):
            for ref in r.get(field,"").split("; "):
                match=re.match(r"^(tests/[^:]+\.py:[A-Za-z0-9_]+\.test_[A-Za-z0-9_]+)",ref)
                if match and match.group(1) not in known:
                    raise ValueError(f"Unknown existing software execution: {ref}")
    cases=read(ROOT/"MASTER_CERTIFICATION_MATRIX.csv")
    plans=read(DIR/"HARD_REAL_CASE_PLAN.tsv","\t")
    if len(cases)!=24 or len(plans)!=24 or {r["id"] for r in cases}!={r["case_id"] for r in plans}:
        raise ValueError("Authentic case plan partition drift")
    if any(r["status"]!="NOT_RUN" for r in cases) or any(r["authentic_status_at_static_review"]!="NOT_RUN"
                                                      or not all(r.values()) for r in plans):
        raise ValueError("Planning is not an authentic result")
    headings=read(DIR/"PRIORITY_GAPS.tsv","\t")
    all_gaps=read(ROOT/"MASTER_GAP_REGISTER.csv")
    g={r["gap_id"]:r for r in all_gaps}
    matrix_keys={r["key"] for r in links}
    if len(headings)!=12 or len(g)!=len(all_gaps) or {k for k in g if k.startswith("V32-A")}!={f"V32-A{i}" for i in range(1,9)}:
        raise ValueError("Expected 12 candidate and 8 Atlas entries")
    for r in headings:
        if not all(r.values()) or (g[r["gap_id"]]["planned_pr"]!="UNASSIGNED" and not re.fullmatch(r"R[0-9]{2}",g[r["gap_id"]]["planned_pr"])):
            raise ValueError("Empty or premature implementation planning record")
        for affected in r["affected_keys"].split(";"):
            if affected not in matrix_keys and affected!="MASTER_OPERATIONAL_RECONCILIATION.csv":
                raise ValueError(f"Unknown affected key: {affected}")
        if any(dep not in g for dep in r["dependencies"].split(";")):
            raise ValueError("Unknown gap dependency")
    edges={r["gap_id"]:set(r["dependencies"].split(";")) for r in headings}
    seen=set()
    def visit(x,active):
        if x in active:
            raise ValueError("Gap dependency cycle")
        if x not in seen:
            for dep in edges.get(x,()):
                visit(dep,active|{x})
            seen.add(x)
    for x in edges:
        visit(x,set())
    stats=Counter(r["assertion_disposition"] for r in rows)
    out.mkdir(parents=True,exist_ok=True)
    summary={"audited_sha":BASE,"supplemental_canonical_keys":len(rows),
             "test_dispositions":dict(stats),"new_exact_runtime_call_links":
                 sum(stats[s] for s in ("EXACT_RUNTIME_LITERAL","EXACT_RUNTIME_DISPATCH_LOOP","EXACT_RUNTIME_LITERAL_DENIAL")),
             "authentic_case_plans":len(plans),"authentic_pass":0,
             "candidate_gap_families":len(headings),"atlas_findings":sum(k.startswith("V32-A") for k in g),
             "remaining_pr_count":None}
    (out/"closure_plan_summary.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n",encoding="utf-8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    run(p.parse_args().out)
