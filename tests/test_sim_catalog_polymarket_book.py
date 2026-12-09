import json
import unittest
from unittest.mock import patch

import httpx
from simmer_master import sim_catalog_polymarket_book as book

COND = "0x" + "a"*64
NOW = 1776000000000
YES, NO = "101", "102"
PARENT = {"condition_id": COND, "primary_token_id": NO, "secondary_token_id": YES}
MARKET = {"t": [{"t": YES, "o": "Yes"}, {"t": NO, "o": "No"}]}


def observed(token=YES):
    return {"market": COND, "asset_id":token, "timestamp": str(NOW-4200),
            "bids":[{"price":"0.40","size":"42.625"},{"price":"0.46","size":"13"}],
            "asks":[{"price":"0.91","size":"8"},{"price":"0.55","size":"1.661"}]}


class PublicBookTest(unittest.TestCase):
    def test_identity_mapping_must_match_parent_and_labels(self):
        self.assertEqual(book.validate_mapping(PARENT, MARKET, yes_token=YES, no_token=NO), COND)
        for parent, market in [(PARENT | {"primary_token_id":"103"}, MARKET),
                               (PARENT,{"t":[{"t": NO,"o":"yes"},{"t": YES,"o":"no"}]}),
                               (PARENT,MARKET | {"condition_id":"0x"+"b"*64})]:
            with self.subTest(parent=parent,market=market), self.assertRaises(book.BookObservationError):
                book.validate_mapping(parent,market,yes_token=YES,no_token=NO)

    def test_same_token_bid_ask_spread_exact(self):
        report=book.validate_book(observed(),condition=COND,token=YES,outcome="YES",as_of_ms=NOW)
        self.assertEqual(report["bids"],[{"price":"0.46","shares":"13"},{"price":"0.40","shares":"42.625"}])
        self.assertEqual(report["asks"][0],{"price":"0.55","shares":"1.661"})
        self.assertEqual(report["spread_exact"],{"numerator":"9","denominator":"100"})
        self.assertEqual(report["observed_age_ms"],4200)
        self.assertFalse(report["complete"])
        empty=book.validate_book(observed() | {"asks":[]},condition=COND,token=YES,outcome="YES",as_of_ms=NOW)
        self.assertIsNone(empty["spread_exact"])

    def test_unsolicited_stale_future_wrong_type_and_crossed_are_rejected(self):
        for delta, reason in [
            ({"asset_id":NO}, "INSTRUMENT_MISMATCH"), ({"market":"bad"}, "INSTRUMENT_MISMATCH"),
            ({"timestamp":str(NOW-15001)}, "STALE_BOOK"), ({"timestamp":str(NOW+1)}, "INVALID_CLOCK"),
            ({"timestamp":NOW-4}, "INVALID_CLOCK"), ({"asks":[{"price":"0.45","size":"1"}]}, "CROSSED_BOOK"),
            ({"bids":[{"price":"0.40","size":"1"},{"price":"0.4","size":"5"}]}, "SCHEMA_MISMATCH"),
            ({"asks":[{"price":0.55,"size":"1"}]}, "SCHEMA_MISMATCH")]:
            with self.subTest(delta=delta), self.assertRaisesRegex(book.BookObservationError, reason):
                book.validate_book(observed() | delta, condition=COND,token=YES,outcome="YES",as_of_ms=NOW)

    def test_four_fixed_reads_no_cookies_or_auth_and_no_redirects(self):
        real_client=httpx.Client
        payloads=[PARENT, MARKET, observed(), observed(NO)]
        expected=["/markets-by-token/"+YES, "/clob-markets/"+COND, "/book?token_id="+YES, "/book?token_id="+NO]
        traces=[]
        def fixture(req):
            traces.append(req.url.raw_path.decode())
            self.assertEqual(req.url.host,"clob.polymarket.com")
            self.assertEqual(req.method,"GET")
            self.assertFalse({"authorization","cookie","proxy-authorization"} & set(req.headers))
            return httpx.Response(200,headers={"content-type":"application/json","set-cookie":"sample=x"},
                                  stream=httpx.ByteStream(json.dumps(payloads[len(traces)-1]).encode()))
        def factory(**kwargs):
            self.assertIs(kwargs["trust_env"],False)
            self.assertIs(kwargs["follow_redirects"],False)
            self.assertIs(kwargs["verify"], True)
            return real_client(transport=httpx.MockTransport(fixture),**kwargs)
        with patch.object(book.httpx,"Client",factory),patch.object(book,"time_ns",return_value=NOW*1_000_000):
            result=book.read_binary_books(yes_token=YES,no_token=NO)
        self.assertEqual(traces,expected)
        self.assertEqual([x["outcome"] for x in result["books"]],["YES","NO"])
        self.assertFalse(result["snapshot_simultaneous_attested"])

    def test_bad_http_and_duplicate_json_fail_after_one_request(self):
        real_client=httpx.Client
        for status,payload,error in [(302,b"", "READ_UNAVAILABLE"),(429,b"", "RATE_LIMITED"),
                                     (200,b'{"a":1,"a":2}',"SCHEMA_MISMATCH"),
                                     (200,b"1"*(book._MAX_BYTES+1),"RESPONSE_LIMIT")]:
            traces=[]
            def fixture(req):
                traces.append(req.url.raw_path)
                return httpx.Response(status,headers={"content-type":"application/json",
                                      "location":"https://external.invalid/no"},
                                      stream=httpx.ByteStream(payload))
            with self.subTest(code=status), patch.object(book.httpx, "Client",
                    lambda **kw:real_client(transport=httpx.MockTransport(fixture),**kw)):
                with self.assertRaisesRegex(book.BookObservationError,error):
                    book.read_binary_books(yes_token=YES,no_token=NO)
            self.assertEqual(len(traces),1)
