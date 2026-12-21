"""Private loopback MCP proof, using the SDK client and fixture-only boundaries."""
import asyncio
import json
import socket
from contextlib import asynccontextmanager

import httpx
import unittest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from simmer_master.mcp import toronto_http as remote

RESOURCE = "https://toronto-mcp.example.test/mcp"
ISSUER = "https://auth.example.test"
OWNER = "fixture-owner"
CREDENTIAL = "synthetic-opaque-token"
CURRENT = 100
HASH = "0x" + "0" * 64


def claims(**fields):
    return {"active": True, "iss": ISSUER, "aud": [RESOURCE], "sub": OWNER,
            "exp": CURRENT + 60, "scope": f"{remote.CATALOG} {remote.MARKET}", **fields}


class Boundary:
    def __init__(self):
        self.claims = claims()
        self.requests = []
        self.failure = None
        self.auth = []

    async def introspect(self, token):
        self.auth.append(token)
        return self.claims if token == CREDENTIAL.encode() else None

    def public(self, url, pairs):
        self.requests.append(("public", url, pairs))
        if self.failure:
            raise RuntimeError(self.failure)
        return 200, json.dumps({"status": "success", "data": []}).encode()

    def market(self, url, pairs):
        self.requests.append(("market", url, pairs))
        value = {"version": "fixture-version", "marketHash": HASH, "outcomeOne": [], "outcomeTwo": []}
        if self.failure:
            value["private-key"] = self.failure
        return 200, json.dumps({"status": "success", "data": value}).encode()


@asynccontextmanager
async def listening(boundary, *, assembly=None):
    with socket.socket() as sock:
        sock.bind((remote.HOST, 0))
        port = sock.getsockname()[1]
        app = (remote._app(port=port, oauth=remote.TorontoOAuth(
            ISSUER, RESOURCE, OWNER, boundary.introspect, lambda: CURRENT),
            public=boundary.public, market=boundary.market, source="FIXTURE")
            if assembly is None else assembly(port))
        server = uvicorn.Server(uvicorn.Config(
            app, proxy_headers=False, access_log=False, log_level="critical", ws="none"))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(5):
                while not server.started:
                    await asyncio.sleep(.01)
            yield f"http://{remote.HOST}:{port}"
        finally:
            server.should_exit = True
            await task


async def raw(client, origin, operation="tools/list", params=None, *, extra=None, token=CREDENTIAL):
    headers = {"Accept": "application/json, text/event-stream"}
    if token is not None:
        headers["Authorization"] = "Bearer " + token
    headers.update(extra or {})
    body = {"jsonrpc": "2.0", "id": 7, "method": operation}
    if params is not None:
        body["params"] = params
    return await client.post(origin + "/mcp", headers=headers, json=body)


