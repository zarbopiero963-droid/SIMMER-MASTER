"""Opt-in native MCP STDIO catalogue; final HTTPS hop replaced by a deny fixture."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

import anyio
from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from simmer_master.mcp_stdio import build_server
from simmer_master.rest_reads import SimmerRestReads
from simmer_master.sim_catalog_contract import TOOL_NAME

ROOT = Path(__file__).resolve().parents[1]
ENV = {"PYTHONPATH": f"{ROOT/'src'}:{ROOT/'tests'}", "PYTHONDONTWRITEBYTECODE": "1"}
FIXTURE_SERVER = """import anyio, json, sys
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from simmer_master.mcp_stdio import build_server, serve
from simmer_master.rest_reads import SimmerRestReads, _provider_https, HttpResponse
from test_sim_catalog_scope import ROW, AGENT

calls=[]
def trace(method, url, headers, timeout):
    return _provider_https(method, url, headers, timeout, catalog=True)

async def wire(method, url, headers, timeout, proxy, public):
    target=urlsplit(url)
    assert method == "GET" and target.scheme == "https" and target.netloc == "api.simmer.markets"
    assert proxy is None and not public and headers["Authorization"] == "Bearer fixture-key"
    query = parse_qs(target.query)
    calls.append((target.path, query))
    if target.path == "/api/sdk/agents/me" and not query:
        data={"agent_id": AGENT, "real_trading_enabled":True}
    elif target.path == "/api/sdk/markets" and query.get("venue")==["sim"]:
        offset=query["offset"][0]
        metadata = ({"external_price_yes":0, "volume_24h":None, "seconds_to_resolution":-7.25}
                    if offset=="0" else {"volume_24h":120.5, "seconds_to_resolution":0})
        data={"markets":[{**ROW,**metadata,"id":"row-"+offset,"provider_account_ref":"must-not-leak"}],
              "total":1000, "truncated":True, "capped_at_limit":True}
    else:
        raise AssertionError("Unexpected egress")
    Path(sys.argv[1]).write_text(json.dumps(calls),encoding="utf-8")
    return HttpResponse(200, {"content-type": "application/json"},json.dumps(data).encode())

reads=SimmerRestReads(transport=trace,catalog_enabled=True,api_key="fixture-key",authorised_sim_agent_id=AGENT)
with patch("simmer_master.rest_reads._read_with_deadline", wire):
    anyio.run(serve,build_server(reads,sim_catalog_page_enabled=True))
