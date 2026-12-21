import csv
from decimal import Decimal
from pathlib import Path
import unittest

from simmer_master.multiprovider.core import Environment, Profile
from simmer_master.multiprovider.sx_v3_contract import ROUTES
from simmer_master.multiprovider.sx_v3_read import ORIGIN, TORONTO, ReadError, SXV3Read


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
        self.assertEqual(self.public, [(ORIGIN+"/markets/active", (("sportIds","2"),("sportIds","4"),("liveOnly","false"),("pageSize","3"))),
                                      (ORIGIN+"/markets/active", (("paginationKey","a+/="),))])
        self.assertFalse(self.scoped)

    def test_account_fee_shape_exact_money(self):
        self.response = (200, b'{"status":"success","data":{"makerPayoutFee":"0.000000000000001","n":0.1234567890123456789012,"takerParlayPayoutFee":null}}')
        d = self.client.read("getUserFeesV3", account="test-account")["data"]
        self.assertEqual(d["makerPayoutFee"], "0.000000000000001")
        self.assertEqual(d["n"], Decimal("0.1234567890123456789012"))
        self.assertIsNone(d["takerParlayPayoutFee"])
        self.assertEqual(self.scoped, [(ORIGIN+"/user/fees-v3", ())])
        self.assertFalse(self.public)

    def test_fixture_orderbook_exactness(self):
        self.response = (200,b'{"status":"success","data":{"outcomeOne":[{"odds":"20000000000000000001"}],"outcomeTwo":[],"version":{"x":1}}}')
        b = self.client.read("getMarketOrderbookSnapshotV3", account="test-account", marketHash="abcd", showTakerPerspective=False)
        self.assertEqual(b["data"]["outcomeOne"][0]["odds"], "20000000000000000001")
        self.assertEqual(self.scoped[0][1], (("marketHash","abcd"),("showTakerPerspective","false")))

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
        for op, (path, scope, fields, shape, arrays) in ROUTES.items():
            data = '[]' if shape == "array" else '{' + ','.join('"'+key+'":[]' for key in arrays) + '}'
            self.response = (200, ('{"status":"success","data":' + data + '}').encode())
            parameters = {}
            for name,(kind,required,_) in fields.items():
                if required:
                    parameters[name] = {"integer":1,"string":"sample","array:string":["sample"]}[kind]
            account = None if scope == "PUBLIC" else "test-account"
            with self.subTest(op=op):
                self.client.read(op, account=account, **parameters)
                channel = self.public if account is None else self.scoped
                self.assertEqual(channel[-1][0], ORIGIN + path)
        self.assertEqual(len(self.public) + len(self.scoped), 24)
