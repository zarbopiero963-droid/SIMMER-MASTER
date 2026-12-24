"""Actual SDK2 modern/legacy wire proof, no provider or account egress."""
import ast
import asyncio
import json
from pathlib import Path
import unittest

import httpx
import httpx2
from mcp import Client, ClientSession, types
from mcp.client.streamable_http import streamable_http_client

from simmer_master.mcp import sdk_compat
from test_toronto_http import Boundary, CREDENTIAL, HASH, claims, listening
from simmer_master.mcp import toronto_http as remote

VERSION = "2026-07-28"
META = {"io.modelcontextprotocol/protocolVersion": VERSION,
        "io.modelcontextprotocol/clientCapabilities": {},
        "io.modelcontextprotocol/clientInfo": {"name": "fixture", "version": "1"}}


def envelope(method, params=None):
    return {"jsonrpc": "2.0", "id": 7, "method": method,
            "params": {**(params or {}), "_meta": META}}


class SDKWireTests(unittest.TestCase):
    def test_native_modern_http_and_scope_rechecked(self):
        async def run():
            provider = Boundary()
            sessions = []
            async def seen(response):
                sessions.append(response.headers.get("mcp-session-id"))
                self.assertEqual(response.headers.get("cache-control"), "no-store")
            async with listening(provider) as origin:
                async with httpx2.AsyncClient(trust_env=False,
                        headers={"Authorization": "Bearer " + CREDENTIAL},
                        event_hooks={"response":[seen]}) as http:
                    async with streamable_http_client(origin + remote.PATH,
                            http_client=http) as (read, write):
                        async with ClientSession(read, write) as m:
                            await m.discover()
                            self.assertEqual(m.protocol_version, VERSION)
                            self.assertEqual(m.server_info.version, "2.4.0")
                            full = await m.list_tools()
                            self.assertEqual({x.name for x in full.tools},
                                set(map(remote._tool_name, (*remote.CATALOG_OPS,*remote.MARKET_OPS))))
                            self.assertEqual(provider.requests, [])
                            result = await m.call_tool("sm_sx_get_sports", {})
                            self.assertFalse(result.is_error)
                            self.assertEqual(result.structured_content["data"], [])
                            market = "sm_sx_get_market_orderbook_snapshot_v3"
                            result = await m.call_tool(market, {"marketHash": HASH})
                            self.assertEqual(result.structured_content["data"]["marketHash"], HASH)
                            provider.claims = claims(scope=remote.CATALOG)
                            self.assertEqual(len((await m.list_tools()).tools),12)
                            denied = await m.call_tool(market, {"marketHash": HASH})
                            self.assertTrue(denied.is_error)
                            self.assertEqual(len(provider.requests),2)
                self.assertTrue(sessions)
                self.assertTrue(all(x is None for x in sessions))
                provider.claims = claims(active=False)
                async with httpx.AsyncClient(trust_env=False) as http:
                    denied = await http.post(origin+remote.PATH,
                        headers={"Authorization":"Bearer "+CREDENTIAL,
                            "Accept":"application/json, text/event-stream",
                            "MCP-Protocol-Version":VERSION,"Mcp-Method":"tools/list"},
                        json=envelope("tools/list"))
                    self.assertEqual(denied.status_code,401)
                    self.assertEqual(len(provider.requests),2)
        asyncio.run(run())

    def test_modern_headers_and_auth_denials_before_provider(self):
        async def run():
            provider=Boundary()
            async with listening(provider) as origin, httpx.AsyncClient(trust_env=False) as c:
                base=[("Authorization","Bearer "+CREDENTIAL),
                      ("Accept","application/json, text/event-stream")]
                valid=[("MCP-Protocol-Version",VERSION),("Mcp-Method","tools/call"),
                       ("Mcp-Name","sm_sx_get_sports")]
                body=envelope("tools/call",{"name":"sm_sx_get_sports","arguments":{}})
                cases=[
                    (valid[:1]+valid[2:],body),
                    (valid,{k:v for k,v in body.items() if k != "id"}),
                    (valid,{**body,"id":True}),
                    (valid[:2],body),
                    (valid+[("Mcp-Method","tools/list")],body),
                    (valid+[("Mcp-Name","sm_sx_get_sports")],body),
                    (valid+[("MCP-Protocol-Version",VERSION)],body),
                    (valid+[("Mcp-Param-x","q")],body),
                    ([valid[0],("Mcp-Method","tools/list"),valid[2]],body),
                    ([*valid[:2],("Mcp-Name","other")],body),
                    (valid[1:],body),
                    (valid,{"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"sm_sx_get_sports"}}),
                    (valid, {**body,"params":{**body["params"],"_meta":{**META,"io.modelcontextprotocol/protocolVersion":"2025-11-25"}}}),
                ]
                for headers,payload in cases:
                    r=await c.post(origin+remote.PATH,headers=base+headers,json=payload)
                    self.assertEqual(r.status_code,400,headers)
                    self.assertEqual(provider.requests,[])
                for payload in (
                        json.dumps(body).replace('"arguments": {}','"arguments": {"x": 1e999}'),
                        json.dumps(body).replace('"arguments": {}','"arguments": {}, "arguments": {}')):
                    r=await c.post(origin+remote.PATH,headers=base+valid+[("Content-Type","application/json")],content=payload)
                    self.assertEqual(r.status_code,400)
                    self.assertEqual(provider.requests,[])
                # A duplicated params envelope must not fall through to the
                # legacy dispatcher merely because the modern header is absent.
                malformed=json.dumps(body).replace('"params": {','"params": {}, "params": {')
                r=await c.post(origin+remote.PATH,headers=base+[("Content-Type","application/json")],content=malformed)
                self.assertEqual(r.status_code,400)
                self.assertEqual(provider.requests,[])
                r=await c.post(origin+remote.PATH,headers=base+[("MCP-Protocol-Version",VERSION),("Mcp-Method","server/discover")],json=envelope("server/discover"))
                self.assertEqual(r.status_code,200)
                self.assertEqual(r.headers.get("cache-control"),"no-store")
                discover=r.json()["result"]
                self.assertEqual(discover["resultType"],"complete")
                self.assertEqual(discover["_meta"]["io.modelcontextprotocol/serverInfo"]["version"],"2.4.0")
                self.assertEqual(discover["ttlMs"],0)
                self.assertEqual(discover["cacheScope"],"private")
                listed=await c.post(origin+remote.PATH,headers=base+[("MCP-Protocol-Version",VERSION),("Mcp-Method","tools/list")],json=envelope("tools/list"))
                self.assertEqual(listed.status_code,200)
                self.assertEqual(listed.json()["result"]["ttlMs"],0)
                self.assertEqual(listed.json()["result"]["cacheScope"],"private")
                self.assertEqual(provider.requests,[])
                r=await c.post(origin+remote.PATH,headers=base+valid,json=body)
                self.assertEqual(r.status_code,200)
                result=r.json()["result"]
                self.assertEqual(result["resultType"],"complete")
                self.assertEqual(result["structuredContent"]["data"],[])
                self.assertNotIn("ttlMs",result)  # tools/call is not cacheable in the spec
                self.assertNotIn("cacheScope",result)
                self.assertEqual(len(provider.requests),1)
                legacy=await c.post(origin+remote.PATH,headers=base+[("MCP-Protocol-Version","2025-11-25")],
                    json={"jsonrpc":"2.0","id":8,"method":"tools/call","params":{"name":"sm_sx_get_sports","arguments":{}}})
                self.assertEqual(legacy.status_code,200)
                old=legacy.json()["result"]
                self.assertNotIn("resultType",old)
                self.assertNotIn("ttlMs",old)
                self.assertNotIn("cacheScope",old)
                self.assertEqual(old["structuredContent"],result["structuredContent"])
                self.assertEqual(old["content"],result["content"])
                self.assertEqual(len(provider.requests),2)
                legacy_init=await c.post(origin+remote.PATH,headers=base,
                    json={"jsonrpc":"2.0","id":9,"method":"initialize","params":{
                        "protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"fixture","version":"1"}}})
                self.assertEqual(legacy_init.json()["result"]["serverInfo"]["version"],"2.4.0")
        asyncio.run(run())

    def test_admin_native_semantic_result_and_error_redaction(self):
        from types import SimpleNamespace
        from simmer_master.mcp import admin_stdio
        from simmer_master.mcp.admin import Principal, AdminDenied
        class Store:
            def propose(self,*args,**kwargs): return "fixture-id"
            def audit(self,*args,**kwargs): return [{"kind":"fixture"}]
        def dispatch(scope,tool):
            if scope.get("deny"):
                raise AdminDenied("Scope not granted")
            return {"status":"fixture"}
        async def run():
            for mode in ("legacy",VERSION):
                s=admin_stdio.make_server(SimpleNamespace(store=Store(),
                    principal=Principal("fixture","owner"),dispatch=dispatch))
                async with Client(s,mode=mode) as c:
                    m=c.session
                    got=await m.call_tool("sm_admin_dashboard",{"scope":{"ok":"yes"}})
                    self.assertFalse(got.is_error)
                    self.assertEqual(json.loads(got.content[0].text),{"status":"fixture"})
                    deny=await m.call_tool("sm_admin_dashboard",{"scope":{"deny":"yes"}})
                    self.assertTrue(deny.is_error)
                    self.assertNotIn("Scope not granted",deny.content[0].text)
                    malformed=await m.call_tool("sm_admin_dashboard",{"scope":17})
                    self.assertTrue(malformed.is_error)
                    self.assertNotIn("input_value=17",malformed.content[0].text)
                    proposal=await m.call_tool("sm_admin_propose_grant",{"scope":{},"expires":123})
                    self.assertFalse(proposal.is_error)
                    self.assertEqual(proposal.structured_content,{"result":"fixture-id"})
                    audited=await m.call_tool("sm_admin_audit",{})
                    self.assertEqual(json.loads(audited.content[0].text),{"kind":"fixture"})
                    self.assertTrue((await m.call_tool("unknown",{})).is_error)
        asyncio.run(run())

    @staticmethod
    def guarded(source):
        """Registrations with ``read_only=True``; any form that could hide one is refused."""
        def named(node):
            return getattr(node, "attr", getattr(node, "id", None)) == "register_call_tool"
        nodes = list(ast.walk(ast.parse(source)))
        calls = [n for n in nodes if isinstance(n, ast.Call) and named(n.func)]
        imported = any(isinstance(n, ast.alias) and n.name == "register_call_tool" for n in nodes)
        if imported or sum(map(named, nodes)) != len(calls):
            raise AssertionError("register_call_tool must be called directly")
        values = [k for n in calls for k in n.keywords if k.arg in (None, "read_only")]
        if any(k.arg is None or getattr(k.value, "value", None) is not True for k in values):
            raise AssertionError("read_only must be a literal True or absent")
        return len(values)

    def test_output_guard_scan_sees_every_form(self):
        self.assertEqual(self.guarded("c.register_call_tool(s, validate_input=bool(0),\n read_only=True)"), 1)
        self.assertEqual(self.guarded("c.register_call_tool(s)"), 0)
        for source in ("c.register_call_tool(s, **o)", "c.register_call_tool(s, read_only=False)",
                       "c.register_call_tool(s, read_only=x)", "f = c.register_call_tool",
                       "from c import register_call_tool as f"):
            with self.subTest(source=source), self.assertRaises(AssertionError):
                self.guarded(source)

    def test_output_guard_is_limited_to_reviewed_read_only_servers(self):
        # Any other server, above all one with side effects, needs its own review:
        # an error in place of a result could hide an operation already executed.
        source = Path(sdk_compat.__file__).parents[1]
        opted = {p.relative_to(source).as_posix(): n for p in source.rglob("*.py")
                 if (n := self.guarded(p.read_text(encoding="utf-8")))}
        self.assertEqual(opted, {
            "mcp/toronto_account_http.py": 1, "mcp/toronto_http.py": 2, "multiprovider/sx_mcp.py": 1,
            "multiprovider/sx_toronto_orders_read_stdio.py": 1, "multiprovider/sx_toronto_realtime_runtime.py": 1})

    def test_other_servers_keep_their_exact_result(self):
        result = types.CallToolResult(content=[types.TextContent(type="text", text="a\ud800b")], is_error=False)

        async def run():
            server = sdk_compat.new_server("fixture")

            @sdk_compat.register_call_tool(server, validate_input=False)
            async def call(name, arguments):
                return result
            return await sdk_compat.call_tool_delegate(server)(
                None, types.CallToolRequestParams(name="any", arguments={}))
        self.assertIs(asyncio.run(run()), result)

    def test_every_handler_result_is_encodable_before_the_wire(self):
        bad = "a\ud800b"
        text = [types.TextContent(type="text", text=bad)]
        cases = {"dict": {"value": bad}, "key": {bad: 1}, "nested": {"rows": [{"value": bad}]},
                 "content": text, "pair": (text, {"ok": 1}),
                 "result": types.CallToolResult(content=text, is_error=False),
                 "error": ValueError(bad), "valid": {"value": "\U0001f600\u0085\n"}}

        async def run():
            server = sdk_compat.new_server("fixture")

            @sdk_compat.register_list_tools(server)
            async def tools():
                return [types.Tool(name=name, input_schema={"type": "object"}) for name in cases]

            @sdk_compat.register_call_tool(server, read_only=True)
            async def call(name, arguments):
                if isinstance(cases[name], Exception):
                    raise cases[name]
                return cases[name]

            handler = sdk_compat.call_tool_delegate(server)
            for name in cases:
                result = await handler(None, types.CallToolRequestParams(name=name, arguments={}))
                with self.subTest(name=name):
                    self.assertEqual(result.is_error, name != "valid")
                    result.model_dump_json()
                    if name == "valid":
                        self.assertEqual(result.structured_content, cases["valid"])
                    else:
                        self.assertEqual([c.text for c in result.content], ["INVALID_RESPONSE"])
                        self.assertIsNone(result.structured_content)
        asyncio.run(run())

    def test_auto_and_forced_modern_in_process(self):
        async def run():
            for mode in ("auto",VERSION,"legacy"):
                s=sdk_compat.new_server("fixture")
                @sdk_compat.register_list_tools(s)
                async def listed():
                    return [types.Tool(name="fixture",inputSchema={"type":"object","properties":{}})]
                @sdk_compat.register_call_tool(s)
                async def call(name,args):
                    return {"source":"fixture"}
                async with Client(s,mode=mode) as c:
                    if mode != "legacy":
                        self.assertEqual(c.session.protocol_version,VERSION)
                    self.assertEqual([x.name for x in (await c.session.list_tools()).tools],["fixture"])
                    result=await c.session.call_tool("fixture",{})
                    self.assertEqual(result.structured_content,{"source":"fixture"})
        asyncio.run(run())
