"""Cross-wire MCP conformance with isolated SDK clients (U16 / FU-98-A)."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from time import time
import unittest

import anyio
import httpx
from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp_wire_clients import streamable_http_client
from pydantic import AnyUrl

from hard.test_pr16_http import HEADERS, TOKEN, running
from simmer_master.mcp.http import application
from simmer_master.mcp.oauth import HTTP_READ_TOOLS, OAuthGrant, LocalGrant
from simmer_master.mcp.registry import canonical, pack
from simmer_master.mcp.resources import URI

SOURCE = Path(__file__).resolve().parents[1] / "src"
FIXTURE_GATEWAY = """
import anyio
from simmer_master.mcp.oauth import HTTP_READ_TOOLS
from simmer_master.mcp_stdio import build_server, serve
from simmer_master.replay.tools import ReplayTools
import simmer_master.mcp_stdio as gateway
gateway.REPLAY_DISPATCH = {k: v for k, v in gateway.REPLAY_DISPATCH.items() if k in HTTP_READ_TOOLS}
whole = gateway.pack
gateway.pack = lambda stem: [tool for tool in whole(stem) if tool["name"] in HTTP_READ_TOOLS]
anyio.run(serve, build_server(replay=ReplayTools()))
"""
BASE = set(HTTP_READ_TOOLS)
HEALTH = {"sm_capabilities"}
CASES = (
    ("sm_capabilities", {}, None),
    ("sm_capabilities", {"invalid_fixture_argument": True}, "VALIDATION_ERROR"),
    ("sm_backtest_report", {"fixture_ref": "pr14-synthetic-v1"}, None),
    ("sm_get_health", {}, "POLICY_DENIED"),
    ("sm_sim_order", {}, "POLICY_DENIED"),
)


class Fu98aConformance(unittest.TestCase):
    async def observe(self, session, expected, transport):
        hello = await session.initialize()
        self.assertEqual(hello.protocol_version, "2025-11-25")
        tools = (await session.list_tools()).tools
        self.assertEqual([x.name for x in tools], sorted(expected))
        schemas = {}
        wire = []
        declared = {tool["name"]: tool for tool in pack("pr14")}
        for tool in tools:
            wire.append(tool.model_dump(mode="json", by_alias=True, exclude_none=True))
            self.assertEqual(tool.input_schema, declared[tool.name]["inputSchema"])
            self.assertEqual(tool.output_schema, declared[tool.name]["outputSchema"])
            self.assertTrue(tool.annotations.read_only_hint)
            schemas[tool.name] = tool.output_schema
        read = await session.read_resource(URI)
        manifest = json.loads(read.contents[0].text)
        self.assertEqual(manifest["transport"], transport)
        self.assertEqual(manifest["tool_count"], len(expected))
        self.assertEqual(manifest["discovery_sha256"],
                         hashlib.sha256(canonical(wire).encode()).hexdigest())
        results = {}
        for name, args, expected_error in CASES:
            with self.subTest(transport=transport, name=name, arguments=args):
                if name not in expected:
                    expected_error = "POLICY_DENIED"
                call = await session.call_tool(name, arguments=args)
                payload = call.structured_content
                self.assertEqual(json.loads(call.content[0].text), payload)
                self.assertEqual(bool(call.is_error), expected_error is not None)
                if name in schemas:
                    Draft202012Validator(schemas[name]).validate(payload)
                if expected_error is not None:
                    self.assertEqual(payload["error"]["code"], expected_error)
                else:
                    self.assertEqual(payload["provenance"], "fixture" if name in HEALTH else "derived")
                self.assertNotIn(TOKEN, call.model_dump_json())
                results[(name, bool(args))] = (
                    bool(call.is_error), payload.get("data"), payload.get("provenance"),
                    payload.get("error", {}).get("code"),
                )
        return results, manifest["discovery_sha256"]

    def test_stdio_and_http_full_parity_and_oauth_intentional_non_parity(self):
        def loopback(port):
            return application(port=port, grant=LocalGrant(
                hashlib.sha256(TOKEN.encode()).hexdigest(), int(time()) + 60))

        def oauth(port):
            resource = "https://health.example.invalid/mcp"
            issuer = "https://issuer.example.invalid"

            async def fixture(_token):
                return {"iss": issuer, "aud": resource, "sub": "fixture",
                        "exp": int(time()) + 60, "active": True, "scope": "simmer:read"}

            return application(port=port, canonical_https_resource=resource,
                               grant=OAuthGrant(issuer, resource, "fixture", fixture))

        async def http_observation(factory, expected):
            async with running(factory) as addr, httpx.AsyncClient(
                headers=HEADERS, trust_env=False
            ) as http_client:
                async with streamable_http_client(addr + "/mcp", http_client=http_client) as (
                    read, write, session_id
                ):
                    async with ClientSession(read, write) as m:
                        report = await self.observe(m, expected, "streamable-http")
                        self.assertIsNone(session_id())
                        return report

        async def compare(work):
            env = {"PYTHONPATH": str(SOURCE), "HOME": work}
            params = StdioServerParameters(command=sys.executable, args=["-c", FIXTURE_GATEWAY], env=env)
            with anyio.fail_after(40):
                async with stdio_client(params) as channels:
                    async with ClientSession(*channels) as m:
                        stdio, stdio_digest = await self.observe(m, BASE, "stdio")
                local, http_digest = await http_observation(loopback, BASE)
                narrowed, oauth_digest = await http_observation(oauth, HEALTH)
            self.assertEqual(local, stdio)
            self.assertEqual(http_digest, stdio_digest)
            self.assertNotEqual(oauth_digest, http_digest)
            for key, result in narrowed.items():
                if key[0] in HEALTH:
                    self.assertEqual(result, local[key])
                else:
                    self.assertEqual(result[-1], "POLICY_DENIED")

        with tempfile.TemporaryDirectory() as work:
            anyio.run(compare, work)
