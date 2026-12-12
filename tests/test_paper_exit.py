"""Exact offline oracles; no external book or account access."""
from dataclasses import replace
from fractions import Fraction as F
import unittest

from simmer_master.execution.paper import Snapshot
from simmer_master.risk.paper_exit import decide_paper_exit


class PaperExitTest(unittest.TestCase):
    def setUp(self):
        bids = (("0.5", "1"), ("0.4", "2"))
        asks = (("0.6", "5"),)
        self.book = Snapshot("A", 10_000, "a", "a", 10_000, bids, asks, bids[::-1], asks, "OPEN")

    def decide(self, **args):
        defaults = dict(mode="PAPER", token="A", quantity=F(3), basis=F("1.5"),
                        snapshot=self.book, now_ms=10_050, freshness_ms=50, fee_rate="0",
                        stop_loss="0.1", take_profit="0.1")
        return decide_paper_exit(**(defaults | args))

    def test_depth_and_fee_oracle_coincides_with_stop_calculation(self):
        result = self.decide(fee_rate="0.1")
        self.assertEqual((result.reason, result.gross, result.modeled_fee),
                         ("STOP_LOSS", F("1.3"), F("0.073")))
        self.assertEqual(result.net_return, F("-0.273") / F("1.5"))

    def test_exact_threshold_edges_and_non_trigger(self):
        self.assertEqual(self.decide(quantity=F(1), basis=F("0.625"),
                                     stop_loss="0.20").reason, "STOP_LOSS")
        result = self.decide(quantity=F(1), basis=F("0.4"), take_profit="0.25")
        self.assertEqual((result.reason, result.net_return), ("TAKE_PROFIT", F("0.25")))
        self.assertEqual(self.decide(quantity=F(1), basis=F("0.4"),
                                     take_profit="0.250000000000000001").reason, "NO_THRESHOLD_MET")

    def test_take_profit_not_based_on_mid_or_best_bid(self):
        self.assertEqual(self.decide(basis=F("1.2"), stop_loss=None,
                                     take_profit="0.1").reason, "NO_THRESHOLD_MET")

    def test_no_return_for_insufficient_depth(self):
        result = self.decide(quantity=F("3.01"), stop_loss="0.0001")
        self.assertEqual((result.reason, result.net_return), ("INSUFFICIENT_OBSERVED_DEPTH", None))

    def test_bad_sources_never_trigger(self):
        faults = [dict(snapshot=None), dict(token="B"), dict(now_ms=10_051), dict(now_ms=9_999),
                  dict(snapshot=replace(self.book, market_status="SUSPENDED")),
                  dict(snapshot=replace(self.book, rest_event_ms=10_001)),
                  dict(snapshot=replace(self.book, rest_hash="b")),
                  dict(snapshot=replace(self.book, rest_bids=(("0.5", "1"),)))]
        for fault in faults:
            with self.subTest(fault=fault):
                result = self.decide(**fault)
                self.assertEqual((result.reason, result.net_return), ("NO_QUALIFIED_BOOK", None))

    def test_no_implicit_modes_thresholds_fees_or_approximations(self):
        faults = [dict(mode="SIM"), dict(mode="LIVE"), dict(mode=None), dict(quantity=3.0),
                  dict(basis=F(0)), dict(stop_loss="1.01"), dict(take_profit="0"),
                  dict(stop_loss=None, take_profit=None), dict(fee_rate=None), dict(fee_rate="1")]
        for fault in faults:
            with self.subTest(fault=fault), self.assertRaises(ValueError):
                self.decide(**fault)


if __name__ == "__main__":
    unittest.main()
