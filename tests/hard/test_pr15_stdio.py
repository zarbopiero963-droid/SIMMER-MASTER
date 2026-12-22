import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import anyio
from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import MCPError
from pydantic import AnyUrl

from simmer_master.mcp.registry import canonical, pack
from simmer_master.mcp.resources import URI
from simmer_master.storage.journal import Journal

FLAGS = ("CATALOG", "PORTFOLIO", "RISK_READS", "EVENTS", "AGENT_VIEWS", "REPLAY", "PUBLIC_SKILLS")
ENV = {key: value for key, value in os.environ.items() if key in {"PATH", "PYTHONPATH", "SYSTEMROOT"}}
ARGS = ["-m", "simmer_master.mcp_stdio", "--build-sha", "1"*40]


class StdioGatewayTests(unittest.TestCase):
    def test_sdk_client_profiles_all_listed_schemas_invalid_input_and_isolation(self):
        async def interact(directory, profile, modern):
            full = profile == "full"
            flags = {"SIMMER_MASTER_ENABLE_" + flag: "1" for flag in FLAGS} if full else {}
            args = [*ARGS, "--evidence-dir", directory + "/receipts"]
            stems = ["pr02"]
            if full:
                root = Path(directory, "journal")
                root.mkdir(mode=0o700)
                Journal(root, "orders-fixture", create=True)
                args += ["--journal-dir", directory + "/journal", "--journal-scope", "orders-fixture",
                         "--orders-fixture", "--sim-order-fixture"]
                stems += ["pr04", "pr05", "pr06", "pr07", "pr09", "pr10", "pr11", "pr12", "pr14"]
            if profile == "score":
                root = Path(directory, "score")
                root.mkdir(mode=0o700)
                Journal(root, "score-fixture", create=True)
                args += ["--journal-dir", str(root), "--journal-scope", "score-fixture", "--correct-score-fixture"]
                stems += ["pr05", "pr08"]
            expected = {tool["name"]: tool for stem in stems for tool in pack(stem)}
            params = StdioServerParameters(command=sys.executable, args=args, env={**ENV, **flags})
            with anyio.fail_after(35):
                async with stdio_client(params) as (read, write):
                    async with ClientSession(read, write) as m:
                        if modern:
                            await m.discover()
                            self.assertEqual(m.protocol_version, "2026-07-28")
                            self.assertEqual(m.server_info.name, "simmer-master")
                            self.assertEqual(m.server_info.version, "0.2.0")
                        else:
                            hello = await m.initialize()
                            self.assertEqual(hello.server_info.name, "simmer-master")
                            self.assertEqual(hello.server_info.version, "0.2.0")
                        actual = (await m.list_tools()).tools
                        self.assertEqual([x.name for x in actual], sorted(expected))
                        for tool in actual:
                            declared = expected[tool.name]
                            self.assertEqual(tool.input_schema, declared["inputSchema"])
                            self.assertEqual(tool.output_schema, declared["outputSchema"])
                            for schema in (tool.input_schema, tool.output_schema):
                                Draft202012Validator.check_schema(schema)
                            bad = {"pr15_fixture_unknown": None}
                            # All deployed input contracts must refuse an extra property.
                            self.assertFalse(Draft202012Validator(tool.input_schema).is_valid(bad), tool.name)
                            got = await m.call_tool(tool.name, bad)
                            self.assertTrue(got.is_error, tool.name)
                            self.assertEqual(got.structured_content["error"]["code"], "VALIDATION_ERROR")
                            self.assertEqual(json.loads(got.content[0].text), got.structured_content)
                            Draft202012Validator(tool.output_schema).validate(got.structured_content)
                        if full:
                            lookup = {t.name: t for t in actual}
                            self.assertFalse(lookup["sm_sim_batch"].annotations.read_only_hint)
                            self.assertFalse(lookup["sm_sim_batch"].annotations.open_world_hint)
                            self.assertTrue(lookup["sm_sim_order"].annotations.read_only_hint)
                            result = await m.call_tool("sm_backtest_report", {"fixture_ref":"pr14-synthetic-v1"})
                            self.assertFalse(result.is_error)
                            self.assertEqual(result.structured_content["provenance"], "derived")
                        if profile == "score":
                            lookup = {t.name: t for t in actual}
                            self.assertFalse(lookup["sm_sim_dutch_order"].annotations.read_only_hint)
                            self.assertNotIn("sm_sim_batch", lookup)
                        forbidden = await m.call_tool("sm_wallet_link", {})
                        self.assertTrue(forbidden.is_error)
                        self.assertEqual(forbidden.structured_content["error"]["code"], "POLICY_DENIED")
                        self.assertNotIn("data", forbidden.structured_content)
                        self.assertEqual([str(r.uri) for r in (await m.list_resources()).resources], [URI])
                        response = await m.read_resource(URI)
                        manifest = json.loads(response.contents[0].text)
                        self.assertEqual(response.contents[0].mime_type, "application/json")
                        self.assertEqual(set(manifest), {"schema_revision", "transport", "tool_count", "discovery_sha256"})
                        self.assertEqual(manifest["tool_count"], len(actual))
                        self.assertEqual(manifest["discovery_sha256"], hashlib.sha256(canonical([
                            t.model_dump(mode="json", by_alias=True, exclude_none=True) for t in actual]).encode()).hexdigest())
                        self.assertEqual((await m.list_resource_templates()).resource_templates, [])
                        with self.assertRaises(MCPError) as ctx:
                            await m.read_resource("simmer-result:pr15-fixture")
                        self.assertEqual(ctx.exception.error.code, -32002)
                        return manifest["discovery_sha256"]
        for modern in (False,True):
            with self.subTest(modern=modern), tempfile.TemporaryDirectory() as d:
                base = anyio.run(interact, d, "base", modern)
                self.assertNotEqual(base, anyio.run(interact, d, "full", modern))
                self.assertNotEqual(base, anyio.run(interact, d, "score", modern))
                self.assertEqual(base, anyio.run(interact, d, "base", modern))

    def test_raw_stdout_json_only_and_eof(self):
        with tempfile.TemporaryDirectory() as d:
            frames = [
                {"jsonrpc":"2.0","method":"initialize","id":1,"params":{
                    "protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"pr15-fixture","version":"1"}}},
            ]
            command = [sys.executable,*ARGS,"--evidence-dir",d]
            with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, env=ENV) as child:
                init = (canonical(frames[0]) + "\n").encode()
                # Timeout the first-line handshake too, without relying on process EOF.
                import selectors
                with selectors.DefaultSelector() as selector:
                    selector.register(child.stdout, selectors.EVENT_READ)
                    try:
                        child.stdin.write(init)
                        child.stdin.flush()
                        self.assertTrue(selector.select(12), "No initialize response")
                        first = json.loads(child.stdout.readline())
                        self.assertEqual(first["id"], 1)
                        self.assertEqual(first["jsonrpc"], "2.0")
                        child.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
                        request = {"jsonrpc":"2.0","method":"tools/call","id":2,"params":{
                            "name":"sm_get_health","arguments":{"unexpected":1}}}
                        child.stdin.write((canonical(request)+"\n").encode())
                        child.stdin.flush()
                        self.assertTrue(selector.select(12), "No call response")
                        second=json.loads(child.stdout.readline())
                        self.assertEqual(second["id"],2)
                        self.assertTrue(second["result"]["isError"])
                        self.assertEqual(second["result"]["structuredContent"]["error"]["code"],"VALIDATION_ERROR")
                        child.stdin.close()
                        self.assertEqual(child.wait(timeout=12),0)
                        self.assertEqual(child.stdout.read(),b"")
                    finally:
                        if child.poll() is None:
                            child.kill()

    def test_invalid_configuration_stderr_only_before_fixture_io(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "must-not-exist")
            args = [sys.executable, *ARGS, "--evidence-dir", str(path)]
            for flags in ({"SIMMER_MASTER_ENABLE_REPLAY":"wrong"}, {"SIMMER_MASTER_ENABLE_PUBLIC_SKILLS":"1"}):
                result = subprocess.run(args, input=b"", capture_output=True, timeout=12, env={**ENV,**flags})
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertNotIn(b"wrong", result.stderr)
                self.assertFalse(path.exists())
