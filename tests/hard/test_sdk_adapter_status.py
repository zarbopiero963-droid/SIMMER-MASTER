"""The diagnostic is opt-in, pure, typed and never an account probe."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import anyio
from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client

from simmer_master.adapters.sdk_read import GuardedSdkRouteReads
from simmer_master.financial_policy import registered_financial_names
from simmer_master.mcp.registry import canonical, pack
from simmer_master.mcp.sdk_adapter_status import TOOL_NAME, contract, projection
from simmer_master.mcp_stdio import EvidenceStore, build_server
from simmer_master.rest_reads import SimmerRestReads

ROOT = Path(__file__).resolve().parents[2]
BASE = {x["name"] for x in pack("pr02")}
ERR = next(s for s in pack("pr02")[0]["outputSchema"]["oneOf"]
           if s.get("properties", {}).get("status") == {"const": "error"})


class LocalSdkAdapterStatusTests(unittest.TestCase):
    def test_real_stdio_default_and_opt_in_without_provider(self):
        async def interact(root, enabled):
            receipts = root / ("enabled" if enabled else "disabled")
            argv = ["-m", "simmer_master.mcp_stdio", "--build-sha", "1"*40,
                    "--evidence-dir", str(receipts)]
            if enabled:
                argv += ["--sdk-adapter-status"]
            params = StdioServerParameters(command=sys.executable, args=argv, env={
                "PATH": "/usr/bin:/bin", "PYTHONPATH": str(ROOT/"src"),
                "PYTHONDONTWRITEBYTECODE": "1", "HOME": str(root),
            })
            with anyio.fail_after(10):
                async with stdio_client(params) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        tools = {t.name:t for t in (await session.list_tools()).tools}
                        expected = BASE | ({TOOL_NAME} if enabled else set())
                        self.assertEqual(set(tools), expected)
                        self.assertTrue(set(tools).isdisjoint(registered_financial_names()))
                        denied = await session.call_tool("sm_wallet_link", {})
                        self.assertTrue(denied.isError)
                        self.assertEqual(denied.structuredContent["error"]["code"], "POLICY_DENIED")
                        got = await session.call_tool(TOOL_NAME, {})
                        if not enabled:
                            self.assertTrue(got.isError)
                            self.assertEqual(got.structuredContent["error"]["code"], "POLICY_DENIED")
                        else:
                            tool = tools[TOOL_NAME]
                            self.assertTrue(tool.annotations.readOnlyHint)
                            self.assertFalse(tool.annotations.destructiveHint)
                            self.assertFalse(tool.annotations.openWorldHint)
                            self.assertEqual(tool.inputSchema, contract(ERR)["inputSchema"])
                            self.assertEqual(tool.outputSchema, contract(ERR)["outputSchema"])
                            self.assertFalse(got.isError)
                            payload = got.structuredContent
                            Draft202012Validator(tool.outputSchema).validate(payload)
                            self.assertEqual(json.loads(got.content[0].text), payload)
                            self.assertEqual(payload["data"]["configured_guard"], "NOT_CONFIGURED")
                            self.assertEqual(payload["data"]["observed_provider_parity"], "NOT_RUN")
                            self.assertEqual(payload["evidence_ref"], "sha256:"+hashlib.sha256(
                                canonical(payload["data"]).encode("ascii")).hexdigest())
                            bad = await session.call_tool(TOOL_NAME, {"api_key":"reject_me"})
                            self.assertTrue(bad.isError)
                            self.assertEqual(bad.structuredContent["error"]["code"], "VALIDATION_ERROR")
                            self.assertNotIn("reject_me", bad.content[0].text)
                            Draft202012Validator(tool.outputSchema).validate(bad.structuredContent)
            self.assertEqual(list(receipts.iterdir()), [])
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            anyio.run(interact, root, False)
            anyio.run(interact, root, True)

    def test_enabled_and_disabled_projections_have_closed_schema(self):
        validator = Draft202012Validator(contract(ERR)["outputSchema"])
        for configured in (False, True):
            payload = projection("local-id", initialized=configured)
            validator.validate(payload)
            self.assertEqual(payload["data"]["configured_guard"],
                             "INITIALIZED_LOCAL_ONLY" if configured else "NOT_CONFIGURED")
            self.assertEqual(payload["data"]["observed_provider_sdk_execution"], "NOT_RUN")
            payload["data"]["observed_provider_parity"] = "PASS"
            self.assertFalse(validator.is_valid(payload))
        payload = projection("local-id", initialized=True)
        payload["data"]["key_present"] = True
        self.assertFalse(validator.is_valid(payload))

    def test_opt_in_refuses_http_and_non_bool(self):
        with self.assertRaisesRegex(ValueError, "STDIO only"):
            build_server(object(), sdk_status_enabled=True, gateway_transport="streamable-http")
        with self.assertRaisesRegex(ValueError, "trusted diagnostic"):
            build_server(object(), sdk_status_enabled="1")

    def test_tool_bypasses_configured_provider_read_and_receipt(self):
        # Even when the server is split over the authentic read adapter, the
        # diagnostic must return with no provider transport/evidence calls.
        async def request():
            with tempfile.TemporaryDirectory() as raw:
                reads = SimmerRestReads()
                # Exact-type fixture proves classification only. Deliberately
                # does not load or attest the vendor package or archive.
                reads._sdk_reads = object.__new__(GuardedSdkRouteReads)
                try:
                    evidence = EvidenceStore(Path(raw)/"evidence", "1"*40)
                    app = build_server(reads, evidence=evidence, sdk_status_enabled=True)
                    with patch.object(reads, "_get", side_effect=AssertionError("provider path")) as get, \
                         patch.object(evidence, "record", side_effect=AssertionError("provider receipt")) as record:
                        raw_result = await app.request_handlers[types.CallToolRequest](
                            types.CallToolRequest(method="tools/call",
                                                  params=types.CallToolRequestParams(name=TOOL_NAME, arguments={})))
                        self.assertFalse(raw_result.root.isError)
                        self.assertEqual(raw_result.root.structuredContent["source"], "project")
                        self.assertEqual(raw_result.root.structuredContent["data"]["configured_guard"],
                                         "INITIALIZED_LOCAL_ONLY")
                        self.assertEqual(get.call_count, 0)
                        self.assertEqual(record.call_count, 0)
                finally:
                    close = getattr(reads, "close", None)
                    if close:
                        close()
        anyio.run(request)


if __name__ == "__main__":
    unittest.main()
