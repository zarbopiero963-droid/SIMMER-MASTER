import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

import anyio
from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from simmer_master.mcp_stdio import EvidenceStore

SHA = "a" * 40


class WireTests(unittest.TestCase):
    def test_official_mcp_sdk_discovers_and_calls_real_stdio_process(self):
        with tempfile.TemporaryDirectory() as work:
            async def check():
                params = StdioServerParameters(
                    command=sys.executable,
                    args=["-m", "simmer_master.mcp_stdio", "--build-sha", SHA,
                          "--evidence-dir", work],
                    env={"PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src"), "SIMMER_MASTER_READ_API_KEY": "", "SIMMER_MASTER_READ_AGENT_ID": ""},
                )
                with anyio.fail_after(20):
                    async with stdio_client(params) as (reader, writer):
                        async with ClientSession(reader, writer) as session:
                            await session.initialize()
                            tools = {t.name: t for t in (await session.list_tools()).tools}
                            self.assertEqual(set(tools), {"sm_get_health", "sm_agent_status", "sm_briefing", "sm_get_version_check"})
                            for t in tools.values():
                                self.assertTrue(t.annotations.read_only_hint)
                            for name, args, expected in (
                                ("sm_get_health", {"venue": "live", "token": "must-not-echo"}, "VALIDATION_ERROR"),
                                ("sm_agent_status", {}, "BLOCKED_AUTHORIZATION"),
                                ("sm_briefing", {}, "BLOCKED_AUTHORIZATION"),
                                ("sm_sim_order", {}, "POLICY_DENIED"),
                                ("sm_post_troubleshoot", {}, "POLICY_DENIED"),
                            ):
                                res = await session.call_tool(name, arguments=args)
                                self.assertTrue(res.is_error)
                                self.assertEqual(expected, res.structured_content["error"]["code"])
                                self.assertEqual(json.loads(res.content[0].text), res.structured_content)
                                self.assertNotIn("must-not-echo", res.model_dump_json())
                                if name in tools:
                                    Draft202012Validator(tools[name].output_schema).validate(res.structured_content)
                            self.assertEqual(list(Path(work).iterdir()), [])
            anyio.run(check)

    def test_stdio_never_checks_identity_for_blocked_briefing(self):
        code = """
import runpy
import simmer_master.rest_reads as reads

def no_network(*args, **kwargs):
    raise AssertionError("The offline security test must not call the provider")

reads._provider_https = no_network
runpy.run_module("simmer_master.mcp_stdio", run_name="__main__")
"""
        async def check(work):
            params = StdioServerParameters(
                command=sys.executable,
                args=["-c", code, "--build-sha", SHA, "--evidence-dir", work],
                env={"PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src"),
                     "SIMMER_MASTER_READ_API_KEY": "synthetic-key",
                     "SIMMER_MASTER_READ_AGENT_ID": "synthetic-pin"},
            )
            with anyio.fail_after(20):
                async with stdio_client(params) as (reader, writer):
                    async with ClientSession(reader, writer) as session:
                        await session.initialize()
                        tools = {t.name: t for t in (await session.list_tools()).tools}
                        result = await session.call_tool("sm_briefing", {})
                        self.assertTrue(result.is_error)
                        self.assertEqual(result.structured_content["error"]["code"],
                                         "BLOCKED_PROVIDER_CONTRACT")
                        self.assertEqual(json.loads(result.content[0].text), result.structured_content)
                        Draft202012Validator(tools["sm_briefing"].output_schema).validate(result.structured_content)
                        self.assertNotIn("synthetic-", result.model_dump_json())
        with tempfile.TemporaryDirectory() as work:
            anyio.run(check, work)
            self.assertEqual(list(Path(work).iterdir()), [])

    def test_positive_fixture_health_and_provider_evidence_stay_distinct(self):
        root = Path(__file__).resolve().parents[2]
        code = '''
import sys
from pathlib import Path
import anyio
from simmer_master.mcp_stdio import EvidenceStore, build_server, serve
class Reads:
    def health(self): return {"up": True, "http_status": 200}
mode = sys.argv[1]
store = EvidenceStore(Path(sys.argv[2]), "a"*40) if mode == "trusted_fixture_receipt" else None
anyio.run(serve, build_server(Reads(), evidence=store))
'''
        with tempfile.TemporaryDirectory() as work:
            async def check(mode):
                params = StdioServerParameters(
                    command=sys.executable, args=["-c", code, mode, work],
                    env={"PYTHONPATH": str(root / "src")},
                )
                with anyio.fail_after(20):
                    async with stdio_client(params) as (reader, writer):
                        async with ClientSession(reader, writer) as session:
                            await session.initialize()
                            result = await session.call_tool("sm_get_health", {})
                            self.assertFalse(result.is_error)
                            return result.structured_content
            # Only fixture behavior is certified by this test, never a provider PASS.
            result = anyio.run(check, "fixture")
            self.assertEqual(result["provenance"], "fixture")
            self.assertNotIn("evidence_ref", result)
            self.assertEqual(anyio.run(check, "trusted_fixture_receipt")["provenance"], "fixture")
            self.assertEqual(list(Path(work).iterdir()), [])
            evidence = EvidenceStore(Path(work), SHA)
            token = evidence.record("sm_get_health", "a" * 32, result["data"], True)
            item = Path(work) / (token.split(":", 1)[1] + ".json")
            self.assertEqual("sha256:" + hashlib.sha256(item.read_bytes()).hexdigest(), token)
            self.assertNotIn("http_status", item.read_text())
            self.assertEqual(json.loads(item.read_text())["build_sha"], SHA)
