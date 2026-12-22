"""Local native MCP recovery, with upstream replaced by an exact GET fixture."""
from pathlib import Path
import tempfile
import unittest
import json
import sys

import anyio
from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from simmer_master.mcp_stdio import _load_recovery_key, build_server
from simmer_master.rest_reads import SimmerRestReads
from simmer_master.sim_catalog_contract import RECOVERY_TOOL_NAME
from test_sim_catalog_stdio import ENV, FIXTURE_SERVER
from test_sim_catalog_scope import AGENT


class RecoveryStdioTests(unittest.TestCase):
    def test_owner_key_is_private_regular_file_and_transport_local(self):
        with tempfile.TemporaryDirectory() as work:
            p = Path(work) / "key"
            p.write_bytes(b"a" * 32)
            p.chmod(0o644)
            with self.assertRaises(ValueError):
                _load_recovery_key(p)
            p.chmod(0o600)
            self.assertEqual(_load_recovery_key(p), b"a" * 32)
            link = Path(work) / "link"
            link.symlink_to(p)
            with self.assertRaises(OSError):
                _load_recovery_key(link)
        read = SimmerRestReads(transport=lambda *args: None, catalog_enabled=True, authorised_sim_agent_id=AGENT)
        with self.assertRaises(ValueError):
            build_server(read, gateway_transport="streamable-http", sim_catalog_recovery_key=b"a" * 32)

    def test_native_resume_in_new_process_and_reject_wrong_query_without_egress(self):
        fixture = FIXTURE_SERVER.replace("sim_catalog_page_enabled=True",
                                         "sim_catalog_recovery_key=b'fixture-seed-not-a-real-key-0000'")
        with tempfile.TemporaryDirectory() as work:
            async def call(path, args, is_error=False):
                spec = StdioServerParameters(command=sys.executable, args=["-c", fixture, str(path)], env=ENV)
                with anyio.fail_after(15):
                    async with stdio_client(spec) as channels:
                        async with ClientSession(*channels) as client:
                            await client.initialize()
                            t = next(t for t in (await client.list_tools()).tools if t.name == RECOVERY_TOOL_NAME)
                            self.assertTrue(t.annotations.read_only_hint)
                            result = await client.call_tool(t.name, args)
                            self.assertEqual(result.is_error, is_error, result.structured_content)
                            Draft202012Validator(t.output_schema).validate(result.structured_content)
                            return result.structured_content
            def offsets(path):
                return [p["offset"][0] for route,p in json.loads(path.read_text()) if route == "/api/sdk/markets"]
            a,b,c = (Path(work) / v for v in "abc")
            args = {"venue":"sim", "limit":1, "max_requests":1, "tags":"sports"}
            first = anyio.run(call, a, args)["data"]
            checkpoint = first["checkpoint"]
            second = anyio.run(call, b, {**args,"max_requests":2,"checkpoint":checkpoint})["data"]
            self.assertEqual(offsets(a), ["0"])
            self.assertEqual(offsets(b), ["0","1"])
            self.assertEqual(second["episode_id"], first["episode_id"])
            self.assertEqual(second["observed_market_count"], 2)
            self.assertEqual([x["role"] for x in second["pages"]], ["anchor","observation"])
            self.assertFalse(second["snapshot_attested"])
            anyio.run(call, c, {**args,"checkpoint":checkpoint,"tags":"other"}, True)
            self.assertFalse(c.exists())
