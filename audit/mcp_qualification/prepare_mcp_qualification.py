"""Produce named MCP/HRM ledgers from immutable contracts, a baseline crosswalk and sanitized observations."""
import csv,gzip,hashlib,json,re,sys
from pathlib import Path
src,dst=map(Path,sys.argv[1:]); ev=json.loads((dst/"AGENT37_MCP_READS_20261209.json").read_text())
day=ev["observation_utc"]
def sha_json(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
def csv_rows(p):
    with p.open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))
def keyed(rows,k):
    result={r[k]:r for r in rows}
    if len(result)!=len(rows):raise ValueError("duplicate keys")
    return result
def output(name,rows):
    with (dst/name).open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n");w.writeheader();w.writerows(rows)
p=src/"evidence/provider-coverage-20261209"
pending=keyed(csv_rows(p/"MCP_PENDING_AFTER_SDK_STATUS.csv"),"tool")
with gzip.open(p/"COVERAGE_505.csv.gz","rt",encoding="utf-8-sig",newline="") as f: coverage=list(csv.DictReader(f))
assert len(coverage)==505
covered=keyed([r for r in coverage if r["kind"]=="CANONICAL_MCP"],"id")
canon={}
for file in sorted((src/"contracts/mcp").glob("tools-*.json")):
    for t in json.loads(file.read_text()):
        if t["name"] in canon:raise ValueError("duplicate canonical name")
        canon[t["name"]]=(file.relative_to(src),t)
assert len(canon)==137 and set(canon)==set(covered) and len(pending)==51 and set(pending)<=set(canon)
o={
    "sm_agent_status": (2,1,"Authentic MCP returns partial identity projection; anonymous request denied."),
    "sm_portfolio": (2,1,"Missing venue denied locally; explicit SIM yields SCOPE_DENIED after identity check. Direct SIM REST 200."),
    "sm_positions": (1,1,"Explicit SIM yields SCOPE_DENIED after identity check. Direct SIM REST 200, empty result."),
    "sm_get_health": (1,1,"Public MCP to REST HTTP 200; no account or credential."),
    "sm_sdk_adapter_status": (1,0,"Opt-in local-only diagnostic, schema valid; soak admission sample."),
}
rows=[]
for name,(f,t) in sorted(canon.items()):
    x=covered[name]; policy=pending.get(name,{}).get("category","ANNOUNCED_IN_TESTED_PROFILE")
    n,up,obs=o.get(name,(0,0,"No new invocation. See the baseline for older evidence."))
    status="NOT_APPLICABLE" if policy=="INTERNAL_OR_CLIENT_NOT_A_TOOL" else (
       "BLOCKED" if name in {"sm_portfolio","sm_positions"} or policy in {"KEEP_EXCLUDED_SAFETY","KEEP_EXCLUDED_WRITE","KEEP_EXCLUDED_PAID"} else
       "NOT_RUN")
    rows.append(dict(id=t["capability_id"],tool=name,contract=str(f),coverage=x["implementation"],disposition=policy,
        input_schema_sha256=sha_json(t["inputSchema"]),output_schema_sha256=sha_json(t["outputSchema"]),
        procedure="Observe canonical tools/list and tools/call under approved scope; verify schema and source.",
        expected="Only applicable authorized calls; validate against canonical or scoped runtime schema.",
        mcp_calls=n,provider_calls=up,result=status,observed=obs,candidate=ev["candidate"],
        checked_at=day,receipt="AGENT37_MCP_READS_20261209.json" if n else "",independent_review="PENDING" if n else "NOT_RUN",
        plan_limitation=("Documented paid route; not probed" if policy=="KEEP_EXCLUDED_PAID" else "No plan denial observed" if n else "Not inferred")))
output("MCP_137_QUALIFICATION.csv",rows)
source=src/"roadmap/HARD_REAL_MCP.md"
cases={}
for l in source.read_text().splitlines():
    m=re.match(r"^\| (HRM-\d\d) \| (.*?) \| (.*?) \|",l)
    if m:cases[m[1]]=(m[2],m[3])
assert len(cases)==24
hrm={
 "HRM-07":("NOT_RUN","Partial: real STDIO discovery found five tools in one exact profile. Other intended clients and grants are not covered.",0,0),
 "HRM-08":("NOT_RUN","Partial: confirmed native STDIO transport, public health, local diagnostic and authenticated identity. Intended remote clients not verified.",7,4),
 "HRM-09":("NOT_RUN","Authentic private identity observed via gateway with validated output. Broader qualified auth read and independent review remain open.",1,1),
 "HRM-10":("BLOCKED","SDK parity not tested; direct REST and gateway differ for SIM reads because the project gate rejects the provider real-trading flag.",2,2),
 "HRM-11":("BLOCKED","Virtual-only approval granted. Project SIM guard closed; no order sent.",0,0),
 "HRM-13":("BLOCKED","Virtual-only approval granted. Native SIM prerequisite not passed; no order or replay sent.",0,0),
 "HRM-19":("NOT_RUN","One independent, read-only STDIO observation started; continuity evidence pending.",0,0),
 "HRM-20":("NOT_RUN","Read-only STDIO soak in progress; 24 hours not elapsed and remote ingress not part of this test.",0,0),
 "HRM-22":("NOT_RUN","Initial local latency observation only, no SLO or percentiles.",1,0),
 "HRM-24":("NOT_RUN","No trading command invoked; formal separate deny-only certification not run.",0,0),
}
h=[]
for i,(name,expected) in sorted(cases.items()):
    verdict,observed,n,up=hrm.get(i,("NOT_RUN","No new exact scoped observation.",0,0))
    h.append(dict(id=i,function=name,procedure="roadmap/HARD_REAL_MCP.md#"+i.lower(),expected=expected,
       observed=observed,result=verdict,mcp_calls_observed=n,provider_calls_in_mcp_observed=up,candidate=ev["candidate"],checked_at=day,
       receipt="AGENT37_MCP_READS_20261209.json" if i in hrm else "",
       baseline_ci="48322813439 (previous exact f2d3b38; offline only)",
       independent_review="PENDING" if i in hrm else "NOT_RUN",plan_limitation="Not inferred"))
output("HARD_REAL_24_QUALIFICATION.csv",h)
print(json.dumps({"mcp":len(rows),"hrm":len(h),"pending_exposure":len(pending),"certified":0}))
