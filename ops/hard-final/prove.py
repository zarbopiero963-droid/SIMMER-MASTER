"""U40 offline evidence under a disposable Linux network namespace, never HARD REAL."""
import argparse
import asyncio
from datetime import datetime, timezone
from errno import ENETUNREACH
import importlib.abc
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import McpError

from simmer_master.execution.paper import PaperLedger, Snapshot
from simmer_master.multiprovider.polymarket_public import PolymarketPublicRead, ROUTES
from simmer_master.strategy_config import ConfigStore
from simmer_master.strategy_runtime import PaperRuntime

HERE = Path(__file__).resolve()
POLICY = dict(mode="PAPER", opening_cash="25", fee_rate="0", freshness_ms=5000)
TOK = "31"
CONDITION = "0x" + "12" * 32
CRASH_EXIT = 74


def require(condition, failure):
    if not condition:
        raise RuntimeError(failure)


def isolation(outer):
    require(sys.platform == "linux", "LINUX_REQUIRED")
    current = os.readlink("/proc/self/ns/net")
    require(re.fullmatch(r"net:\[[0-9]+\]", outer) is not None and current != outer,
            "ISOLATED_NETWORK_NAMESPACE_REQUIRED")
    interfaces = Path("/proc/self/net/dev").read_text().splitlines()[2:]
    require([line.partition(":")[0].strip() for line in interfaces] == ["lo"],
            "UNEXPECTED_NON_LOOPBACK_INTERFACE")
    routes = Path("/proc/self/net/route").read_text().splitlines()
    require(not routes or (len(routes) == 1 and routes[0].split()[0] == "Iface"),
            "UNEXPECTED_IP_ROUTE")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(1)
        require(probe.connect_ex(("192.0.2.1", 443)) == ENETUNREACH, "EGRESS_NOT_DENIED")
    require("PYTHONPATH" not in os.environ and not any(
        k.startswith(("SIMMER_", "SX_", "KALSHI_", "POLYMARKET_", "OPENCLAW_"))
        or k in {"WALLET_PRIVATE_KEY", "SOLANA_PRIVATE_KEY", "OWS_WALLET"} for k in os.environ),
        "AMBIENT_PROVIDER_CONFIG")
    require(importlib.util.find_spec("simmer_sdk") is None, "AMBIENT_SIMMER_SDK")
    import simmer_master
    require("site-packages" in Path(simmer_master.__file__).parts, "INSTALLED_PACKAGE_REQUIRED")


def market_fixture():
    def get(method, url, pairs):
        require(method == "GET", "FIXTURE_WRITE_FORBIDDEN")
        if url == ROUTES["markets"]:
            require(dict(pairs).get("condition_ids") == CONDITION, "WRONG_CONDITION")
            payload = {"markets": [{"id": "1", "slug": "fixture", "question": "Synthetic?",
                                    "active": True, "closed": False, "version": "v1",
                                    "conditionId": CONDITION, "outcomes": '["Yes","No"]',
                                    "clobTokenIds": '["31","32"]'}]}
        elif url == ROUTES["book"]:
            require(dict(pairs) == {"token_id": TOK}, "WRONG_ASSET")
            payload = {"market": CONDITION, "asset_id": TOK, "timestamp": "1000",
                       "bids": [{"price": "0.4", "size": "30"}],
                       "asks": [{"price": "0.5", "size": "30"}]}
        else:
            raise RuntimeError("UNEXPECTED_FIXTURE_ROUTE")
        return 200, json.dumps(payload).encode()

    reader = PolymarketPublicRead(get, lambda: datetime(2026, 12, 21, tzinfo=timezone.utc))
    market = reader.read("markets", condition=CONDITION, version="v1").data["markets"][0]["market"]
    book = reader.read("book", market=market, asset_id=TOK)
    require(book.source == "POLYMARKET_PUBLIC_REST_INJECTED", "FIXTURE_PROVENANCE_LOST")
    return book


def fixture_snapshot(book, stamp):
    """Supply synthetic corroboration; this never admits an authentic PAPER snapshot."""
    def levels(side):
        return tuple((str(x["price"]), str(x["size"])) for x in book.data[side])
    bids, asks = levels("bids"), levels("asks")
    digest = f"synthetic-{stamp}"
    return Snapshot(TOK, stamp, digest, digest, stamp, bids, asks, bids, asks, "OPEN")


def runtime(root, account):
    return PaperRuntime(PaperLedger(root, account, **POLICY),
                        ConfigStore(root / f"{account}.sqlite", provider="local",
                                    environment="paper", account=account, capabilities={"entry", "exit"}))


