from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import json
from pathlib import Path
import tempfile
import sys
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs,urlsplit

import anyio
import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from simmer_master.execution.sim_order import AmbiguousOrder, Order, SimOrders, SimPost
from simmer_master.policy import PolicyViolation, provider_url
from simmer_master.portfolio import PORTFOLIO_DISPATCH, PortfolioReads
from simmer_master.rest_reads import HttpResponse, ProviderError, SimmerRestReads, _provider_https
from simmer_master.settlement_sim import (
    CashoutObservation, SettlementObservation, SimClose, reconcile_cashout,
    reconcile_settlement, safe_position_ref,
)
from simmer_master.storage.journal import Journal

PIN = "fixture-agent"
KEY = "fixture-pr07"
NOW = datetime(2026,1,1,tzinfo=timezone.utc)
POSITION = dict(market_id="market-a",venue="sim",shares_yes=4.5,shares_no=0,
                agent_id=PIN,resolves_at="2026-01-01T04:00:00Z",holder_address="not-for-client")
# History rows use the authentic shape of GET /api/sdk/trades: the identifier
# is `id` (issue #102, 102-A). POST receipts still carry `trade_id`.
TRADE = dict(venue="sim",agent_id=PIN,id="trade-1",market_id="market-a",side="yes",
             action="sell",shares=2.25,cost=1.5,created_at="2026-01-01T00:00:00Z")
RECEIPT_BASE = {k: v for k, v in TRADE.items() if k != "id"}
BAL = dict(sim=dict(balance=1500.2,pnl=-0.2,positions_count=1,total_exposure=30),
           total={"balance":999999},polymarket={"balance":0,"pnl":None},kalshi={})


class Fixture:
    def __init__(self):
        self.payloads = {"/api/sdk/agents/me":{"agent_id":PIN,"real_trading_enabled":False},
             "/api/sdk/portfolio":BAL, "/api/sdk/positions":{"positions":[POSITION]},
             "/api/sdk/trades":lambda q: {"trades":[dict(TRADE,id="t-"+q["offset"][0])],
                                          "total_count":2}}
        self.calls = []
        self.reads = SimmerRestReads(api_key=KEY,authorised_sim_agent_id=PIN,
                                     portfolio_enabled=True,transport=self.get)
        self.portfolio = PortfolioReads(self.reads,clock=lambda: NOW)

    def get(self, method,url,headers,timeout):
        u=urlsplit(url)
        assert method=="GET" and u.netloc=="api.simmer.markets" and headers["Authorization"]=="Bearer "+KEY
        query=parse_qs(u.query)
        self.calls.append((u.path,query))
        p=self.payloads[u.path]
        if callable(p):
            p=p(query)
        if isinstance(p,HttpResponse):
            return p
        return HttpResponse(200,{"Content-Type":"application/json"},json.dumps(p).encode())


