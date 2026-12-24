"""Synthetic owner accounting checks; no provider I/O."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, AsyncMock

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp_wire_clients import create_connected_server_and_client_session

from simmer_master.credentials import SimmerCredentials
from simmer_master.multiprovider import simmer_owner_summary_stdio as mod

CRED = SimmerCredentials("synthetic-key-ABC", "synthetic-pin-XYZ")
ME = {"agent_id": CRED.agent_id, "name": "untrusted-name", "wallet_address": "unused"}
DATA = {"polymarket": {"balance": 0, "pnl": -1.25, "positions_count": 3,
                       "total_exposure": None, "pnl_source": "untrusted-source",
                       "pnl_as_of": "2026-01-02T03:04:05Z"},
        "kalshi": {"balance": 999}, "sim": {"balance": 777}, "total": {"balance": 99999},
        "warnings": ["untrusted-text"]}


def wire(data):
    return json.dumps(data).encode()


class ReaderTests(unittest.IsolatedAsyncioTestCase):
    async def test_sdk_list_call_and_bucket_only(self):
        for venue in ("polymarket", "kalshi"):
            request = AsyncMock(side_effect=[wire(ME), wire(DATA)])
            reader = mod.OwnerReader(CRED, venue, request=request)
            with patch.object(httpx, "AsyncClient", side_effect=AssertionError("network")):
                async with create_connected_server_and_client_session(mod.build_server(reader)) as client:
                    listed = await client.list_tools()
                    self.assertEqual({t.name for t in listed.tools}, set(mod.NAMES))
                    for tool in listed.tools:
                        self.assertTrue(tool.annotations.read_only_hint)
                        self.assertFalse(tool.annotations.destructive_hint)
                    result = await client.call_tool(mod.SUMMARY, {})
                self.assertFalse(result.is_error)
                out = result.structured_content
                self.assertEqual(out["venue"], venue)
                self.assertEqual(out["source"], "ISOLATED_FIXTURE")
                self.assertEqual(out["identity_pin"], "MATCHED")
                self.assertEqual(out["execution"], "DISABLED")
                self.assertFalse(out["atomic_snapshot"])
                self.assertEqual(out["accounting"]["balance"]["value"], "0" if venue == "polymarket" else "999")
                if venue == "polymarket":
                    self.assertEqual(out["accounting"]["pnl"]["value"], "-1.25")
                    self.assertEqual(out["accounting"]["total_exposure"], {"state": "NULL", "value": None})
                    self.assertEqual(out["accounting"]["pnl_stale"], {"state": "MISSING", "value": None})
                self.assertNotIn("untrusted", str(out))
                self.assertNotIn(CRED.api_key, str(result))
                self.assertNotIn(CRED.agent_id, str(result))
                self.assertEqual([x.args[1:] for x in request.await_args_list],
                                 [(venue, "identity"), (venue, "summary")])

    async def test_wrong_identity_no_summary(self):
        for body in (wire({"agent_id":"other"}), wire({"agent_id":None}), b'{"agent_id":"wrong","agent_id":"synthetic-pin-XYZ"}'):
            request = AsyncMock(return_value=body)
            reader = mod.OwnerReader(CRED, "kalshi", request=request)
            with self.assertRaises(mod.ReadDenied):
                await reader.read(mod.SUMMARY)
            self.assertEqual(request.await_count, 1)

    async def test_no_arguments_or_other_tools_and_call_limit(self):
        request = AsyncMock(return_value=wire(ME))
        reader = mod.OwnerReader(CRED, "kalshi", request=request)
        async with create_connected_server_and_client_session(mod.build_server(reader)) as client:
            for name,args in [(mod.SUMMARY, {"venue":"sim"}),(mod.IDENTITY, {"agent_id":"other"}),
                              ("place_order",{}),(mod.SUMMARY, {"url":"https://wrong"})]:
                answer = await client.call_tool(name,args)
                self.assertTrue(answer.is_error)
            self.assertEqual(request.await_count,0)
            answer = await client.call_tool(mod.IDENTITY,{})
            self.assertFalse(answer.is_error)
            self.assertTrue((await client.call_tool(mod.IDENTITY,{})).is_error)
            self.assertEqual(request.await_count,1)

    async def test_fresh_identity_for_each_summary_and_no_stale_result(self):
        request = AsyncMock(side_effect=[wire(ME),wire(DATA),wire({"agent_id":"wrong"})])
        with patch.object(mod,"MIN_CALL_GAP",0):
            reader = mod.OwnerReader(CRED,"polymarket",request=request)
            await reader.read(mod.SUMMARY)
            with self.assertRaisesRegex(mod.ReadDenied,"OWNER_PIN_MISMATCH"):
                await reader.read(mod.SUMMARY)
        self.assertEqual(request.await_count,3)

    async def test_sanitized_unknown_error(self):
        reader = mod.OwnerReader(CRED,"kalshi",request=AsyncMock(side_effect=RuntimeError(CRED.api_key)))
        async with create_connected_server_and_client_session(mod.build_server(reader)) as client:
            answer = await client.call_tool(mod.SUMMARY,{})
        self.assertTrue(answer.is_error)
        self.assertNotIn(CRED.api_key,str(answer))

    async def test_429_cooldown_shared(self):
        request = AsyncMock(side_effect=mod.ReadDenied("PROVIDER_RATE_LIMIT",retry=600))
        reader = mod.OwnerReader(CRED,"kalshi",request=request)
        for name in mod.NAMES:
            with self.assertRaisesRegex(mod.ReadDenied,"PROVIDER_RATE_LIMIT"):
                await reader.read(name)
        self.assertEqual(request.await_count,1)

    async def test_portfolio_429_blocks_identity_through_retry_after(self):
        request = AsyncMock(side_effect=[wire(ME), mod.ReadDenied("PROVIDER_RATE_LIMIT", retry=600),
                                         wire(ME)])
        clock = [100.0]
        with patch.object(mod, "monotonic", lambda: clock[0]):
            reader = mod.OwnerReader(CRED, "kalshi", request=request)
            with self.assertRaisesRegex(mod.ReadDenied, "PROVIDER_RATE_LIMIT"):
                await reader.read(mod.SUMMARY)
            clock[0] = 699.999
            for name in mod.NAMES:
                with self.assertRaisesRegex(mod.ReadDenied, "PROVIDER_RATE_LIMIT"):
                    await reader.read(name)
            self.assertEqual(request.await_count, 2)
            clock[0] = 700.0
            await reader.read(mod.IDENTITY)
            self.assertEqual(request.await_count, 3)

    async def test_portfolio_budget_blocks_both_requests_until_window(self):
        async def fixture(_credentials, _venue, operation):
            return wire(ME if operation == "identity" else DATA)
        request = AsyncMock(side_effect=fixture)
        clock = [100.0]
        with patch.object(mod, "monotonic", lambda: clock[0]):
            reader = mod.OwnerReader(CRED, "kalshi", request=request)
            for i in range(6):
                clock[0] = 100.0 + i * mod.MIN_CALL_GAP
                await reader.read(mod.SUMMARY)
            self.assertEqual(request.await_count, 12)
            for now in (112.0, 159.999):
                clock[0] = now
                with self.assertRaisesRegex(mod.ReadDenied, "PROVIDER_RATE_LIMIT"):
                    await reader.read(mod.SUMMARY)
                self.assertEqual(request.await_count, 12)
            # Identity has its own budget, independent of exhausted portfolio.
            await reader.read(mod.IDENTITY)
            self.assertEqual(request.await_count, 13)
            clock[0] = 162.0  # first summary token expired; respect call gap too
            await reader.read(mod.SUMMARY)
            self.assertEqual(request.await_count, 15)

    async def test_identity_budget_includes_failed_attempts_and_exact_boundary(self):
        request = AsyncMock(side_effect=mod.ReadDenied("TRANSPORT_FAILED"))
        clock = [100.0]
        with patch.object(mod, "monotonic", lambda: clock[0]), patch.object(mod, "MIN_CALL_GAP", 0):
            reader = mod.OwnerReader(CRED, "kalshi", request=request)
            for i in range(30):
                clock[0] = 100.0 + i
                with self.assertRaisesRegex(mod.ReadDenied, "TRANSPORT_FAILED"):
                    await reader.read(mod.IDENTITY)
            clock[0] = 159.999
            for name in mod.NAMES:
                with self.assertRaisesRegex(mod.ReadDenied, "PROVIDER_RATE_LIMIT"):
                    await reader.read(name)
            self.assertEqual(request.await_count, 30)
            clock[0] = 160.0
            with self.assertRaisesRegex(mod.ReadDenied, "TRANSPORT_FAILED"):
                await reader.read(mod.IDENTITY)
            self.assertEqual(request.await_count, 31)

    async def test_failed_portfolio_attempts_debit_budget(self):
        async def fixture(_credentials, _venue, operation):
            if operation == "identity":
                return wire(ME)
            raise mod.ReadDenied("TRANSPORT_FAILED")
        request = AsyncMock(side_effect=fixture)
        clock = [100.0]
        with patch.object(mod, "monotonic", lambda: clock[0]):
            reader = mod.OwnerReader(CRED, "kalshi", request=request)
            for i in range(6):
                clock[0] = 100.0 + i * mod.MIN_CALL_GAP
                with self.assertRaisesRegex(mod.ReadDenied, "TRANSPORT_FAILED"):
                    await reader.read(mod.SUMMARY)
            clock[0] = 159.999
            with self.assertRaisesRegex(mod.ReadDenied, "PROVIDER_RATE_LIMIT"):
                await reader.read(mod.SUMMARY)
            self.assertEqual(request.await_count, 12)
            clock[0] = 160.0
            with self.assertRaisesRegex(mod.ReadDenied, "TRANSPORT_FAILED"):
                await reader.read(mod.SUMMARY)
            self.assertEqual(request.await_count, 14)

    async def test_explicit_portfolio_pin_is_checked_even_when_bucket_missing(self):
        for value in ("other", None, True, 123, [], {}, "bad pin", ""):
            for data in ({"agent_id": value}, {**DATA, "agent_id": value}):
                request = AsyncMock(side_effect=[wire(ME), wire(data)])
                reader = mod.OwnerReader(CRED, "kalshi", request=request)
                with self.assertRaisesRegex(mod.ReadDenied, "OWNER_PIN_MISMATCH"):
                    await reader.read(mod.SUMMARY)
                self.assertEqual(request.await_count, 2)
        for data in (DATA, {**DATA, "agent_id": CRED.agent_id}):
            request = AsyncMock(side_effect=[wire(ME), wire(data)])
            result = await mod.OwnerReader(CRED, "kalshi", request=request).read(mod.SUMMARY)
            self.assertEqual(result["accounting"]["balance"]["value"], "999")
            self.assertNotIn(CRED.agent_id, str(result))

    async def test_numeric_credential_echo_is_withheld(self):
        cred=SimmerCredentials("12345","54321")
        req=AsyncMock(side_effect=[wire({"agent_id":"54321"}),wire({"kalshi":{"balance":12345}})])
        async with create_connected_server_and_client_session(mod.build_server(
                mod.OwnerReader(cred,"kalshi",request=req))) as client:
            result=await client.call_tool(mod.SUMMARY,{})
        self.assertTrue(result.is_error)
        self.assertNotIn("12345",str(result))
        self.assertNotIn("54321",str(result))

    async def test_projected_provider_secret_substrings_are_withheld(self):
        for cred, field_json in (
            (SimmerCredentials("12345", "54321"), '"balance":12345.00'),
            (SimmerCredentials("12345", "54321"), '"pnl":-12345.00'),
            (SimmerCredentials("12345", "54321"), '"positions_count":123456'),
            (SimmerCredentials("12345", "54321"), '"total_exposure":-54321.1'),
            (SimmerCredentials("synthetic-key", "2026"), '"pnl_as_of":"2026-01-02T03:04:05Z"'),
            (SimmerCredentials("T03", "synthetic-pin"), '"pnl_as_of":"2026-01-02T03:04:05Z"'),
            (SimmerCredentials("0", "synthetic-pin"), '"balance":0'),
            (SimmerCredentials("true", "synthetic-pin"), '"pnl_stale":true'),
            (SimmerCredentials("synthetic-key", "false"), '"pnl_stale":false'),
        ):
            with self.subTest(field=field_json.split(":")[0]):
                body = ('{"kalshi":{' + field_json + '}}').encode()
                req = AsyncMock(side_effect=[wire({"agent_id":cred.agent_id}), body])
                async with create_connected_server_and_client_session(mod.build_server(
                        mod.OwnerReader(cred, "kalshi", request=req))) as client:
                    result = await client.call_tool(mod.SUMMARY,{})
                self.assertTrue(result.is_error)
                self.assertEqual(result.content[0].text, "INVALID_RESPONSE")

    async def test_static_labels_and_nulls_do_not_trigger_value_guard(self):
        # The provider text is never projected; the "NOT_EXPOSED" label,
        # missing/null placeholders and state names are fixed local constants.
        for cred in (SimmerCredentials("NOT_EXPOSED","VALUE"),
                     SimmerCredentials("null","MISSING"),
                     SimmerCredentials("NULL","NOT_RUN")):
            req = AsyncMock(side_effect=[wire({"agent_id":cred.agent_id}),
                wire({"kalshi":{"balance":0,"pnl":None,"pnl_source":"arbitrary-provider-text"}})])
            async with create_connected_server_and_client_session(mod.build_server(
                    mod.OwnerReader(cred, "kalshi", request=req))) as client:
                result = await client.call_tool(mod.SUMMARY,{})
            self.assertFalse(result.is_error)
            self.assertEqual(result.structured_content["accounting"]["balance"]["value"],"0")
            self.assertEqual(result.structured_content["accounting"]["pnl"]["state"],"NULL")
            self.assertEqual(result.structured_content["accounting"]["pnl_source"]["value"],"NOT_EXPOSED")

    async def test_financial_env_denied_before_io(self):
        request = AsyncMock()
        reader = mod.OwnerReader(CRED,"kalshi",request=request)
        with patch.dict(os.environ,{"SIMMER_MASTER_ENABLE_LIVE":"0"}):
            with self.assertRaises(ValueError):
                await reader.read(mod.IDENTITY)
        request.assert_not_awaited()


class ParsingTests(unittest.TestCase):
    def test_exact_numeric_and_null_missing_distinction(self):
        for raw,state in [(b'{}',"MISSING"),(b'{"kalshi":null}',"NULL")]:
            result=mod._accounting(mod._object(raw),"kalshi")
            self.assertEqual(result,{"bucket_state":state,"accounting":None})
        data=mod._object(b'{"kalshi":{"balance":0,"pnl":0.123456789012345678,"positions_count":0}}')
        result=mod._accounting(data,"kalshi")["accounting"]
        self.assertEqual(result["balance"]["value"],"0")
        self.assertEqual(result["pnl"]["value"],"0.123456789012345678")
        self.assertEqual(result["positions_count"]["value"],0)

    def test_rejects_bad_values(self):
        for raw in (b'{"kalshi":{"balance":true}}',b'{"kalshi":{"balance":"0"}}',
                    b'{"kalshi":{"pnl":NaN}}',b'{"kalshi":{"pnl":1e9999}}',
                    b'{"kalshi":{"positions_count":-1}}',b'{"kalshi":{"positions_count":1.0}}',
                    b'{"kalshi":{"pnl_as_of":"raw-secret"}}',b'{"kalshi":{"pnl_stale":"yes"}}',
                    b'{"kalshi":[]}',b'{"kalshi":{"pnl":1,"pnl":2}}', b'[]', b'x'*(mod.MAX_BYTES+1)):
            with self.subTest(raw=raw[:100]), self.assertRaises(mod.ReadDenied):
                mod._accounting(mod._object(raw),"kalshi")
        for venue in ("sim","all",None,["kalshi"]):
            with self.assertRaises(mod.ReadDenied):
                mod.OwnerReader(CRED,venue)


class _ResponseStream(httpx.AsyncByteStream):
    def __init__(self, chunks):
        self.chunks=chunks

    async def __aiter__(self):
        for c in self.chunks:
            yield c


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_fixed_https_get_and_no_cookie_or_proxy(self):
        records=[]
        original=httpx.AsyncClient
        def handler(req):
            records.append(req)
            return httpx.Response(200,headers={"Set-Cookie":"session=opaque"},stream=_ResponseStream([b"{}"]))
        transport=httpx.MockTransport(handler)
        def client(**kwargs):
            self.assertTrue(kwargs["verify"])
            self.assertFalse(kwargs["trust_env"])
            self.assertFalse(kwargs["follow_redirects"])
            self.assertEqual(kwargs["headers"]["Authorization"],"Bearer "+CRED.api_key)
            return original(**kwargs,transport=transport)
        with patch.object(httpx,"AsyncClient",side_effect=client):
            for op in ("identity","summary"):
                await mod._https_get(CRED,"kalshi",op)
        self.assertEqual([str(r.url) for r in records],[
            mod.ORIGIN+"/api/sdk/agents/me", mod.ORIGIN+"/api/sdk/portfolio?venue=kalshi"])
        self.assertTrue(all(r.method=="GET" and "cookie" not in r.headers for r in records))

    async def test_redirect_compression_cap_429(self):
        original=httpx.AsyncClient
        for status,headers,chunks,code in [
            (302,{"Location":"https://wrong.invalid"},[b"{}"],"OWNER_READ_UNAVAILABLE"),
            (200,{"Content-Encoding":"gzip"},[b"{}"],"INVALID_RESPONSE"),
            (200,{},[b"x"*(mod.MAX_BYTES+1)],"INVALID_RESPONSE"),
            (429,{"Retry-After":"120"},[b"{}"],"PROVIDER_RATE_LIMIT"),
        ]:
            seen=[]
            def handler(r):
                seen.append(r)
                return httpx.Response(status,headers=headers,stream=_ResponseStream(chunks))
            with patch.object(httpx,"AsyncClient",side_effect=lambda **k: original(**k,transport=httpx.MockTransport(handler))):
                with self.assertRaisesRegex(mod.ReadDenied,code):
                    await mod._https_get(CRED,"polymarket","summary")
            self.assertEqual(len(seen),1)

    async def test_total_deadline(self):
        original=httpx.AsyncClient
        async def handler(r):
            await asyncio.sleep(1)
            return httpx.Response(200,stream=_ResponseStream([b"{}"]))
        with patch.object(mod,"DEADLINE",0.01), patch.object(httpx,"AsyncClient",side_effect=lambda **k:
                original(**k,transport=httpx.MockTransport(handler))):
            with self.assertRaisesRegex(mod.ReadDenied,"TRANSPORT_TIMEOUT"):
                await mod._https_get(CRED,"polymarket","summary")


class EntryTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_stdio_list_and_rejected_call_no_provider_io(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"private"; path.write_text(f"Simmer key: {CRED.api_key}\nAgent ID: {CRED.agent_id}\n")
            path.chmod(0o600)
            src=Path(__file__).resolve().parents[1]/"src"
            params=StdioServerParameters(command=sys.executable,
                args=["-m",mod.__name__,"--venue","polymarket","--credentials-file",str(path)],
                env={"PATH":os.environ.get("PATH",""),"PYTHONPATH":str(src)})
            async with asyncio.timeout(20), stdio_client(params) as (read,write), ClientSession(read,write) as client:
                await client.initialize()
                self.assertEqual({t.name for t in (await client.list_tools()).tools},set(mod.NAMES))
                result=await client.call_tool(mod.SUMMARY,{"venue":"sim"})
                self.assertTrue(result.is_error)
                self.assertNotIn(CRED.agent_id,str(result))

    async def test_stdio_fixture_summary_call(self):
        # The child uses the exact server and reader with an explicit injected
        # fixture transport; the real CLI test above never sends a valid GET.
        # Neither the key nor pin is placed in child arguments.
        fixture = """