def prepare(rt, strategy, at=1):
    spec = dict(sport="fixture", competition="fixture", market="fixture",
                entry=[{"field":"price_bps","op":"gte","value":0}],
                exit=[{"field":"price_bps","op":"gte","value":0}],
                actions=[{"kind":"entry","fraction_bps":10000},{"kind":"exit","fraction_bps":10000}],
                budget_units=25, stake_units=25, max_positions=3, interval_seconds=1)
    rt._config.create(strategy, "manual", spec, at=at)
    rt._config.change(strategy,"start", expected_version=1, expected_state="draft", expected_revision=1, at=at+1)
    for kind in ("BATCH", "MANUAL_EXIT"):
        rt.grant(kind + strategy, strategy, kind, expires=100000, kind=kind, version=1, interval_ms=1000)
    rt.enable(True)


def tick(rt, strategy, run, stamp, book, *, side="BUY", size="2", kind="BATCH"):
    return rt.tick(grant=kind+strategy, strategy=strategy, principal=kind, run=run, version=1,
                   now_ms=stamp, interval_ms=1000, kind=kind,
                   legs=[(TOK, side, size, "1" if side=="BUY" else "0.01",
                          fixture_snapshot(book, stamp), None, None)])


def profile_child(lane, root):
    if lane == "absent":
        class NoSimmer(importlib.abc.MetaPathFinder):
            def find_spec(self, name, path=None, target=None):
                if name.startswith(("simmer_sdk", "simmer_master.mcp_stdio",
                                    "simmer_master.multiprovider.simmer_plugin", "simmer_master.rest_reads")):
                    raise RuntimeError("DISABLED_PLUGIN_IMPORT")
        sys.meta_path.insert(0, NoSimmer())
        from simmer_master.multiprovider.stdio import main
        main(["--without-simmer"])
    elif lane == "degraded":
        from simmer_master.multiprovider.stdio import main
        from simmer_master.rest_reads import HttpResponse
        def unavailable(method, url, *_args, **_kwargs):
            require((method,url) == ("GET", "https://api.simmer.markets/api/sdk/health"),
                    "UNEXPECTED_SIMMER_DISPATCH")
            with (root/"dispatched").open("x") as f:
                f.write("FIXTURE_GET_HEALTH\n")
            return HttpResponse(503, {}, b"")
        with patch("simmer_master.rest_reads._provider_https", unavailable):
            main(["--evidence-dir", str(root / "evidence"), "--build-sha", "1"*40])
    elif lane == "paper":
        from simmer_master.paper_mcp_stdio import main
        main(["--operating-mode","PAPER","--paper-root",str(root),"--paper-account","alpha",
              "--opening-cash","25","--modeled-fee-rate","0","--freshness-ms","5000"])


async def discover(lane, root, outer, *, expected_positions=None):
    spec = StdioServerParameters(command=sys.executable,
                                 args=["-I", str(HERE), "profile", outer, lane, str(root)], cwd=root,
                                 env={"HOME":str(root)})
    async with asyncio.timeout(20):
        async with stdio_client(spec) as (read,write):
            async with ClientSession(read,write) as session:
                intro = await session.initialize()
                names = {t.name for t in (await session.list_tools()).tools}
                if lane == "absent":
                    require(intro.serverInfo.name == "simmer-master-core" and not names, "UNEXPECTED_PROVIDER_DISCOVERY")
                    try:
                        denied = (await session.call_tool("sm_get_health", {})).isError
                    except McpError as exc:
                        denied = exc.error.code == -32601
                    require(denied and not (root/"dispatched").exists(), "ABSENT_PROVIDER_FALLBACK")
                elif lane == "degraded":
                    require("sm_get_health" in names, "DEGRADED_PROFILE_NOT_ACTIVE")
                    failed = await session.call_tool("sm_get_health", {})
                    require(failed.isError and failed.structuredContent["error"]["code"]=="UPSTREAM_UNAVAILABLE"
                            and "data" not in failed.structuredContent, "DEGRADED_PROVIDER_FALLBACK")
                    require("sm_sim_order" not in names, "UNEXPECTED_MUTATOR_DISCOVERY")
                    denied = await session.call_tool("sm_sim_order", {})
                    require(denied.isError and (root/"dispatched").read_text()=="FIXTURE_GET_HEALTH\n",
                            "UNEXPOSED_TOOL_OR_RETRY_REACHED_PROVIDER")
                else:
                    require(intro.serverInfo.name=="simmer-master-paper-inspection" and
                            names=={"paper_state","paper_audit","paper_receipt"}, "PAPER_TOOL_SURFACE_DRIFT")
                    for name,args in (("paper_state",{"mode":"LIVE"}),("paper_state",{"mode":"SIM"}),
                                      ("paper_execute",{"mode":"PAPER"}),("sm_sim_order",{"mode":"SIM"})):
                        require((await session.call_tool(name,args)).isError, "PAPER_MUTATION_OR_MODE_LEAK")
                    result = await session.call_tool("paper_state", {"mode":"PAPER"})
                    data = result.structuredContent
                    require(not result.isError and data["source"]=="LOCAL_PAPER_NOT_PROVIDER"
                            and data["data"]["positions"]==expected_positions, "PAPER_MCP_STATE_MISMATCH")
                    audit = await session.call_tool("paper_audit", {"mode":"PAPER"})
                    require(not audit.isError and audit.structuredContent["data"]["cash"]==data["data"]["cash"],
                            "PAPER_MCP_RECONCILIATION_FAILED")


