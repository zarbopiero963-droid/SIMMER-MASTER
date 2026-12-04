"""Contract and idempotency tests use simulated responses; no provider write."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest
from urllib.parse import parse_qs, urlsplit

from simmer_master.catalog import CatalogReads
from simmer_master.markets.import_review import ScopedImportReview, draft_import
from simmer_master.policy import PolicyViolation, require_read
from simmer_master.rest_reads import HttpResponse, ProviderError, SimmerRestReads
from simmer_master.storage.journal import Journal

A = "0x" + "a" * 64
B = "0x" + "b" * 64
URL = "https://polymarket.com/event/test-event"
PIN = "fixture-agent"


class ImportReviewTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.journal = Journal(self.root, "r04-review", create=True)
        self.calls = []
        self.pin_on_wire = PIN
        self.observed = {}

    def send(self, method, url, headers, timeout):
        parts = urlsplit(url)
        query = parse_qs(parts.query)
        self.assertEqual((method, parts.scheme, parts.netloc), ("GET", "https", "api.simmer.markets"))
        self.calls.append((parts.path, query))
        if parts.path == "/api/sdk/agents/me":
            payload = {"agent_id": self.pin_on_wire, "real_trading_enabled": False}
        else:
            self.assertEqual(parts.path, "/api/sdk/markets/check")
            (selector, values), = query.items()
            self.assertIn(selector, {"condition_id", "ticker"})
            payload = self.observed.get(values[0], {"exists": False})
        if isinstance(payload, Exception):
            raise payload
        if isinstance(payload, HttpResponse):
            return payload
        return HttpResponse(200, {"Content-Type": "application/json"}, json.dumps(payload).encode())

    def adapter(self, pin=PIN, journal=None):
        reads = SimmerRestReads("fixture-r04", authorised_sim_agent_id=pin,
                               transport=self.send, catalog_enabled=True)
        return ScopedImportReview(CatalogReads(reads), journal or self.journal)

    def test_exact_wire_contracts_remain_outside_runtime_policy(self):
        cases = [
            (draft_import("polymarket", URL, condition_ids=[A]),
             "/api/sdk/markets/import", {"polymarket_url": URL, "shared": False, "market_ids": [A]}),
            (draft_import("kalshi_market", "kx-test"),
             "/api/sdk/markets/import/kalshi", {"kalshi_url": "KX-TEST"}),
            (draft_import("kalshi_event", "https://kalshi.com/markets/kx-test"),
             "/api/sdk/markets/import/kalshi/event", {"event_ticker": "KX-TEST"}),
        ]
        for draft, route, body in cases:
            self.assertFalse(draft.executable)
            self.assertEqual(draft.wire_review(), ("POST", route, body))
            for method in ("GET", "POST"):
                with self.assertRaises(PolicyViolation):
                    require_read(method, route, {}, catalog=True)

    def test_duplicate_half_window_and_no_provider_permit(self):
        self.observed[A] = {"exists": True, "market_id": "sim-market-1"}
        impl = self.adapter()
        out = impl.inspect("polymarket", URL, condition_ids=[B, A])
        self.assertEqual(out["status"], "PARTIALLY_PRESENT_BLOCKED")
        self.assertFalse(out["execution_permitted"])
        self.assertEqual(self.calls, [
            ("/api/sdk/agents/me", {}), ("/api/sdk/markets/check", {"condition_id": [A]}),
            ("/api/sdk/agents/me", {}), ("/api/sdk/markets/check", {"condition_id": [B]}),
        ])
        self.calls.clear()
        self.observed[B] = {"exists": True, "market_id": "sim-market-2"}
        again = self.adapter(journal=Journal(self.root, "r04-review")).inspect(
            "polymarket", "https://www.polymarket.com/event/test-event/", condition_ids=[A, B])
        self.assertEqual(again["status"], "ALREADY_PRESENT")
        self.assertEqual(again["review_ref"], out["review_ref"])
        self.pin_on_wire = "different-agent"
        alternate = self.adapter(pin=self.pin_on_wire).inspect("polymarket", URL, condition_ids=[A, B])
        self.assertNotEqual(alternate["review_ref"], out["review_ref"])

    def test_journal_concurrency_for_one_canonical_intent(self):
        review = self.adapter()
        with ThreadPoolExecutor(max_workers=4) as pool:
            result = list(pool.map(lambda _: review.inspect("kalshi_market", "kx-test"), range(8)))
        self.assertEqual(len({r["review_ref"] for r in result}), 1)
        self.assertTrue(all(r["status"] == "ABSENCE_OBSERVED_NOT_AUTHORIZED" and
                            r["execution_permitted"] is False for r in result))
        self.assertEqual(self.journal.operation_status(result[0]["review_ref"])["resolution"], "NO_DISPATCH")

    def test_event_cannot_fallback_to_market(self):
        result = self.adapter().inspect("kalshi_event", "kx-test")
        self.assertEqual(result, {"status": "BLOCKED_PROVIDER_CONTRACT", "execution_permitted": False})
        self.assertEqual(self.calls, [])

    def test_invalid_or_unbounded_target_never_calls_transport(self):
        for kind, target, ids in (
            ("polymarket", URL, []), ("polymarket", URL, [A, "0x" + "A" * 64]),
            ("polymarket", URL + "?other=1", [A]), ("polymarket", URL + "#", [A]),
            ("polymarket", "https://kalshi.com/event/test", [A]),
            ("polymarket", "https://polymarket.com.invalid/event/test", [A]),
            ("kalshi_market", "https://kalshi.com/markets/unknown/two", []),
            ("kalshi_market", "kx-test", [A]), ("kalshi_event", "kx-test\n", []),
        ):
            with self.subTest(kind=kind, target=target), self.assertRaises(ProviderError):
                self.adapter().inspect(kind, target, condition_ids=ids)
        self.assertEqual(self.calls, [])

    def test_unknown_observation_does_not_continue_or_retry(self):
        for observation, code in (
            ({"exists": True}, "BLOCKED_PROVIDER_CONTRACT"),
            ({"exists": False, "market_id": "conflict"}, "BLOCKED_PROVIDER_CONTRACT"),
            (HttpResponse(402, {"Payment-Required":"mock"}, b"not echoed"), "BLOCKED_PROVIDER_CONTRACT"),
            (HttpResponse(429, {"Retry-After":"9"}, b"not echoed"), "RATE_LIMITED"),
            (TimeoutError("fixture"), "TIMEOUT"),
        ):
            self.observed[A] = observation
            self.calls.clear()
            with self.subTest(code=code), self.assertRaises(ProviderError) as err:
                self.adapter().inspect("polymarket", URL, condition_ids=[A, B])
            self.assertEqual(err.exception.code, code)
            self.assertEqual(self.calls[-1], ("/api/sdk/markets/check", {"condition_id": [A]}))
            self.assertEqual(len(self.calls), 2)
        self.pin_on_wire = "wrong"
        self.calls.clear()
        with self.assertRaises(ProviderError) as err:
            self.adapter().inspect("kalshi_market", "kx-test")
        self.assertEqual(err.exception.code, "SCOPE_DENIED")
        self.assertEqual(len(self.calls), 1)