class PortfolioTests(unittest.TestCase):
    def setUp(self):
        self.f = Fixture()

    def test_scoped_portfolio_and_normalized_positions(self):
        p = self.f.portfolio
        summary = p.portfolio(venue="sim")
        self.assertEqual(summary["sim"]["balance"],"1500.2")
        self.assertEqual(summary["sim"]["pnl"],"-0.2")
        self.assertNotIn("999999",str(summary))
        pos = p.positions(venue="sim")
        self.assertEqual(pos["positions"][0]["shares"],"4.5")
        self.assertEqual(pos["positions"][0]["position_ref"],safe_position_ref(PIN,"market-a","yes"))
        self.assertNotIn("holder_address",str(pos))
        self.assertEqual([x[1] for x in self.f.calls[1::2]],
                         [{"venue":["sim"]},{"venue":["sim"],"status":["active"]}])

    def test_sim_portfolio_partial_bucket_ignores_mixed_and_legacy_totals(self):
        # The provider documents both venue buckets and legacy flat fields.
        # Missing SIM fields stay unknown; blank other buckets and legacy fields are not substitutes.
        self.f.payloads["/api/sdk/portfolio"] = {
            "sim": {"balance": 0, "pnl": None, "positions_count": 0,
                    "pnl_stale": True, "pnl_as_of": None},
            "total": {"positions_count": 27, "total_exposure": 8000},
            "sim_balance": 321, "sim_pnl": 987, "balance_usdc": 6000,
            "polymarket": {"pnl": 0, "pnl_stale": False}, "kalshi": None,
        }
        self.assertEqual(self.f.portfolio.portfolio(venue="sim")["sim"], {
            "balance": "0", "pnl": None, "positions_count": 0,
            "total_exposure": None, "pnl_as_of": None,
        })
        self.assertEqual(self.f.calls[-1], ("/api/sdk/portfolio", {"venue": ["sim"]}))

    def test_sim_portfolio_does_not_substitute_legacy_or_other_venue(self):
        for bucket in (None, [], {"positions_count": True}, {"balance": -1}):
            f = Fixture()
            f.payloads["/api/sdk/portfolio"] = {
                "sim": bucket, "sim_balance": 999, "sim_pnl": 12,
                "polymarket": {"balance": 500}, "total": {"positions_count": 2},
            }
            with self.subTest(bucket=bucket), self.assertRaises(ProviderError) as err:
                f.portfolio.portfolio(venue="sim")
            self.assertEqual(err.exception.code, "BLOCKED_PROVIDER_CONTRACT")
            self.assertEqual(len(f.calls), 2)

    def test_expiring_uses_scoped_positions_and_unknown_is_not_empty(self):
        p = self.f.portfolio
        self.assertEqual(len(p.expiring(hours=4)["records"]),1)
        self.assertEqual(p.expiring(hours=3)["status"],"empty_documented")
        self.f.payloads["/api/sdk/positions"]={"positions":[dict(POSITION,resolves_at=None)]}
        unknown = p.expiring()
        self.assertEqual(unknown["status"],"unverified")
        self.assertTrue(unknown["page"]["truncated"])
        self.assertNotIn("/api/sdk/positions/expiring",[x[0] for x in self.f.calls])

    def test_expiring_keeps_both_window_edges_without_cross_venue_request(self):
        cases = {
            "before": "2025-12-31T23:59:59Z",
            "lower": "2026-01-01T00:00:00Z",
            "upper": "2026-01-01T04:00:00Z",
            "after": "2026-01-01T04:00:01Z",
            "unknown": None,
        }
        self.f.payloads["/api/sdk/positions"] = {"positions": [
            dict(POSITION, market_id=market, resolves_at=deadline)
            for market, deadline in cases.items()
        ]}
        out = self.f.portfolio.expiring(hours=4)
        self.assertEqual({row["record_id"] for row in out["records"]},
                         {"lower:yes", "upper:yes"})
        self.assertTrue(out["page"]["truncated"])
        self.assertEqual(self.f.calls, [
            ("/api/sdk/agents/me", {}),
            ("/api/sdk/positions", {"venue": ["sim"], "status": ["active"]}),
        ])

    def test_expiring_keeps_nanosecond_after_window_outside(self):
        self.f.payloads["/api/sdk/positions"] = {"positions": [
            dict(POSITION, market_id="exact", resolves_at="2026-01-01T04:00:00.000000000Z"),
            dict(POSITION, market_id="after", resolves_at="2026-01-01T05:00:00.000000001+01:00"),
        ]}
        out = self.f.portfolio.expiring(hours=4)
        self.assertEqual([row["record_id"] for row in out["records"]], ["exact:yes"])
        self.assertFalse(out["page"]["truncated"])

    def test_an_open_position_stays_readable_when_its_expiry_has_no_offset(self):
        # Shape of the first authentic open SIM position (28/12/2026). The holding
        # is readable; the expiry is never promoted to a known time.
        self.f.payloads["/api/sdk/positions"] = {"positions": [
            dict(POSITION, resolves_at="2026-01-01T04:00:00")]}
        out = self.f.portfolio.positions(venue="sim")
        self.assertEqual(len(out["positions"]), 1)
        self.assertNotIn("2026-01-01T04", repr(out))
        unknown = self.f.portfolio.expiring(hours=4)
        self.assertEqual((unknown["records"], unknown["status"], unknown["page"]["truncated"]), ([], "unverified", True))
        self.assertNotIn("2026-01-01T04", repr(unknown))
        self.f.payloads["/api/sdk/positions"]["positions"].append(dict(POSITION, market_id="known"))
        self.assertEqual([row["record_id"] for row in self.f.portfolio.expiring(hours=4)["records"]], ["known:yes"])
        for wrong in ("2026-01-01", "2026-01-01 04:00:00", "2026-01-01T04:00:00+9", "x",
                      "2026-13-45T25:61:61", "2026-02-30T00:00:00", "0000-00-00T99:99:99"):
            self.f.payloads["/api/sdk/positions"] = {"positions": [dict(POSITION, resolves_at=wrong)]}
            with self.subTest(wrong), self.assertRaises(ProviderError) as err:
                self.f.portfolio.expiring(hours=4)
            self.assertEqual(err.exception.code, "BLOCKED_PROVIDER_CONTRACT")
        # Only expiring() counts it as unknown.
        self.f.payloads["/api/sdk/positions"] = {"positions": [dict(POSITION, resolves_at="2026-01-01T04:00:00Z")]}
        pin, raw = self.f.reads._read_explicit_sim_projection("/api/sdk/positions", venue="sim")
        self.assertEqual(len(self.f.portfolio._decode_positions(pin, raw)), 1)
        raw["positions"][0]["resolves_at"] = "2026-01-01T04:00:00"
        with self.assertRaises(ProviderError):
            self.f.portfolio._decode_positions(pin, raw)

    def test_expiring_invalid_window_makes_no_request(self):
        for hours in (False, True, 0, 169, 1.0, "4"):
            with self.subTest(hours=hours), self.assertRaises(ProviderError) as err:
                self.f.portfolio.expiring(hours=hours)
            self.assertEqual(err.exception.code, "VALIDATION_ERROR")
        self.assertEqual(self.f.calls, [])

    def test_history_optional_amounts_distinguish_missing_null_and_zero(self):
        absent = {k: v for k, v in TRADE.items() if k not in ("shares", "cost", "created_at")}
        explicit_null = dict(absent, id="null", shares=None, cost=None, created_at=None)
        zero_amount = dict(absent, id="zero", shares=0, cost=0, created_at="2026-01-01T00:00:00Z")
        self.f.payloads["/api/sdk/trades"] = {"trades":[absent, explicit_null, zero_amount], "total_count":3}
        response = self.f.portfolio.trades(venue="sim")
        fields = [{x["field_id"]: (x["kind"], x["value"], x["unit"]) for x in row["fields"]}
                  for row in response["records"]]
        for key in ("shares", "cost", "created_at"):
            self.assertNotIn(key, fields[0])
            self.assertEqual(fields[1][key], ("null", None, None))
        self.assertEqual(fields[2]["shares"], ("decimal", "0", "shares"))
        self.assertEqual(fields[2]["cost"], ("decimal", "0", "SIM"))
        self.assertEqual(fields[2]["created_at"], ("timestamp", "2026-01-01T00:00:00Z", None))

    def test_wrong_ownership_and_malformed_optional_timestamp_are_not_missing(self):
        cases = [
            ("/api/sdk/portfolio", {"agent_id":"other", "sim":{"balance":0}},
             lambda: self.f.portfolio.portfolio(venue="sim"), "SCOPE_DENIED"),
            ("/api/sdk/positions", {"agent_id":"other", "positions":[POSITION]},
             lambda: self.f.portfolio.positions(venue="sim"), "SCOPE_DENIED"),
            ("/api/sdk/positions", {"venue":"kalshi", "positions":[POSITION]},
             lambda: self.f.portfolio.expiring(), "BLOCKED_PROVIDER_CONTRACT"),
        ]
        for malformed in ("", False, 0, "2026-01-01T00:00:00+01:60"):
            cases.append(("/api/sdk/trades", {"trades":[dict(TRADE, created_at=malformed)], "total_count":1},
                          lambda: self.f.portfolio.trades(venue="sim"), "BLOCKED_PROVIDER_CONTRACT"))
        for path, data, read, code in cases:
            self.f.payloads[path] = data
            with self.subTest(path=path, data=data):
                with self.assertRaises(ProviderError) as err:
                    read()
                self.assertEqual(err.exception.code, code)

    def test_trade_history_accepts_boolean_true_only_for_pinned_sim_get(self):
        f = Fixture()
        f.payloads["/api/sdk/agents/me"]["real_trading_enabled"] = True
        f.payloads["/api/sdk/trades"] = {"trades":[dict(TRADE, holder_address="not-for-client")],
                                           "total_count":1}
        result = f.portfolio.trades(venue="sim", page_size=1)
        self.assertEqual(result["records"][0]["record_id"], TRADE["id"])
        self.assertNotIn("not-for-client", str(result))
        self.assertEqual(f.calls, [("/api/sdk/agents/me", {}), ("/api/sdk/trades",
            {"agent_id":[PIN], "venue":["sim"], "limit":["1"], "offset":["0"]})])
        with self.assertRaises(ProviderError) as err:
            f.reads._verify_sim_identity()
        self.assertEqual(err.exception.code, "SCOPE_DENIED")

    def test_trade_history_denies_invalid_identity_and_mixed_results(self):
        for identity in ({"agent_id":PIN}, {"agent_id":PIN,"real_trading_enabled":1},
                         {"agent_id":"other","real_trading_enabled":True}):
            f = Fixture()
            f.payloads["/api/sdk/agents/me"] = identity
            with self.assertRaises(ProviderError) as err:
                f.portfolio.trades(venue="sim")
            self.assertEqual(err.exception.code, "SCOPE_DENIED")
            self.assertEqual(f.calls, [("/api/sdk/agents/me", {})])
        for raw in (dict(trades=[dict(TRADE,venue="kalshi")], total_count=1),
                    dict(trades=[dict(TRADE,agent_id="other")], total_count=1),
                    dict(trades=[dict(TRADE,currency="USD")], total_count=1),
                    dict(trades=[TRADE], total_count=1, venue="all"),
                    dict(trades=[TRADE], total_count=1, agent_id="other"),
                    dict(trades=[TRADE], total_count=1, kalshi={"balance":5})):
            f = Fixture()
            f.payloads["/api/sdk/trades"] = raw
            with self.assertRaises(ProviderError):
                f.portfolio.trades(venue="sim")
            self.assertEqual(len(f.calls), 2)
        f = Fixture()
        for venue in ("all", "polymarket", ""):
            with self.assertRaises(ProviderError):
                f.portfolio.trades(venue=venue)
        self.assertEqual(f.calls, [])

    def test_trade_history_transport_requires_exact_bounded_sim_filters(self):
        q = {"venue":"sim", "agent_id":PIN, "limit":"2", "offset":"0"}
        for bad in ({}, {k:v for k,v in q.items() if k != "agent_id"},
                    q | {"venue":"all"}, q | {"limit":"201"}, q | {"offset":"100000"},
                    q | {"agent_id":"agent/foreign"}, q | {"market_id":"unused"}):
            with self.assertRaises(PolicyViolation):
                provider_url("/api/sdk/trades", bad, portfolio=True)
        self.assertIn("venue=sim", provider_url("/api/sdk/trades", q, portfolio=True))

    def test_trade_history_default_https_policy_checks_parsed_query_offline(self):
        requests = []
        market = "4571389a-1234-4067-8abc-123456789abc"
        client_arguments = []
        original = httpx.AsyncClient

        def respond(request):
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.url.host, "api.simmer.markets")
            self.assertEqual(request.url.scheme, "https")
            self.assertEqual(request.headers["Authorization"], "Bearer " + KEY)
            requests.append((request.url.path, dict(request.url.params)))
            if request.url.path == "/api/sdk/agents/me":
                return httpx.Response(200, headers={"content-type":"application/json"},
                    stream=httpx.ByteStream(json.dumps({"agent_id":PIN,"real_trading_enabled":True}).encode()))
            self.assertEqual(request.url.path, "/api/sdk/trades")
            # A streamed response is needed by the actual default HTTPX transport.
            return httpx.Response(200, headers={"content-type":"application/json"},
                stream=httpx.ByteStream(json.dumps({"trades":[dict(TRADE,market_id=market)],"total_count":1}).encode()))

        def offline_client(**kwargs):
            client_arguments.append(kwargs)
            self.assertIs(kwargs["follow_redirects"], False)
            self.assertIs(kwargs["trust_env"], False)
            if kwargs["proxy"] is not None:
                self.fail("Unexpected proxy")
            return original(**kwargs, transport=httpx.MockTransport(respond))

        reads = SimmerRestReads(api_key=KEY, authorised_sim_agent_id=PIN, portfolio_enabled=True)
        self.assertFalse(reads.fixture_mode)
        with patch("simmer_master.rest_reads.httpx.AsyncClient", side_effect=offline_client):
            history = PortfolioReads(reads).trades(venue="sim", page_size=1)
            self.assertEqual(history["records"][0]["record_id"], TRADE["id"])
            window = {"since":"2025-12-31T23:59:55Z","until":"2026-01-01T00:00:05Z"}
            history = PortfolioReads(reads).trades(venue="sim",page_size=1,market_id=market,**window)
            self.assertEqual(history["records"][0]["record_id"], TRADE["id"])
            base = "https://api.simmer.markets/api/sdk/trades"
            for query in ("", "venue=sim&agent_id=fixture-agent&limit=1",
                          f"venue=sim&agent_id=fixture-agent&limit=1&offset=0&market_id={market}&%6darket_id={market}",
                          "venue=sim&agent_id=fixture-agent&limit=1&offset=0&market_id=bogus",
                          f"venue=sim&agent_id=fixture-agent&limit=1&offset=0&market_id={market}&include_failed=true",
                          "venue=sim&agent_id=fixture-agent&limit=1&%6cimit=2",
                          "venue=sim&agent_id=fixture-agent&limit=1&offset=0&offset=1",
                          "venue=sim&agent_id=fixture-agent&limit=1&offset=0&since=2025-12-31T23:59:55Z",
                          "venue=sim&agent_id=fixture-agent&limit=1&offset=0&since=2025-12-31T23:59:55Z&%73ince=2026-01-01T00:00:05Z"):
                with self.subTest(query=query), self.assertRaises(PolicyViolation):
                    _provider_https("GET", base + "?" + query, {}, 3, portfolio=True)
            with self.assertRaises(PolicyViolation):
                _provider_https("GET", base + "/unknown?market_id=" + market, {}, 3, portfolio=True)
        self.assertEqual(len(client_arguments), 4)
        q = {"venue":"sim", "agent_id":PIN, "limit":"1", "offset":"0"}
        self.assertEqual(requests, [("/api/sdk/agents/me", {}), ("/api/sdk/trades", q),
                                    ("/api/sdk/agents/me", {}), ("/api/sdk/trades", q | window | {"market_id":market})])

    def test_trade_history_market_filter_is_explicit_and_cursor_scoped(self):
        market = "4571389a-1234-4067-8abc-123456789abc"
        another = "5571389a-1234-4067-8abc-123456789abc"
        window = {"since":"2025-12-31T23:59:55Z","until":"2026-01-01T00:00:05Z"}
        f = Fixture()
        f.payloads["/api/sdk/trades"] = {"trades":[dict(TRADE, market_id=market)],"total_count":2}
        def fetch(**kw):
            return f.portfolio.trades(venue="sim",page_size=1,**kw)
        raw = fetch()["page"]["next_cursor"]
        temporal = fetch(**window)["page"]["next_cursor"]
        market_cursor = fetch(market_id=market)["page"]["next_cursor"]
        combined = fetch(market_id=market,**window)["page"]["next_cursor"]
        self.assertEqual(len({raw,temporal,market_cursor,combined}),4)
        self.assertEqual(f.calls[-1][1]["market_id"],[market])
        fetch(cursor=market_cursor,market_id=market)
        fetch(cursor=combined,market_id=market,**window)
        fetch(cursor=temporal,**window)
        fetch(cursor=raw)
        before = list(f.calls)
        for kwargs in ({"cursor":combined,"market_id":another,**window},
                       {"cursor":combined,**window},{"cursor":market_cursor},
                       {"cursor":temporal,"market_id":market,**window},
                       {"cursor":raw,"market_id":market},{"market_id":market.upper()},
                       {"market_id":market+"\n"},{"market_id":""},{"market_id":42}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ProviderError) as err:
                fetch(**kwargs)
            self.assertEqual(err.exception.code,"VALIDATION_ERROR")
        self.assertEqual(f.calls,before)
        for fields in ({"market_id":another},{"market_id":None},{"venue":"kalshi"},{"agent_id":"other"}):
            f.payloads["/api/sdk/trades"] = {"trades":[dict(TRADE, market_id=market),dict(TRADE, **fields)],
                                             "total_count":2}
            with self.assertRaises(ProviderError) as err:
                f.portfolio.trades(venue="sim",page_size=2,market_id=market,**window)
            self.assertEqual(err.exception.code,"BLOCKED_PROVIDER_CONTRACT")

    def test_trade_history_windows_validate_scope_and_bind_pagination(self):
        f = Fixture()
        p = f.portfolio
        window = {"since":"2025-12-31T23:59:55Z", "until":"2026-01-01T00:00:05Z"}
        first = p.trades(venue="sim",page_size=1, **window)
        cursor = first["page"]["next_cursor"]
        self.assertEqual(f.calls[-1][1], {"venue":["sim"],"agent_id":[PIN],"limit":["1"],
            "offset":["0"],"since":[window["since"]],"until":[window["until"]]})
        self.assertEqual(p.trades(venue="sim",page_size=1,cursor=cursor,**window)["records"][0]["record_id"],"t-1")
        self.assertEqual(f.calls[-1][1]["offset"],["1"])
        unfiltered = p.trades(venue="sim",page_size=1)["page"]["next_cursor"]
        self.assertNotEqual(unfiltered,cursor)
        before = len(f.calls)
        for arguments in ({"cursor":cursor}, {"cursor":cursor,**(window | {"until":"2026-01-01T00:00:06Z"})},
                          {"cursor":unfiltered,**window}, {"since":window["since"]}, {"until":window["until"]},
                          window | {"since":"2025-12-30T00:00:00Z"},
                          window | {"since":"2026-01-01T00:00:05Z"},
                          window | {"since":"2026-02-30T00:00:00Z"},
                          window | {"since":"2025-12-31T23:59:55+00:00"}):
            with self.subTest(arguments=arguments), self.assertRaises(ProviderError) as err:
                p.trades(venue="sim",page_size=1,**arguments)
            self.assertEqual(err.exception.code,"VALIDATION_ERROR")
        self.assertEqual(len(f.calls),before)

    def test_trade_history_window_rejects_mixed_or_unattributed_rows(self):
        args = {"venue":"sim","since":"2025-12-31T23:59:59Z","until":"2026-01-01T00:00:01Z"}
        for created_at in ("2025-12-31T23:59:59Z", "2026-01-01T00:00:01.000000000Z",
                           "2026-01-01T02:00:01+02:00", "2025-12-31T18:59:59-05:00",
                           "2026-01-01T01:00:00.999999999+01:00",
                           "2025-12-31T23:59:59.000000001Z"):
            with self.subTest(created_at=created_at):
                f = Fixture()
                f.payloads["/api/sdk/trades"] = {"trades":[dict(TRADE,created_at=created_at)],"total_count":1}
                record = f.portfolio.trades(**args)["records"][0]
                self.assertEqual(record["record_id"], TRADE["id"])
                self.assertIn(created_at, str(record))
        for row in (dict(TRADE,created_at="2026-01-01T00:00:02Z"),
                    dict(TRADE,created_at="2026-01-01T00:00:01.000000001Z"),
                    dict(TRADE,created_at="2025-12-31T19:00:01.000000001-05:00"),
                    dict(TRADE,created_at="2026-01-01T01:59:58.999999999+02:00"),
                    dict(TRADE,created_at="0001-01-01T00:00:00+01:00"),
                    dict(TRADE,created_at="2026-01-01T01:00:00+00:60"),
                    dict(TRADE,created_at="2025-12-31T23:00:00-00:60"),
                    dict(TRADE,created_at=None),dict(TRADE,venue="kalshi"),dict(TRADE,agent_id="other")):
            f=Fixture()
            f.payloads["/api/sdk/trades"]={"trades":[row],"total_count":1}
            with self.assertRaises(ProviderError) as err:
                f.portfolio.trades(**args)
            self.assertEqual(err.exception.code,"BLOCKED_PROVIDER_CONTRACT")
            self.assertEqual(len(f.calls),2)
        f=Fixture()
        f.payloads["/api/sdk/trades"]={"trades":[],"total_count":0}
        self.assertEqual(f.portfolio.trades(**args)["status"],"empty_documented")

    def test_signed_cursor_scope_and_mutation(self):
        p = self.f.portfolio
        a = p.trades(venue="sim",page_size=1)
        cursor=a["page"]["next_cursor"]
        b=p.trades(venue="sim",page_size=1,cursor=cursor)
        self.assertEqual([a["records"][0]["record_id"],b["records"][0]["record_id"]],["t-0","t-1"])
        self.assertFalse(b["page"]["truncated"])
        self.assertEqual(self.f.calls[-1][1]["agent_id"],[PIN])
        for bad,size in [(cursor.replace(".1.",".8."),1),(cursor,2)]:
            with self.assertRaises(ProviderError) as err:
                p.trades(venue="sim",page_size=size,cursor=bad)
            self.assertEqual(err.exception.code,"VALIDATION_ERROR")

    def test_trade_history_empty_nonterminal_page_is_unverified(self):
        for offset, total, expected, truncated in (
            (0, 0, "empty_documented", False),
            (0, 2, "unverified", True),
            (1, 2, "unverified", True),
            (1, 1, "empty_documented", False),
        ):
            with self.subTest(offset=offset, total=total):
                f = Fixture()
                args = {"venue": "sim", "page_size": 1}
                if offset:
                    args["cursor"] = f.portfolio.trades(**args)["page"]["next_cursor"]
                f.payloads["/api/sdk/trades"] = {"trades": [], "total_count": total}
                f.calls.clear()
                result = f.portfolio.trades(**args)
                self.assertEqual((result["status"], result["records"]), (expected, []))
                self.assertIs(result["page"]["truncated"], truncated)
                self.assertIsNone(result["page"]["next_cursor"])
                self.assertEqual(result["page"]["total"], total)
                self.assertEqual(f.calls, [("/api/sdk/agents/me", {}), ("/api/sdk/trades",
                    {"venue": ["sim"], "agent_id": [PIN], "limit": ["1"], "offset": [str(offset)]})])

    def test_trade_history_refuses_count_inconsistent_with_nonempty_page(self):
        for offset, total in ((0, 0), (1, 1), (0, -1), (0, True), (0, "2"), (0, None)):
            with self.subTest(offset=offset, total=total):
                f = Fixture()
                args = {"venue": "sim", "page_size": 1}
                if offset:
                    args["cursor"] = f.portfolio.trades(**args)["page"]["next_cursor"]
                f.payloads["/api/sdk/trades"] = {"trades": [TRADE], "total_count": total}
                f.calls.clear()
                with self.assertRaises(ProviderError) as err:
                    f.portfolio.trades(**args)
                self.assertEqual(err.exception.code, "BLOCKED_PROVIDER_CONTRACT")
                self.assertEqual([x[0] for x in f.calls], ["/api/sdk/agents/me", "/api/sdk/trades"])

    def test_venue_provider_shape_jwt_and_scope_fail_closed(self):
        p = self.f.portfolio
        with self.assertRaises(PolicyViolation):
            provider_url("/api/sdk/portfolio", {"venue":"kalshi"},portfolio=True)
        for query in ("venue=sim&venue=polymarket","venue=sim&%76enue=kalshi","venue=sim&wallet_address=no"):
            with self.assertRaises(PolicyViolation):
                _provider_https("GET","https://api.simmer.markets/api/sdk/portfolio?"+query,{},3,portfolio=True)
        for method,args,code in [(p.positions,{"venue":"kalshi"},"SCOPE_DENIED"),
             (p.jwt_only,{},"BLOCKED_AUTHORIZATION"),(p.jwt_only,{"agent_id":"other"},"SCOPE_DENIED"),
             (p.mixed_outcomes,{},"BLOCKED_PROVIDER_CONTRACT")]:
            with self.assertRaises(ProviderError) as err:
                method(**args)
            self.assertEqual(err.exception.code,code)
        self.assertFalse(self.f.calls)
        for row in (dict(POSITION,venue="kalshi"),dict(POSITION,agent_id="other"),dict(POSITION,shares_yes=-1)):
            self.f.payloads["/api/sdk/positions"]={"positions":[row]}
            with self.assertRaises(ProviderError):
                p.positions(venue="sim")

    def test_authorization_and_rate_limit_no_fallback(self):
        p = self.f.portfolio
        for _ in range(6):
            p.portfolio(venue="sim")
        with self.assertRaises(ProviderError) as error:
            p.portfolio(venue="sim")
        self.assertEqual(error.exception.code,"RATE_LIMITED")
        self.assertEqual(sum(r[0]=="/api/sdk/portfolio" for r in self.f.calls),6)
        for status,expected in [(401,"BLOCKED_AUTHORIZATION"),(403,"BLOCKED_AUTHORIZATION"),(429,"RATE_LIMITED")]:
            f = Fixture()
            f.payloads["/api/sdk/positions"]=HttpResponse(status,{"retry-after":"1"},b"")
            with self.assertRaises(ProviderError) as err:
                f.portfolio.positions(venue="sim")
            self.assertEqual(err.exception.code,expected)
            self.assertEqual(len(f.calls),2)

    def test_partial_and_full_sell_with_independent_snapshot_delta(self):
        with tempfile.TemporaryDirectory() as tmp:
            j=Journal(Path(tmp),"fixture",create=True)
            for close_all,qty,remaining in [(False,"2.25","2.25"),(True,"4.5","0")]:
                sent=[]
                key=f"request-test-close-{close_all}"
                sell=dict(market_id="market-a",side="yes",action="sell",venue="sim",
                          dry_run=False,shares=qty,idempotency_key=key)
                def respond(req):
                    wire=json.loads(req.content,parse_float=Decimal)
                    sent.append(wire)
                    return httpx.Response(200,json=dict(RECEIPT_BASE,trade_id="close-fill",dry_run=False,success=True,
                                   shares_sold=float(wire["shares"]),new_price=.6,fill_status="filled"))
                def attest(order, trade_id):
                    self.assertEqual(trade_id,"close-fill")
                    self.assertEqual(Decimal(POSITION["shares_yes"])-Decimal(remaining),Decimal(order.quantity))
                    return CashoutObservation(
                        PIN,safe_position_ref(PIN,"market-a","yes"),trade_id,"4.5",remaining,
                        "100","100.9","1","0.1",
                    )
                adapter=SimOrders(journal=j,pin=PIN,api_key=KEY,identity=lambda: self.f.payloads["/api/sdk/agents/me"],
                     permit=Order.parse(sell),post=SimPost(transport=httpx.MockTransport(respond)))
                close=SimClose(self.f.portfolio,adapter,observe_close=attest)
                args = dict(position_ref=safe_position_ref(PIN,"market-a","yes"),venue="sim",dry_run=False,
                            close_all=close_all,idempotency_key=key,shares=None if close_all else qty)
                result=close.call(**args)
                self.assertEqual(result["reconciliation"],"confirmed")
                self.assertEqual(result["legs"][0]["filled_shares"],qty)
                with self.assertRaises(AmbiguousOrder):
                    close.call(**args)
                self.assertEqual(len(sent),1)
                with self.assertRaises(ProviderError):
                    close.call(**dict(args,position_ref=safe_position_ref("other","market-a","yes")))

    def test_strategy_cashout_keeps_grant_and_specific_attestation(self):
        from time import time

        with tempfile.TemporaryDirectory() as tmp:
            journal = Journal(Path(tmp), PIN, create=True)
            now = int(time())
            grant_id = journal.issue_sim_strategy_grant(
                agent=PIN, strategy="strategy-a", market="market-a", side="yes",
                max_sell_shares="4.5", starts_at=now - 10, expires_at=now + 60,
            )
            position = safe_position_ref(PIN, "market-a", "yes")
            posts = []
            def respond(request):
                quantity = json.loads(request.content)["shares"]
                posts.append(quantity)
                return httpx.Response(200, json=dict(
                    RECEIPT_BASE, trade_id=f"strategy-close-{len(posts)}", dry_run=False, success=True,
                    shares_sold=quantity, new_price=.6, fill_status="filled",
                ))

            adapter = SimOrders.for_strategy(
                journal=journal, pin=PIN, api_key=KEY, strategy="strategy-a", grant_id=grant_id,
                identity=lambda: self.f.payloads["/api/sdk/agents/me"],
                post=SimPost(transport=httpx.MockTransport(respond)), attest=lambda *_: "a" * 64,
            )
            for close_all, shares, status in ((False, "1", "pending"), (True, None, "confirmed")):
                observer = None
                if close_all:
                    def observer(order, trade_id):
                        self.assertEqual(order.quantity, "4.5")
                        self.assertEqual(trade_id, "strategy-close-2")
                        return CashoutObservation(
                            PIN, position, trade_id, "4.5", "0", "100", "100.9", "1", "0.1",
                        )
                result = SimClose(self.f.portfolio, adapter, observe_close=observer).call(
                    position_ref=position, venue="sim", dry_run=False, close_all=close_all,
                    idempotency_key=f"strategy-close-{close_all}", shares=shares,
                )
                self.assertEqual(result["reconciliation"], status)
                claim = journal.sim_strategy_claim(result["legs"][0]["leg_ref"])
                self.assertEqual(claim["grant_id"], grant_id)
            self.assertEqual(posts, [1, 4.5])

    def test_strategy_cashout_is_stopped_by_halted_kill_switch_but_manual_is_not(self):
        # PR-A: the local automation kill switch stops strategy-grant cashouts
        # (SimClose -> SimOrders strategy lane) before journal and network,
        # while a manual SIM cashout keeps working with the switch HALTED.
        from time import time
        from simmer_master.execution.sim_kill_switch import AutomationKillSwitch

        position = safe_position_ref(PIN, "market-a", "yes")
        with tempfile.TemporaryDirectory() as tmp:
            switch = AutomationKillSwitch(Path(tmp) / "switch" / "sim-automation.json")
            self.assertEqual(switch.set(True), "HALTED")
            journal = Journal(Path(tmp), PIN, create=True)
            now = int(time())
            grant_id = journal.issue_sim_strategy_grant(
                agent=PIN, strategy="strategy-a", market="market-a", side="yes",
                max_sell_shares="4.5", starts_at=now - 10, expires_at=now + 60,
            )
            posts = []
            def respond(request):
                posts.append(json.loads(request.content))
                return httpx.Response(200, json=dict(
                    RECEIPT_BASE, trade_id=f"halt-close-{len(posts)}", dry_run=False, success=True,
                    shares_sold=posts[-1]["shares"], new_price=.6, fill_status="filled",
                ))
            strategy = SimOrders.for_strategy(
                journal=journal, pin=PIN, api_key=KEY, strategy="strategy-a", grant_id=grant_id,
                identity=lambda: self.f.payloads["/api/sdk/agents/me"],
                post=SimPost(transport=httpx.MockTransport(respond)), attest=lambda *_: "a" * 64,
                kill_switch=switch,
            )
            for close_all, shares in ((False, "1"), (True, None)):
                with patch.object(journal, "authorize_sim_strategy",
                                  side_effect=AssertionError("journal must not be touched")), \
                     patch.object(journal, "prepare", side_effect=AssertionError("no prepare")), \
                     self.assertRaises(ProviderError) as raised:
                    SimClose(self.f.portfolio, strategy).call(
                        position_ref=position, venue="sim", dry_run=False, close_all=close_all,
                        idempotency_key=f"halted-strategy-close-{close_all}", shares=shares,
                    )
                self.assertEqual((raised.exception.code, raised.exception.phase),
                                 ("POLICY_DENIED", "local_kill_switch"))
            self.assertEqual(posts, [])

            key = "halted-manual-close-0001"
            request = dict(market_id="market-a", side="yes", action="sell", venue="sim",
                           dry_run=False, shares="1", idempotency_key=key)
            manual = SimOrders(journal=journal, pin=PIN, api_key=KEY,
                               identity=lambda: self.f.payloads["/api/sdk/agents/me"],
                               permit=Order.parse(request),
                               post=SimPost(transport=httpx.MockTransport(respond)),
                               attest=lambda *_: "a" * 64, kill_switch=switch)
            result = SimClose(self.f.portfolio, manual).call(
                position_ref=position, venue="sim", dry_run=False, close_all=False,
                idempotency_key=key, shares="1",
            )
            self.assertEqual(result["state"], "submitted")
            self.assertEqual([(p["action"], p["venue"], p["shares"]) for p in posts],
                             [("sell", "sim", 1)])

            self.assertEqual(switch.set(False), "RUNNING")
            result = SimClose(self.f.portfolio, strategy).call(
                position_ref=position, venue="sim", dry_run=False, close_all=False,
                idempotency_key="resumed-strategy-close-01", shares="1",
            )
            self.assertEqual(result["state"], "submitted")
            self.assertEqual(len(posts), 2)

    def test_r09_cashout_exact_net_delta_and_ownership(self):
        ref = safe_position_ref(PIN, "market-a", "yes")
        obs = CashoutObservation(PIN, ref, "receipt-1", "4.5", "2.25",
                                 "100", "100.90000001", "1", "0.09999999")
        proof_args = dict(expected_scope=PIN, expected_position=ref, expected_receipt="receipt-1",
                          expected_before="4.50", expected_shares="2.25")
        result = reconcile_cashout(obs, **proof_args)
        self.assertRegex(result, r"^[a-f0-9]{64}$")
        self.assertEqual(result, reconcile_cashout(replace(obs,balance_before="100.00"), **proof_args))
        for bad in (replace(obs,scope="other"), replace(obs,receipt="receipt-2"),
                    replace(obs,position_after="2.25000001"), replace(obs,balance_after="100.9"),
                    replace(obs,fee_sim=None), replace(obs,gross_sim="2.26"),
                    replace(obs,position_before="4.6",position_after="2.35"),
                    replace(obs,position_ref=safe_position_ref(PIN,"market-a","no"))):
            with self.subTest(bad=bad), self.assertRaises(ProviderError):
                reconcile_cashout(bad, **proof_args)

    def test_cashout_digest_preserves_fine_precision_under_caller_context(self):
        ref = safe_position_ref(PIN, TRADE["market_id"], "yes")
        obs = CashoutObservation(PIN, ref, "receipt-1", "4.000000000001", "4",
                                 "100000000000000000000", "100000000000000000000.0000000000004",
                                 "0.0000000000005", "0.0000000000001")
        kwargs = dict(expected_scope=PIN, expected_position=ref, expected_receipt="receipt-1",
                      expected_before=obs.position_before, expected_shares="0.000000000001")
        normal = reconcile_cashout(obs, **kwargs)
        with localcontext() as context:
            context.prec = 2
            self.assertEqual(reconcile_cashout(obs, **kwargs), normal)

    def test_r09_generic_order_digest_cannot_confirm_cashout(self):
        ref = safe_position_ref(PIN,"market-a","yes")
        key = "r09-fixture-close-0001"
        request = dict(market_id="market-a",side="yes",action="sell",venue="sim",
                       dry_run=False,shares="1",idempotency_key=key)
        receipt = dict(RECEIPT_BASE,trade_id="fixture-r09-receipt",dry_run=False,success=True,
                       shares_sold=1,new_price=.6,fill_status="filled")
        with tempfile.TemporaryDirectory() as tmp:
            j=Journal(Path(tmp),"fixture",create=True)
            sent=[]
            def respond(req):
                sent.append(req)
                return httpx.Response(200,json=receipt)
            adapter=SimOrders(journal=j,pin=PIN,api_key=KEY,
                identity=lambda: self.f.payloads["/api/sdk/agents/me"],permit=Order.parse(request),
                post=SimPost(transport=httpx.MockTransport(respond)),attest=lambda *_: "a"*64)
            result=SimClose(self.f.portfolio,adapter).call(
                position_ref=ref,venue="sim",dry_run=False,close_all=False,
                idempotency_key=key,shares="1")
            leg=result["legs"][0]
            self.assertEqual((result["state"],result["reconciliation"]),("submitted","pending"))
            self.assertEqual(j.operation_status(leg["leg_ref"])["status"],"AMBIGUOUS")
            self.assertEqual(len(sent),1)

    def test_settlement_win_loss_void_and_no_double_or_inferred_credit(self):
        obs=SettlementObservation("scoped","fixture-1","yes","yes","2","0","100","102","2")
        for item in (obs,replace(obs,resolved_outcome="no",balance_after="100",payout="0"),
                     replace(obs,resolved_outcome="void",void_basis="1.25",balance_after="101.25",payout="1.25")):
            self.assertRegex(reconcile_settlement(item,expected_scope="scoped",observed_receipts=set()),r"^[a-f0-9]{64}$")
        for item,seen in [(obs,{"fixture-1"}),(replace(obs,position_after="1"),set()),
                          (replace(obs,resolved_outcome="void"),set()),(replace(obs,payout="3"),set())]:
            with self.assertRaises(ProviderError):
                reconcile_settlement(item,expected_scope="scoped",observed_receipts=seen)

    def test_mcp_sdk_stdio_and_declared_gates(self):
        run="""import socket
def blocked(*args, **kwargs):
    raise AssertionError("offline test: networking blocked")
socket.create_connection = socket.getaddrinfo = blocked
socket.socket.connect = socket.socket.connect_ex = blocked
import anyio
from pr07_portfolio_runtime_test import Fixture
from simmer_master.mcp_stdio import build_server,serve
f=Fixture()
from pr07_portfolio_runtime_test import TRADE
f.payloads["/api/sdk/trades"]=lambda query: (
    {"trades": [], "total_count": 2} if query.get("limit") == ["2"] else
    {"trades": [], "total_count": 0} if query.get("limit") == ["3"] else
    {"trades": [dict(TRADE, cost=None, shares=0)], "total_count": 1} if query.get("limit") == ["4"] else
    {"trades":[dict(TRADE,market_id="4571389a-1234-4067-8abc-123456789abc")],"total_count":1})
anyio.run(serve,build_server(f.reads,portfolio=f.portfolio))
"""
        root=Path(__file__).resolve().parents[1]
        spec=StdioServerParameters(command=sys.executable,args=["-c",run],
                        env={"PYTHONPATH":f"{root/'src'}:{root/'tests'}"})
        async def verify():
            with anyio.fail_after(15):
                async with stdio_client(spec) as (read,write):
                    async with ClientSession(read,write) as client:
                        await client.initialize()
                        self.assertTrue(set(PORTFOLIO_DISPATCH)<=set(t.name for t in (await client.list_tools()).tools))
                        for name,args in [("sm_positions",{"venue":"sim"}),("sm_positions_expiring",{}),
                                     ("sm_portfolio",{"venue":"sim"}),("sm_get_trades",{"venue":"sim","page_size":1}),
                                     ("sm_get_trades",{"venue":"sim","page_size":1,
                                         "since":"2025-12-31T23:59:55Z","until":"2026-01-01T00:00:05Z",
                                         "market_id":"4571389a-1234-4067-8abc-123456789abc"})]:
                            result=await client.call_tool(name,args)
                            self.assertFalse(result.is_error,(name,result.structured_content))
                            self.assertEqual(result.structured_content["provenance"],"fixture")
                        for limit, data_status, truncated in (
                            (2, "unverified", True), (3, "empty_documented", False),
                        ):
                            response = await client.call_tool("sm_get_trades", {"venue":"sim", "page_size":limit})
                            self.assertFalse(response.is_error, response.structured_content)
                            out = response.structured_content
                            self.assertEqual(out["provenance"], "fixture")
                            if truncated:
                                self.assertEqual((out["status"], out["complete"]), ("partial", False))
                            self.assertEqual(out["data"]["status"], data_status)
                            self.assertEqual(out["data"]["records"], [])
                            self.assertIs(out["data"]["page"]["truncated"], truncated)
                            self.assertIsNone(out["data"]["page"]["next_cursor"])
                        response=await client.call_tool("sm_get_trades", {"venue":"sim", "page_size":4})
                        self.assertFalse(response.is_error, response.structured_content)
                        fields={f["field_id"]:(f["kind"],f["value"])
                                for f in response.structured_content["data"]["records"][0]["fields"]}
                        self.assertEqual(fields["cost"], ("null", None))
                        self.assertEqual(fields["shares"], ("decimal", "0"))
                        for name,args,code in [
                              ("sm_get_agents_agent_id_sim_positions",{"agent_id":"other"},"SCOPE_DENIED"),
                              ("sm_get_user_sim_positions",{},"BLOCKED_AUTHORIZATION"),
                              ("sm_get_outcomes",{"skill":"fixture"},"BLOCKED_PROVIDER_CONTRACT"),
                              ("sm_get_trades",{"venue":"sim","since":"2025-12-31T23:59:55Z"},"VALIDATION_ERROR"),
                              ("sm_get_trades",{"venue":"sim","market_id":"not-a-uuid"},"VALIDATION_ERROR"),
                              ("sm_get_trades",{"venue":"sim","market_id":None},"VALIDATION_ERROR"),
                              ("sm_sim_close_position",dict(venue="sim",close_all=True,dry_run=False,
                                position_ref="fixture",idempotency_key="fixture-order-0001"),"BLOCKED_AUTHORIZATION")]:
                            error=await client.call_tool(name,args)
                            self.assertTrue(error.is_error,error.structured_content)
                            self.assertEqual(error.structured_content["error"]["code"],code)
        anyio.run(verify)

    @unittest.skipUnless(__import__("os").environ.get("SIMMER_SDK_RUNTIME_TEST")=="1","requires pinned SDK")
    def test_pinned_sdk_reads_use_same_scoped_rest_routes_in_fixtures(self):
        from os import environ
        from socket import socket
        from unittest.mock import patch
        from simmer_master.adapters.sdk_read import _installed_client
        upstream = _installed_client(Path(environ["SIMMER_SDK_SDIST"]))
        calls=[]
        def req(client, method, uri, **opts):
            self.assertEqual(method,"GET")
            self.assertEqual(opts["params"]["venue"],"sim")
            calls.append(uri)
            return self.f.payloads[uri]
        with patch.object(socket,"connect",side_effect=AssertionError("network forbidden")), \
                patch.object(upstream,"_request",req), \
                patch.object(upstream,"_verify_skill_integrity",return_value=None):
            sdk=upstream.readonly(api_key=KEY,venue="sim",_ignore_env_wallets=True,process_risk_alerts=False)
            try:
                self.assertEqual(Decimal(self.f.portfolio.portfolio(venue="sim")["sim"]["balance"]),
                                 Decimal(str(sdk.get_portfolio(venue="sim")["sim"]["balance"])))
                sdk_pos=sdk._get_api_positions(venue="sim")[0]
                our_pos=self.f.portfolio.positions(venue="sim")["positions"][0]
                self.assertEqual((sdk_pos.market_id,Decimal(str(sdk_pos.shares_yes))),
                                 (our_pos["market_id"],Decimal(our_pos["shares"])))
            finally:
                sdk._session.close()
        self.assertEqual(calls,["/api/sdk/portfolio","/api/sdk/positions"])
