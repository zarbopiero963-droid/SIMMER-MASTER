"""Audit exact method/path reachability; do not make HTTP calls."""
import argparse
import ast
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BASE = "5f618579e6e2670e592dca27076f9e8cb75700db"
ARCHIVE = "docs_acquired/openapi.md"
PREFIX = "/api/sdk/"
SRC = "src/simmer_master/"
# Source-reviewed handlers for exact original REST operations, not equivalence
# claims inferred from shared tool names. Each applies within its configured lane.
GROUPS = (
    ("GET", "rest_reads.py", "SimmerRestReads", "SCOPED_CLI_PROVIDER_READ",
     {"health":"health","version-check":"version_check","agents/me":"agent_identity","briefing":"briefing"}),
    ("GET", "catalog.py", "CatalogReads", "SCOPED_CLI_PROVIDER_READ",
     {"markets":"markets","markets/{market_id}":"detail","markets/{market_id}/history":"history",
      "markets/{market_id}/executable-price":"price","markets/opportunities":"opportunities",
      "markets/check":"check","markets/importable":"importable","fast-markets":"fast"}),
    ("GET", "portfolio.py", "PortfolioReads", "SCOPED_CLI_PROVIDER_READ",
     {"positions":"positions","portfolio":"portfolio","trades":"trades"}),
    ("GET", "risk/reads.py", "RiskReads", "SCOPED_CLI_PROVIDER_READ", {"user/settings":"user_settings"}),
    ("GET", "events/alerts.py", "AlertReads", "SCOPED_CLI_PROVIDER_READ",
     {"alerts":"alerts","alerts/triggered":"triggered","webhooks":"webhooks"}),
    ("GET", "replay/tools.py", "ReplayTools", "SCOPED_CLI_PROVIDER_READ", {"skills":"skill_catalog"}),
    ("GET", "portfolio.py", "PortfolioReads", "LOCAL_FROM_DIFFERENT_ROUTE", {"positions/expiring":"expiring"}),
    ("GET", "portfolio.py", "PortfolioReads", "DENIED_AUTHORIZATION_STUB",
     {p:"jwt_only" for base in ("user", "agents/{agent_id}") for p in
      [base+"/sim-positions",base+"/sim-trades",base+"/sim-resolved"]}),
    ("GET", "portfolio.py", "PortfolioReads", "DENIED_CONTRACT_STUB", {"outcomes":"mixed_outcomes"}),
    ("GET", "catalog.py", "CatalogReads", "DENIED_CONTRACT_STUB", {"context/{market_id}":"context"}),
    ("GET", "risk/reads.py", "RiskReads", "DENIED_CONTRACT_STUB",
     {"positions/monitors":"blocked","risk-alerts":"blocked","settings":"blocked"}),
    ("GET", "replay/tools.py", "ReplayTools", "DENIED_CONTRACT_STUB",
     {"skills/{slug}":"blocked_contract","skills/featured":"blocked_contract","skill-leaderboard":"blocked_contract"}),
    ("GET", "replay/tools.py", "ReplayTools", "DENIED_AUTHORIZATION_STUB",
     {p:"blocked_auth" for p in ("skills/mine","skills/mine/metrics","skills/mine/metrics/{slug}/trend",
                                "skills/mine/metrics/{slug}/insights","skill-rewards")}),
    ("GET", "agents.py", "AgentViews", "DENIED_AUTHORIZATION_STUB",
     {"agents":"agents","agents/{agent_id}/cooldowns":"cooldowns","fleet/summary":"fleet"}),
    ("POST", "agents.py", "AgentViews", "DENIED_REVIEW_STUB",
     {p:"review" for p in ("agents/register","agents/{agent_id}/reactivate",
                           "agents/{agent_id}/release","copytrading/execute")}),
    ("PATCH", "agents.py", "AgentViews", "DENIED_REVIEW_STUB",
     {"agents/me/settings":"review","agents/{agent_id}/settings":"review"}),
    ("POST", "execution/sim_order.py", "SimPost", "DORMANT_SCOPED_SIM_ADAPTER_CLI_PREVIEW_ONLY", {"trade":"send"}),
    ("POST", "execution/batches.py", "", "FIXTURE_NOT_EXACT_ROUTE", {"trades/batch":"batch_preview"}),
    ("GET", "execution/orders.py", "FixtureOrders", "FIXTURE_NOT_EXACT_ROUTE", {"orders/open":"open"}),
    ("DELETE", "execution/orders.py", "FixtureOrders", "FIXTURE_NOT_EXACT_ROUTE", {"orders/{order_id}":"cancel_preview"}),
    ("DELETE", "execution/orders.py", "FixtureOrders", "DENIED_REVIEW_STUB", {"orders":"review_only","markets/{market_id}/orders":"review_only"}),
    ("PATCH", "risk/reads.py", "RiskReads", "DENIED_REVIEW_STUB", {"user/settings":"review"}),
    ("POST", "risk/reads.py", "RiskReads", "DENIED_REVIEW_STUB", {"positions/{market_id}/monitor":"review","settings":"review"}),
    ("DELETE", "risk/reads.py", "RiskReads", "DENIED_REVIEW_STUB", {"positions/{market_id}/monitor":"review","risk-alerts/{market_id}/{side}":"review"}),
    ("POST", "events/alerts.py", "AlertReads", "DENIED_REVIEW_STUB", {"alerts":"review","webhooks":"review","webhooks/test":"review"}),
    ("DELETE", "events/alerts.py", "AlertReads", "DENIED_REVIEW_STUB", {"alerts/{alert_id}":"review","webhooks/{webhook_id}":"review"}),
    ("POST", "replay/tools.py", "ReplayTools", "DENIED_REVIEW_STUB", {"skills":"review"}),
    ("POST", "replay/tools.py", "ReplayTools", "LOCAL_DIAGNOSTIC_NO_POST", {"troubleshoot":"troubleshoot"}),
)
LEADERS = {
    ("GET","/api/leaderboard/all"):("catalog.py","CatalogReads.leaderboards","SCOPED_CLI_PROVIDER_READ"),
    ("GET","/api/leaderboard/sdk-agents"):("catalog.py","CatalogReads.leaderboard","SCOPED_PYTHON_READ_CLI_USES_DIFFERENT_ROUTE"),
    ("GET","/api/leaderboard/{venue}"):("catalog.py","CatalogReads.leaderboard","SCOPED_PYTHON_READ_CLI_USES_DIFFERENT_ROUTE"),
}
EXACT = {**LEADERS}
for method, file, cls, disposition, entries in GROUPS:
    for suffix, fn in entries.items():
        key = method, PREFIX+suffix
        if key in EXACT:
            raise ValueError(f"Duplicated scope entry: {key}")
        EXACT[key] = file, ".".join(filter(None,(cls,fn))), disposition


