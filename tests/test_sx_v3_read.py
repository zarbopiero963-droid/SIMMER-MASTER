import csv
import json
from decimal import Decimal
from pathlib import Path
import unittest

from simmer_master.multiprovider.core import Environment, Profile
from simmer_master.multiprovider.sx_v3_contract import ROUTES
from simmer_master.multiprovider.sx_v3_read import ORIGIN, TORONTO, ReadError, SXV3Read


HASH = "0x" + "0a" * 32


class SXReadTests(unittest.TestCase):
    def setUp(self):
        self.public, self.scoped = [], []
        self.response = (200, b'{"status":"success","data":{"markets":[],"nextKey":"a+/="}}')
        def pub(*args):
            self.public.append(args)
            return self.response
        def scoped(*args):
            self.scoped.append(args)
            return self.response
        self.client = SXV3Read(TORONTO, public_transport=pub, account="test-account",
                               scoped_transport=scoped, scopes=["ACCOUNT_READ","MARKET_DATA_READ"])

    def test_pagination_query_and_origin(self):
        p = self.client.read("getActiveMarkets", sportIds=[2, 4], liveOnly=False, pageSize=3)
        self.client.read("getActiveMarkets", paginationKey=p["data"]["nextKey"])
        self.assertEqual(self.public, [(ORIGIN+"/markets/active", (("sportIds","2,4"),("liveOnly","false"),("pageSize","3"))),
                                      (ORIGIN+"/markets/active", (("paginationKey","a+/="),))])
        self.assertFalse(self.scoped)

    def test_account_fee_shape_exact_money(self):
        self.response = (200, b'{"status":"success","data":{"refundFee":null,"makerParlayPayoutFee":"0.05","takerPayoutFee":"0.01","makerPayoutFee":"0.000000000000001","n":0.1234567890123456789012,"takerParlayPayoutFee":null}}')
        d = self.client.read("getUserFeesV3", account="test-account")["data"]
        self.assertEqual(d["makerPayoutFee"], "0.000000000000001")
        self.assertEqual(d["n"], Decimal("0.1234567890123456789012"))
        self.assertIsNone(d["takerParlayPayoutFee"])
        self.assertEqual(self.scoped, [(ORIGIN+"/user/fees-v3", ())])
        self.assertFalse(self.public)

    def test_fixture_orderbook_exactness(self):
        self.response = (200,b'{"status":"success","data":{"marketHash":"abcd","outcomeOne":[{"percentageOdds":"20000000000000000001","size":"50","newestOrderCreatedAtMs":12}],"outcomeTwo":[],"version":"1"}}')
        b = self.client.read("getMarketOrderbookSnapshotV3", account="test-account", marketHash=HASH, showTakerPerspective=False)
        self.assertEqual(b["data"]["outcomeOne"][0]["percentageOdds"], "20000000000000000001")
        self.assertEqual(self.scoped[0][1], (("marketHash",HASH),("showTakerPerspective","false")))

    def test_denial_is_before_io(self):
        for op, kwargs in [("createOrdersV3", {}), ("setUserPrivacyV3", {}), ("createPartnerUser", {}),
                           ("getUserFeesV3", {}), ("getUserFeesV3", {"account":"wrong"}),
                           ("getSports", {"account":"test-account"}), ("getSports", {"path":"/user"}),
                           ("getActiveMarkets", {"pageSize":True}), ("searchEvents", {"query":"a"}),
                           ("getMarketOrderbookSnapshotV3", {"account":"test-account"})]:
            with self.subTest(op=op, kwargs=kwargs), self.assertRaises(ReadError):
                self.client.read(op, **kwargs)
        pub_only = SXV3Read(TORONTO, public_transport=lambda *args: self.public.append(args))
        with self.assertRaises(ReadError):
            pub_only.read("getUserFeesV3", account="test-account")
        with self.assertRaises(ReadError):
            SXV3Read(Profile("sx_bet",Environment.LIVE), public_transport=lambda *args: self.public.append(args))
        self.assertEqual((self.public,self.scoped), ([],[]))

    def test_errors_no_fallback_or_echo(self):
        for status, expected in [(302,"PROVIDER_HTTP_ERROR"),(401,"PROVIDER_UNAUTHENTICATED"),
                                 (403,"PROVIDER_DENIED"),(429,"PROVIDER_RATE_LIMIT"),(503,"PROVIDER_UNAVAILABLE")]:
            self.response = (status,b"private upstream body")
            with self.assertRaises(ReadError) as e:
                self.client.read("getUserFeesV3",account="test-account")
            self.assertEqual(str(e.exception),expected)
            self.assertEqual(e.exception.http_status,status)
        self.assertEqual(len(self.scoped),5)
        self.assertFalse(self.public)

    def test_invalid_responses(self):
        for payload in [b"{}", b'{"status":"fail","data":{}}',
                        b'{"status":"success","data":{"markets":[],"markets":[]}}',
                        b'{"status":"success","data":{"markets":[],"n":NaN}}',
                        b'{"status":"success","data":{"markets":[],"nextKey":true}}']:
            self.response = (200,payload)
            with self.assertRaisesRegex(ReadError,"INVALID_RESPONSE"):
                self.client.read("getActiveMarkets")

    def test_operation_map_completeness(self):
        base = Path(__file__).resolve().parents[1] / "evidence/total-reconciliation-20261218"
        with (base/"SX_BET_OPENAPI_OPERATION_INDEX.csv").open() as f:
            original = {x["operation_id"]:(x["method"],x["path"]) for x in csv.DictReader(f)}
        with (base/"SX_V3_READ_OPERATION_MAP.csv").open() as f:
            mapping = list(csv.DictReader(f))
        self.assertEqual(len(mapping), 60)
        self.assertEqual({x["operationId"]:(x["method"],x["path"]) for x in mapping},original)
        self.assertEqual({x["operationId"] for x in mapping if x["status"]=="IMPLEMENTED_FIXTURE"},set(ROUTES))
        for op,(path,*_) in ROUTES.items():
            self.assertEqual(original[op],("GET",path))

    def test_every_registered_route_hits_exact_fixture_boundary(self):
        # Provider field references, not generated from the adapter descriptors.
        public = {
            "getSports": ("/sports", {}, [{"sportId":1,"label":"fixture"}]),
            "getLeagues": ("/leagues", {}, [{"leagueId":2,"sportId":1}]),
            "getActiveLeagues": ("/leagues/active", {}, [{"leagueId":2,"eventsByType":{}}]),
            "getActiveFixtures": ("/fixture/active", {"leagueId":2}, [{"sportXEventId":"e"}]),
            "getFixtureStatus": ("/fixture/status", {"sportXEventIds":["e"]}, {"e":{"status":1}}),
            "searchEvents": ("/search", {"query":"test"}, []),
            "getLiveScores": ("/live-scores", {"sportXEventIds":["e"]}, []),
            "getActiveMarkets": ("/markets/active", {}, {"markets":[{"marketHash":HASH}]}),
            "findMarkets": ("/markets/find", {"marketHashes":[HASH]}, [{"marketHash":HASH}]),
            "getPopularMarkets": ("/markets/popular", {}, []),
            "getMetadataObv3": ("/metadata/obv3", {}, {}),
            "getPublicTradesV3": ("/trades-v3/public", {}, {"trades":[]}),
        }
        market_book = {"marketHash":HASH,"outcomeOne":[],"outcomeTwo":[],"version":"1"}
        balance = {"userAddress":"u","wallet":"w","tokenAddress":"t","escrowAddress":"e",
                   "availableAmount":"10000000000000000001","pendingAvailableAmount":"0",
                   "escrowedAmount":"0","pendingEscrowAmount":"0"}
        position = {"marketHash":HASH,"market":{},"totalStake":"1","maxWin":"2","maxLoss":"1",
                    "isOutcomeOneMaxWin":True}
        scoped = {
            "getMarketOrderbookSnapshotV3": ("/orderbook-v3/snapshot/market", {"marketHash":HASH}, market_book),
            "getEventOrderbookSnapshotV3": ("/orderbook-v3/snapshot/event", {"eventId":"e"}, {"eventId":"e","markets":[market_book]}),
            "getBestOddsV3": ("/orders-v3/odds/best", {"marketHashes":HASH}, {"bestOdds":[{"marketHash":HASH,"outcomeOne":{"percentageOdds":"40","size":"10"},"outcomeTwo":None}]}),
            "getPublicOrdersV3": ("/orders-v3/public", {"marketHash":HASH}, {"orders":[]}),
            "getPublicUserOrdersV3": ("/orders-v3/public/user", {"userAddress":"u"}, {"orders":[]}),
            "getPublicPositionsV3": ("/positions-v3/public", {"userAddress":"u","status":"MATCHED,LOCKED"}, {"positions":[position]}),
            "getTradesV3": ("/trades-v3", {}, {"trades":[]}),
            "getFillsV3": ("/fills-v3", {}, {"fills":[]}),
            "getPositionsV3": ("/positions-v3", {"status":"SETTLED","sortBy":"pnl"}, {"positions":[dict(position,netMaxWin="2",pnl="-1")]}),
            "getLedgerV3": ("/ledger-v3", {}, {"entries":[]}),
            "getUserBalanceV3": ("/user/balance-v3", {}, {"balances":[balance]}),
            "getUserFeesV3": ("/user/fees-v3", {}, {"refundFee":None,"makerPayoutFee":"0","takerPayoutFee":"0.01","makerParlayPayoutFee":"0.05","takerParlayPayoutFee":"0.05"}),
        }
        self.assertEqual(set(public) | set(scoped), set(ROUTES))
        for cases, account, channel in ((public,None,self.public),(scoped,"test-account",self.scoped)):
            for op,(path,params,data) in cases.items():
                self.response = (200,json.dumps({"status":"success","data":data}).encode())
                with self.subTest(op=op):
                    self.assertEqual(self.client.read(op, account=account, **params)["data"],data)
                    self.assertEqual(channel[-1][0], ORIGIN + path)
        self.assertEqual(len(self.public) + len(self.scoped), 24)

    def test_semantic_filters_and_core_payloads(self):
        for params in ({"status":"ACTIVE"},{"status":"LOCKED,,FAILED"},
                       {"status":"SETTLED","eventId":"e1","marketHash":HASH},
                       {"status":"LOCKED,SETTLED","sortBy":"pnl"}):
            with self.assertRaises(ReadError):
                self.client.read("getPositionsV3", account="test-account", **params)
        self.assertFalse(self.scoped)
        for op,params in (("getUserBalanceV3",{}),("getUserFeesV3",{}),("getPositionsV3",{"status":"SETTLED"}),
                          ("getMarketOrderbookSnapshotV3",{"marketHash":HASH}),("getBestOddsV3",{"marketHashes":HASH})):
            self.response=(200,b'{"status":"success","data":{}}')
            with self.subTest(op=op), self.assertRaisesRegex(ReadError,"INVALID_RESPONSE"):
                self.client.read(op, account="test-account", **params)

    def test_hash_caps_and_comma_wire(self):
        for op,params in (("getBestOddsV3",{"marketHashes":",".join([HASH]*101)}),
                          ("findMarkets",{"marketHashes":[HASH]*31}),
                          ("getFixtureStatus",{"sportXEventIds":["e"]*31}),
                          ("getActiveMarkets",{"pageSize":101}),
                          ("getActiveMarkets",{"betGroup":"test","type":[1]})):
            with self.subTest(op=op), self.assertRaises(ReadError):
                self.client.read(op, account="test-account" if op=="getBestOddsV3" else None, **params)
        self.assertEqual((self.public,self.scoped), ([],[]))
        self.response=(200,b'{"status":"success","data":[]}')
        self.client.read("findMarkets", marketHashes=[HASH,"0x"+"01"*32])
        self.assertEqual(self.public[-1][1], (("marketHashes",HASH+","+"0x"+"01"*32),))
