"""Offline tests for the P1 market comparison. Synthetic records only."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import unittest
from unittest.mock import patch

from simmer_master.market_comparison import compare_markets
from simmer_master.multiprovider.core import Environment, Market, MarketKey, Outcome, Profile

EXPIRY = datetime(2026, 12, 30, 20, 0, tzinfo=timezone.utc)


def market(provider="sx_bet", environment=Environment.TORONTO, **changes):
    values = dict(key=MarketKey(Profile(provider, environment), "native-1"), title="A - B", currency="USDC",
                  tick=Decimal("0.01"), precision=2, expires_at=EXPIRY, resolution_rules="Final score",
                  outcomes=(Outcome("1", "Home"), Outcome("2", "Away")))
    return Market(**(values | changes))


class MarketComparisonTest(unittest.TestCase):
    source = market()
    target = market("kalshi", Environment.DEMO)

    def statuses(self, source, target):
        return {row["field"]: row["status"] for row in compare_markets(source, target)["fields"]}

    def test_identical_statements_never_become_a_verdict(self):
        with patch("socket.socket", side_effect=AssertionError("network not allowed")):
            report = compare_markets(self.source, self.target)
        self.assertEqual({row["status"] for row in report["fields"]}, {"EQUAL"})
        self.assertEqual((report["same_event"], report["compatibility"], report["evidence"], report["executable"]),
                         ("NOT_VERIFIED", "NOT_VERIFIED", "CALLER_SUPPLIED", False))
        self.assertIn("fees", report["not_compared"])
        self.assertIn("order_minimum_and_maximum", report["not_compared"])
        self.assertEqual(json.loads(json.dumps(report)), report)

    def test_each_field_reports_its_own_difference(self):
        changes = {"currency": ("currency", "USD"), "tick": ("tick", Decimal("0.02")), "precision": ("precision", 3),
                   "expires_at": ("expires_at", EXPIRY + timedelta(seconds=1)),
                   "resolution_rules": ("resolution_rules", "final score"),
                   "outcome_labels": ("outcomes", (Outcome("1", "Home"), Outcome("2", "Draw")))}
        for field, (name, value) in changes.items():
            with self.subTest(field):
                expected = dict.fromkeys(changes, "EQUAL") | {field: "DIFFERENT"}
                self.assertEqual(self.statuses(self.source, replace(self.target, **{name: value})), expected)

    def test_absent_value_is_unknown_on_either_side_or_both(self):
        for field, name, empty in (("currency", "currency", None), ("tick", "tick", None),
                                   ("precision", "precision", None), ("expires_at", "expires_at", None),
                                   ("resolution_rules", "resolution_rules", None), ("outcome_labels", "outcomes", ())):
            source, target = replace(self.source, **{name: empty}), replace(self.target, **{name: empty})
            for pair in ((source, self.target), (self.source, target), (source, target)):
                with self.subTest(field):
                    self.assertEqual(self.statuses(*pair)[field], "UNKNOWN")

    def test_both_stated_values_are_reported_on_their_own_side(self):
        report = compare_markets(self.source, replace(self.target, currency="USD"))
        self.assertEqual(report["fields"][0], {"field": "currency", "source": "USDC", "target": "USD",
                                               "status": "DIFFERENT"})

    def test_zero_precision_is_a_value(self):
        source = replace(self.source, tick=Decimal("1"), precision=0)
        self.assertEqual(self.statuses(source, self.target)["precision"], "DIFFERENT")

    def test_equal_values_in_other_notations_match_exactly(self):
        rome = EXPIRY.astimezone(timezone(timedelta(hours=1)))
        target = replace(self.target, tick=Decimal("0.0100"), expires_at=rome,
                         outcomes=(Outcome("x", "Away"), Outcome("y", "Home")))
        self.assertEqual(set(self.statuses(self.source, target).values()), {"EQUAL"})
        long = Decimal("0.0100000000000000000000000000000000001")
        self.assertEqual(self.statuses(replace(self.source, precision=None),
                                       replace(self.target, tick=long, precision=None))["tick"], "DIFFERENT")
        hundred = replace(self.source, tick=Decimal("1E+2"), precision=None)
        report = compare_markets(hundred, replace(self.target, tick=Decimal("100"), precision=None))
        self.assertEqual([r["source"] for r in report["fields"] if r["field"] == "tick"], ["100"])

    def test_repeated_labels_are_not_collapsed(self):
        source = replace(self.source, outcomes=(Outcome("1", "Home"), Outcome("2", "Home")))
        target = replace(self.target, outcomes=(Outcome("1", "Home"),))
        self.assertEqual(self.statuses(source, target)["outcome_labels"], "DIFFERENT")

    def test_identity_is_shown_per_side_and_inputs_are_checked(self):
        report = compare_markets(self.source, self.target)
        self.assertEqual(report["source"], {"provider": "sx_bet", "environment": "TORONTO",
                                            "native_id": "native-1", "title": "A - B"})
        self.assertEqual((report["target"]["provider"], report["target"]["environment"]), ("kalshi", "DEMO"))
        for pair in ((self.source, self.source), (self.source, None), ({}, self.target),
                     (self.source, market("sx_bet", Environment.DEMO)), (market("other"), self.target)):
            with self.subTest(pair=pair), self.assertRaises(ValueError):
                compare_markets(*pair)


if __name__ == "__main__":
    unittest.main()
