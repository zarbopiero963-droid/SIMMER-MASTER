"""Reconcile reviewed redacted transport observations without using any provider."""
import argparse
from collections import Counter
import csv
from datetime import datetime
import hashlib
import io
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
OUT = "evidence/residual-r30"
AUDITED_BASE = "b0c205a02758ab60b5ce2bfd714e033e38184f68"
SUPPLEMENT = "sm_sim_fleet_accounting"
_NAME = re.compile("sm_[a-z0-9_]{1,120}")
HEX64 = re.compile("[0-9a-f]{64}")
FIRST = "evidence/colab/REST_FIRST_11_REDACTED.json"
SECOND = "evidence/colab/REST_LAB_ROUND_2_REDACTED.json"
MCP = OUT + "/OWNER_MCP_READ_OBSERVATION.json"
REVIEW = "evidence/colab/REST_OPERATION_REVIEW.csv"


def pairs(data):
    out = {}
    for key,value in data:
        if key in out:
            raise ValueError("Repeated JSON key")
        out[key] = value
    return out


def read(root,path):
    return json.loads((root/path).read_bytes(), object_pairs_hook=pairs)


def check(test, why):
    if not test:
        raise ValueError(why)


def keyed(items, key):
    out = {}
    for x in items:
        k = key(x)
        check(k not in out, "Repeated evidence or inventory identity")
        out[k] = x
    return out


def utc(value):
    dt = datetime.fromisoformat(value)
    check(dt.utcoffset() is not None and dt.utcoffset().total_seconds() == 0, "Evidence time not UTC")
    return dt