def definition(file, dotted):
    node = ast.parse((ROOT/file).read_bytes())
    for name in dotted.split("."):
        node = next(it for it in node.body if isinstance(it,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef))
                    and it.name==name)
    return node.lineno


def run(out):
    subprocess.run(["git","diff","--exit-code",BASE,"HEAD","--",
                    "src","tests","contracts/mcp","FULL_COVERAGE_MATRIX.csv",ARCHIVE],cwd=ROOT,check=True)
    spec_bytes = (ROOT/ARCHIVE).read_bytes()
    source_digest = sha256(spec_bytes).hexdigest()
    if source_digest != json.loads((ROOT/"API_INVENTORY.json").read_bytes())["sha256"]:
        raise ValueError("Archived OpenAPI hash drift")
    spec = json.loads(spec_bytes)
    pairs = {(method.upper(),path):op for path, group in spec["paths"].items() for method,op in group.items()
             if method in {"get","post","delete","put","patch","head","options","trace"}}
    with (ROOT/"FULL_COVERAGE_MATRIX.csv").open(newline="",encoding="utf-8") as f:
        rows = {r["id"]:r for r in csv.DictReader(f) if r["record_kind"]=="INVENTORY" and r["id"].startswith("REST-")}
    if len(pairs) != 88 or {f"REST-{m}{p}" for m,p in pairs} != rows.keys() or not EXACT.keys() <= pairs.keys():
        raise ValueError("Exact REST key drift")
    with tempfile.TemporaryDirectory() as temp:
        subprocess.run([sys.executable,"audit/test_assertion_review.py","--out",temp],
                       cwd=ROOT,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        with (Path(temp)/"INVENTORY_TEST_CROSSWALK.csv").open(newline="",encoding="utf-8") as f:
            links = {r["key"]: r for r in csv.DictReader(f) if r["kind"]=="INVENTORY"}
    out.mkdir(parents=True,exist_ok=True)
    counts = Counter()
    empty_ok = 0
    with (out/"REST_ROUTE_TRACE.csv").open("w",newline="",encoding="utf-8") as f:
        writer=csv.writer(f,lineterminator="\n")
        writer.writerow(("audited_sha","inventory_id","http_method","path","openapi_json_pointer",
                         "empty_json_200_schema","planned_mcp_name","transport_observation","source_file",
                         "source_symbol","source_line","assigned_software_test_count","coverage_semantics",
                         "authentic_evidence"))
        for (m,p), op in pairs.items():
            key=f"REST-{m}{p}"
            file, sym, state=EXACT.get((m,p),("","","NO_EXACT_TRANSPORT_MAPPING_IN_AUDITED_GATEWAYS"))
            empty=op.get("responses",{}).get("200",{}).get("content",{}).get("application/json",{}).get("schema")=={}
            empty_ok+=empty
            counts[state]+=1
            pointer="#/paths/"+p.replace("~","~0").replace("/","~1")+"/"+m.lower()
            line=definition(SRC+file,sym) if file else ""
            link=links[key]
            writer.writerow((BASE,key,m,p,pointer,"yes" if empty else "no",rows[key]["tool_canonico_proposto"],
                             state,SRC+file if file else "",sym,line,link["explicit_link_count"],link["audit_state"],"NOT_RUN"))
    summary={"audited_sha":BASE,"archived_openapi_sha256":source_digest,
             "operations":len(pairs),"paths":len(spec["paths"]),"empty_json_200_schemas":empty_ok,
             "transport_observations":dict(counts),"authenticated_calls":0,"provider_contract_certified":0}
    (out/"rest_summary.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n",encoding="utf-8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    run(p.parse_args().out)
