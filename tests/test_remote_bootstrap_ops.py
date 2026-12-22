"""HRM-05 private helper and transparent ASGI observer, no provider network."""
import asyncio
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import httpx
from mcp import ClientSession
from mcp_wire_clients import streamable_http_client

from simmer_master.ops import remote_bootstrap as rb
from simmer_master.mcp import toronto_http as remote
from simmer_master.mcp import toronto_account_http as account
from test_hrm05_remote_discovery import Fixture
from test_toronto_http import CREDENTIAL, listening, raw

ISSUER = "https://issuer.example.test"
PRIVATE = "never-copy-private-fixture"
CATALOG = ["openid", "offline_access", remote.CATALOG, remote.MARKET]
ACCOUNT = ["openid", "offline_access", account.ACCOUNT, account.ORDERS]


def native():
    return {
        "issuer": ISSUER,
        "authorization_endpoint": ISSUER + "/api/oidc/authorization",
        "token_endpoint": ISSUER + "/api/oidc/token",
        "jwks_uri": ISSUER + "/jwks.json",
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["client_secret_basic", "none"],
        "response_types_supported": ["code", "id_token", "token", "id_token token", "code id_token", "code token", "code id_token token"],
        "grant_types_supported": ["authorization_code", "implicit", "client_credentials", "refresh_token", "urn:ietf:params:oauth:grant-type:device_code"],
        "authorization_response_iss_parameter_supported": True,
        "scopes_supported": ["openid", "offline_access", "profile", "email",
                             "groups", "address", "phone"],
        "subject_types_supported": ["public"],
    }


