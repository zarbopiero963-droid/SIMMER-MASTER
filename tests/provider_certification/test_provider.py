import unittest

import httpx

from provider_certification.fakes import KEY, World
from provider_certification.provider import ORIGIN, ReadOnlyProvider, ReadRefused


class ReadOnlyProviderTests(unittest.TestCase):
    def setUp(self):
        self.world = World()
        self.client = ReadOnlyProvider(KEY, transport=self.world.transport())

    def test_get_only_surface(self):
        self.assertFalse([name for name in dir(self.client)
                          if name.lower() in ("post", "put", "patch", "delete", "request", "send")])

    def test_reads_allowlisted_documents(self):
        settings = self.client.document("/api/sdk/settings")
        self.assertIs(settings["sdk_real_trading_enabled"], False)
        self.client.document("/api/sdk/portfolio", {"venue": "sim"})
        self.assertEqual(self.world.gets, ["/api/sdk/settings", "/api/sdk/portfolio"])
        self.assertEqual(self.client.observations[0].rate_limit, {"x-ratelimit-remaining": "59"})

    def test_refuses_before_any_request(self):
        for path, query, code in (("/api/sdk/trade", None, "READ_NOT_ALLOWLISTED"),
                                  ("/api/sdk/briefing", None, "READ_NOT_ALLOWLISTED"),
                                  ("/api/sdk/settings", {"x": "1"}, "READ_NOT_ALLOWLISTED"),
                                  ("/api/sdk/portfolio", None, "SIM_VENUE_REQUIRED"),
                                  ("/api/sdk/portfolio", {"venue": "polymarket"}, "SIM_VENUE_REQUIRED"),
                                  ("/api/sdk/trades", {"venue": "sim", "limit": 5}, "READ_NOT_ALLOWLISTED")):
            with self.subTest(path=path, query=query), self.assertRaises(ReadRefused) as raised:
                self.client.get(path, query)
            self.assertEqual(raised.exception.code, code)
        self.assertEqual(self.world.gets, [])

    def test_redirect_is_not_followed_and_never_data(self):
        self.world.status_override["/api/sdk/settings"] = 302
        observation = self.client.get("/api/sdk/settings")
        self.assertEqual((observation.status, observation.body), (302, None))
        with self.assertRaises(ReadRefused) as raised:
            self.client.document("/api/sdk/settings")
        self.assertEqual(raised.exception.code, "HTTP_302")
        self.assertEqual(self.world.gets, ["/api/sdk/settings"] * 2)

    def test_body_bounds_and_shape(self):
        for content, code in ((b"x" * ((1 << 20) + 10), "READ_TOO_LARGE"), (b"<html>", "READ_NOT_JSON"),
                              (b"[1]", "READ_NOT_OBJECT")):
            client = ReadOnlyProvider(KEY, transport=httpx.MockTransport(
                lambda request, content=content: httpx.Response(200, stream=httpx.ByteStream(content))))
            with self.subTest(code=code):
                with self.assertRaises(ReadRefused) as raised:
                    client.get("/api/sdk/settings")
                self.assertEqual(raised.exception.code, code)

    def test_sends_bearer_only_to_the_fixed_origin(self):
        seen = []
        client = ReadOnlyProvider(KEY, transport=httpx.MockTransport(
            lambda request: seen.append(request) or httpx.Response(200, stream=httpx.ByteStream(b"{}"))))
        client.get("/api/sdk/agents/me")
        self.assertEqual(str(seen[0].url), ORIGIN + "/api/sdk/agents/me")
        self.assertEqual(seen[0].headers["authorization"], "Bearer " + KEY)
        self.assertNotIn(KEY, repr(client.observations))

    def test_requires_a_key(self):
        with self.assertRaises(ReadRefused):
            ReadOnlyProvider("")


if __name__ == "__main__":
    unittest.main()
