"""Generate the current 505-key operational overlay. No upstream calls."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import re
import subprocess
import sys

import anyio
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from audit import reconciliation_rest as routes
from audit.operational_matrix_seed import load
from simmer_master.adapters.sdk_read import _members, _route_plan, load_pinned_sdk_source
from simmer_master.policy import PolicyViolation, require_effect_free_read, require_read

ROOT = Path(__file__).resolve().parents[1]
# The earlier reviewers are separate modules (invoked by path in their original CI).
sys.path.insert(0, str(ROOT / "audit"))
import reconciliation_discovery as discovery  # noqa: E402
from reconciliation_mcp_handlers import GROUPS, read  # noqa: E402

HIST = ROOT / "evidence/reconciliation-0010"
RUNTIME_INPUTS = ("src", "tests", "docs_acquired", "FULL_COVERAGE_MATRIX.csv", "contracts/mcp",
                  "API_INVENTORY.json", "pyproject.toml")
SUPPLEMENT = "sm_sim_fleet_accounting"
SDK_PROBES = (
    ("/api/sdk/user/settings", {}),
    ("/api/sdk/webhooks", {}),
    ("/api/sdk/markets/r22-fixture-id", {}),
    ("/api/sdk/portfolio", {"venue":"sim"}),
    ("/api/sdk/alerts", {"include_triggered":"false"}),
    ("/api/sdk/alerts/triggered", {"hours":"1"}),
    ("/api/sdk/markets/check", {"ticker":"r22-fixture"}),
    ("/api/sdk/fast-markets", {"limit":"1"}),
    ("/api/sdk/markets/importable", {"min_volume":"1", "limit":"1"}),
)
COLS = ("kind", "id", "official_reference", "planned_tool_only", "archive_plan_minimum",
        "archive_free", "archive_pro", "archive_elite", "archive_rate_limits", "archive_sim",
        "archive_live", "wallet_evidence", "implementation", "source", "integration",
        "software_evidence", "authentic_evidence", "open_item", "next_evidence")


def index(rows, name):
    keyed = {r[name]:r for r in rows}
    if "" in keyed or len(keyed) != len(rows):
        raise ValueError(f"Duplicate or empty key: {name}")
    return keyed


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


async def http_private():
    """Probe the health-only local rehearsal, not HTTPS ingress or hosted OAuth."""
    sys.path.insert(0, str(ROOT / "tests/hard"))
    from test_pr16_http import HEADERS, running
    from test_r20_private_profile import ISSUER, RESOURCE
    from simmer_master.mcp.http import application
    from simmer_master.mcp.oauth import OAuthGrant
    from time import time

    async def introspect(_):
        return {"iss":ISSUER, "aud":RESOURCE, "sub":"fixture", "exp":int(time())+60,
                "active":True, "scope":"simmer:read"}

    def factory(port):
        return application(port=port, grant=OAuthGrant(ISSUER, RESOURCE, "fixture", introspect),
                           canonical_https_resource=RESOURCE)

    with anyio.fail_after(15):
        async with running(factory) as addr, httpx.AsyncClient(headers=HEADERS, trust_env=False) as client:
            async with streamable_http_client(addr + "/mcp", http_client=client) as (read_, write, _):
                return await call_discovery(read_, write)


async def call_discovery(read_, write):
    async with ClientSession(read_, write) as session:
        found = await discovery.collect(session, expected={"sm_get_health"})
        if set(found) != {"sm_get_health"}:
            raise ValueError("Private profile is not exactly health-only")
        return found


def observed_profiles(audited_sha):
    discovery.BASE = audited_sha  # Original archival run() has its own historical diff guard and is not used.
    found = {p:anyio.run(discovery.loopback) if p == "http_loopback" else anyio.run(discovery.stdio, p)
             for p in discovery.PROFILES}
    found["http_private_health_fixture"] = anyio.run(http_private)
    return found


def route_observation(method, route, disposition):
    """Call policy only; never construct a transport or send a request."""
    example = re.sub(r"{\w+}", "r22-fixture-id", route)
    if route == "/api/leaderboard/{venue}":
        example = "/api/leaderboard/polymarket"
    if method == "GET":
        try:
            require_effect_free_read(example)
        except PolicyViolation:
            return "EFFECTFUL_GET_DENIED"
        try:
            require_read(method, example, {}, catalog=True, portfolio=True, risk=True, events=True, skills=True)
        except PolicyViolation:
            return "POLICY_DENIED_OR_NOT_WIRED"
        return "READ_POLICY_ALLOWS_HANDLER" if disposition.startswith("SCOPED_") else "POLICY_MATCH_IS_NOT_DISPATCH"
    if method == "POST" and route == "/api/sdk/trade":
        return "MOCK_TRANSPORT_ONLY_R07"
    return "NOT_A_READ_NO_DISPATCH_PROOF"


def build(sdist, found):
    inventory, contracts = load(ROOT)
    if version("mcp") != "1.29.0":
        raise ValueError("Use the pinned MCP client")
    allowed = index(read(HIST/"acceptance-planning/REST_TEST_REVIEW.tsv","\t"),"id")
    other = index(read(HIST/"mcp-handlers/OTHER_INVENTORY_REVIEW.tsv","\t"),"id")
    sdk_families = index([r for p in sorted((HIST/"sdk-semantics").glob("SDK_FAMILIES_*.tsv"))
                         for r in read(p,"\t")], "inventory_id")
    sdk_client = {bits[0]:bits[1:] for bits in (line.split("|",3) for line in
                  (HIST/"sdk-semantics/client-review.txt").read_text(encoding="utf-8").splitlines())}
    source = load_pinned_sdk_source(sdist)
    sdk_members = _members(source)
    if len(sdk_client) != 63 or not set(sdk_client) <= sdk_members.keys():
        raise ValueError("SDK client reconciliation differs from the exact pinned archive")
    sdk_native = {}
    for path, query in SDK_PROBES:
        name, _ = _route_plan(path, query)
        if name in sdk_native or name not in sdk_client:
            raise ValueError("Expected distinct pinned SDK method")
        sdk_native[name] = path

    contract_rows = {r["name"]:r for r in contracts}
    packages = {}
    for path in sorted((ROOT/routes.SRC).glob("pr*_tools.json")):
        for t in json.loads(path.read_bytes()):
            if t["name"] in packages:
                raise ValueError("Duplicate packaged tool")
            packages[t["name"]] = (str(path.relative_to(ROOT)), discovery.digest(t))
    negatives = index(read(HIST/"discovery/financial-denied-review.tsv","\t")+
                      read(HIST/"discovery/not-advertised-other.tsv","\t"),"tool")
    handlers = {}
    for path, cls, state, mapping in GROUPS:
        for name, sym in mapping.items():
            f = routes.SRC+path
            dotted = ".".join(filter(None,(cls,sym)))
            if name in handlers:
                raise ValueError("Duplicate reviewed tool handler")
            handlers[name] = (state, f"{f}:{routes.definition(f,dotted)}:{dotted}")
    names = {name for tools in found.values() for name in tools}
    if (names != packages.keys() or names != handlers.keys() or names & negatives.keys()
            or names | negatives.keys() != contract_rows.keys() | {SUPPLEMENT}):
        raise ValueError("Unreconciled package/discovery/handler/denial surface")
    for p, items in found.items():
        for name, schema in items.items():
            if packages.get(name, (None,None))[1] != schema:
                raise ValueError(f"Packaged schema differs from discovery: {p}/{name}")

    raw = (ROOT/routes.ARCHIVE).read_bytes()
    if sha256(raw).hexdigest() != json.loads((ROOT/"API_INVENTORY.json").read_bytes())["sha256"]:
        raise ValueError("Official archived OpenAPI digest drift")
    spec = {f"REST-{m.upper()}{p}":(m.upper(),p) for p, group in json.loads(raw)["paths"].items()
            for m in group if m in {"get","post","delete","put","patch","head","options","trace"}}
    sdk_ids = {"SDK-simmer_sdk/client.py:SimmerClient."+name for name in sdk_client}
    groups = [set(spec), sdk_ids, set(sdk_families), set(other)]
    if ([len(g) for g in groups] != [88,63,160,56] or set(spec) != allowed.keys()
            or set().union(*groups) != {r["id"] for r in inventory}):
        raise ValueError("Inventory source group drift")

    rows = []
    for r in inventory:
        key = r["id"]
        common = ("INVENTORY", key, r["fonte"], r["tool_canonico_proposto"], r["piano_minimo"],
                  r["limite_Free"], r["limite_Pro"], r["limite_Elite"], r["rate_limits"],
                  r["SIM"],r["LIVE"],"ARCHIVE_ONLY_FOR_PLANS_WALLETS_NOT_ATTESTED")
        if key in spec:
            pair = spec[key]
            f, s, state = routes.EXACT.get(pair,("","","NO_REVIEWED_EXACT_HANDLER"))
            transport = route_observation(*pair, state)
            path_sym = f"{routes.SRC}{f}:{routes.definition(routes.SRC+f,s)}:{s}" if f else ""
            trace = allowed[key]
            if transport == "EFFECTFUL_GET_DENIED":
                state = "BLOCKED_PROVIDER_CONTRACT"
                path_sym = "src/simmer_master/policy.py:require_effect_free_read; "+path_sym
            result = (state, path_sym, transport,
                      "HISTORICAL_ONLY:"+trace["assertion_disposition"]+":"+trace["exact_test_or_none"],
                      "F01",trace["positive_acceptance_needed"]+" "+trace["negative_acceptance_needed"])
        elif key in sdk_ids:
            name = key.rsplit(".",1)[1]
            state, path_sym, limit = sdk_client[name]
            exact = f"{source.digest}:SimmerClient.{name}:{sdk_members[name].lineno}"
            if name in sdk_native:
                result = ("PARTIAL_SCOPED_SDK_ROUTE",exact+";src/simmer_master/adapters/sdk_read.py:_route_plan",
                          "MATCHED_OFFLINE_SDK_QUERY_SHAPE:"+sdk_native[name],
                          "tests/r02_sdk_routes_test.py","F01","Compare exact projected output to authorized provider READ.")
            elif name == "get_briefing":
                result = ("BLOCKED_PROVIDER_CONTRACT",exact+";src/simmer_master/policy.py:require_effect_free_read",
                          "EFFECTFUL_GET_DENIED","tests/fast/test_r01_effect_boundary.py","F01",limit)
            else:
                result = ("HISTORICAL_REVIEW:"+state,exact+";"+path_sym,"NO_CURRENT_SDK_PARITY_CLAIM",
                          "REVIEW_ONLY","F01",limit)
        elif key in sdk_families:
            x = sdk_families[key]
            result = ("HISTORICAL_REVIEW:"+x["desk_classification"],x["sdist_member"]+":"+x["start_line"],
                      "HELPER_OR_CAPABILITY_NOT_A_TOOL_CLAIM","HISTORICAL_ONLY:"+x["existing_test_scope_NOT_CERTIFICATION"],
                      "F01",x["closure"])
        elif key == "WS-PROVIDER":
            result = ("BLOCKED_PROVIDER_CONTRACT","docs_acquired/Risk_Management.md;src/simmer_master/events/alerts.py",
                      "NATIVE_CLIENT_CONTRACT_NOT_IN_VERIFIED_ARCHIVE","DENIAL_ONLY:tests/pr11_events_test.py",
                      "R30+","Official URL, authentication, plans, event schemas, reconnect and gap proof required.")
        elif key in {"WS-INTERNAL","EVENT-WEBHOOK"}:
            result = ("IMPLEMENTED_LOCAL","src/simmer_master/events/feed.py:EventFeed;src/simmer_master/events/webhooks.py",
                      "LOCAL_REPLAY_AND_SIMULATED_EVENTS_NOT_NATIVE_WEBSOCKET_OR_REGISTERED_WEBHOOK",
                      "tests/pr11_events_test.py","R30+","Separate native webhook delivery from local cursor/replay; no registration.")
        else:
            x = other[key]
            result = ("HISTORICAL_REVIEW:"+x["implementation_disposition"],x["related_path_symbol"],
                      "HISTORICAL_ONLY:"+x["reachable_surface"],"HISTORICAL_ONLY:"+x["evidence_or_test"],
                      "F01/F09",x["gap"]+" "+x["next_criterion"])
        rows.append((*common,*result[:4],"NOT_RUN",*result[4:]))

    for name in sorted(contract_rows.keys() | {SUPPLEMENT}):
        c = contract_rows.get(name,{})
        common = ("CANONICAL_MCP" if c else "OPERATIONAL_SUPPLEMENT",name,
                  "contracts/mcp:"+name if c else "contracts/mcp (operational supplement):"+name,
                  name,"","","","","",str(c.get("modes","")),
                  "OFF","NO_RUNTIME_ENTITLEMENT_ATTESTATION")
        if name in names:
            state, f = handlers[name]
            if name in {"sm_briefing","sm_get_context_market_id"}:
                state = "BLOCKED_PROVIDER_CONTRACT"
            integration = "|".join(p for p, items in found.items() if name in items)
            tail = (state,f,"TOOLS_LIST:"+integration,"LOCAL_DISCOVERY_ONLY","NOT_RUN","F09",
                    "Invocation and provider or local semantic proof are separate from discovery.")
        else:
            x = negatives[name]
            tail = (x.get("runtime_disposition") or x["disposition"],
                    x.get("implementation_path") or x.get("related_source",""),"NOT_ANNOUNCED_IN_TESTED_PROFILES",
                    "HISTORICAL_ONLY:"+x.get("example_hard_test",""),"NOT_RUN","F09",
                    x.get("provider_gap") or x.get("next_evidence",""))
        rows.append((*common,*tail))

    if len(rows) != 505 or len({r[:2] for r in rows}) != 505:
        raise ValueError("Expected every inventory, contract and supplement key exactly once")
    summary = {"keys":dict(Counter(r[0] for r in rows)), "sdk_pinned_sha256":source.digest,
               "openapi_sha256":sha256(raw).hexdigest(), "sdk_optional_exact_query_shapes":len(sdk_native),
               "rest_policy":dict(Counter(r[14] for r in rows if r[1] in spec)),
               "profiles":{p:len(x) for p,x in found.items()}, "announced_canonical":len(names & contract_rows.keys()),
               "announced_supplements":sorted(names-contract_rows.keys()), "not_announced":len(negatives),
               "authentic_pass":0,"authentic_campaign_total":24,"hrm05":"OPEN_NOT_RUN","live":"OFF"}
    return sorted(rows),summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    args = parser.parse_args()
    head = git("rev-parse","HEAD")
    if git("status","--porcelain","--",*RUNTIME_INPUTS):
        raise ValueError("Runtime and reference source must be clean at the audited SHA")
    rows, summary = build(args.sdk,observed_profiles(head))
    if head != git("rev-parse","HEAD") or git("status","--porcelain","--",*RUNTIME_INPUTS):
        raise ValueError("Audit inputs changed during collection")
    args.out.mkdir(parents=True,exist_ok=True)
    with (args.out/"MASTER_OPERATIONAL_R22.csv").open("w",encoding="utf-8",newline="") as file:
        w = csv.writer(file,lineterminator="\n")
        w.writerow(("audited_sha",*COLS))
        w.writerows((head,*r) for r in rows)
    summary.update(audited_sha=head,scope="pinned sources, policy checks and offline discovery; no provider dispatch")
    (args.out/"summary.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n",encoding="utf-8")


if __name__ == "__main__":
    main()