class ProjectionTests(unittest.TestCase):
    def project(self, oauth=None, oidc=None, registrations=None, issuer=ISSUER):
        return rb.project_discovery_scopes(
            native() if oauth is None else oauth,
            native() if oidc is None else oidc,
            issuer=issuer,
            registered_scopes=[CATALOG] if registrations is None else registrations,
        )

    def test_exact_scope_only_projection_and_independent_inputs(self):
        oauth, oidc = native(), native() | {"userinfo_endpoint": ISSUER + "/whoami"}
        orig = deepcopy((oauth, oidc))
        first, second = self.project(oauth, oidc, [CATALOG, CATALOG[::-1]])
        for source, projected in zip(orig, (first, second), strict=True):
            self.assertEqual(projected, source | {"scopes_supported": sorted(CATALOG)})
            self.assertEqual(set(projected["scopes_supported"]) & {"profile", "email", "groups", "address", "phone"}, set())
        first["code_challenge_methods_supported"].clear()
        second["scopes_supported"].append("different")
        self.assertEqual((oauth, oidc), orig)

    def test_two_lanes_union_without_other_capabilities(self):
        for registrations in ([CATALOG, ACCOUNT], [["openid", remote.CATALOG], ["openid", account.ACCOUNT]]):
            for result in self.project(registrations=registrations):
                self.assertEqual(result["scopes_supported"], sorted(set().union(*registrations)))
        # No market or orders scope added when absent, and no refresh assumed.
        base = ["openid", remote.CATALOG]
        m = native() | {"grant_types_supported": ["authorization_code"], "scopes_supported": ["openid", "profile"]}
        self.assertEqual(self.project(m, m, [base])[0]["scopes_supported"], sorted(base))

    def test_registration_rejects_widening_and_mixed_policy(self):
        cases = [
            [], [CATALOG + ["profile"]], [CATALOG + ["email"]],
            [CATALOG + ["groups"]], [CATALOG + ["address"]], [CATALOG + ["phone"]],
            [CATALOG + ["live:write"]], [CATALOG + [account.ACCOUNT]],
            [CATALOG + [account.ORDERS]], [CATALOG + [remote.MARKET]],
            [["openid", remote.MARKET]], [["offline_access", remote.CATALOG]],
            [["openid", account.ORDERS]], [CATALOG, ["openid", remote.CATALOG]],
            [CATALOG, ["openid", "offline_access", remote.CATALOG]],
            [CATALOG, ["openid", account.ACCOUNT]], [CATALOG] * 17,
            ["openid"], [{}], [[None]], [CATALOG + [PRIVATE]],
        ]
        for scopes in cases:
            with self.subTest(scopes_nonsecret_case=cases.index(scopes)):
                with self.assertRaises(rb.BootstrapError) as error:
                    self.project(registrations=scopes)
                self.assertNotIn(PRIVATE, str(error.exception))

    def test_rejects_identity_mode_and_endpoint_drift(self):
        changes = [
            {"issuer": ISSUER + "/"},
            {"issuer": "https://elsewhere.example.test"},
            {"authorization_endpoint": "http://issuer.example.test/auth"},
            {"token_endpoint": ISSUER + "/token?secret=" + PRIVATE},
            {"token_endpoint": "https://user:password@issuer.example.test/token"},
            {"token_endpoint": ISSUER + "/%2e%2e/token"},
            {"token_endpoint": ISSUER + "/a/../token"},
            {"jwks_uri": "https://elsewhere.example.test/jwks"},
            {"token_endpoint": ISSUER + "/other"},
            {"signed_metadata": "never-rewrite"},
            {"registration_endpoint": ISSUER + "/register"},
            {"client_id_metadata_document_supported": True},
            {"client_id_metadata_document_supported": None},
            {"require_pushed_authorization_requests": True},
            {"authorization_response_iss_parameter_supported": False},
            {"code_challenge_methods_supported": ["plain"]},
            {"token_endpoint_auth_methods_supported": ["client_secret_post"]},
            {"grant_types_supported": ["client_credentials", "refresh_token"]},
            {"grant_types_supported": ["authorization_code"]},
            {"response_types_supported": ["token"]},
            {"response_types_supported": ["code", " id_token"]},
            {"response_types_supported": ["code", "code  id_token"]},
            {"response_types_supported": ["code", "code\tid_token"]},
            {"response_types_supported": ["code", "code id_token " ]},
            {"scopes_supported": ["email"]},
        ]
        for i, change in enumerate(changes):
            for side in ("oauth", "oidc"):
                with self.subTest(i=i, side=side):
                    with self.assertRaises(rb.BootstrapError) as error:
                        self.project(**{side: native() | change})
                    self.assertNotIn(PRIVATE, str(error.exception))
        for issuer in ("http://issuer.example.test", ISSUER + "/", ISSUER + "/tenant", "HTTPS://issuer.example.test", "https://bad_label.example.test"):
            with self.assertRaises(rb.BootstrapError):
                self.project(issuer=issuer)

    def test_required_metadata_and_type_validation_both_documents(self):
        for key in ("issuer", "authorization_endpoint", "token_endpoint", "authorization_response_iss_parameter_supported",
                    "scopes_supported", "token_endpoint_auth_methods_supported", "code_challenge_methods_supported",
                    "response_types_supported", "grant_types_supported"):
            document = native()
            del document[key]
            with self.subTest(key=key):
                with self.assertRaises(rb.BootstrapError):
                    self.project(document, native())
        for value in (None, {}, "", "openid", [], ["openid", "openid"], [True], ["openid bad"], [PRIVATE] * 129):
            with self.assertRaises(rb.BootstrapError):
                self.project(native() | {"scopes_supported": value}, native())

    def test_strict_json_decode(self):
        self.assertEqual(rb.decode_public_metadata(json.dumps(native()).encode()), native())
        for value in (b"", b"x" * 65537, b"[]", b'{"a":1,"a":2}', b'{"nested":{"a":1,"a":2}}',
                      b'{"x":NaN}', b"\xff", b"eyJhbGciOiJSUzI1NiJ9.fixture.signature"):
            with self.assertRaises(rb.BootstrapError):
                rb.decode_public_metadata(value)


    def test_strict_json_rejects_nonfinite_overflow_and_excess_depth(self):
        for value in (b'{"a":1e9999}', b'{"a":-1e9999}',
                      b'{"a":NaN}', b'{"a":Infinity}', b'{"a":-Infinity}',
                      b'{"a":' + b"[" * 700 + b"0" + b"]" * 700 + b"}",
                      b'{"a":' + b"1" * 1400 + b"}",
                      b'{"a":[' + b"0," * 17000 + b"0]}",
                      b'{"a":"\\ud800"}'):
            with self.subTest(length=len(value)):
                with self.assertRaises(rb.BootstrapError):
                    rb.decode_public_metadata(value)
        # Ordinary nested and exponent-valued public extension data remains
        # byte-decodable and serializable without nonstandard numeric values.
        value = rb.decode_public_metadata(b'{"a":{"b":[-1e2,1.5e-2,true,null,"ok"]}}')
        self.assertEqual(value, {"a": {"b": [-100.0, .015, True, None, "ok"]}})
        json.dumps(value, allow_nan=False)

    def test_already_decoded_json_validation_before_copy(self):
        cycle = []
        cycle.append(cycle)
        dict_cycle = {}
        dict_cycle["loop"] = dict_cycle
        depth = 0
        for _ in range(700):
            depth = [depth]
        class Hook:
            def __deepcopy__(self, _memo):
                raise AssertionError("unapproved copy hook ran")
            def __repr__(self):
                raise AssertionError("unapproved repr ran")
        from decimal import Decimal
        cases = [
            float("nan"), float("inf"), float("-inf"), depth,
            cycle, dict_cycle, Hook(), Decimal("1.0"), b"bytes",
            (1, 2), {1: "not a JSON key"}, {"x": "\ud800"},
            10 ** 1400, [0] * 17000, "a" * 65537,
        ]
        for i, bad in enumerate(cases):
            for side in ("oauth", "oidc"):
                with self.subTest(i=i, side=side):
                    with self.assertRaisesRegex(rb.BootstrapError, "^METADATA_JSON_"):
                        self.project(**{side: native() | {"fixture-extension": bad}})
        shared = {"a": [1.5, True, None, "valid"]}
        doc = native() | {"extension": [shared, shared]}
        for projected in self.project(doc, doc):
            self.assertEqual(projected["extension"], doc["extension"])
            self.assertEqual(json.loads(json.dumps(projected, allow_nan=False)), projected)
        self.assertEqual(doc["extension"], [shared, shared])


