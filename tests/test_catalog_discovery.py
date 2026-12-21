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
