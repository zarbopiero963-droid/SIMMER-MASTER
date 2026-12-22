"""Public venue book using native STDIO with both HTTP transports stubbed."""
from pathlib import Path
import tempfile
import unittest
import sys
import anyio
from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_sim_catalog_stdio import ENV
from simmer_master.sim_catalog_venue_book_contract import MONETARY_PROJECTION, PROJECTION, TOOL_NAME

SERVER = """import anyio,sys
from pathlib import Path
from unittest.mock import patch
from test_sim_catalog_venue_book import fixture, RESULT
from simmer_master.mcp_stdio import build_server,serve

scope,calls=fixture()
marker=Path(sys.argv[1])
def read(*,yes_token,no_token):
    assert (yes_token,no_token)==("666101","666102")
    marker.write_text(str(len(calls)))
    return RESULT
with patch("simmer_master.sim_catalog_venue_book.read_binary_books",read):
    anyio.run(serve,build_server(scope._client,sim_venue_book_enabled=True))
"""


class TestVenueStdio(unittest.TestCase):
    def test_native_book_scoped_and_off_by_default(self):
        with tempfile.TemporaryDirectory() as work:
            marker=Path(work)/"public"
            async def verify():
                local=StdioServerParameters(command=sys.executable,args=["-c",SERVER,str(marker)],env=ENV)
                with anyio.fail_after(15):
                    async with stdio_client(local) as channels:
                        async with ClientSession(*channels) as client:
                            await client.initialize()
                            names={t.name:t for t in (await client.list_tools()).tools}
                            self.assertNotIn("sm_sim_order",names)
                            self.assertNotIn("sm_venue_order_book",names)
                            t=names[TOOL_NAME]
                            self.assertTrue(t.annotations.read_only_hint)
                            q={"venue":"sim","market_id":"known"}
                            for args in ({**q,"venue":"polymarket"},{**q,"token_id":"override"}):
                                self.assertTrue((await client.call_tool(t.name,args)).is_error)
                            self.assertFalse(marker.exists())
                            response=await client.call_tool(t.name,q)
                            self.assertFalse(response.is_error,response.structured_content)
                            out=response.structured_content
                            Draft202012Validator(t.output_schema).validate(out)
                            self.assertEqual(marker.read_text(),"3")
                            self.assertFalse(out["complete"])
                            self.assertEqual(out["data"]["source"],"polymarket_clob_public_book")
                            self.assertEqual([x["outcome"] for x in out["data"]["books"]],["YES","NO"])
                            self.assertNotIn("666101",str(out))
                            model=await client.call_tool(t.name,{**q,"hypothetical":{
                                "outcome":"YES","book_side":"asks","stake_unit":"shares","stake":"2"}})
                            self.assertFalse(model.is_error,model.structured_content)
                            Draft202012Validator(t.output_schema).validate(model.structured_content)
                            self.assertEqual(model.structured_content["data"]["hypothetical"]["status"],"MODELLED_PARTIAL")
                            self.assertEqual(model.structured_content["data"]["schema_id"],PROJECTION)
                            money=await client.call_tool(t.name,{**q,"hypothetical":{
                                "outcome":"YES","book_side":"asks","stake_unit":"shares","stake":"2",
                                "include_monetary":True}})
                            self.assertFalse(money.is_error,money.structured_content)
                            out=money.structured_content
                            Draft202012Validator(t.output_schema).validate(out)
                            self.assertEqual(out["data"]["schema_id"],MONETARY_PROJECTION)
                            self.assertIsNone(out["data"]["hypothetical"]["monetary"]["fee"])
                    base=StdioServerParameters(command=sys.executable,args=["-m","simmer_master.mcp_stdio",
                        "--build-sha","a"*40,"--evidence-dir",str(Path(work)/"ev")],env=ENV)
                    async with stdio_client(base) as channels:
                        async with ClientSession(*channels) as client:
                            await client.initialize()
                            self.assertNotIn(TOOL_NAME,{t.name for t in (await client.list_tools()).tools})
            anyio.run(verify)
