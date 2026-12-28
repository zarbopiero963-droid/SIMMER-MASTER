import unittest

import httpx
from simmer_master.markets.combos import PublicComboCatalog, URL
from simmer_master.provider_http import ProviderError


def payload():
    return {"markets": [{"condition_id": "0x" + "0" * 64, "position_ids": ["1", "2"],
                         "outcomes": ["Yes", "No"], "outcome_prices": ["0.375", "0.625"],
                         "title": "Synthetic catalog using no text fields"}], "next_cursor": None}


class TestComboCatalog(unittest.IsolatedAsyncioTestCase):
    async def test_fixed_keyless_get(self):
        async def handler(request):
            self.assertEqual(request.method, "GET")
            self.assertEqual(str(request.url).split("?")[0], URL)
            self.assertEqual(dict(request.url.params), {"limit": "10", "cursor": "+/01="})
            self.assertNotIn("authorization", request.headers)
            self.assertNotIn("cookie", request.headers)
            return httpx.Response(200, json=payload())
        a = PublicComboCatalog(enabled=True, transport=httpx.MockTransport(handler))
        result = await a.page(limit=10, cursor="+/01=")
        self.assertEqual(result.source, "local_fixture")
        self.assertEqual(result.legs[0].tokens, ("1", "2"))
        self.assertEqual(str(result.legs[0].prices[0]), "0.375")
        self.assertNotIn("Synthetic", repr(result))

    async def test_fit_to_trusted_profile_and_validation(self):
        async def forbidden(_):
            self.fail("Network called before validation")
        t = httpx.MockTransport(forbidden)
        with self.assertRaisesRegex(ProviderError, "disabled"):
            await PublicComboCatalog(transport=t).page()
        for opts in ({"limit": True}, {"limit": 101}, {"cursor": "abc&extra=1"}, {"cursor": "a"*257}):
            with self.subTest(opts=opts), self.assertRaises(ProviderError):
                await PublicComboCatalog(enabled=True, transport=t).page(**opts)

    async def test_statuses_no_fallback_or_retry(self):
        for code, expected in ((302, "POLICY_DENIED"), (403, "BLOCKED_AUTHORIZATION"),
                               (429, "RATE_LIMITED"), (503, "UPSTREAM_UNAVAILABLE")):
            calls = []
            async def handler(req):
                calls.append(req)
                return httpx.Response(code, headers={"location": "https://example.invalid/", "retry-after": "120"})
            a = PublicComboCatalog(enabled=True, transport=httpx.MockTransport(handler))
            with self.subTest(code=code), self.assertRaises(ProviderError) as found:
                await a.page()
            self.assertEqual(found.exception.code, expected)
            if code == 429:
                self.assertEqual(found.exception.retry_after_ms, 120000)
                with self.assertRaises(ProviderError):
                    await a.page()
            self.assertEqual(len(calls), 1)

    async def test_fail_closed_on_malformed_envelopes(self):
        cases = []
        p = payload()
        p["markets"] *= 2
        cases.append(p)
        p = payload()
        p["markets"][0]["outcomes"].reverse()
        cases.append(p)
        p = payload()
        p["markets"][0]["outcome_prices"] = [True, "0.625"]
        cases.append(p)
        cases += [{"markets": []}, {"markets": [], "next_cursor": "same"}, {"markets": "unknown", "next_cursor": None}]
        for bad in cases:
            async def handler(_):
                return httpx.Response(200, json=bad)
            with self.subTest(bad=bad), self.assertRaises(ProviderError):
                await PublicComboCatalog(enabled=True, transport=httpx.MockTransport(handler)).page(cursor="same")

    async def test_timeout_and_body_ceiling(self):
        async def timeout(req):
            raise httpx.ReadTimeout("unsafe upstream details", request=req)
        async def oversize(_):
            return httpx.Response(200, content=b" " * 262145)
        for handler in (timeout, oversize):
            with self.assertRaises(ProviderError) as found:
                await PublicComboCatalog(enabled=True, transport=httpx.MockTransport(handler)).page()
            self.assertNotIn("unsafe upstream", str(found.exception))
