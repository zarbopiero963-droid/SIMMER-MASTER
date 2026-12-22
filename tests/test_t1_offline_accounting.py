"""Historical fixture accounting only; no scheduler-to-order path."""
import json
import unittest

from simmer_master.replay.backtest import replay, replay_partitioned
from simmer_master.replay.tapes import load


class ScopedReplayTest(unittest.TestCase):
    def tape(self, signals, *, cash=1000, quotes=None, source="synthetic"):
        return json.dumps({
            "version": 1, "source": source, "starting_cash_micros": cash, "fee_bps": 100,
            "quotes": quotes if quotes is not None else [[2, "m", 40, 42, 10, 10],
                                                       [4, "m", 51, 52, 10, 10],
                                                       [5, "m", 99, 100, 10, 10]],
            "signals": signals,
        }).encode()

    def test_share_one_fixture_book_and_keep_positions_cash_and_fees_separate(self):
        alpha = self.tape([[1, "m", "buy", 6, 2], [3, "m", "sell", 6, 4]])
        beta = self.tape([[1, "m", "buy", 6, 2], [3, "m", "sell", 4, 4]])
        gamma = self.tape([[1, "m", "buy", 4, 2]])
        tapes = (("beta", beta), ("gamma", gamma), ("alpha", alpha))
        result = replay_partitioned(tapes, end_epoch_s=5, slippage_bps=100)
        self.assertEqual(result, replay_partitioned(tuple(reversed(tapes)), end_epoch_s=5,
                                                   slippage_bps=100))
        self.assertFalse(result["executable"])
        self.assertEqual(result["environment"], "OFFLINE")
        rows = result["strategies"]
        self.assertEqual(list(rows), ["alpha", "beta", "gamma"])
        self.assertEqual(rows["alpha"]["outcomes"], [(0,"virtual_fill",2,43,6,3),
                                                      (1,"virtual_fill",4,50,6,3)])
        self.assertEqual(rows["alpha"]["ending_cash_micros"], 1036)
        self.assertEqual(rows["alpha"]["pnl_marked_micros"], 36)
        self.assertEqual(rows["alpha"]["positions"], [])
        self.assertEqual(rows["beta"]["outcomes"][0][1], "no_liquidity")
        self.assertEqual(rows["beta"]["outcomes"][1][1], "insufficient_position")
        self.assertEqual(rows["beta"]["ending_cash_micros"], 1000)
        self.assertEqual(rows["gamma"]["positions"], [("m", 4)])
        self.assertEqual(rows["gamma"]["ending_cash_micros"], 826)
        self.assertEqual(rows["gamma"]["open_mark_micros"], 204)
        self.assertEqual(rows["gamma"]["pnl_marked_micros"], 30)
        self.assertEqual(result["net_pnl_micros"], 66)
        self.assertEqual(result["fee_micros"], 8)
        self.assertEqual(result["gross_pnl_micros"], 74)

    def test_budget_is_independent_and_cutoff_removes_later_quote(self):
        alpha = self.tape([[1, "m", "buy", 6, 2]], cash=250)
        beta = self.tape([[1, "m", "buy", 6, 2], [3, "m", "sell", 6, 5]])
        result = replay_partitioned((("alpha", alpha), ("beta", beta)), end_epoch_s=4)
        self.assertEqual(result["strategies"]["alpha"]["outcomes"][0][1], "insufficient_cash")
        self.assertEqual(result["strategies"]["beta"]["outcomes"][1][1], "censored")
        self.assertEqual(result["strategies"]["beta"]["positions"], [("m",6)])
        self.assertEqual(result["strategies"]["beta"]["open_mark_micros"], 240)

    def test_mismatch_and_nonfixture_rejected(self):
        a = self.tape([[1,"m","buy",1,2]])
        b = self.tape([[1,"m","buy",1,2]], quotes=[[2,"m",40,43,10,10]])
        for input_ in ((("a",a),("a",a)), (("a",a),("b",b)),
                       (("a",self.tape([],source="historical_import")),)):
            with self.assertRaises(ValueError):
                replay_partitioned(input_, end_epoch_s=5)

    def test_legacy_replay_report_unchanged(self):
        actual = replay(load("pr14-synthetic-v1"), slippage_bps=100)
        self.assertEqual(actual["report_sha256"],
                         "bf76be6b5b21b24054b93739bd0142d50d666389a0da51b4092e6eef4cee5adc")