"""


class SimCatalogMcpTests(unittest.TestCase):
    def test_native_mcp_discovery_exact_sim_paging_and_filter_egress(self):
        with tempfile.TemporaryDirectory() as work:
            trace = Path(work)/"egress.json"
            spec = StdioServerParameters(command=sys.executable, args=["-c", FIXTURE_SERVER, str(trace)], env=ENV)

            async def verify():
                with anyio.fail_after(15):
                    async with stdio_client(spec) as (read, write):
                        async with ClientSession(read, write) as client:
                            await client.initialize()
                            tools = {t.name: t for t in (await client.list_tools()).tools}
                            self.assertIn(TOOL_NAME, tools)
                            self.assertNotIn("sm_market_catalog", tools)
                            self.assertNotIn("sm_sim_order", tools)
                            self.assertTrue(tools[TOOL_NAME].annotations.read_only_hint)
                            validator = Draft202012Validator(tools[TOOL_NAME].output_schema)
                            for args in ({}, {"venue":"LIVE"}, {"venue":"SIM"}, {"venue":"polymarket"},
                                         {"venue":"simmer"}, {"venue":"sim","mode":"LIVE"},
                                         {"venue":"sim","category":"sports"}, {"venue":"sim","limit":501}):
                                result = await client.call_tool(TOOL_NAME, args)
                                self.assertTrue(result.is_error)
                                validator.validate(result.structured_content)
                                self.assertEqual(result.structured_content["error"]["code"], "VALIDATION_ERROR")
                            self.assertFalse(trace.exists())
                            for args, row, next_offset in [
                                ({"venue":"sim","limit":1}, "row-0", 1),
                                ({"venue":"sim","limit":1,"offset":1,"tags":"sports,new-taxonomy",
                                  "tradeable_only":False}, "row-1", 2),
                            ]:
                                result = await client.call_tool(TOOL_NAME, args)
                                self.assertFalse(result.is_error, result.structured_content)
                                body = result.structured_content
                                validator.validate(body)
                                self.assertEqual(json.loads(result.content[0].text), body)
                                self.assertEqual(body["provenance"], "fixture")
                                self.assertEqual(body["status"], "partial")
                                self.assertIs(body["complete"], False)
                                self.assertNotIn("must-not-leak", str(body))
                                data = body["data"]
                                self.assertEqual(data["schema_id"], "sim-catalog-page-v1")
                                market, = data["markets"]
                                self.assertEqual(market["id"], row)
                                self.assertEqual(market["event_id"], "event-42")
                                self.assertEqual(market["outcome_name"], "Option A")
                                self.assertIn("provider-group", market["tags"])
                                if row == "row-0":
                                    self.assertEqual(market["external_price_yes"], 0)
                                    self.assertIsNone(market["volume_24h"])
                                    self.assertEqual(market["seconds_to_resolution"], -7.25)
                                else:
                                    self.assertNotIn("external_price_yes", market)
                                    self.assertEqual(market["volume_24h"], 120.5)
                                    self.assertEqual(market["seconds_to_resolution"], 0)
                                self.assertNotIn("currency", market)
                                self.assertNotIn("liquidity", market)
                                self.assertEqual(data["page"]["status"], "capped_window")
                                self.assertEqual(data["page"]["next_offset"], next_offset)
            anyio.run(verify)
            self.assertEqual(json.loads(trace.read_text()), [
                ["/api/sdk/agents/me", {}],
                ["/api/sdk/markets", {"venue":["sim"],"limit":["1"],"offset":["0"]}],
                ["/api/sdk/agents/me", {}],
                ["/api/sdk/markets", {"venue":["sim"],"limit":["1"],"offset":["1"],
                                      "tags":["sports,new-taxonomy"],"tradeable_only":["false"]}],
            ])

    def test_native_mcp_exact_lookup(self):
        with tempfile.TemporaryDirectory() as work:
            trace = Path(work) / "egress.json"
            fixture = FIXTURE_SERVER.replace('"total":1000, "truncated":True, "capped_at_limit":True',
                                             '"total":1')
            spec = StdioServerParameters(command=sys.executable, args=["-c", fixture, str(trace)], env=ENV)

            async def verify():
                with anyio.fail_after(15):
                    async with stdio_client(spec) as channels:
                        async with ClientSession(*channels) as client:
                            await client.initialize()
                            t = next(t for t in (await client.list_tools()).tools if t.name == TOOL_NAME)
                            invalid = await client.call_tool(t.name, {"venue":"sim","ids":["row-0", "row-0"]})
                            self.assertTrue(invalid.is_error)
                            self.assertFalse(trace.exists())
                            result = await client.call_tool(t.name, {"venue":"sim","ids":["missing","row-0"],"limit":2})
                            self.assertFalse(result.is_error, result.structured_content)
                            body = result.structured_content
                            Draft202012Validator(t.output_schema).validate(body)
                            self.assertFalse(body["complete"])
                            self.assertEqual(body["data"]["id_lookup"], {"requested_ids":["missing","row-0"],
                                                                         "not_returned_ids": ["missing"]})
            anyio.run(verify)
            self.assertEqual(json.loads(trace.read_text())[-1], ["/api/sdk/markets",
                {"venue":["sim"],"limit":["2"],"offset":["0"],"ids":["missing,row-0"]}])

    def test_cli_default_and_opt_in_discovery_without_credentials(self):
        with tempfile.TemporaryDirectory() as work:
            async def names(opt_in):
                args = ["-m", "simmer_master.mcp_stdio", "--build-sha", "a" * 40, "--evidence-dir", work]
                if opt_in:
                    args.append("--sim-catalog-page")
                with anyio.fail_after(15):
                    async with stdio_client(StdioServerParameters(command=sys.executable,args=args,env=ENV)) as channels:
                        async with ClientSession(*channels) as client:
                            await client.initialize()
                            result = {t.name for t in (await client.list_tools()).tools}
                            if opt_in:
                                blocked = await client.call_tool(TOOL_NAME, {"venue":"sim"})
                                self.assertEqual(blocked.structured_content["error"]["code"], "BLOCKED_AUTHORIZATION")
                            return result
            base = anyio.run(names, False)
            extended = anyio.run(names, True)
            self.assertEqual(extended - base, {TOOL_NAME})
            self.assertEqual(base - extended, set())
            self.assertNotIn("sm_market_catalog", extended)

    def test_opt_in_not_available_on_http_or_unscoped_reads(self):
        for catalog, transport in ((True, "streamable-http"), (False, "stdio")):
            with self.assertRaises((ValueError, RuntimeError)):
                build_server(SimmerRestReads(transport=lambda *args: None, catalog_enabled=catalog),
                             gateway_transport=transport, sim_catalog_page_enabled=True)
