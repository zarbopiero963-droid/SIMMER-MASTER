import json
from types import SimpleNamespace
import unittest

from simmer_master.multiprovider.sx_market_observation import observe_toronto_market
from simmer_master.multiprovider.sx_v3_read import SXV3Read, TORONTO

H = "0x" + "a" * 64
OTHER = "0x" + "b" * 64
LEVEL = {"percentageOdds": "0.5", "size": "1", "newestOrderCreatedAtMs": 1}


def reply(data):
    return 200, json.dumps({"status": "success", "data": data}).encode()


class ObservationTests(unittest.TestCase):
    def make_reader(self, listings, book=None):
        self.public, self.scoped = [], []
        def public(url, pairs):
            self.public.append((url, pairs))
            return reply(listings)
        def private(url, pairs):
            self.scoped.append((url, pairs))
            return reply(book) if book is not None else (403, b"")
        return SXV3Read(TORONTO, public_transport=public, scoped_transport=private,
                        account="local", scopes={"MARKET_DATA_READ"})

    def test_absence_suspension_scope_and_invalid_identity_never_query_book(self):
        for rows, market, state, scope in (
            ([], "NOT_RETURNED", "NOT_CHECKED", True),
            ([{"marketHash": H, "status": "SUSPENDED"}], "SUSPENDED", "NOT_CHECKED", True),
            ([{"marketHash": H, "status": "ACTIVE"}], "FOUND", "SCOPE_MISSING", False),
            ([{"marketHash": OTHER}], "INVALID", "NOT_CHECKED", True)):
            result = observe_toronto_market(self.make_reader(rows), H, book_permitted=scope)
            self.assertEqual((result["marketState"], result["bookState"]), (market, state))
            self.assertEqual(result["orderability"], "NOT_ASSESSED")
            self.assertEqual(len(self.public), 1)
            self.assertEqual(self.scoped, [])

    def test_valid_empty_levels_distinguish_from_deny_and_wrong_book(self):
        for book, expected in (
            ({"marketHash": H, "version": "1", "outcomeOne": [], "outcomeTwo": []}, "EMPTY"),
            ({"marketHash": H, "version": "1", "outcomeOne": [LEVEL], "outcomeTwo": []}, "HAS_LEVELS"),
            ({"marketHash": OTHER, "version": "1", "outcomeOne": [], "outcomeTwo": []}, "INVALID"),
            (None, "DENIED")):
            reader = self.make_reader([{"marketHash": H}], book)
            result = observe_toronto_market(reader, H, book_permitted=True)
            self.assertEqual((result["bookState"], result["bookSource"]), (expected, "REST_RESPONSE"))
            self.assertEqual(len(self.scoped), 1)

    def test_stale_bound_view_and_late_rest_response_do_not_look_empty(self):
        for state, data, expected in (("STALE", None, "STALE"), ("NEED_SEED", None, "UNAVAILABLE"),
                                       ("STREAM", SimpleNamespace(sides=((), ())), "EMPTY")):
            reader = self.make_reader([{"marketHash": H}])
            result = observe_toronto_market(reader, H, book_permitted=True, bound_book=lambda: (state, data))
            self.assertEqual((result["bookSource"], result["bookState"]), ("BOUND_VIEW", expected))
            self.assertEqual(self.scoped, [])
        reader = self.make_reader([{"marketHash": H}], {
            "marketHash": H, "version": "1", "outcomeOne": [], "outcomeTwo": []})
        clock = iter((0.0, 0.1, 21.0))
        result = observe_toronto_market(reader, H, book_permitted=True, request_clock=lambda: next(clock))
        self.assertEqual(result["bookState"], "STALE")

    def test_registry_opt_in_and_public_fence(self):
        from simmer_master.multiprovider.sx_mcp import OBSERVE, build_isolated_registry
        def public(url, pairs):
            return reply([{"marketHash": H, "status": "ACTIVE"}])
        registry = build_isolated_registry(profile=TORONTO, public_transport=public, discovery=True)
        vanilla = build_isolated_registry(profile=TORONTO, public_transport=public)
        self.assertNotIn(OBSERVE, vanilla.dispatch)
        self.assertFalse(registry.accepts(OBSERVE, "inputSchema", {"marketHash": H, "account": "other"}))
        result = registry.dispatch[OBSERVE](marketHash=H)
        self.assertTrue(registry.accepts(OBSERVE, "outputSchema", result))
        self.assertEqual(result["bookState"], "SCOPE_MISSING")

    def test_book_404_does_not_override_observed_market_or_equal_503(self):
        for status, expected in ((404, "NOT_RETURNED"), (503, "UNAVAILABLE")):
            calls = []
            def public(*args):
                return reply([{"marketHash": H, "status": "ACTIVE"}])
            def scoped(*args):
                calls.append(args)
                return status, b""
            reader = SXV3Read(TORONTO, public_transport=public, scoped_transport=scoped,
                              account="local", scopes={"MARKET_DATA_READ"})
            result = observe_toronto_market(reader, H, book_permitted=True)
            self.assertEqual((result["marketState"], result["bookState"], result["bookSource"]),
                             ("FOUND", expected, "REST_RESPONSE"))
            self.assertEqual(len(calls), 1)
