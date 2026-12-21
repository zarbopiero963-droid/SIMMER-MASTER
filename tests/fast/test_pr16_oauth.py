from base64 import b64decode
from hashlib import sha256
from time import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, unquote_plus

import anyio
import httpx

from simmer_master.mcp.oauth import HTTPSIntrospection, LocalGrant, OAuthGrant, bearer

ISSUER = "https://issuer.example.invalid"
RESOURCE = "http://127.0.0.1:8765/mcp"
FIXTURE = b"fixture-token-for-in-memory-tests-only"


class OAuthBoundaryTests(unittest.TestCase):
    def test_bearer_and_expiring_digest(self):
        grant = LocalGrant(sha256(FIXTURE).hexdigest(), int(time()) + 60)
        self.assertEqual(bearer(b"bearer " + FIXTURE), FIXTURE)
        self.assertEqual(anyio.run(grant.verify, FIXTURE), 200)
        for header in (b"Basic token", b"Bearer a b", b"Bearer ", b"Bearer \xff", None):
            self.assertIsNone(bearer(header))
        self.assertEqual(anyio.run(grant.verify, b"this-is-not-a-configured-test-token"), 401)
        with self.assertRaises(ValueError):
            LocalGrant(sha256(FIXTURE).hexdigest(), int(time()) + 3601)

    def test_introspection_fails_closed_for_wrong_identity_resource_scope_or_time(self):
        good = dict(iss=ISSUER, aud=RESOURCE, sub="test-sub", active=True, exp=1001, nbf=990, scope="simmer:read")
        async def verify(overrides, expected):
            async def fixture(_):
                return {**good, **overrides}
            grant = OAuthGrant(ISSUER, RESOURCE, "test-sub", fixture, clock=lambda: 1000)
            self.assertEqual(await grant.verify(FIXTURE), expected)

        for overrides, expected in (({},200), ({"aud":[RESOURCE]},200), ({"active":1},401),
                                    ({"aud":[RESOURCE,"other"]},401), ({"aud":"other"},401),
                                    ({"iss":"https://other.invalid"},401), ({"sub":"other"},401),
                                    ({"exp":1000},401), ({"exp":10**500},401), ({"nbf":1001},401),
                                    ({"scope":"simmer:read-only"},403), ({"scope":["simmer:read"]},403)):
            with self.subTest(overrides=overrides):
                anyio.run(verify, overrides, expected)

    def test_introspection_client_secret_basic_form_encodes_each_component(self):
        cases = (
            ("test-id", "test-secret", "test-id:test-secret"),
            ("https://resource.example.invalid/mcp", "secret:fixture",
             "https%3A%2F%2Fresource.example.invalid%2Fmcp:secret%3Afixture"),
            ("lab+id% /é", "secret &+:%雪",
             "lab%2Bid%25+%2F%C3%A9:secret+%26%2B%3A%25%E9%9B%AA"),
        )
        url = ISSUER + "/introspect"
        real_client = httpx.AsyncClient

        async def verify(client_id, client_secret, expected):
            seen = []

            def issuer(request):
                seen.append(request)
                if len(seen) == 1:
                    return httpx.Response(200, json={"active": True})
                return httpx.Response(302, headers={"Location": "https://other.invalid/introspect"})

            with patch("simmer_master.mcp.oauth.httpx.AsyncClient",
                       side_effect=lambda **opts: real_client(
                           **opts, transport=httpx.MockTransport(issuer))) as client:
                introspect = HTTPSIntrospection(url, client_id, client_secret)
                self.assertEqual(await introspect(FIXTURE), {"active": True})
                self.assertIsNone(await introspect(FIXTURE))
            self.assertFalse(client.call_args.kwargs["trust_env"])
            self.assertFalse(client.call_args.kwargs["follow_redirects"])
            self.assertEqual(len(seen), 2)
            for request in seen:
                self.assertEqual((request.method, str(request.url)), ("POST", url))
                self.assertEqual(parse_qs(request.content.decode("ascii")), {
                    "token": [FIXTURE.decode("ascii")], "token_type_hint": ["access_token"],
                })
                authorization = request.headers.get_list("Authorization")
                self.assertEqual(len(authorization), 1)
                kind, credentials = authorization[0].split(" ", 1)
                self.assertEqual(kind, "Basic")
                raw = b64decode(credentials, validate=True).decode("ascii")
                self.assertEqual(raw, expected)
                username, password = raw.split(":")
                self.assertEqual((unquote_plus(username), unquote_plus(password)),
                                 (client_id, client_secret))

        for client_id, client_secret, expected in cases:
            with self.subTest(client_id=client_id):
                anyio.run(verify, client_id, client_secret, expected)

    def test_trust_config_and_unavailable_verifier(self):
        for url in ("http://issuer.invalid", "https://example.invalid/?access=1", "https://user@example.invalid",
                    "https://example.invalid/#fragment"):
            with self.assertRaises(ValueError):
                HTTPSIntrospection(url, "test-id", "test-secret")
        def unavailable(_):
            raise OSError("test detail must not be forwarded")
        g = OAuthGrant(ISSUER, RESOURCE, "test-sub", unavailable)
        self.assertEqual(anyio.run(g.verify, FIXTURE), 401)
