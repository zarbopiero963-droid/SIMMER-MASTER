import json
import unittest

from simmer_master.replay.strategy_rules import replay_rules
from simmer_master.replay.tapes import TapeError


def branch(name, op, field, value, action):
    return {"id": name, "condition": {"version": 1, "condition": {
        "op": op, "field": field, "value": value,
    }}, "action": action, "quantity": 2, "expires_after_s": 2}


class TestRuleReplay(unittest.TestCase):
    def setUp(self):
        self.tape = {
            "version": 1, "source": "synthetic", "starting_cash_micros": 200,
            "fee_bps": 100, "quotes": [[1, "m", 31, 32, 4, 4], [2, "m", 40, 42, 4, 4],
                                     [4, "m", 51, 52, 4, 4]], "signals": [],
        }
        self.strategy = {"version": 1, "market": "m", "branches": [
            branch("entry", "LTE", "ask_micros", 32, "buy"),
            branch("exit", "GTE", "bid_micros", 40, "sell"),
        ]}

    def evaluate(self, cutoff=5):
        return replay_rules(json.dumps(self.tape).encode(), self.strategy, end_epoch_s=cutoff,
                            slippage_bps=100)

    def test_golden_same_rule_reads_current_quote_fills_on_next(self):
        report = self.evaluate()
        self.assertEqual(self.evaluate(), report)
        # 2 × 43 + 1 charged on buy, 2 × 50 − 1 received on sell.
        replay = report["replay"]
        self.assertEqual(replay["outcomes"],
                         [(0, "virtual_fill", 2, 43, 2, 1),
                          (1, "virtual_fill", 4, 50, 2, 1),
                          (2, "censored", None, None, 0, 0)])
        self.assertEqual(replay["ending_cash_micros"], 212)
        self.assertEqual(replay["fee_micros"], 2)
        self.assertEqual(replay["slippage_micros"], 4)
        self.assertEqual((report["gross_pnl_micros"], report["net_pnl_micros"]), (14, 12))
        self.assertEqual([x["signal_index"] for x in report["trace"]], [0, 1, 2])
        self.assertEqual([x["rule_id"] for x in report["trace"][1]["examined"]],
                         ["entry", "exit"])

    def test_future_quotes_cannot_change_prior_decisions_or_cutoff_mark(self):
        before = self.evaluate(cutoff=4)
        self.tape["quotes"][-1][2:4] = [95, 98]
        self.tape["quotes"].append([5, "m", 99, 100, 4, 4])
        after = self.evaluate(cutoff=4)
        self.assertEqual(before["trace"], after["trace"])
        self.assertEqual(before["replay"]["outcomes"], after["replay"]["outcomes"])
        self.assertEqual(before["replay"]["open_mark_micros"], 80)
        self.assertEqual(after["replay"]["open_mark_micros"], 80)
        self.assertNotEqual(before["report_sha256"], after["report_sha256"])

    def test_ordered_conflict_emits_only_one_signal_per_row(self):
        self.strategy["branches"][1] = branch("exit", "GTE", "bid_micros", 0, "sell")
        report = self.evaluate()
        self.assertEqual([b["rule_id"] for b in report["trace"][0]["examined"]], ["entry"])
        self.assertEqual(report["replay"]["outcomes"][0], (0, "virtual_fill", 2, 43, 2, 1))

    def test_rejects_mixed_inputs_missing_market_and_duplicate_ids(self):
        branch2 = self.strategy["branches"][1]
        branch2["id"] = "entry"
        with self.assertRaises(TapeError):
            self.evaluate()
        branch2["id"] = "exit"
        self.strategy["market"] = "missing"
        with self.assertRaises(TapeError):
            self.evaluate(cutoff=2)
        self.strategy["market"] = "m"
        self.tape["signals"] = [[1, "m", "buy", 2, 2]]
        with self.assertRaises(TapeError):
            self.evaluate()
