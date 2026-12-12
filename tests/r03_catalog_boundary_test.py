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
                        self.assertIn("market_ids", tools[name].inputSchema["required"])
                        self.assertNotIn("sm_dutching_preview", tools)
                        self.assertNotIn("sm_sim_order", tools)
                        out=await session.call_tool(name, {"event_id":EXPECTED,"market_ids":IDS,"only_complete":False})
                        self.assertFalse(out.isError, out.structuredContent)
                        self.assertEqual(out.structuredContent["status"],"partial")
                        self.assertEqual(out.structuredContent["provenance"],"fixture")
                        self.assertFalse(out.structuredContent["complete"])
                        Draft202012Validator(tools[name].outputSchema).validate(out.structuredContent)
                        denied=await session.call_tool(name, {"event_id":EXPECTED,"market_ids":IDS})
                        self.assertTrue(denied.isError)
                        self.assertEqual(denied.structuredContent["error"]["code"], "BLOCKED_PROVIDER_CONTRACT")
        anyio.run(go)
