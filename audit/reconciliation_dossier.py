"""Generate the exact-SHA residual work plan and test ledger; no invocation."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re
import subprocess

from operational_matrix_seed import load
from reconciliation_rest import BASE, ROOT
from reconciliation_mcp_handlers import read
from reconciliation_last_assertions import table

D=ROOT/"evidence/reconciliation-0010/dossier"
ARCH=ROOT/"evidence/reconciliation-0010/acceptance-planning"
MUTATING_IMPORTS={"sm_post_markets_import","sm_post_markets_import_kalshi","sm_import_kalshi_event"}
ACCOUNT_READ_HAZARDS={"REST-GET/api/sdk/briefing","REST-GET/api/sdk/context/{market_id}",
                      "sm_briefing","sm_get_context_market_id"}


def verify_work():
    work=read(D/"RESIDUAL_WORK.tsv","\t")
    ids=[r["work_id"] for r in work]
    if ids != [f"R{i:02}" for i in range(1,len(ids)+1)] or not all(all(r.values()) for r in work):
        raise ValueError("Work order must be numbered, unique and documented")
    seen=set()
    owner={}
    for r in work:
        if set(r["after"].split(";"))-{"-"}-seen:
            raise ValueError(f"Unresolved or forward dependency: {r['work_id']}")
        seen.add(r["work_id"])
        for pr in set(r["historical_owner"].split(";"))-{"-"}:
            if pr in owner:
                raise ValueError(f"Multiple owners for old scope {pr}")
            owner[pr]=r["work_id"]
    if set(owner)!={f"PR{i:02}" for i in range(1,27)}:
        raise ValueError("A baseline program was lost")
    gap_rows=read(ROOT/"MASTER_GAP_REGISTER.csv")
    gap_map=read(D/"GAP_OWNERS.tsv","\t")
    gaps={r["gap_id"]:r["work_id"] for r in gap_map}
    if len(gap_map)!=len(gaps) or gaps.keys()!={r["gap_id"] for r in gap_rows} or set(gaps.values())-seen:
        raise ValueError("Scope unresolved or duplicate entry in gap dispatch")
    if any(r["planned_pr"]!=gaps[r["gap_id"]] for r in gap_rows):
        raise ValueError("Disagreement with master gap register")
    for row in gap_rows:
        if row["gap_id"].startswith("G-"):
            for dep in row["dependencies"].split(";"):
                if dep not in gaps or ids.index(gaps[dep])>ids.index(gaps[row["gap_id"]]):
                    # A dependent certification gap can constrain acceptance
                    # after a work package without blocking offline preparation.
                    if dep not in {"V32-A3","V32-A4","V32-A6"}:
                        raise ValueError(f"Dependency inversion: {row['gap_id']} -> {dep}")
    return owner,work,gaps


def assignment(key, data, owner):
    # Assign stewardship, not presence of a new feature or permission to expose it.
    if key in MUTATING_IMPORTS or key.startswith(("REST-POST/api/sdk/markets/import","SOURCE-POST/api/sdk/markets/import")):
        return "R04"
    if key.endswith(("SimmerClient.import_market","SimmerClient.import_kalshi_market","SimmerClient.import_kalshi_event")):
        return "R04"
    if key=="sm_sim_dutch_order" or key.startswith(("DUTCHING-","SDK-simmer_sdk/polymarket_fees.py:")):
        return "R10"
    if key in {"sm_x402_briefing_policy","sm_x402_forecast_policy"} or key.startswith("SOURCE-X402-"):
        return "R01"
    if data["kind"]=="OPERATIONAL_SUPPLEMENT":
        return "R06"
    return owner[data["historical_pr"]]


def main(out):
    subprocess.run(["git","diff","--exit-code",BASE,"HEAD","--",
                    "src","tests","contracts/mcp","FULL_COVERAGE_MATRIX.csv"],cwd=ROOT,check=True)
    owner,work,gaps=verify_work()
    inv,contracts=load(ROOT)
    base={("INVENTORY",r["id"]):r["roadmap_pr"] for r in inv}
    base.update({("CANONICAL_MCP",r["name"]):r["owner"] for r in contracts})
    base["OPERATIONAL_SUPPLEMENT","sm_sim_fleet_accounting"]="PR12"
    draft=read(out/"MASTER_TEST_ACCEPTANCE_DRAFT.csv")
    by_key={(r["kind"],r["key"]):r for r in draft}
    if len(draft)!=505 or base.keys()!=by_key.keys():
        raise ValueError("Acceptance matrix is not whole")
    ledger=table()
    sdk={r["inventory_id"]:r for r in read(out/"SDK_CLIENT_TEST_OVERLAY.csv")}
    if len(sdk)!=63 or len(ledger)!=216:
        raise ValueError("Remaining assertion overlays are incomplete")
    cert=read(ROOT/"MASTER_CERTIFICATION_MATRIX.csv")
    hard=read(ROOT/"MASTER_TEST_COVERAGE.csv")
    if len(cert)!=24 or any(r["status"]!="NOT_RUN" for r in cert) or len(hard)!=21:
        raise ValueError("A case or suite was miscounted as certified")
    counts=Counter()
    classes=Counter()
    with (out/"MASTER_DOSSIER_505.csv").open("w",newline="",encoding="utf-8") as file:
        w=csv.writer(file,lineterminator="\n")
        w.writerow(("audited_sha","kind","key","historical_pr","work_package","implementation_observed",
                    "evidence_class","software_refs","existing_scope","positive_gate","negative_gate",
                    "remaining_objective_evidence","plan_state","authentic_state"))
        for k,r in sorted(by_key.items()):
            kind,key=k
            data={**r,"historical_pr":base[k]}
            reviewer=assignment(key,data,owner)
            cls=r["existing_proof_class"]
            refs=r["existing_proof_reference"]
            limit=r["existing_scope_or_limit"]
            positive,negative=r["positive_acceptance_to_verify"],r["negative_acceptance_to_verify"]
            need=r["key_specific_remaining_criterion"]
            if kind=="INVENTORY" and key in ledger:
                a=ledger[key][1]
                cls,refs=a["test_disposition"],a["test_reference"]
                limit=a["positive_scope"]+" "+a["negative_scope"]
                need=a["required_evidence"]
            elif kind=="INVENTORY" and key in sdk:
                a=sdk[key]
                cls,refs,limit=a["provenance"],a["existing_exact_test_reference"],a["assertion_scope"]
            if key in ACCOUNT_READ_HAZARDS or key.endswith("SimmerClient.get_briefing") or key.endswith("SimmerClient.get_market_context"):
                need+=" Establish documented isolation and no real side effects before any genuine call; otherwise blocked."
            if not all((reviewer,cls,limit,positive,negative,need)) or r["authentic_state"]!="NOT_RUN":
                raise ValueError(f"Incomplete or improper scope: {key}")
            w.writerow((BASE,kind,key,base[k],reviewer,r["observed_implementation"],cls,refs,limit,
                        positive,negative,need,r["plan_evidence"],"NOT_RUN"))
            counts[reviewer]+=1
            classes[cls]+=1
    summary={"audited_sha":BASE,"audited_keys":len(base),"certification_cases":len(cert),
             "certification_pass":0,"gap_register_entries":len(gaps),"work_packages_planned":len(work),
             "keys_by_package":dict(counts),"evidence_classes":dict(classes),
             "claim":"planning complete for audited snapshot; work items and authentic gates not executed"}
    (out/"master_dossier_summary.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n",encoding="utf-8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    main(p.parse_args().out)