def make(root=ROOT):
    source_digests = {}
    def load(path):
        value = read(root,path)
        source_digests[str(path)] = hashlib.sha256((root/path).read_bytes()).hexdigest()
        return value

    arch = load("API_INVENTORY.json")
    doc_path = arch["exact_original_repo_path"]
    doc = load(doc_path)
    check(source_digests[doc_path] == arch["sha256"], "Archived OpenAPI digest mismatch")
    routes = keyed(arch["operations"],lambda x:(x["method"],x["path"]))
    check(len(routes) == 88, "Unexpected REST denominator")
    review_bytes = (root/REVIEW).read_bytes()
    source_digests[REVIEW] = hashlib.sha256(review_bytes).hexdigest()
    review = keyed(csv.DictReader(io.StringIO(review_bytes.decode())), lambda x:(x["method"],x["path_template"]))
    check(review.keys() == routes.keys(), "Review differs from exact inventory")

    first, second = load(FIRST), load(SECOND)
    for result in (first,second):
        check(result["source"] == "OWNER_RUN_COLAB_REDACTED", "Unknown REST source")
        check(result["inventory_sha256"] == arch["sha256"] and HEX64.fullmatch(result["runner_source_sha256"]),
              "Evidence inventory/runner mismatch")
        utc(result["observed_at_utc"])
    check(utc(first["observed_at_utc"]) < utc(second["observed_at_utc"]), "Observation order")
    one = keyed(first["operations"],lambda x:(x["method"],x["path_template"]))
    two = keyed(second["operations"],lambda x:(x["method"],x["path_template"]))
    check(len(one) == 11 and len(two) == 4 and len(one.keys() | two.keys()) == 14, "Owner observation denominators changed")
    check(all(k in routes and k[0] == "GET" for k in one.keys() | two.keys()), "Invalid observed route")
    review_block = [(m,p,why) for m,p,why in second["blocked_inventory"]]
    check(len(review_block)==60 and len({(m,p) for m,p,_ in review_block})==60 and
          {(m,p,x["prior_block_reason"]) for (m,p),x in review.items() if x["prior_block_reason"]} == set(review_block),
          "Owner blocked rows no longer match archived review")

    rest = []
    rest_index = {}
    allowed_first = {"READ_OBSERVED_CHECKED_PROJECTION","HTTP_200_JSON_OBJECT_UNTYPED","RESPONSE_TOO_LARGE"}
    allowed_second = {
        ("PASS","OFFICIAL_RESPONSE_SCHEMA_VALIDATED",200): "OWNER_SCHEMA_SAMPLE_PASS",
        ("BLOCKED","EMPTY_SKILL_SAMPLE_SCHEMA_VALID",200): "OWNER_SCHEMA_EMPTY_SAMPLE",
        ("BLOCKED","SAMPLE_NOT_FOUND",404): "OWNER_HTTP_404_SAMPLE",
        ("FAIL","NETWORK_OR_TLS_ERROR",None): "OWNER_TRANSPORT_UNCLASSIFIED",
    }
    for (m,p), detail in sorted(routes.items()):
        scheme = doc["paths"][p][m.lower()]["responses"].get("200",{}).get("content",{}).get("application/json",{}).get("schema",{})
        check(review[m,p]["openapi_pointer"] == detail["source_pointer"], "OpenAPI pointer mismatch")
        previous, recent = one.get((m,p)), two.get((m,p))
        prior_status = "NOT_OBSERVED"
        recent_status = "NOT_OBSERVED"
        if previous:
            check(previous["prior_status"] in allowed_first and previous["http_status"] == 200,
                  "Unexpected first-round claim")
            prior_status = previous["prior_status"]
        if recent:
            check(type(recent["samples"]) is list and 1 <= len(recent["samples"]) <= 2, "Unsupported sample count")
            cases = {(s["status"],s["reason"],s["http_status"]) for s in recent["samples"]}
            check(len(cases)==1 and next(iter(cases)) in allowed_second and
                  (recent["prior_status"],recent["prior_reason"])==next(iter(cases))[:2], "Unexpected second-round claim")
            recent_status = allowed_second[next(iter(cases))]
            if recent_status == "OWNER_SCHEMA_SAMPLE_PASS":
                check(bool(scheme), "Schema PASS cannot point to an empty official schema")
        row = dict(method=m,path_template=p,openapi_pointer=detail["source_pointer"],
                   official_response_schema="NONEMPTY" if scheme else "NO_TYPED_200",
                   audit_category=review[m,p]["review_category"], audit_reason=review[m,p]["reason"],
                   owner_round_1=prior_status,owner_round_2=recent_status,
                   formal_provider_certificate="NOT_PROMOTED",account_plan="NOT_VERIFIED")
        rest.append(row)
        rest_index[m,p] = row

    frozen = [c for path in sorted((root/"contracts/mcp").glob("tools-0*.json"))
              for c in load(path.relative_to(root))]
    canonical = keyed(frozen,lambda x:x["name"])
    check(len(canonical)==137 and all(_NAME.fullmatch(n) for n in canonical), "Canonical MCP inventory drift")
    packaged = keyed([c for path in sorted((root/"src/simmer_master").glob("*_tools.json"))
                      for c in load(path.relative_to(root))],lambda x:x["name"])
    check(set(packaged)-set(canonical) == {SUPPLEMENT}, "Unreconciled packaged tools")
    mcp_observation = load(MCP)
    check(mcp_observation["source"]=="OWNER_RUN_COLAB_REDACTED_MCP"
          and re.fullmatch("[0-9a-f]{40}",mcp_observation["runner_sha"])
          and mcp_observation["observed_tools"] == ["sm_agent_status","sm_get_health"]
          and mcp_observation["live_enabled"] is False and mcp_observation["sim_mutations_enabled"] is False
          and mcp_observation["hrm_not_run"]==24, "Unexpected MCP scope in reviewed evidence")
    utc(mcp_observation["obs_at_utc"])
    direct = set(mcp_observation["observed_tools"])
    check(direct <= set(packaged)&set(canonical), "Observed MCP tool lacks registry entry")
    mcp = []
    all_links = []
    for name in sorted(set(canonical)|{SUPPLEMENT}):
        contract = canonical.get(name)
        routes_linked = []
        for edge in (contract or {}).get("upstream_contract",[]):
            key = edge["method"], edge["path"]
            check(key in rest_index and edge["openapi_pointer"] == rest_index[key]["openapi_pointer"],
                  "MCP-to-REST linkage differs from exact archive")
            routes_linked.append(key)
            all_links.append(key)
        mcp.append(dict(tool=name,scope="CANONICAL" if contract else "SUPPLEMENT",
                        package="PACKAGED_NOT_RUNTIME_PROOF" if name in packaged else "NOT_PACKAGED",
                        direct_mcp="OWNER_STDIO_READ_OBSERVED" if name in direct else "NOT_OBSERVED",
                        rest_links="; ".join(m+" "+p for m,p in routes_linked),
                        linked_rest_observations="; ".join(
                            rest_index[k]["owner_round_2"] if rest_index[k]["owner_round_2"]!="NOT_OBSERVED"
                            else rest_index[k]["owner_round_1"] for k in routes_linked),
                        sdk_parity="NOT_PROVEN",hrm="NOT_PROMOTED"))
    check(len(all_links)==88 and set(all_links)==routes.keys(), "Direct REST linkage no longer exactly one per operation")
    full = [x for x in rest if x["owner_round_2"]=="OWNER_SCHEMA_SAMPLE_PASS"]
    check(len(full)==1, "Schema PASS denominator changed")
    summary = {"audited_base_sha":AUDITED_BASE,"source_sha256":source_digests,
               "rest":{"operations":len(rest),"observed_owner_distinct":len(one.keys()|two.keys()),
                       "owner_schema_sample_pass":len(full),"owner_round_1":dict(Counter(x["prior_status"] for x in one.values())),
                       "owner_round_2":dict(Counter(x["prior_status"] for x in two.values())),
                       "historical_block_reasons":dict(Counter(review[m,p]["review_category"] for m,p,_ in review_block)),
                       "formal_certificates":0},
               "mcp":{"canonical_contracts":len(canonical),"supplement":1,
                      "canonical_packaged":len(set(canonical)&set(packaged)),"packaged_total":len(packaged),
                      "explicit_archive_links":len(all_links),"owner_direct_observed_tools":len(direct),
                      "owner_scope":mcp_observation["client"],"formal_certificates":0},
               "sdk":{"authentic_parity":"NOT_PROVEN"},"websocket":{"native":"BLOCKED_PROVIDER_CONTRACT"},
               "hrm":{"pass":0,"not_run":24},"live_enabled":False,"sim_mutations_enabled":False}
    return rest,mcp,summary


def csv_text(items):
    handle=io.StringIO(newline="")
    writer=csv.DictWriter(handle,fieldnames=list(items[0]),lineterminator="\n")
    writer.writeheader()
    writer.writerows(items)
    return handle.getvalue()


def outputs(root=ROOT):
    rest,mcp,summary = make(root)
    return {"REST_EVIDENCE_R30.csv":csv_text(rest),"MCP_EVIDENCE_R30.csv":csv_text(mcp),
            "SUMMARY.json":json.dumps(summary,indent=2,sort_keys=True,allow_nan=False)+"\n"}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    opt=parser.parse_args()
    opt.out.mkdir(parents=True,exist_ok=True)
    for name, value in outputs().items():
        (opt.out/name).write_bytes(value.encode())


if __name__=="__main__":
    main()