def crash_process(root, rt, outer):
    prior = rt._ledger.state()
    worker = subprocess.run([sys.executable,"-I",str(HERE),"crash",outer,"crash",str(root)],
                            cwd=root, stdin=subprocess.DEVNULL, capture_output=True, timeout=15, check=False)
    require(worker.returncode == CRASH_EXIT, "POST_MATCH_CRASH_NOT_REACHED")
    after = runtime(root, "alpha")
    require(after._ledger.state()==prior and after.result("one","interrupted") is None,
            "PAPER_CRASH_PARTIALLY_COMMITTED")
    require(after.result("one","partial") == rt.result("one","partial"), "PAPER_COMMITTED_RUN_LOST")
    return after


def exercise(root, outer):
    asyncio.run(discover("absent", root, outer))
    first, second = runtime(root, "alpha"), runtime(root, "beta")
    prepare(first,"one")
    prepare(first,"sameaccount", at=3)
    prepare(second,"two")
    manual = PaperLedger(root,"manual",**POLICY)
    book = market_fixture()
    manual.execute(key="local-fixture-manual",token=TOK,side="BUY",quantity="1",limit_price="1",
                   snapshot=fixture_snapshot(book,1000),now_ms=1000)
    require(tick(first,"one","openone",1000,book)["legs"][0]["status"]=="FILLED", "FIRST_NOT_FILLED")
    require(tick(second,"two","opentwo",1000,book)["legs"][0]["status"]=="FILLED", "SECOND_NOT_FILLED")
    require(tick(first,"sameaccount","sameaccount",1000,book)["legs"][0]["status"]=="DENIED",
            "UNSUPPORTED_SAME_ACCOUNT_OWNERSHIP_ADMITTED")
    second_state, manual_state = second._ledger.state(), manual.state()
    partial = tick(first,"one","partial",2000,book,side="SELL",size="1",kind="MANUAL_EXIT")
    require(partial["legs"][0]["status"]=="FILLED", "PARTIAL_EXIT_NOT_FILLED")
    require(first._ledger.state()["positions"][TOK]["quantity"]=="1", "PARTIAL_EXIT_QUANTITY_WRONG")
    asyncio.run(discover("degraded",root,outer))
    # READ outage closes its own lane, leaves the separate PAPER ledger usable.
    first = crash_process(root,first,outer)
    require(runtime(root,"beta")._ledger.state()==second_state and
            PaperLedger.open_existing(root,"manual",**POLICY).state()==manual_state, "SCOPED_EXIT_INTERFERENCE")
    require(tick(first,"one","partial",3000,book,side="SELL",size="1",kind="MANUAL_EXIT")==partial
            and first._ledger.state()["receipt_count"]==2, "COMMITTED_INTENT_REPLAYED")
    asyncio.run(discover("paper",root,outer,expected_positions=first._ledger.state()["positions"]))
    return {"core_stdio":"EMPTY_NO_SIMMER", "degraded_stdio":"FIXTURE_503_NO_FALLBACK",
            "paper_stdio":"READ_ONLY", "same_asset_isolated_accounts":2,
            "shared_account_second_owner":"DENIED", "local_receipts":2,
            "local_partial_exit":"RECONCILED", "forced_crash":"NO_PARTIAL_COMMIT",
            "provider_writes":0, "external_provider_calls":0}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("run","profile","crash"))
    parser.add_argument("outer")
    parser.add_argument("parameter")
    parser.add_argument("root", nargs="?", type=Path)
    args = parser.parse_args()
    isolation(args.outer)
    if args.action == "profile":
        profile_child(args.parameter,args.root)
    elif args.action == "crash":
        rt = runtime(args.root,"alpha")
        match = rt._ledger._match
        def die(*a, **k):
            matched = match(*a, **k)
            if matched.get("status") == "FILLED":
                os._exit(CRASH_EXIT)
            raise RuntimeError("CRASH_FIXTURE_NOT_MATCHED")
        with patch.object(rt._ledger,"_match",side_effect=die):
            tick(rt,"one","interrupted",3000,market_fixture())
        raise RuntimeError("CRASH_FIXTURE_DID_NOT_TERMINATE")
    else:
        require(re.fullmatch("[0-9a-f]{40}",args.parameter), "EXACT_CANDIDATE_SHA_REQUIRED")
        with tempfile.TemporaryDirectory(prefix="u40-offline-") as directory:
            result = exercise(Path(directory),args.outer)
        print(json.dumps({"candidate_sha":args.parameter,"mode":"OFFLINE_FIXTURE",**result},sort_keys=True))


if __name__ == "__main__":
    main()
