"""Offline selected-market and price contracts. No real network or funds."""
from datetime import datetime, timedelta, timezone
import sys
import unittest
from pathlib import Path

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from jsonschema import Draft202012Validator

from hard import test_score_provider_read as checks
from hard.test_score_provider_read import EXPECTED, IDS, fixture
from pr04_catalog_runtime_test import FixtureReads
from simmer_master.catalog import CatalogReads
from simmer_master.rest_reads import ProviderError


class MarketBoundary(unittest.TestCase):
    def score_fixture(self):
        rows = fixture()
        for row in rows["markets"]:
            row["import_source"] = "polymarket"
        return rows

    def test_selected_no_completeness_or_fallback(self):
        for venue, expected_code in (("kalshi", "SCOPE_DENIED"), ("sim", "VALIDATION_ERROR")):
            reader, calls = checks.ScoreProviderRead().make_reader(self.score_fixture())
            with self.assertRaises(ProviderError) as err:
                reader.catalog(event_id=EXPECTED, market_ids=IDS, only_complete=False, venue=venue)
            self.assertEqual(err.exception.code, expected_code)
            self.assertEqual(len(calls), 2 if venue == "kalshi" else 0)
        reader, calls = checks.ScoreProviderRead().make_reader(self.score_fixture())
        with self.assertRaises(ProviderError) as err:
            reader.catalog(event_id=EXPECTED, market_ids=IDS)
        self.assertEqual(err.exception.code, "BLOCKED_PROVIDER_CONTRACT")
        self.assertEqual(calls, [])
        out = reader.catalog(event_id=EXPECTED, market_ids=IDS, only_complete=False, venue="polymarket")
        self.assertEqual([x["record_id"] for x in out["records"]], ["m1", "m2"])
        self.assertIn("NOT_ESTABLISHED", str(out))
        self.assertNotIn("price", str(out))

    def test_quote_requires_fresh_consistent_timestamp_and_scope(self):
        f = FixtureReads()
        now = datetime(2026, 12, 4, tzinfo=timezone.utc)
        cat = CatalogReads(f.client, clock=lambda: now)
        path = "/api/sdk/markets/m1/executable-price"
        valid = dict(success=True, price=.71, quote_ts=(now-timedelta(seconds=5)).isoformat(),
                     quote_age_seconds=5, market_id="m1", side="no", action="buy")
        f.payloads[path] = valid
        ok = cat.price(market_id="m1", side="no", action="buy")
        self.assertEqual([x["unit"] for x in ok["records"][0]["fields"]],
                         ["unit_fraction", None, "seconds"])
        for bad, code in (
            ({"quote_age_seconds":None}, "BLOCKED_PROVIDER_CONTRACT"),
            ({"quote_age_seconds":True}, "BLOCKED_PROVIDER_CONTRACT"),
            ({"quote_age_seconds":31}, "BLOCKED_PROVIDER_CONTRACT"),
            ({"quote_age_seconds":25}, "BLOCKED_PROVIDER_CONTRACT"),
            ({"quote_ts":None}, "BLOCKED_PROVIDER_CONTRACT"),
            ({"quote_ts":(now+timedelta(seconds=1)).isoformat()}, "BLOCKED_PROVIDER_CONTRACT"),
            ({"quote_ts":(now-timedelta(seconds=31)).isoformat()}, "BLOCKED_PROVIDER_CONTRACT"),
            ({"market_id":"m2"}, "SCOPE_DENIED"),
            ({"action":"sell"}, "SCOPE_DENIED"),
            ({"side":"yes"}, "SCOPE_DENIED"),
        ):
            f.calls.clear()
            f.payloads[path] = valid | bad
            with self.subTest(bad=bad), self.assertRaises(ProviderError) as err:
                cat.price(market_id="m1", side="no", action="buy")
            self.assertEqual(err.exception.code, code)
            self.assertEqual(len(f.calls), 2)

    def test_executable_quote_never_relabels_an_explicit_different_venue(self):
        f = FixtureReads()
        now = datetime(2026, 12, 4, tzinfo=timezone.utc)
        cat = CatalogReads(f.client, clock=lambda: now)
        path = "/api/sdk/markets/m1/executable-price"
        valid = dict(success=True, price=.71, quote_ts=now.isoformat(), quote_age_seconds=0)
        expected = [("/api/sdk/agents/me", {}, True),
                    (path, {"side": ["no"], "action": ["sell"], "apply_buffer": ["false"]}, True)]
        for patch in ({}, {"venue": "polymarket"}):
            f.calls.clear()
            f.payloads[path] = valid | patch
            result = cat.price(market_id="m1", side="no", action="sell", apply_buffer=False)
            self.assertEqual(result["schema_id"], "polymarket-executable-quote")
            self.assertEqual(result["records"][0]["fields"][0]["value"], "0.71")
            self.assertEqual(f.calls, expected)
        for venue in ("sim", "kalshi", None, True):
            with self.subTest(venue=venue):
                f.calls.clear()
                f.payloads[path] = valid | {"venue": venue}
                with self.assertRaises(ProviderError) as err:
                    cat.price(market_id="m1", side="no", action="sell", apply_buffer=False)
                self.assertEqual(err.exception.code, "SCOPE_DENIED")
                self.assertEqual(f.calls, expected)

    def test_stdio_quote_rejects_contradictory_venue_and_keeps_fixture_provenance(self):
        root = Path(__file__).resolve().parents[1]
        code = """
import anyio
from datetime import datetime, timezone
from pr04_catalog_runtime_test import FixtureReads
from simmer_master.catalog import CatalogReads
from simmer_master.mcp_stdio import build_server, serve
fixed = datetime(2026, 12, 4, tzinfo=timezone.utc)
f = FixtureReads()
f.payloads["/api/sdk/markets/m1/executable-price"] = lambda q: dict(
    success=True, price=.71, quote_ts=fixed.isoformat(), quote_age_seconds=0,
    venue="polymarket" if q.get("apply_buffer") == ["true"] else "sim")
anyio.run(serve, build_server(f.client, catalog=CatalogReads(f.client, clock=lambda: fixed)))
"""
        async def go():
            spec = StdioServerParameters(command=sys.executable, args=["-c", code],
                env={"PYTHONPATH": f"{root/'src'}:{root/'tests'}"})
            async with stdio_client(spec) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    name = "sm_get_markets_market_id_executable_price"
                    args = {"market_id": "m1", "side": "no", "action": "sell"}
                    ok = await session.call_tool(name, args | {"apply_buffer": True})
                    self.assertFalse(ok.is_error, ok.structured_content)
                    self.assertEqual(ok.structured_content["provenance"], "fixture")
                    self.assertEqual(ok.structured_content["status"], "partial")
                    self.assertFalse(ok.structured_content["complete"])
                    refused = await session.call_tool(name, args | {"apply_buffer": False})
                    self.assertTrue(refused.is_error, refused.structured_content)
                    self.assertEqual(refused.structured_content["error"]["code"], "SCOPE_DENIED")
        async def bounded():
            with anyio.fail_after(10):
                await go()
        anyio.run(bounded)

    def test_stdio_selected_score_is_partial_and_has_no_execution(self):
        root = Path(__file__).resolve().parents[1]
        code = """
import anyio
from hard.test_score_provider_read import ScoreProviderRead, fixture
from simmer_master.mcp_stdio import build_server, serve
score, _ = ScoreProviderRead().make_reader(fixture())
anyio.run(serve, build_server(score.base.client, catalog=score.base, score_catalog=score))
"""
        async def go():
            spec = StdioServerParameters(command=sys.executable,args=["-c",code],
                env={"PYTHONPATH": f"{root/'src'}:{root/'tests'}"})
            with anyio.fail_after(10):
                async with stdio_client(spec) as (read,write):
                    async with ClientSession(read,write) as session:
                        await session.initialize()
                        tools={t.name:t for t in (await session.list_tools()).tools}
                        name="sm_correct_score_catalog"
                        self.assertIn("market_ids", tools[name].input_schema["required"])
                        self.assertNotIn("sm_dutching_preview", tools)
                        self.assertNotIn("sm_sim_order", tools)
                        out=await session.call_tool(name, {"event_id":EXPECTED,"market_ids":IDS,"only_complete":False})
                        self.assertFalse(out.is_error, out.structured_content)
                        self.assertEqual(out.structured_content["status"],"partial")
                        self.assertEqual(out.structured_content["provenance"],"fixture")
                        self.assertFalse(out.structured_content["complete"])
                        Draft202012Validator(tools[name].output_schema).validate(out.structured_content)
                        denied=await session.call_tool(name, {"event_id":EXPECTED,"market_ids":IDS})
                        self.assertTrue(denied.is_error)
                        self.assertEqual(denied.structured_content["error"]["code"], "BLOCKED_PROVIDER_CONTRACT")
        anyio.run(go)
