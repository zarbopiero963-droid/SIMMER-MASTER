"""Native MCP entry point, with the final network hop replaced by a fixture."""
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
from simmer_master.sim_catalog_contract import SCAN_TOOL_NAME, TOOL_NAME
from test_sim_catalog_stdio import ENV, FIXTURE_SERVER


class SimCatalogScanMcpTests(unittest.TestCase):
    def test_native_scan_lists_only_opt_in_tool_and_reads_two_pages(self):
        with tempfile.TemporaryDirectory() as work:
            trace = Path(work) / "egress.json"
            server = FIXTURE_SERVER.replace("sim_catalog_page_enabled=True", "sim_catalog_scan_enabled=True")
            spec = StdioServerParameters(command=sys.executable, args=["-c", server, str(trace)], env=ENV)

            async def verify():
                with anyio.fail_after(15):
                    async with stdio_client(spec) as channels:
                        async with ClientSession(*channels) as client:
                            await client.initialize()
                            tools = {t.name: t for t in (await client.list_tools()).tools}
                            self.assertIn(SCAN_TOOL_NAME, tools)
                            self.assertNotIn(TOOL_NAME, tools)
                            self.assertNotIn("sm_sim_order", tools)
                            self.assertTrue(tools[SCAN_TOOL_NAME].annotations.read_only_hint)
                            validator = Draft202012Validator(tools[SCAN_TOOL_NAME].output_schema)
                            for bad in ({"venue": "sim"}, {"venue": "live", "max_pages": 2},
                                        {"venue": "sim", "max_pages": 21},
                                        {"venue": "sim", "max_pages": 2, "category": "sports"}):
                                response = await client.call_tool(SCAN_TOOL_NAME, bad)
                                self.assertTrue(response.is_error)
                                validator.validate(response.structured_content)
                            self.assertFalse(trace.exists())
                            response = await client.call_tool(SCAN_TOOL_NAME, {
                                "venue": "sim", "max_pages": 2, "limit": 1, "tags": "sports,new-taxonomy"})
                            self.assertFalse(response.is_error, response.structured_content)
                            body = response.structured_content
                            validator.validate(body)
                            self.assertEqual(json.loads(response.content[0].text), body)
                            self.assertIs(body["complete"], False)
                            data = body["data"]
                            self.assertIs(data["snapshot_attested"], False)
                            self.assertEqual(data["observed_market_count"], 2)
                            self.assertEqual([x["market_id"] for x in data["observed_markets"]], ["row-0", "row-1"])
                            self.assertEqual(data["observed_events"][0]["event_id"], "event-42")
                            self.assertEqual(data["observed_tags"], [{"tag": "provider-group", "market_count": 2}, {"tag": "sport-without-taxonomy", "market_count": 2}])
                            self.assertEqual((data["next_offset"], data["stop_reason"]), (2, "page_budget"))
                            self.assertIs(data["provider_cap_observed"], True)
                            self.assertNotIn("must-not-leak", str(body))
            anyio.run(verify)
            calls = json.loads(trace.read_text())
            self.assertEqual([x[0] for x in calls], ["/api/sdk/agents/me", "/api/sdk/markets"] * 2)
            for i, index in enumerate((1, 3)):
                self.assertEqual(calls[index][1], {
                    "venue": ["sim"], "limit": ["1"], "offset": [str(i)], "tags": ["sports,new-taxonomy"]})

    def test_scan_not_exposed_by_default_or_on_http(self):
        reads = SimmerRestReads(transport=lambda *args: None, catalog_enabled=True)
        with self.assertRaises(ValueError):
            build_server(reads, gateway_transport="streamable-http", sim_catalog_scan_enabled=True)
        with self.assertRaises(ValueError):
            build_server(reads, sim_catalog_scan_enabled="true")

        async def verify(work, scan):
            args = ["-m", "simmer_master.mcp_stdio", "--build-sha", "a" * 40, "--evidence-dir", work]
            if scan:
                args.append("--sim-catalog-scan")
            with anyio.fail_after(15):
                async with stdio_client(StdioServerParameters(command=sys.executable, args=args, env=ENV)) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize()
                        tools = {x.name for x in (await client.list_tools()).tools}
                        if scan:
                            result = await client.call_tool(SCAN_TOOL_NAME, {"venue": "sim", "max_pages": 1})
                            self.assertEqual(result.structured_content["error"]["code"], "BLOCKED_AUTHORIZATION")
                        return tools
        with tempfile.TemporaryDirectory() as work:
            self.assertEqual(anyio.run(verify, work, True) - anyio.run(verify, work, False), {SCAN_TOOL_NAME})
