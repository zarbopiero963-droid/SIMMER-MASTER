from hashlib import sha256
from time import time
import unittest

import anyio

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

    def test_trust_config_and_unavailable_verifier(self):
        for url in ("http://issuer.invalid", "https://example.invalid/?access=1", "https://user@example.invalid",
                    "https://example.invalid/#fragment"):
            with self.assertRaises(ValueError):
                HTTPSIntrospection(url, "test-id", "test-secret")
        def unavailable(_):
            raise OSError("test detail must not be forwarded")
        g = OAuthGrant(ISSUER, RESOURCE, "test-sub", unavailable)
        self.assertEqual(anyio.run(g.verify, FIXTURE), 401)