import asyncio,json,sys
from simmer_master.credentials import load_credentials
from simmer_master.multiprovider import simmer_owner_summary_stdio as m
cred=load_credentials(sys.argv[1])
async def request(c,v,op):
    if op=="identity": return json.dumps({"agent_id":c.agent_id}).encode()
    return b'{"kalshi":{"balance":0,"pnl":-2},"polymarket":{"balance":999}}'
asyncio.run(m._serve(m.build_server(m.OwnerReader(cred,"kalshi",request=request))))
"""
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"private"; path.write_text(f"Simmer key: {CRED.api_key}\nAgent ID: {CRED.agent_id}\n")
            path.chmod(0o600)
            src=Path(__file__).resolve().parents[1]/"src"
            params=StdioServerParameters(command=sys.executable,args=["-c",fixture,str(path)],
                env={"PATH":os.environ.get("PATH",""),"PYTHONPATH":str(src)})
            async with asyncio.timeout(20), stdio_client(params) as (read,write), ClientSession(read,write) as client:
                await client.initialize()
                result=await client.call_tool(mod.SUMMARY,{})
                self.assertFalse(result.is_error)
                self.assertEqual(result.structured_content["accounting"]["balance"]["value"],"0")
                self.assertEqual(result.structured_content["source"],"ISOLATED_FIXTURE")
                self.assertNotIn(CRED.api_key,str(result))
                self.assertNotIn(CRED.agent_id,str(result))

    def test_cli_no_default_or_invalid_value_echo(self):
        src=Path(__file__).resolve().parents[1]/"src"
        env={"PATH":os.environ.get("PATH",""),"PYTHONPATH":str(src)}
        for args in ([],["--venue","sensitive-invalid"],["--venue","kalshi","--credentials-file","relative"]):
            result=subprocess.run([sys.executable,"-m",mod.__name__,*args],env=env,
                                  capture_output=True,timeout=10)
            self.assertEqual(result.returncode,2)
            self.assertEqual(result.stdout,b"")
            self.assertEqual(result.stderr,b"OWNER_READ_CONFIGURATION_DENIED\n")
