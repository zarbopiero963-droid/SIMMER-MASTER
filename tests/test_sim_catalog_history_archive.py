"""Private archive boundary fixtures; native range must have no provider egress."""
from pathlib import Path
import tempfile
import unittest
import sys
import anyio
from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from test_sim_catalog_stdio import ENV
from simmer_master.sim_catalog_history_store import PRICE_CIVIL, SimCatalogHistoryStore
from simmer_master.sim_catalog_history_archive import SimCatalogHistoryArchive
from simmer_master.sim_catalog_contract import HISTORY_ARCHIVE_TOOL


class HistoryArchiveTests(unittest.TestCase):
    def test_native_local_range_no_network_and_receipt_overlap(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)/"private"
            folder.mkdir(mode=0o700)
            arch = SimCatalogHistoryArchive(SimCatalogHistoryStore(folder))
            kwargs={"view":"external_price_history","catalogue_scope":"explicit_sim_id",
                    "price_origin":"provider_external_price_history","market_id":"book-test",
                    "observation_status":"observed","timestamp_basis":"provider_offset_not_attested",
                    "interval_minutes":60,"provider_points_received":1,
                    "points":[{"timestamp":"2026-01-03 10:00:00","price_yes":0.4,"price_no":0.55}],
                    "acquisition":{"source":"simmer_rest","market_id":"book-test",
                                   "gateway_read_at_utc":"2026-01-03T11:00:00Z"}}
            self.assertIn("1 new", arch.capture(kwargs, "sha256:" + "a"*64))
            self.assertIn("0 new", arch.capture(kwargs, "sha256:" + "b"*64))
            self.assertIn("No local", arch.capture({**kwargs, "observation_status":"output_truncated"},
                                                        "sha256:" + "c"*64))
            args=["-m","simmer_master.mcp_stdio","--build-sha","a"*40,"--evidence-dir",str(Path(work)/"ev"),
                  "--sim-market-history-dir",str(folder)]
            async def verify():
                spec=StdioServerParameters(command=sys.executable,args=args,env=ENV)
                with anyio.fail_after(15):
                    async with stdio_client(spec) as channels:
                        async with ClientSession(*channels) as client:
                            await client.initialize()
                            names={t.name:t for t in (await client.list_tools()).tools}
                            self.assertNotIn("sm_sim_market_observation",names)
                            self.assertNotIn("sm_sim_order",names)
                            t=names[HISTORY_ARCHIVE_TOOL]
                            self.assertTrue(t.annotations.read_only_hint)
                            q={"dataset":PRICE_CIVIL,"market_id":"book-test","interval_minutes":60,
                               "start":"2026-01-03 00:00:00","end":"2026-01-04 00:00:00"}
                            response=await client.call_tool(t.name,q)
                            self.assertFalse(response.is_error,response.structured_content)
                            out=response.structured_content
                            Draft202012Validator(t.output_schema).validate(out)
                            self.assertEqual((out["source"],out["provenance"]),("project","derived"))
                            self.assertFalse(out["complete"])
                            data=out["data"]
                            self.assertIsNone(data["scope_venue"])
                            self.assertEqual(len(data["observations"]),1)
                            self.assertEqual(data["observations"][0]["receipt_count"],2)
                            self.assertEqual(data["observations"][0]["point"]["timestamp"],kwargs["points"][0]["timestamp"])
                            self.assertFalse(data["provider_coverage_attested"])
                            wrong=await client.call_tool(t.name,{**q,"start":"2026-01-03T00:00:00Z"})
                            self.assertTrue(wrong.is_error)
            anyio.run(verify)
