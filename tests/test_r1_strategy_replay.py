import json
import unittest
from datetime import datetime, timezone

from simmer_master.replay.strategy_rules import OfflineRuleStream, compile_replay_strategy, replay_rules
from simmer_master.strategy_rules import Observation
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

    def test_stream_rebuild_keeps_priority_unknown_and_consumed_once(self):
        stop = branch("unknown_first", "EQ", "bid_qty", 0, "sell")
        once = branch("entry", "GTE", "ask_micros", 40, "buy")
        once["condition"]["condition"] = {
            "op": "ONCE", "condition": once["condition"]["condition"],
        }
        self.strategy["branches"] = [stop, once]
        _, branches = compile_replay_strategy(self.strategy)
        stream = OfflineRuleStream(branches)

        def step(engine, second, *, missing=False):
            at = datetime.fromtimestamp(second, timezone.utc)
            sample = {"ask_micros": Observation(41, at)}
            if not missing:
                sample["bid_qty"] = Observation(4, at)
            return engine.advance(sample, at=at)

        self.assertIsNone(step(stream, 1, missing=True)[0])
        self.assertEqual(step(stream, 2)[1], "THEN")
        restored = OfflineRuleStream(branches)
        step(restored, 1, missing=True)
        step(restored, 2)
        state = json.loads(json.dumps(stream.checkpoint()))
        checkpointed = OfflineRuleStream.from_checkpoint(branches, state)
        original, rebuilt = step(stream, 3), step(restored, 3)
        self.assertEqual(rebuilt, original)
        self.assertEqual(step(checkpointed, 3), original)
        state[1]["version"] = True
        with self.assertRaises(ValueError):
            OfflineRuleStream.from_checkpoint(branches, state)
        self.assertIsNone(rebuilt[0])
        self.assertEqual(rebuilt[2][1]["decision"]["reason"], "LATCHED")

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

    def temporal_case(self, samples, node, *, cutoff=20):
        self.tape["quotes"] = [[t, "m", ask - 1, ask, 4, 4] for t, ask in samples]
        one = branch("entry", "EQ", "ask_micros", 1, "buy")
        one["condition"]["condition"] = node
        self.strategy["branches"] = [one]
        return self.evaluate(cutoff=cutoff)

    def test_for_restarts_after_gap_and_never_uses_future_rows(self):
        node = {"op": "FOR", "duration_s": 2, "max_gap_s": 1,
                "condition": {"op": "GTE", "field": "ask_micros", "value": 40}}
        data = [(1, 41), (2, 41), (4, 41), (5, 41), (6, 41), (7, 45)]
        before = self.temporal_case(data, node, cutoff=7)
        after = self.temporal_case(data[:-1] + [(7, 80), (8, 90)], node, cutoff=7)
        self.assertEqual([x["signal_index"] for x in before["trace"]],
                         [None, None, None, None, 0])
        self.assertEqual(before["trace"], after["trace"])
        self.assertEqual(before["replay"]["outcomes"], after["replay"]["outcomes"])
        self.assertEqual(before["replay"]["outcomes"][0][1], "censored")

    def test_cross_requires_previous_current_and_does_not_cross_at_equality(self):
        node = {"op": "CROSS_ABOVE", "field": "ask_micros", "value": 42, "max_gap_s": 1}
        report = self.temporal_case([(1, 40), (2, 42), (3, 43), (4, 39), (6, 44), (7, 45)], node)
        self.assertEqual([x["signal_index"] for x in report["trace"]],
                         [None, None, 0, None, None, None])
        self.assertEqual(report["replay"]["outcomes"][0][2], 4)

    def test_once_is_not_consumed_by_unselected_rule_and_does_not_reset_after_gap(self):
        node = {"op": "ONCE", "condition": {"op": "GTE", "field": "ask_micros", "value": 40}}
        self.temporal_case([(1, 45), (2, 43), (3, 44), (8, 50)], node)
        self.strategy["branches"].insert(0, branch("higher", "EQ", "ask_micros", 45, "buy"))
        result = self.evaluate(cutoff=10)
        self.assertEqual(result["trace"][0]["deferred"][0]["decision"]["truth"], "TRUE")
        self.assertEqual([x["signal_index"] for x in result["trace"]], [0, 1, None, None])
        self.assertEqual(result, self.evaluate(cutoff=10))
        self.strategy["branches"][1]["else"] = {"action": "sell", "quantity": 1, "expires_after_s": 2}
        with self.assertRaises(TapeError):
            self.evaluate(cutoff=10)

    def test_if_else_uses_false_only_and_unknown_vetoes_lower_branch(self):
        node = {"op": "CROSS_ABOVE", "field": "ask_micros", "value": 42, "max_gap_s": 1}
        self.temporal_case([(1, 40), (2, 41), (4, 44), (5, 45)], node)
        self.strategy["branches"][0]["else"] = {"action": "buy", "quantity": 1, "expires_after_s": 2}
        self.strategy["branches"].append(branch("lower", "GTE", "ask_micros", 40, "buy"))
        result = self.evaluate(cutoff=6)
        self.assertEqual([x["signal_index"] for x in result["trace"]], [None, 0, None, 1])
        self.assertEqual([x["selected_side"] for x in result["trace"]], [None, "ELSE", None, "ELSE"])
        self.assertEqual(result["replay"]["outcomes"][0][4], 1)
