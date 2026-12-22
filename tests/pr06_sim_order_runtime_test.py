from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest

import anyio
import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import sys

from simmer_master.execution.sim_order import AmbiguousOrder, Order, SimOrderLimits, SimOrders, SimPost
from simmer_master.rest_reads import ProviderError
from simmer_master.storage.journal import Journal

BASE = {"market_id":"fixture-match","action":"buy","side":"yes","venue":"sim",
        "dry_run":False,"idempotency_key":"fixture-order-req-0001","amount":"1.0500"}
AUTH = {"agent_id":"fixture-agent","real_trading_enabled":False}
RECEIPT = {"success":True,"venue":"sim","action":"buy","side":"yes","market_id":"fixture-match",
           "trade_id":"sample-fill-1","shares_bought":2.5,"cost":1.05,"new_price":.42,
           "dry_run":False,"fill_status":"filled"}


class SimOrderTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.journal = Journal(self.root,"test-scope",create=True)
        self.calls = []

    def make(self, args=BASE, *, reply=RECEIPT, account=AUTH, attest=None, status=200, limits=None):
        def send(req):
            self.calls.append(req)
            if isinstance(reply, Exception):
                raise reply
            return httpx.Response(status, json=reply, headers={"Location": "https://example.invalid/"})
        return SimOrders(journal=self.journal,pin="fixture-agent",api_key="fixture-pr06",
                         identity=lambda: account,permit=Order.parse(args),
                         post=SimPost(transport=httpx.MockTransport(send)), attest=attest, limits=limits)

    def test_operator_limits_are_separate_units_and_deny_before_dispatch(self):
        limits = SimOrderLimits.from_mapping({"max_buy_sim": "650", "max_sell_shares": "750"})
        buy = {**BASE, "amount": "750.01"}
        sell = {k: v for k, v in BASE.items() if k != "amount"}
        sell.update(action="sell", shares="750.01", idempotency_key="fixture-limit-sell")
        for request in (buy, sell):
            service = self.make(request, limits=limits, account=None)
            service.identity = lambda: self.fail("limit reached identity read")
            with self.assertRaises(ProviderError) as err:
                service.call(**request)
            self.assertEqual(err.exception.code, "POLICY_DENIED")
        self.assertEqual(self.calls, [])
        with self.journal.connect(write=False) as con:
            self.assertEqual(con.execute("select count(*) from operations").fetchone()[0], 0)

    def test_missing_venue_and_live_intent_do_not_reach_sim_adapter(self):
        for request in ({k: v for k, v in BASE.items() if k != "venue"},
                        {**BASE, "venue": "live"}):
            with self.assertRaises(ProviderError):
                self.make().call(**request)
        self.assertEqual(self.calls, [])

    def test_limit_configuration_rejects_route_overrides_and_invalid_numbers(self):
        for config in ({"venue": "live"}, {"max_buy_sim": "1e9"}, {"max_sell_shares": True}):
            with self.assertRaises(ValueError):
                SimOrderLimits.from_mapping(config)

    def test_exact_wire_and_read_only_receipt_reconciliation(self):
        observed = []
        def attest(order, trade_id):
            observed.append((order, trade_id))
            return "a"*64
        service = self.make(attest=attest)
        result = service.call(**BASE)
        self.assertEqual(len(self.calls),1)
        req, = self.calls
        self.assertEqual((req.method,str(req.url)),("POST","https://api.simmer.markets/api/sdk/trade"))
        self.assertEqual(req.headers["Authorization"],"Bearer fixture-pr06")
        decoded = json.loads(req.content,parse_float=Decimal)
        self.assertEqual(decoded,{"venue":"sim","action":"buy","side":"yes","market_id":"fixture-match",
                                  "dry_run":False,"idempotency_key":Order.parse(BASE).wire_key(),
                                  "amount":Decimal("1.05")})
        self.assertEqual(observed,[(Order.parse(BASE),"sample-fill-1")])
        self.assertEqual(result["reconciliation"],"confirmed")
        self.assertEqual(result["legs"][0]["filled_shares"],"2.5")
        self.assertIsNone(result["legs"][0]["fill_price"])
        self.assertNotIn("sample-fill-1",str(result))
        with self.assertRaises(AmbiguousOrder):
            service.call(**BASE)
        self.assertEqual(len(self.calls),1)

    def test_receipt_not_equal_to_conclusive_ledger_reconciliation(self):
        result = self.make().call(**BASE)
        leg = result["legs"][0]
        self.assertEqual(result["reconciliation"],"pending")
        self.assertEqual(leg["state"],"submitted")
        self.assertIsNone(leg["filled_shares"])
        self.assertEqual(self.journal.operation_status(leg["leg_ref"])["status"],"AMBIGUOUS")

    def test_sell_uses_share_units_and_explicit_side(self):
        sell = {**BASE,"action":"sell","side":"no","shares":"2.500001"}
        del sell["amount"]
        ack = {**RECEIPT,"action":"sell","side":"no","shares_sold":2.500001}
        del ack["shares_bought"]
        result = self.make(sell,reply=ack,attest=lambda *_:"b"*64).call(**sell)
        payload = json.loads(self.calls[0].content,parse_float=Decimal)
        self.assertNotIn("amount",payload)
        self.assertEqual(payload["shares"], Decimal("2.500001"))
        self.assertEqual(result["legs"][0]["filled_shares"],"2.500001")

    def test_fail_closed_scope_mode_size_and_fields(self):
        cases = [
            ({"venue":"polymarket"},"POLICY_DENIED"), ({"side":"yes/no"},"VALIDATION_ERROR"),
            ({"dry_run":0},"POLICY_DENIED"), ({"amount":"1e3"},"VALIDATION_ERROR"),
            ({"amount":"0." + "0" * 98 + "1"},"VALIDATION_ERROR"), ({"wallet_address":"opaque"},"VALIDATION_ERROR"),
            ({"order_type":"FAK"},"VALIDATION_ERROR"), ({"amount":"2"},"BLOCKED_AUTHORIZATION"),
        ]
        for delta, expected in cases:
            with self.subTest(delta=delta), self.assertRaises(ProviderError) as err:
                self.make().call(**{**BASE,**delta})
            self.assertEqual(err.exception.code,expected)
        for invalid in ({**AUTH,"real_trading_enabled":True},{"agent_id":"fixture-agent"},
                        {**AUTH,"agent_id":"other-agent"}):
            with self.assertRaises(ProviderError) as err:
                self.make(account=invalid).call(**BASE)
            self.assertEqual(err.exception.code,"SCOPE_DENIED")
        self.assertEqual(self.calls,[])

    def test_preview_not_written_and_dedup_domain_separate(self):
        preview = {**BASE,"dry_run":True}
        ack = {**RECEIPT,"dry_run":True,"trade_id":None}
        result = self.make(preview,reply=ack).call(**preview)
        self.assertTrue(json.loads(self.calls[0].content)["dry_run"])
        self.assertNotEqual(Order.parse(BASE).wire_key(),Order.parse(preview).wire_key())
        self.assertEqual(result["state"],"preview")
        self.assertEqual(result["reconciliation"],"not_applicable")
        with self.journal.connect(write=False) as con:
            self.assertEqual(con.execute("select count(*) from operations").fetchone()[0],0)

    def test_ambiguous_responses_never_replay_after_reopen(self):
        scenarios = [(httpx.ReadTimeout("fixture"),200), (RECEIPT,307), (RECEIPT,429),
                     ({**RECEIPT,"venue":None},200), ({**RECEIPT,"dry_run":True},200)]
        for idx,(response,status) in enumerate(scenarios):
            arg = {**BASE,"idempotency_key":f"fixture-order-req-{idx:04}"}
            with self.assertRaises(AmbiguousOrder) as err:
                self.make(arg,reply=response,status=status).call(**arg)
            j = Journal(self.root,"test-scope")
            self.assertEqual(j.operation_status(err.exception.operation_id)["status"],"AMBIGUOUS")
            with self.assertRaises(AmbiguousOrder):
                self.make(arg,reply=response,status=status).call(**arg)
            self.assertEqual(len(self.calls),idx+1)

    def test_concurrent_one_shot(self):
        sim = self.make()
        def execute(_):
            try:
                return sim.call(**BASE)
            except AmbiguousOrder:
                return None
        with ThreadPoolExecutor(max_workers=8) as pool:
            outcomes = list(pool.map(execute,range(16)))
        self.assertEqual(sum(r is not None for r in outcomes),1)
        self.assertEqual(len(self.calls),1)

    def test_residual_r07_blocks_unqualified_transport_before_identity_or_journal(self):
        for dry_run in (False, True):
            req = {**BASE, "dry_run": dry_run}
            for transport in (None, httpx.AsyncHTTPTransport()):
                with self.subTest(dry_run=dry_run, transport=transport):
                    post = SimPost(transport=transport)
                    adapter = SimOrders(journal=self.journal, pin="fixture-agent", api_key="fixture-pr06",
                                        identity=lambda: self.fail("unexpected identity access"),
                                        permit=Order.parse(req), post=post)
                    for fn in (lambda: adapter.call(**req),
                               lambda: post.send(Order.parse(req), "fixture-pr06")):
                        with self.assertRaises(ProviderError) as err:
                            fn()
                        self.assertEqual(err.exception.code, "BLOCKED_AUTHORIZATION")
        with self.journal.connect(write=False) as con:
            self.assertEqual(con.execute("select count(*) from operations").fetchone()[0], 0)

    def test_residual_r07_all_sim_actions_and_sides_keep_wire_units(self):
        for idx, (action, side, qty) in enumerate((
            ("buy", "yes", "0.000001"), ("buy", "no", "750.01"),
            ("sell", "yes", "750.01"), ("sell", "no", "0.000001"),
        )):
            with self.subTest(action=action, side=side):
                units = "amount" if action == "buy" else "shares"
                req = {k: v for k, v in BASE.items() if k != "amount"}
                req.update(action=action, side=side, idempotency_key=f"fixture-r07-matrix-{idx}")
                req[units] = qty
                ack = {k: v for k, v in RECEIPT.items() if k not in ("shares_bought", "cost")}
                ack.update(action=action, side=side)
                if action == "buy":
                    ack.update(shares_bought=1, cost=float(qty))
                else:
                    ack.update(shares_sold=float(qty))
                result = self.make(req, reply=ack, attest=lambda *_: "b"*64).call(**req)
                body = json.loads(self.calls[-1].content, parse_float=Decimal)
                self.assertEqual((body["action"], body["side"], body["venue"]), (action, side, "sim"))
                self.assertEqual(Decimal(body[units]), Decimal(qty))
                self.assertNotIn("shares" if action == "buy" else "amount", body)
                self.assertEqual(result["state"], "filled")

    def test_residual_r07_partial_buy_never_promoted_by_callback(self):
        req = {**BASE}
        ack = {**RECEIPT, "cost": 1.04}
        result = self.make(req, reply=ack, attest=lambda *_: "b"*64).call(**req)
        leg = result["legs"][0]
        self.assertEqual((result["state"], result["reconciliation"]), ("submitted", "pending"))
        self.assertIsNone(leg["filled_shares"])
        self.assertEqual(self.journal.operation_status(leg["leg_ref"])["status"], "AMBIGUOUS")

    def test_residual_r07_overfill_and_cross_side_receipts_are_ambiguous(self):
        for idx, mismatch in enumerate(({"shares_sold": 3}, {"shares_bought": 1, "shares_sold": 1})):
            req = {**BASE, "action": "sell", "shares": "2", "idempotency_key": f"fixture-r07-overfill-{idx}"}
            del req["amount"]
            ack = {k: v for k, v in RECEIPT.items() if k != "shares_bought"}
            ack.update(action="sell", **mismatch)
            adapter = self.make(req, reply=ack, attest=lambda *_: self.fail("invalid receipt reached observer"))
            with self.assertRaises(AmbiguousOrder):
                adapter.call(**req)
            with self.assertRaises(AmbiguousOrder):
                adapter.call(**req)
            self.assertEqual(len(self.calls), idx+1)

    def test_stdio_fixture_tool_and_real_venue_denial(self):
        root = Path(__file__).resolve().parents[1]
        spec = StdioServerParameters(command=sys.executable,
            args=["-m","simmer_master.mcp_stdio","--build-sha","1"*40,"--evidence-dir",str(self.root),
                  "--sim-order-fixture"],env={"PYTHONPATH":str(root/"src")})
        async def verify():
            with anyio.fail_after(15):
                async with stdio_client(spec) as (read,write):
                    async with ClientSession(read,write) as client:
                        await client.initialize()
                        name = "sm_sim_order"
                        self.assertIn(name,[t.name for t in (await client.list_tools()).tools])
                        ok = await client.call_tool(name,{**BASE,"dry_run":True})
                        self.assertFalse(ok.is_error,ok.structured_content)
                        self.assertEqual(ok.structured_content["provenance"],"fixture")
                        for payload in (BASE,{**BASE,"venue":"kalshi"}):
                            error = await client.call_tool(name,payload)
                            self.assertTrue(error.is_error)
                            self.assertIn(error.structured_content["error"]["code"],
                                          {"POLICY_DENIED","VALIDATION_ERROR"})
        anyio.run(verify)

    def test_stdio_guarded_adapter_one_attempt_and_evidence_class(self):
        root = Path(__file__).resolve().parents[1]
        run = """import anyio,httpx,sys
from pathlib import Path
from pr06_sim_order_runtime_test import BASE,AUTH,RECEIPT
from simmer_master.mcp_stdio import build_server,serve,EvidenceStore
from simmer_master.execution.sim_order import SimOrders,SimPost,Order
from simmer_master.rest_reads import SimmerRestReads
from simmer_master.storage.journal import Journal
p=Path(sys.argv[1])
j=Journal(p, "test-scope")
post=SimPost(transport=httpx.MockTransport(lambda req: httpx.Response(200,json=RECEIPT)))
adapter=SimOrders(journal=j,pin="fixture-agent",api_key="fixture-pr06",identity=lambda: AUTH,
                  permit=Order.parse(BASE),post=post)
anyio.run(serve,build_server(SimmerRestReads(transport=lambda *a: None),
       evidence=EvidenceStore(p, "1"*40),journal=j,sim_orders=adapter))
"""
        spec = StdioServerParameters(command=sys.executable,args=["-c",run,str(self.root)],
                  env={"PYTHONPATH":f"{root/'src'}:{root/'tests'}"})
        async def verify():
            with anyio.fail_after(15):
                async with stdio_client(spec) as (read,write):
                    async with ClientSession(read,write) as client:
                        await client.initialize()
                        name = "sm_sim_order"
                        tool = next(t for t in (await client.list_tools()).tools if t.name==name)
                        self.assertTrue(tool.annotations.destructive_hint)
                        first = await client.call_tool(name,BASE)
                        self.assertFalse(first.is_error,first.structured_content)
                        obj = first.structured_content
                        self.assertEqual((obj["status"],obj["provenance"]),("pending","fixture"))
                        self.assertEqual(obj,json.loads(first.content[0].text))
                        op = obj["data"]["legs"][0]["leg_ref"]
                        second = await client.call_tool(name,BASE)
                        self.assertTrue(second.is_error)
                        err = second.structured_content["error"]
                        self.assertEqual(err["code"],"AMBIGUOUS_COMMIT")
                        self.assertIn(op,err["message"])
                        history = await client.call_tool("sm_operation_status",{"operation_id":op})
                        self.assertEqual(history.structured_content["data"]["records"][0]["fields"][0]["value"],"AMBIGUOUS")
                        self.assertEqual(list(self.root.glob("*.json")),[])
        anyio.run(verify)
