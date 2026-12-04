"""Reconcile packaged tools, selected profiles, source handlers and test evidence."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import subprocess

from operational_matrix_seed import load
from reconciliation_rest import BASE, ROOT, SRC, definition

# Classifications describe the exact checked-in launcher: a Python adapter
# existing elsewhere does not create an authentic or reachable CLI lane.
GROUPS = (
    ("rest_reads.py","SimmerRestReads","SCOPED_PROVIDER_READ",{
        "sm_get_health":"health","sm_get_version_check":"version_check","sm_agent_status":"agent_identity","sm_briefing":"briefing"}),
    ("catalog.py","CatalogReads","SCOPED_PROVIDER_READ",{
        "sm_market_catalog":"markets","sm_get_markets_market_id":"detail","sm_get_markets_market_id_history":"history",
        "sm_get_markets_market_id_executable_price":"price","sm_get_markets_opportunities":"opportunities",
        "sm_get_markets_check":"check","sm_get_markets_importable":"importable","sm_get_fast_markets":"fast","sm_leaderboards":"leaderboards"}),
    ("catalog.py","CatalogReads","CONTRACT_DENIAL",{"sm_get_context_market_id":"context","sm_market_holders":"holders"}),
    ("mcp_stdio.py","","LOCAL_PERSISTED",{"sm_operation_status":"local_status"}),
    ("execution/sim_preview.py","","LOCAL_FIXTURE",{"sm_sim_order":"preview_fixture_order"}),
    ("portfolio.py","PortfolioReads","SCOPED_PROVIDER_READ",{"sm_positions":"positions","sm_portfolio":"portfolio","sm_get_trades":"trades"}),
    ("portfolio.py","PortfolioReads","DERIVED_FROM_SCOPED_PROVIDER_READ",{"sm_positions_expiring":"expiring"}),
    ("portfolio.py","PortfolioReads","AUTHORIZATION_DENIAL",
        {k:"jwt_only" for k in (
            "sm_get_user_sim_positions","sm_get_user_sim_trades","sm_get_user_sim_resolved",
            "sm_get_agents_agent_id_sim_positions","sm_get_agents_agent_id_sim_trades","sm_get_agents_agent_id_sim_resolved")}),
    ("portfolio.py","PortfolioReads","CONTRACT_DENIAL",{"sm_get_outcomes":"mixed_outcomes"}),
    ("settlement_sim.py","SimClose","CLI_DENIAL_DORMANT_PYTHON_ADAPTER",{"sm_sim_close_position":"call"}),
    ("execution/dutching.py","ScorePreview","LOCAL_FIXTURE",{"sm_correct_score_catalog":"catalog","sm_sim_dutch_order":"preview"}),
    ("execution/orders.py","FixtureOrders","LOCAL_FIXTURE",{"sm_get_orders_open":"open","sm_delete_orders_order_id":"cancel_preview"}),
    ("execution/orders.py","FixtureOrders","POLICY_DENIAL",
        {"sm_delete_orders":"review_only","sm_delete_markets_market_id_orders":"review_only"}),
    ("execution/batches.py","","LOCAL_FIXTURE",{"sm_sim_batch":"batch_preview"}),
    ("risk/reads.py","RiskReads","SCOPED_PROVIDER_READ",{"sm_get_user_settings":"user_settings"}),
    ("risk/reads.py","RiskReads","CONTRACT_DENIAL",
        {k:"blocked" for k in ("sm_get_settings","sm_get_positions_monitors","sm_get_risk_alerts")}),
    ("risk/reads.py","RiskReads","POLICY_DENIAL",
        {k:"review" for k in ("sm_patch_user_settings","sm_post_settings","sm_post_positions_market_id_monitor",
                              "sm_delete_positions_market_id_monitor","sm_delete_risk_alerts_market_id_side")}),
    ("events/alerts.py","AlertReads","SCOPED_PROVIDER_READ",
        {"sm_alert_list":"alerts","sm_get_alerts_triggered":"triggered","sm_webhook_list":"webhooks"}),
    ("events/alerts.py","AlertReads","LOCAL_PERSISTED",{"sm_events_replay":"replay"}),
    ("events/alerts.py","AlertReads","LOCAL_FIXTURE",{"sm_webhook_lifecycle":"lifecycle"}),
    ("events/alerts.py","AlertReads","CONTRACT_DENIAL",{"sm_native_ws_feed":"no_ws"}),
    ("events/alerts.py","AlertReads","POLICY_DENIAL",
        {k:"review" for k in ("sm_alert_create","sm_delete_alerts_alert_id","sm_webhook_register",
                              "sm_delete_webhooks_webhook_id","sm_post_webhooks_test")}),
    ("agents.py","AgentViews","AUTHORIZATION_DENIAL",
        {"sm_get_agents":"agents","sm_get_agents_agent_id_cooldowns":"cooldowns","sm_fleet_summary":"fleet"}),
    ("agents.py","AgentViews","POLICY_DENIAL",
        {k:"review" for k in ("sm_post_agents_register","sm_patch_agents_me_settings","sm_post_agents_agent_id_reactivate",
                              "sm_post_agents_agent_id_release","sm_patch_agents_agent_id_settings","sm_post_copytrading_execute")}),
    ("agents.py","AgentViews","LOCAL_FIXTURE",{"sm_sim_fleet_accounting":"accounting"}),
    ("replay/tools.py","ReplayTools","SCOPED_PROVIDER_READ",{"sm_skill_catalog":"skill_catalog"}),
    ("replay/tools.py","ReplayTools","LOCAL_PERSISTED",
        {"sm_replay_tape":"tape","sm_replay_tape_coverage":"coverage","sm_replay_candles":"candles"}),
    ("replay/tools.py","ReplayTools","LOCAL_REPLAY",{"sm_backtest_report":"report"}),
    ("replay/tools.py","ReplayTools","LOCAL_DIAGNOSTIC",{"sm_capabilities":"capabilities","sm_post_troubleshoot":"troubleshoot"}),
    ("replay/tools.py","ReplayTools","POLICY_DENIAL",
        {k:"review" for k in ("sm_experiment_init","sm_experiment_run","sm_experiment_log","sm_post_skills")}),
    ("replay/tools.py","ReplayTools","CONTRACT_DENIAL",
        {k:"blocked_contract" for k in ("sm_skill_details","sm_get_skills_featured","sm_get_skill_leaderboard")}),
    ("replay/tools.py","ReplayTools","AUTHORIZATION_DENIAL",
        {k:"blocked_auth" for k in ("sm_get_skills_mine","sm_get_skills_mine_metrics","sm_get_skills_mine_metrics_slug_trend",
                                    "sm_get_skills_mine_metrics_slug_insights","sm_get_skill_rewards")}),
    ("ops/replay_worker.py","ReplayWorker","LOCAL_PERSISTED",{"sm_automation_status":"projection"}),
)


def read(path, sep=","):
    with path.open(newline="",encoding="utf-8") as file:
        return list(csv.DictReader(file,delimiter=sep))


def digest_rows(out):
    evidence=ROOT/"evidence/reconciliation-0010/discovery"
    denied=read(evidence/"financial-denied-review.tsv","\t")
    other=read(evidence/"not-advertised-other.tsv","\t")
    expected={r["name"] for r in load(ROOT)[1]}
    apps={tool["name"]:str(path.relative_to(ROOT)) for path in sorted((ROOT/SRC).glob("pr*_tools.json"))
          for tool in json.loads(path.read_bytes())}
    actual={}
    for file,cls,state,tools in GROUPS:
        for name,fn in tools.items():
            if name in actual:
                raise ValueError(f"Duplicated handler: {name}")
            symbol=".".join(x for x in (cls,fn) if x)
            actual[name]=(SRC+file,symbol,definition(SRC+file,symbol),state)
    discovery=read(out/"KEY_DISCOVERY_XREF.csv")
    crosswalk={r["key"]:r for r in discovery if r["kind"] in {"CANONICAL_MCP","OPERATIONAL_SUPPLEMENT"}}
    absent={r["tool"]:r for r in denied+other}
    if set(apps)!=set(actual) or set(actual)&set(absent) or len(absent)!=52 or set(absent)|set(actual)!=set(crosswalk):
        raise ValueError("MCP surface partition drift")
    if len(crosswalk)!=138 or set(crosswalk)-expected!={"sm_sim_fleet_accounting"}:
        raise ValueError("Frozen canonical MCP denominator drift")
    observed={n for n,r in crosswalk.items() if r["name_in_profiles"]}
    if observed!=actual.keys():
        raise ValueError("Source dispatch vs observed discovery disagrees")
    counts=Counter()
    with (out/"MCP_HANDLER_AUDIT.csv").open("w",newline="",encoding="utf-8") as f:
        writer=csv.writer(f,lineterminator="\n")
        writer.writerow(("audited_sha","kind","tool","pack","observed_profiles","runtime_disposition",
                         "related_source","source_symbol","line","assigned_software_test_count",
                         "coverage_semantics","authentic_evidence"))
        for name,r in sorted(crosswalk.items()):
            if name in actual:
                path,sym,line,state=actual[name]
            else:
                x=absent[name]
                path=x.get("implementation_path") or x.get("related_source","")
                sym=x.get("implementation_symbol","")
                line=""
                state="NOT_ADVERTISED:"+x.get("runtime_disposition",x.get("disposition",""))
            counts[state]+=1
            writer.writerow((BASE,r["kind"],name,apps.get(name,""),r["name_in_profiles"],state,path,sym,line,
                             r["assigned_software_test_count"],r["coverage_semantics"],"NOT_RUN"))
    return {"audited_sha":BASE,"rows":len(crosswalk),"announced":len(actual),
            "dispositions":dict(counts),"authenticated_calls":0,"authentic_certification":"NOT_RUN"}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    subprocess.run(["git","diff","--exit-code",BASE,"HEAD","--","src","tests","contracts/mcp",
                    "FULL_COVERAGE_MATRIX.csv"],cwd=ROOT,check=True)
    summary=digest_rows(args.out)
    (args.out/"mcp_handler_summary.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
