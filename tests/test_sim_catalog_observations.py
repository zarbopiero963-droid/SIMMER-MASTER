"""Native STDIO observation contract with an exact final-wire fixture."""
from pathlib import Path
import tempfile
import unittest
import json
import sys

import anyio
from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from test_sim_catalog_stdio import ENV, FIXTURE_SERVER
from simmer_master.mcp_stdio import build_server
from simmer_master.rest_reads import SimmerRestReads
from simmer_master.sim_catalog_contract import OBSERVATION_TOOL_NAME

SERVER = FIXTURE_SERVER.replace("sim_catalog_page_enabled=True", "sim_market_observation_enabled=True").replace(
    'data={"markets":[{**ROW,**metadata,"id":"row-"+offset,"provider_account_ref":"must-not-leak"}],\n'
    '              "total":1000, "truncated":True, "capped_at_limit":True}',
    'assert query == {"venue":["sim"],"limit":["1"],"offset":["0"],"tradeable_only":["false"],"ids":query["ids"]}\n'
    '        items=[{**ROW,"id":"good"}] if query["ids"]==["good"] else []\n'
    '        data={"markets":items,"total":len(items)}').replace(
    '    else:\n        raise AssertionError("Unexpected egress")',
    '    elif target.path == "/api/sdk/markets/good" and not query:\n'
    '        data={"market":{**ROW,"id":"good","external_price_yes":0.55,"_private":"do-not-pass"}}\n'
    '    elif target.path == "/api/sdk/markets/good/history" and query == {"hours":["6"],"interval":["15"]}:\n'
    '        data={"market_id":"good","interval_minutes":15,"points":[{"timestamp":"2026-01-01 10:00:00",'
    '"price_yes":0.4,"price_no":0.57}]}\n'
    '    else:\n        raise AssertionError("Unexpected egress")')


class ObservationTest(unittest.TestCase):
    def test_native_scope_and_history(self):
        with tempfile.TemporaryDirectory() as work:
            trace = Path(work)/"egress.json"
            spec = StdioServerParameters(command=sys.executable, args=["-c", SERVER, str(trace)], env=ENV)

            async def verify():
                with anyio.fail_after(15):
                    async with stdio_client(spec) as channels:
                        async with ClientSession(*channels) as client:
                            await client.initialize()
                            names = {t.name:t for t in (await client.list_tools()).tools}
                            t = names[OBSERVATION_TOOL_NAME]
                            self.assertTrue(t.annotations.read_only_hint)
                            self.assertNotIn("sm_sim_order",names)
                            self.assertNotIn("sm_get_markets_market_id_executable_price",names)
                            validator=Draft202012Validator(t.output_schema)
                            q={"venue":"sim","market_id":"good","view":"detail"}
                            for args in ({**q,"venue":"live"}, {**q,"market_id":"../good"}, {**q,"hours":6}):
                                result=await client.call_tool(t.name,args)
                                self.assertTrue(result.is_error)
                            self.assertFalse(trace.exists())
                            missing=await client.call_tool(t.name,{**q,"market_id":"missing"})
                            self.assertEqual(missing.structured_content["error"]["code"],"SCOPE_DENIED")
                            self.assertEqual(len(json.loads(trace.read_text())),2)
                            detail=await client.call_tool(t.name,q)
                            self.assertFalse(detail.is_error, detail.structured_content)
                            validator.validate(detail.structured_content)
                            m=detail.structured_content["data"]["market"]
                            self.assertEqual((m["id"],m["external_price_yes"]),("good",0.55))
                            self.assertNotIn("_private",m)
                            meta=detail.structured_content["data"]["acquisition"]
                            self.assertFalse(meta["gateway_time_is_provider_time"])
                            self.assertEqual(meta["market_clock_basis"],"unavailable")
                            self.assertEqual(meta["market_id"],"good")
                            self.assertIn({"field":"external_price_yes","unit":"unit_claim_price_fraction",
                                           "kind":"provider_reported","outcome":"YES"},meta["fields"])
                            history=await client.call_tool(t.name,{**q,"view":"external_price_history","hours":6})
                            self.assertFalse(history.is_error, history.structured_content)
                            validator.validate(history.structured_content)
                            data=history.structured_content["data"]
                            self.assertEqual((data["price_origin"],data["observation_status"]),
                                             ("provider_external_price_history","observed"))
                            self.assertEqual((data["points"][0]["price_yes"],data["points"][0]["price_no"]),(.4,.57))
                            self.assertEqual(data["timestamp_basis"], "provider_offset_not_attested")
                            self.assertFalse(history.structured_content["complete"])
                            meta=data["acquisition"]
                            self.assertEqual(meta["market_clock_basis"],"provider_offset_not_attested")
                            self.assertEqual([x["outcome"] for x in meta["fields"]],["YES","NO"])
            anyio.run(verify)
            calls=json.loads(trace.read_text())
            self.assertEqual([x[0] for x in calls], [
                "/api/sdk/agents/me","/api/sdk/markets",
                "/api/sdk/agents/me","/api/sdk/markets","/api/sdk/markets/good",
                "/api/sdk/agents/me","/api/sdk/markets","/api/sdk/markets/good/history"])
            self.assertEqual(calls[-1][1],{"hours":["6"],"interval":["15"]})

    def test_http_and_unscoped_client_rejected(self):
        for transport,enabled in (("streamable-http",True),("stdio",False)):
            reads=SimmerRestReads(transport=lambda *x: None,catalog_enabled=enabled)
            with self.assertRaises((ValueError,RuntimeError)):
                build_server(reads, gateway_transport=transport, sim_market_observation_enabled=True)
