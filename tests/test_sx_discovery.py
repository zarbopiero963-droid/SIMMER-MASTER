import json
import unittest

from simmer_master.multiprovider.sx_discovery import read_toronto_catalog
from simmer_master.multiprovider.sx_v3_read import SXV3Read, TORONTO

A = "0x" + "a" * 64
B = "0x" + "b" * 64


class TorontoDiscoveryTests(unittest.TestCase):
    def reader(self, replies):
        self.requests = []
        outcomes = iter(replies)

        def get(url, pairs):
            self.requests.append((url, dict(pairs)))
            status, data = next(outcomes)
            return status, json.dumps({"status": "success", "data": data}).encode()

        return SXV3Read(TORONTO, public_transport=get)

    def test_short_page_uses_only_official_cursor_and_projects(self):
        reader = self.reader([
            (200, {"markets": [{"marketHash": A, "sportId": 2, "private": "do not return"}],
                   "nextKey": "p1"}),
            (200, {"markets": [{"marketHash": B, "liveEnabled": False}]})
        ])
        result = read_toronto_catalog(reader, filters={"leagueId": 8})
        self.assertTrue(result.complete)
        self.assertEqual(result.rows, ({"marketHash": A, "sportId": 2},
                                       {"marketHash": B, "liveEnabled": False}))
        self.assertEqual([url for url, _ in self.requests],
                         ["https://api.toronto.sx.bet/markets/active"] * 2)
        self.assertNotIn("paginationKey", self.requests[0][1])
        self.assertEqual(self.requests[1][1]["paginationKey"], "p1")
        self.assertEqual(self.requests[0][1]["leagueId"], self.requests[1][1]["leagueId"])

    def test_no_caller_cursor_identity_or_scope_override(self):
        reader = self.reader([])
        for filters in ({"paginationKey": "x"}, {"account": "other"},
                        {"environment": "LIVE"}, {"url": "https://example.invalid"}):
            with self.assertRaises(ValueError):
                read_toronto_catalog(reader, filters=filters)
        self.assertFalse(self.requests)

    def test_no_fallback_on_provider_deny_or_empty_terminal(self):
        denied = read_toronto_catalog(self.reader([(403, {})]), filters={})
        self.assertEqual((denied.rows, denied.complete, denied.reason),
                         ((), False, "UPSTREAM_READ_FAILED"))
        self.assertEqual(len(self.requests), 1)
        empty = read_toronto_catalog(self.reader([(200, {"markets": []})]), filters={})
        self.assertEqual((empty.rows, empty.complete, empty.reason), ((), True, None))