class CounterTests(unittest.TestCase):
    def test_forward_exact_asgi_messages_and_no_request_content(self):
        async def verify():
            body = {"type": "http.request", "body": PRIVATE.encode(), "more_body": False}
            response = {"type": "http.response.start", "status": 303,
                        "headers": [(b"location", PRIVATE.encode())]}
            end = {"type": "http.response.body", "body": PRIVATE.encode()}
            scope = {"type": "http", "method": PRIVATE, "path": "/" + PRIVATE,
                     "query_string": PRIVATE.encode(), "client": (PRIVATE, 1),
                     "headers": [(b"Authorization", PRIVATE.encode()), (b"Origin", PRIVATE.encode()),
                                 (b"mcp-protocol-version", PRIVATE.encode()), (b"mcp-method", PRIVATE.encode()),
                                 (PRIVATE.encode(), PRIVATE.encode())]}
            seen = []
            async def receive():
                return body
            async def send(message):
                seen.append(message)
            async def app(actual_scope, recv, emit):
                self.assertIs(actual_scope, scope)
                self.assertIs(recv, receive)
                self.assertIs(await recv(), body)
                await emit(response)
                await emit(end)
                return "unchanged"
            observer = rb.BootstrapCounters(app)
            self.assertEqual(await observer(scope, receive, send), "unchanged")
            self.assertIs(seen[0], response)
            self.assertIs(seen[1], end)
            snapshot = observer.snapshot()
            self.assertNotIn(PRIVATE, str(snapshot))
            self.assertEqual({row["phase"] for row in snapshot}, {"START", "303"})
            self.assertEqual({(row["method"], row["route"], row["protocol"]) for row in snapshot},
                             {("OTHER", "OTHER", "OTHER")})
            self.assertTrue(all(row["authorization_present"] and row["origin_present"] and row["mcp_method_hint"] == "OTHER" for row in snapshot))
            snapshot[0]["count"] = 100
            self.assertTrue(all(row["count"] == 1 for row in observer.snapshot()))
        asyncio.run(verify())

    def test_concurrent_bounded_categories_and_saturation(self):
        async def verify():
            async def app(scope, receive, send):
                await asyncio.sleep(0)
                await send({"type": "http.response.start", "status": 418})
            async def unused():
                self.fail("diagnostic must not read body")
            async def send(_):
                return None
            observer = rb.BootstrapCounters(app)
            with patch.object(rb, "_COUNT_LIMIT", 7):
                await asyncio.gather(*(observer(
                    {"type": "http", "method": f"UNTRUSTED-{i}", "path": f"/unknown/{i}",
                     "headers": [(b"mcp-protocol-version", f"untrusted-{i}".encode()),
                                 (b"mcp-protocol-version", b"2026-07-28"),
                                 (b"mcp-method", f"untrusted-{i}".encode()),
                                 (b"mcp-method", b"server/discover")]},
                    unused, send) for i in range(250)))
            snapshot = observer.snapshot()
            self.assertEqual(len(snapshot), 2)
            self.assertEqual({row["phase"] for row in snapshot}, {"START", "4XX_OTHER"})
            self.assertTrue(all(row["count"] == 7 and row["protocol"] == "MULTIPLE" and row["mcp_method_hint"] == "MULTIPLE" for row in snapshot))
        asyncio.run(verify())

    def test_protocol_versions_exact_allowlisted_categories(self):
        async def verify():
            async def app(scope, receive, send):
                await send({"type": "http.response.start", "status": 200})
            async def unused():
                self.fail("unexpected read")
            async def send(_):
                return None
            observer = rb.BootstrapCounters(app)
            expected = {
                b"2024-11-05": "LEGACY_2024_11_05",
                b"2025-03-26": "LEGACY_2025_03_26",
                b"2025-06-18": "LEGACY_2025_06_18",
                b"2025-11-25": "LEGACY_2025_11_25",
                b"2026-07-28": "MODERN_2026_07_28",
                b"fixture-unrecognized-version": "OTHER",
            }
            for value in expected:
                await observer({"type": "http", "method": "POST", "path": "/mcp",
                                "headers": [(b"mcp-protocol-version", value)]}, unused, send)
            rows = observer.snapshot()
            self.assertEqual({row["protocol"] for row in rows}, set(expected.values()))
            self.assertEqual(len(rows), len(expected) * 2)
            self.assertNotIn("fixture-unrecognized-version", str(rows))
            self.assertTrue(all(row["count"] == 1 for row in rows))
        asyncio.run(verify())

    def test_bucket_cap_reports_overflow_without_eviction(self):
        async def verify():
            async def app(scope, receive, send):
                await send({"type": "http.response.start", "status": 200})
            async def unused():
                self.fail("unexpected read")
            async def send(_):
                return None
            observer = rb.BootstrapCounters(app)
            async def request(path):
                return await observer({"type": "http", "method": "GET", "path": path}, unused, send)
            with patch.object(rb, "_MAX_BUCKETS", 2):
                await request("/mcp")
                await request("/api/oidc/token")
                await request("/mcp")
            rows = observer.snapshot()
            self.assertEqual(len(rows), 3)
            self.assertEqual({row["phase"]: row["count"] for row in rows},
                             {"START": 2, "200": 2, "OVERFLOW": 2})
            self.assertFalse(any(row["route"] == "TOKEN" for row in rows))
        asyncio.run(verify())

    def test_lifespan_passthrough_and_incomplete_request(self):
        async def verify():
            life = {"type": "lifespan"}
            scope = {"type": "http", "path": "/api/oidc/token", "method": "POST"}
            async def receive():
                self.fail("unexpected read")
            async def send(_):
                raise RuntimeError("send failed")
            async def app(actual_scope, recv, emit):
                if actual_scope is life:
                    self.assertIs(emit, send)
                    return
                await emit({"type": "http.response.start", "status": 200})
            observer = rb.BootstrapCounters(app)
            await observer(life, receive, send)
            self.assertEqual(observer.snapshot(), [])
            with self.assertRaisesRegex(RuntimeError, "send failed"):
                await observer(scope, receive, send)
            self.assertEqual(observer.snapshot()[0]["phase"], "START")
            self.assertEqual(observer.snapshot()[0]["route"], "TOKEN")
            self.assertEqual(len(observer.snapshot()), 1)
        asyncio.run(verify())

    def test_real_loopback_sdk_bootstrap_and_auth_boundary_unchanged(self):
        async def verify():
            f = Fixture()
            observer = None
            def assembly(port):
                nonlocal observer
                observer = rb.BootstrapCounters(f.app(port))
                return observer
            async with listening(f, assembly=assembly) as url, httpx.AsyncClient(trust_env=False) as http:
                discovery = await http.get(url + remote.WELL_KNOWN)
                self.assertEqual(discovery.status_code, 200)
                denied = await raw(http, url, token=None)
                self.assertEqual(denied.status_code, 401)
                self.assertIn('resource_metadata=', denied.headers["www-authenticate"])
                self.assertEqual((await raw(http, url, extra={"Origin": "https://evil.example.test"})).status_code, 403)
                # The approved modern version now reaches authentication, not an
                # unsupported-version response. It still cannot enter anonymously.
                self.assertEqual((await raw(http, url, token=None, extra={"MCP-Protocol-Version": "2026-07-28", "Mcp-Method": "server/discover"})).status_code, 401)
                self.assertEqual((await raw(http, url, extra={"MCP-Protocol-Version": "2026-07-28", "Mcp-Method": "server/discover"})).status_code, 400)
                self.assertEqual((await raw(http, url, token=None, extra={"MCP-Protocol-Version": "2024-11-05"})).status_code, 400)
                async with httpx.AsyncClient(headers={"Authorization": "Bearer " + CREDENTIAL}, trust_env=False) as client:
                    async with streamable_http_client(url + remote.PATH, http_client=client) as (read, write, _):
                        async with ClientSession(read, write) as mcp:
                            await mcp.initialize()
                            self.assertEqual(len((await mcp.list_tools()).tools), 20)
                    async with streamable_http_client(url + remote.PATH, http_client=client) as (read, write, _):
                        async with ClientSession(read, write) as mcp:
                            await mcp.discover()
                            self.assertEqual(mcp.protocol_version, "2026-07-28")
                            self.assertEqual(mcp.server_info.version, "2.4.0")
                            self.assertEqual(len((await mcp.list_tools()).tools), 20)
                self.assertEqual(f.requests, [])  # catalog listing is not provider I/O
                snapshot = observer.snapshot()
                self.assertNotIn(CREDENTIAL, str(snapshot))
                self.assertNotIn("evil.example", str(snapshot))
                self.assertTrue(any(r["phase"] == "401" and not r["authorization_present"] for r in snapshot))
                self.assertTrue(any(r["phase"] == "403" and r["origin_present"] for r in snapshot))
                self.assertTrue(any(r["phase"] == "400" and r["protocol"] == "MODERN_2026_07_28" and r["mcp_method_hint"] == "SERVER_DISCOVER" for r in snapshot))
                self.assertTrue(any(r["phase"] == "401" and r["protocol"] == "MODERN_2026_07_28" and not r["authorization_present"] for r in snapshot))
                self.assertTrue(any(r["phase"] == "200" and r["protocol"] == "MODERN_2026_07_28" and r["authorization_present"] and r["mcp_method_hint"] == "SERVER_DISCOVER" for r in snapshot))
                self.assertTrue(any(r["phase"] == "200" and r["route"] == "RESOURCE_METADATA_CATALOG" for r in snapshot))
                self.assertTrue(any(r["phase"] == "400" and r["protocol"] == "LEGACY_2024_11_05" for r in snapshot))
                self.assertTrue(any(r["phase"] == "200" and r["authorization_present"] and r["route"] == "CATALOG_MCP" and r["mcp_method_hint"] == "ABSENT" for r in snapshot))
        asyncio.run(verify())
