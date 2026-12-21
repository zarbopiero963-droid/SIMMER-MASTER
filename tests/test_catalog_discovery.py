import unittest

from simmer_master.multiprovider.discovery import CatalogPage, scan_catalog


class CatalogDiscoveryTests(unittest.TestCase):
    def scan(self, pages, *, max_pages=4, clock=lambda: 0.0):
        self.cursors = []
        replies = iter(pages)

        def read(cursor):
            self.cursors.append(cursor)
            reply = next(replies)
            if isinstance(reply, Exception):
                raise reply
            return reply

        return scan_catalog(read, str, max_pages=max_pages, max_age_seconds=5, clock=clock)

    def test_terminal_and_empty_are_complete(self):
        report = self.scan([CatalogPage(("asset-a",), "p1"), CatalogPage(("asset-b",), None)])
        self.assertEqual(self.cursors, [None, "p1"])
        self.assertEqual(report.rows, ("asset-a", "asset-b"))
        self.assertTrue(report.complete)
        self.assertTrue(self.scan([CatalogPage((), None)]).complete)

    def test_repeated_cursor_does_not_promote_incomplete_page(self):
        report = self.scan([CatalogPage(("a",), "p1"), CatalogPage(("b",), "p1")])
        self.assertEqual(report.rows, ("a",))
        self.assertEqual(report.reason, "CURSOR_REPEATED")

    def test_duplicate_identity_is_drift_even_if_last_page(self):
        report = self.scan([CatalogPage(("a",), "p1"), CatalogPage(("a",), None)])
        self.assertFalse(report.complete)
        self.assertEqual(report.reason, "PAGINATION_DRIFT")

    def test_page_budget_and_redacted_failure(self):
        page = CatalogPage(("a",), "p1")
        self.assertEqual(self.scan([page], max_pages=1).reason, "PAGE_BUDGET")
        error = self.scan([page, RuntimeError("private query and cursor")])
        self.assertEqual((error.rows, error.complete, error.reason), (("a",), False, "UPSTREAM_READ_FAILED"))
        self.assertNotIn("private", repr(error))

    def test_stale_scan_withholds_accumulated_rows(self):
        time = iter([0.0, 0.0, 1.0, 2.0, 6.0])
        report = self.scan([CatalogPage(("a",), "p1"), CatalogPage(("b",), None)],
                           clock=lambda: next(time))
        self.assertEqual((report.rows, report.complete, report.reason), ((), False, "STALE_SCAN"))

    def test_invalid_page_and_clock(self):
        self.assertEqual(self.scan([CatalogPage(("a",), "")]).reason, "INVALID_PAGE")
        time = iter([1.0, 0.0])
        self.assertEqual(self.scan([], clock=lambda: next(time)).reason, "CLOCK_UNCERTAIN")
        self.assertFalse(self.cursors)

    def test_clock_regression_between_reads_discards_prior_rows(self):
        time = iter([0.0, 0.0, 2.0, 1.0])
        report = self.scan([CatalogPage(("a",), "p1")], clock=lambda: next(time))
        self.assertEqual((report.rows, report.complete, report.reason), ((), False, "CLOCK_UNCERTAIN"))
        self.assertEqual(self.cursors, [None])

    def test_failed_or_non_numeric_clock_never_calls_reader(self):
        for clock in (lambda: "0", lambda: False, lambda: float("nan"), iter(()).__next__):
            report = self.scan([], clock=clock)
            self.assertEqual((report.rows, report.complete, report.reason), ((), False, "CLOCK_UNCERTAIN"))
            self.assertFalse(self.cursors)

    def test_equal_ids_in_distinct_host_profiles_never_fallback(self):
        from simmer_master.multiprovider.core import (
            Capability, Environment, MarketKey, Profile, Registry, UnboundCapability,
        )

        toronto = Profile("sx-bet", Environment.TORONTO)
        demo = Profile("kalshi", Environment.DEMO)
        live = Profile("sx-bet", Environment.LIVE)
        registry = Registry()
        calls = []

        def page(profile, *, fail=False):
            def read(cursor):
                calls.append((profile, cursor))
                if fail:
                    raise ValueError("provider denied the read")
                return CatalogPage((MarketKey(profile, "same-id"),), None)
            return read

        registry.bind(toronto, Capability.MARKET_DATA, page(toronto, fail=True))
        registry.bind(demo, Capability.MARKET_DATA, page(demo))

        def scan(profile):
            return scan_catalog(registry.require(profile, Capability.MARKET_DATA),
                                lambda key: key.native_id, max_pages=2, max_age_seconds=5)
        first = scan(toronto)
        self.assertEqual((first.rows, first.reason), ((), "UPSTREAM_READ_FAILED"))
        self.assertEqual(calls, [(toronto, None)])
        second = scan(demo)
        self.assertEqual(second.rows[0].native_id, "same-id")
        self.assertNotEqual(second.rows[0], MarketKey(toronto, "same-id"))
        self.assertEqual(second.rows[0].profile, demo)
        with self.assertRaises(UnboundCapability):
            scan(live)
        self.assertEqual(calls, [(toronto, None), (demo, None)])
