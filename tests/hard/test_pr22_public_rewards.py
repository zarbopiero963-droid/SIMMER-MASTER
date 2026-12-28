from datetime import date
from decimal import Decimal
import unittest

import httpx

from simmer_master.provider_http import ProviderError
from simmer_master.wallet.rewards import PublicMarketRewards, _project


CONDITION = "0x" + "1" * 64
ASSET = "0x" + "A" * 40
SECOND = "0x" + "b" * 40


def page(config=None):
    rows = [dict(id=1, asset_address=ASSET, start_date="2020-01-01",
                 end_date="2040-01-01", rate_per_day=1)] if config is None else config
    return dict(limit=100, count=1, next_cursor="LTE=",
                data=[dict(condition_id=CONDITION, rewards_config=rows)])


class PR22RewardContract(unittest.TestCase):
    def test_public_exact_get_without_auth_or_client_data(self):
        seen = []
        def handler(request):
            seen.append(request)
            self.assertEqual(request.method, "GET")
            self.assertEqual(str(request.url), f"https://clob.polymarket.com/rewards/markets/{CONDITION}?sponsored=true")
            self.assertNotIn("authorization", request.headers)
            self.assertNotIn("cookie", request.headers)
            self.assertEqual(request.content, b"")
            return httpx.Response(200, json=page())
        adapter = PublicMarketRewards(enabled=True, transport=httpx.MockTransport(handler))
        result = adapter.status(CONDITION, sponsored=True)
        self.assertEqual(result.daily_rates_by_asset, ((ASSET.lower(), "1"),))
        self.assertEqual((result.rate_unit, result.source, result.has_positive_active_rate),
                         ("asset_units/day", "local_fixture", True))
        self.assertEqual(len(seen), 1)
        with self.assertRaisesRegex(ProviderError, "not enabled"):
            PublicMarketRewards(transport=httpx.MockTransport(handler)).status(CONDITION)
        with self.assertRaises(ProviderError) as err:
            adapter.status("not-a-condition")
        self.assertEqual(err.exception.code, "VALIDATION_ERROR")
        self.assertEqual(len(seen), 1)

    def test_by_asset_exact_inclusive_dated_projection(self):
        common = dict(start_date="2026-12-04", end_date="2026-12-04")
        rows = [dict(common, id=1, asset_address=ASSET, rate_per_day=Decimal("0.10000001")),
                dict(common, id=2, asset_address=ASSET, rate_per_day=Decimal("0.2")),
                dict(common, id=3, asset_address=SECOND, rate_per_day=2),
                dict(common, id=4, asset_address=ASSET, rate_per_day=100, end_date="2026-12-05", start_date="2026-12-05")]
        now = date(2026, 12, 4)
        expected = ((ASSET.lower(), "0.30000001"), (SECOND, "2"))
        self.assertEqual(_project(page(rows), CONDITION, now, "local_fixture").daily_rates_by_asset, expected)
        self.assertEqual(_project(page(list(reversed(rows))), CONDITION, now, "local_fixture").daily_rates_by_asset, expected)
        empty = dict(limit=100, count=0, next_cursor="LTE=", data=[])
        self.assertFalse(_project(empty, CONDITION, now, "local_fixture").has_positive_active_rate)

    def test_unreliable_envelope_scope_and_incomplete_pages_refused(self):
        for payload in (dict(page(), next_cursor="next"), dict(page(), count=0),
                        dict(page(), data=[{"condition_id": "unbound"}]),
                        page([dict(page()["data"][0]["rewards_config"][0], rate_per_day=True)]),
                        page([dict(page()["data"][0]["rewards_config"][0], start_date="2026-12-99")]),
                        page(page()["data"][0]["rewards_config"] * 2)):
            with self.assertRaises(ProviderError) as err:
                _project(payload, CONDITION, date(2026, 12, 4), "local_fixture")
            self.assertIn(err.exception.code, {"BLOCKED_PROVIDER_CONTRACT", "SCOPE_DENIED"})

    def test_no_redirect_retry_or_rate_fallback(self):
        calls = []
        def handler(req):
            calls.append(req.url.host)
            return httpx.Response(302, headers={"Location": "https://example.invalid/"})
        a = PublicMarketRewards(enabled=True, transport=httpx.MockTransport(handler))
        for _ in range(12):
            with self.assertRaises(ProviderError):
                a.status(CONDITION)
        with self.assertRaises(ProviderError) as e:
            a.status(CONDITION)
        self.assertEqual(e.exception.code, "RATE_LIMITED")
        self.assertEqual(calls, ["clob.polymarket.com"] * 12)
        for status, expected in ((401, "BLOCKED_AUTHORIZATION"), (403, "BLOCKED_AUTHORIZATION"), (429, "RATE_LIMITED")):
            b = PublicMarketRewards(enabled=True, transport=httpx.MockTransport(
                lambda req: httpx.Response(status, headers={"Retry-After": "1"})))
            with self.assertRaises(ProviderError) as e:
                b.status(CONDITION)
            self.assertEqual(e.exception.code, expected)