class TestTorontoHttp(unittest.TestCase):
    def test_sdk_wire_scopes_then_revocation_and_split_paths(self):
        async def proof():
            provider = Boundary()
            async with listening(provider) as origin:
                async with httpx.AsyncClient(headers={"Authorization": "Bearer " + CREDENTIAL}, trust_env=False) as http:
                    async with streamable_http_client(origin + remote.PATH, http_client=http) as (r, w, get_session):
                        async with ClientSession(r, w) as mcp:
                            await mcp.initialize()
                            full = await mcp.list_tools()
                            assert get_session() is None
                            expected = set(map(remote._tool_name, (*remote.CATALOG_OPS, *remote.MARKET_OPS)))
                            assert {item.name for item in full.tools} == expected
                            assert len(expected) == 16 and len(provider.requests) == 0
                            assert all(tool.annotations.readOnlyHint for tool in full.tools)
                            read = await mcp.call_tool("sm_sx_get_sports", {})
                            assert read.structuredContent == {"source": "FIXTURE", "reference_environment": "TORONTO",
                                                              "operation": "getSports", "data": []}
                            market = "sm_sx_get_market_orderbook_snapshot_v3"
                            reply = await mcp.call_tool(market, {"marketHash": HASH})
                            assert reply.structuredContent["data"]["outcomeOne"] == []
                            assert reply.structuredContent["data"]["marketHash"] == HASH
                            assert [i[0] for i in provider.requests] == ["public", "market"]
                            # Same client, no server session: introspect the reduced grant again.
                            provider.claims = claims(scope=remote.CATALOG)
                            reduced = await mcp.list_tools()
                            assert {item.name for item in reduced.tools} == set(map(remote._tool_name, remote.CATALOG_OPS))
                            denied = await mcp.call_tool(market, {"marketHash": HASH})
                            assert denied.isError and len(provider.requests) == 2

                async with httpx.AsyncClient(trust_env=False) as http:
                    provider.claims = claims(active=False)
                    denied = await raw(http, origin, "tools/call", {"name": "sm_sx_get_sports", "arguments": {}})
                    assert denied.status_code == 401 and len(provider.requests) == 2
                    assert len(provider.auth) >= 8

        asyncio.run(proof())


    def test_bad_proof_denies_discovery_and_dispatch(self):
        cases = [
        ({"aud": "https://different.example.test/mcp"}, 401),
        ({"aud": [RESOURCE, "https://different.example.test/mcp"]}, 401),
        ({"iss": "https://wrong.example.test"}, 401), ({"sub": "not-the-owner"}, 401),
        ({"exp": CURRENT}, 401), ({"exp": True}, 401), ({"nbf": CURRENT + 1}, 401),
        ({"scope": "simmer:read"}, 403), ({"scope": remote.MARKET}, 403),
        ]
        async def proof():
            provider = Boundary()
            provider.claims = claims(**changes)
            async with listening(provider) as origin, httpx.AsyncClient(trust_env=False) as http:
                for operation, params in (
                    ("tools/list", None), ("tools/call", {"name": "sm_sx_get_sports", "arguments": {}}),
                ):
                    reply = await raw(http, origin, operation, params)
                    assert reply.status_code == status and reply.headers["Cache-Control"] == "no-store"
                    assert reply.text == "" and remote.WELL_KNOWN in reply.headers["WWW-Authenticate"]
                assert provider.requests == []

        for changes, status in cases:
            with self.subTest(changes=changes):
                asyncio.run(proof())


    def test_boundary_no_override_or_secrets_and_public_metadata(self):
        async def proof():
            provider = Boundary()
            async with listening(provider) as origin, httpx.AsyncClient(trust_env=False) as http:
                discovery = await http.get(origin + remote.WELL_KNOWN,
                                           headers={"X-Forwarded-Host": "external.invalid"})
                assert discovery.json() == {"resource": RESOURCE, "authorization_servers": [ISSUER],
                                            "scopes_supported": [remote.CATALOG, remote.MARKET],
                                            "bearer_methods_supported": ["header"]}
                assert discovery.headers["Cache-Control"] == "no-store"
                assert (await raw(http, origin, token=None)).status_code == 401
                assert (await raw(http, origin, extra={"Host": "bad.test"})).status_code == 403
                assert (await raw(http, origin, extra={"Origin": "https://bad.test"})).status_code == 403
                assert (await raw(http, origin, extra={"Mcp-Session-Id": "borrowed"})).status_code == 400
                assert (await raw(http, origin, extra={"Cookie": "a=b"})).status_code == 400
                assert (await http.get(origin + "/mcp", headers={"Authorization": "Bearer " + CREDENTIAL})).status_code == 405
                assert (await http.get(origin + "/health")).status_code == 404
                assert (await http.post(origin + "/mcp", content=b"a" * (remote.MAX_BODY + 1),
                                         headers={"Authorization": "Bearer " + CREDENTIAL})).status_code == 413
                sentry = "never-echo-this-value"
                for name, args in (
                    ("sm_sx_get_sports", {"url": sentry, "environment": "LIVE", "account": sentry}),
                    ("sm_sx_get_public_user_orders_v3", {"userAddress": sentry}),
                    ("sm_sx_get_user_balance_v3", {}), ("sm_sx_toronto_wallet_status", {}),
                    ("sm_sx_create_order", {}), ("sm_get_health", {}),
                ):
                    reply = await raw(http, origin, "tools/call", {"name": name, "arguments": args})
                    assert reply.json()["result"]["isError"]
                    assert sentry not in reply.text
                with self.assertNoLogs("mcp.server.lowlevel.server", level="WARNING"):
                    rejected = await raw(http, origin, "tools/call", {"name": sentry, "arguments": {}})
                    assert rejected.json()["result"]["isError"]
                    assert sentry not in rejected.text
                assert provider.requests == []
                provider.failure = sentry
                for name, args in (
                    ("sm_sx_get_sports", {}),
                    ("sm_sx_get_market_orderbook_snapshot_v3", {"marketHash": HASH}),
                ):
                    reply = await raw(http, origin, "tools/call", {"name": name, "arguments": args})
                    assert reply.json()["result"]["isError"]
                    assert sentry not in reply.text

        asyncio.run(proof())

    def test_trusted_assembly_pins_toronto_and_separates_credentials(self):
        from unittest.mock import patch
        from urllib.parse import urlsplit

        async def proof():
            provider = Boundary()
            provider_key = "provider-key-fixture-do-not-leak"
            requests = []
            valid_chain = False

            def fake_get(url, key):
                requests.append((url, key))
                path = urlsplit(url).path
                if path == "/metadata/obv3":
                    chain = remote.TORONTO_CHAIN_ID if valid_chain else 1
                    data = {"chainId": chain, "domain": {"chainId": chain}}
                elif path == "/sports":
                    data = []
                elif path == "/search":
                    data = [provider_key]
                else:
                    data = {"version": "fixture-version", "marketHash": HASH, "outcomeOne": [], "outcomeTwo": []}
                return 200, json.dumps({"status": "success", "data": data}).encode(), None

            def assembly(port):
                return remote.application(
                    port=port, issuer=ISSUER, resource=RESOURCE, subject=OWNER,
                    introspection_url=ISSUER + "/introspect", introspection_client_id="fixture-id",
                    introspection_client_secret="fixture-secret", read_env="/fixture/read.env",
                )

            async def fake_introspect(self, token):
                assert self.url == ISSUER + "/introspect"
                info = await provider.introspect(token)
                return None if info is None else dict(info, exp=remote.time() + 60)

            with (patch.object(remote, "_curl_get", side_effect=fake_get),
                  patch.object(remote, "load_read_env") as env,
                  patch.object(remote.HTTPSIntrospection, "__call__", fake_introspect)):
                env.return_value.key = provider_key
                async with listening(provider, assembly=assembly) as origin, httpx.AsyncClient(trust_env=False) as http:
                    assert (await raw(http, origin)).status_code == 200
                    assert requests == []
                    args = {"name": "sm_sx_get_sports", "arguments": {}}
                    wrong_chain = await raw(http, origin, "tools/call", args)
                    assert wrong_chain.json()["result"]["isError"]
                    assert [urlsplit(r[0]).path for r in requests] == ["/metadata/obv3"]
                    valid_chain = True
                    result = await raw(http, origin, "tools/call", args)
                    assert result.json()["result"]["structuredContent"]["source"] == "TORONTO_HTTPS_GET"
                    market = await raw(http, origin, "tools/call", {
                        "name": "sm_sx_get_market_orderbook_snapshot_v3", "arguments": {"marketHash": HASH},
                    })
                    assert not market.json()["result"]["isError"]
                    assert [key for _, key in requests] == [None, None, None, provider_key]
                    for query in ("safe fixture", provider_key):
                        response = await raw(http, origin, "tools/call", {
                            "name": "sm_sx_search_events", "arguments": {"query": query},
                        })
                        assert response.json()["result"]["isError"] and provider_key not in response.text
                    assert len(requests) == 5  # credential as input was rejected before transport

        asyncio.run(proof())
