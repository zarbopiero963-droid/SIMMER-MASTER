"""Generate documentary plan and evidence columns; never query an account."""
import argparse
from collections import Counter
import csv
from pathlib import Path

DOC="https://docs.simmer.markets/"
OVERVIEW=DOC+"api/overview#rate-limits"
VENUES=DOC+"venues"
FAQ=DOC+"faq#tiers-and-limits"
SDK="https://pypi.org/project/simmer-sdk/0.27.3/"
D="DOCUMENTED_CONDITIONAL"
U="NOT_VERIFIED"
A="NOT_PLAN_DEPENDENT_OFFLINE"
P="PLAN_NOT_ELIGIBLE_DOCUMENTED"
# Exact route keys only; no rate or authorization inherited from a prefix.
LIMITS={
 "REST-GET/api/sdk/markets":(60,180,600),
 "REST-GET/api/sdk/markets/importable":(6,18,60),
 "REST-POST/api/sdk/markets/import":(6,18,60),
 "REST-GET/api/sdk/context/{market_id}":(20,60,200),
 "REST-POST/api/sdk/trade":(60,180,600),
 "REST-POST/api/sdk/trades/batch":(2,6,20),
 "REST-GET/api/sdk/trades":(30,90,300),
 "REST-GET/api/sdk/positions":(12,36,120),
 "REST-GET/api/sdk/portfolio":(6,18,60),
 "REST-GET/api/sdk/briefing":(10,30,100),
 "REST-POST/api/sdk/redeem":(20,60,200),
 "REST-GET/api/sdk/skills":(300,300,300),
}
RESEARCH={
 "MCP-init_experiment","MCP-run_experiment",
 "MCP-log_experiment","MCP-backtest_experiment",
}
PUBLIC={"REST-GET/api/sdk/health"}
PROTECTED_SIM={
 "REST-POST/api/sdk/trade","REST-POST/api/sdk/trades/batch",
}
FEATURE_MATRIX=[
 ("Local fixtures and offline checks",A,A,A,"No account or funds; not HARD REAL MCP.",VENUES),
 ("Persistent $SIM",D,D,D,"10,000 virtual units on a new agent. No real funds; persistent paper venue, not orderbook execution.",VENUES),
 ("Polymarket venue",D,D,D,"Free capability documented for some skills; eligibility, claimed agent, wallet and location unverified. LIVE OFF.",VENUES+" | "+DOC+"skills/worldcup-copytrader"),
 ("Kalshi real SDK",P,D,D,"Pro or Elite stated by SDK. Funded Solana and applicable Proof requirement; SDK dry-run for Kalshi refuses. LIVE OFF.",SDK+" | "+VENUES),
 ("Reactor",P,D,D,"REST signal polling / ACK, not a WebSocket entitlement.",DOC+"pro/reactor"),
 ("Autoresearch",P,D,D,"Provider product; offline local backtest is separate.",DOC+"pro/autoresearch"),
 ("Dedicated wallet per agent",P,P,D,"Shared wallet available in lower tiers; no account change or provisioning.",DOC+"wallets#dedicated-per-agent-wallets-elite"),
 ("Atomic batch and advanced per-skill metrics",P,P,D,"No universal rollback guarantee; do not extend Elite feature to every batch or to SIM.",FAQ),
 ("Project public reads",A,A,A,"Public routes only; inspect the exact authentication contract before any private read.",OVERVIEW),
 ("Project hosted MCP",U,U,U,"Client/workspace support, host and authorization are independent of Simmer plan.", "https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt"),
]


def classify(row):
    name=row["id"]
    availability=[U,U,U]
    sb="NOT_VERIFIED"
    basis=""
    plans=LIMITS.get(name)
    limits=("/".join(map(str,plans))+" req/min (Free/Pro/Elite)" if plans else "")
    entitlement="ACCOUNT_NOT_CHECKED"
    reason="No current per-operation entitlement inferred from an SDK method, registration or historical matrix."
    local="FIXTURE_ONLY_IF_MAPPED"
    if name in PUBLIC:
        availability=[D]*3; basis=OVERVIEW; local="PUBLIC_READ_NO_FUNDS"
        entitlement="DOCUMENTED_NO_API_KEY"
        reason="Documented public endpoint, independent of subscription."
    elif name in RESEARCH:
        availability=[P,D,D]; basis=DOC+"pro/autoresearch"
        local="LOCAL_FIXTURE_ONLY_FOR_CURRENT_IMPLEMENTATION"
        reason="Provider plan policy is not proof of operative project wrapper."
    elif row["integration"].startswith("TOOLS_LIST:"):
        local="LOCAL_DISCOVERY_NO_FUNDS_ONLY"
        reason="Announced in an audited local profile; provider entitlement not checked."
    elif name in PROTECTED_SIM:
        availability=[D]*3;basis=OVERVIEW+" | "+VENUES
        sb="DOCUMENTED_VIRTUAL_ONLY_SCOPE"
        local="AUTHORIZED_SIM_SEPARATE_FROM_OFFLINE"
        reason="Base SIM route documented. Batch atomic is an Elite-specific option; no real calls, order or dry-run executed."
    elif plans:
        basis=OVERVIEW
        reason="Table verifies quota, not operation/venue entitlement."
    if name in {"REST-POST/api/sdk/markets/import","REST-GET/api/sdk/markets/importable",
                "REST-POST/api/sdk/markets/import/kalshi"}:
        reason += " Route and overview documentation may use distinct per-agent and per-key limits; no paid overflow."
    return [*availability,limits,basis,entitlement,sb,"OFF","NOT_RUN_FOR_THIS_PLAN_AUDIT",local,reason]


def read_matrix(path):
    with path.open(newline="", encoding="utf-8") as file:
        reader=csv.DictReader(file)
        rows=list(reader)
        header=reader.fieldnames
    identities={(r["kind"],r["id"]) for r in rows}
    keys=Counter(r["kind"] for r in rows)
    if len(identities)!=505 or len(rows)!=505 or keys!={"INVENTORY":367,"CANONICAL_MCP":137,"OPERATIONAL_SUPPLEMENT":1}:
        raise ValueError("unexpected historical key universe")
    return header,rows


def run(matrix,out):
    _,rows=read_matrix(matrix)
    out.mkdir(mode=0o700,parents=True,exist_ok=True)
    with (out/"PLAN_OVERLAY_505.csv").open("x",newline="",encoding="utf-8") as f:
        writer=csv.writer(f,lineterminator="\n")
        writer.writerow(["kind","id","free_current","pro_current","elite_current","limits_documented",
                         "current_source","auth","sim_scope","live_effective","hard_real","zero_funds_path","limitation"])
        for row in rows:
            writer.writerow([row["kind"],row["id"],*classify(row)])
    with (out/"PLAN_FEATURES.csv").open("x",newline="",encoding="utf-8") as f:
        writer=csv.writer(f,lineterminator="\n")
        writer.writerow(["feature","free","pro","elite","limits","sources"])
        writer.writerows(FEATURE_MATRIX)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--matrix",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    run(a.matrix,a.out)
