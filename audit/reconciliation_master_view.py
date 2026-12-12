"""Generate one auditable four-layer view without promoting indirect evidence."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path

from reconciliation_rest import BASE, ROOT
from reconciliation_mcp_handlers import read

HOME = ROOT/"evidence/reconciliation-0010"
FAMILIES = HOME/"sdk-semantics"
HANDLERS = HOME/"mcp-handlers"


def unique(rows, key):
    out={}
    for row in rows:
        k=row[key]
        if not k or k in out:
            raise ValueError(f"Missing or duplicate {key}: {k!r}")
        out[k]=row
    return out


def plan_limits(row):
    # Snapshot conditional text is not an entitlement or a runtime test.
    return tuple(row.get(col,"") for col in ("piano_minimo","limite_Free","limite_Pro","limite_Elite",
                                              "rate_limits","costi","autorizzazioni","SIM","dry_run","LIVE"))


def normalized(raw):
    return " ".join(raw.split())


def status_for_tests(exact, candidates):
    if exact:
        return "EXPLICIT_PARTIAL_SOFTWARE"
    if candidates:
        return "CANDIDATE_EVIDENCE_NEEDS_ASSERTION_MATCH"
    return "UNRESOLVED_DO_NOT_INFER_MISSING"


def run(out):
    baselines=unique((r for r in read(ROOT/"FULL_COVERAGE_MATRIX.csv") if r["record_kind"]=="INVENTORY"),"id")
    mcp=unique(read(out/"MCP_HANDLER_AUDIT.csv"),"tool")
    rest=unique(read(out/"REST_ROUTE_TRACE.csv"),"inventory_id")
    client=unique(read(out/"SDK_CLIENT_SEMANTICS.csv"),"inventory_id")
    families=unique((r for file in sorted(FAMILIES.glob("SDK_FAMILIES_*.tsv")) for r in read(file,"\t")),"inventory_id")
    extra=unique(read(HANDLERS/"OTHER_INVENTORY_REVIEW.tsv","\t"),"id")
    split={"REST":rest,"SDK_CLIENT":client,"SDK_FAMILY":families,"OTHER":extra}
    if [len(r) for r in split.values()]!=[88,63,160,56]:
        raise ValueError("Inventory source group denominator drift")
    flat={k:(typ,r) for typ,group in split.items() for k,r in group.items()}
    if flat.keys()!=baselines.keys() or len(flat)!=sum(map(len,split.values())):
        raise ValueError("Inventory source partition mismatch")
    links={}
    for r in read(out/"INVENTORY_TEST_CROSSWALK.csv"):
        key=r["kind"],r["key"]
        if key in links or r["audit_sha"]!=BASE or r["authenticated_evidence"]!="NOT_RUN":
            raise ValueError("Missing or duplicated exact test review")
        links[key]=r
    subject={("INVENTORY",k) for k in flat}|{(r["kind"],k) for k,r in mcp.items()}
    if subject!=links.keys() or len(subject)!=505:
        raise ValueError("Master key set drift")
    stats=Counter()
    counts=Counter()
    header=("audited_sha","kind","key","source_group","source_trace","implementation_observation",
            "related_project_symbol","integration_observation","announced_profiles","name_on_historical_inventory",
            "direct_software_tests","test_candidates_not_coverage","coverage_status",
            "next_objective_evidence","plan_gate_readiness","plan_min_archive","free_archive","pro_archive",
            "elite_archive","rate_limits_archive","cost_archive","scope_archive","sim_archive","dry_run_archive",
            "live_archive","effective_live","wallet_entitlement","host_portability","authentic_evidence")
    with (out/"MASTER_OPERATIONAL_RECONCILIATION.csv").open("w",newline="",encoding="utf-8") as file:
        w=csv.writer(file,lineterminator="\n")
        w.writerow(header)
        for kind,key in sorted(subject):
            baseline=baselines.get(key,{}) if kind=="INVENTORY" else {}
            candidates=""
            if kind!="INVENTORY":
                data=mcp[key]
                group="MCP"
                source="MCP_HANDLER_AUDIT.csv:"+key
                implementation=data["runtime_disposition"]
                project=":".join(x for x in (data["related_source"],data["line"],data["source_symbol"]) if x)
                profiles=data["observed_profiles"]
                integration="ANNOUNCED_IN_LOCAL_PROFILES_ONLY" if profiles else "NOT_ANNOUNCED_IN_PROBED_PROFILES"
                criterion="Match exact handler and scope to positive/negative test; record provider limitations separately."
                tool=key
            else:
                group,data=flat[key]
                tool=baseline["tool_canonico_proposto"]
                profiles=""   # Do not propagate discovery by a shared planned name.
                if group=="REST":
                    source="docs_acquired/openapi.md"+data["openapi_json_pointer"]
                    implementation=data["transport_observation"]
                    project=":".join(x for x in (data["source_file"],data["source_line"],data["source_symbol"]) if x)
                    integration="EXACT_METHOD_ROUTE_CODE_REVIEW_NOT_PROVIDER_EXECUTION"
                    criterion="Pin exact method, scope, request/response fields and expected rate behavior; check negative and authorized read proof."
                elif group=="SDK_CLIENT":
                    source=data["sdk_archive_member"]+":"+data["sdk_source_line"]
                    implementation=data["project_observation"]
                    project=data["related_project_symbols"]
                    integration="PINNED_SDK_METHOD_COMPARED_NOT_SDK_PARITY"
                    criterion=data["limitation"]+" Verify matched behavior or record intentional exclusion with evidence."
                elif group=="SDK_FAMILY":
                    source=data["sdist_member"]+":"+data["start_line"]+"-"+data["end_line"]
                    implementation=data["desk_classification"]
                    project=data["code_counterpart_at_5f618579"]
                    integration="PINNED_SDK_HELPER_OR_LANE_COMPARED_NOT_SDK_PARITY"
                    candidates=data["existing_test_scope_NOT_CERTIFICATION"]
                    criterion=data["closure"]
                else:
                    source=baseline["fonte"] or "OTHER_INVENTORY_REVIEW.tsv:"+key
                    implementation=data["implementation_disposition"]
                    project=data["related_path_symbol"]
                    integration=data["reachable_surface"]
                    candidates=data["evidence_or_test"]
                    criterion=data["gap"]+" "+data["next_criterion"]
            l=links[kind,key]
            direct=l["tests"]
            coverage=status_for_tests(direct,candidates)
            plan=plan_limits(baseline)
            state="ARCHIVED_CONDITIONS_NOT_ENTITLEMENT" if any(plan) else "NO_KEY_LEVEL_PLAN_ATTESTATION"
            w.writerow(tuple(normalized(str(x)) for x in (BASE,kind,key,group,source,implementation,project,
                integration,profiles,tool,direct,candidates,coverage,criterion,state,*plan,
                "OFF","NOT_ATTESTED","NOT_ATTESTED","NOT_RUN")))
            counts[kind]+=1
            stats[coverage]+=1
    summary={"audited_sha":BASE,"rows":sum(counts.values()),"keys_by_kind":dict(counts),
             "source_split":{k:len(v) for k,v in split.items()},"evidence_states":dict(stats),
             "authentic_certification":"NOT_RUN","authentic_pass":0,
             "claim":"integrated trace view, not final gap or coverage certification"}
    (out/"master_operational_summary.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n",encoding="utf-8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    run(p.parse_args().out)
