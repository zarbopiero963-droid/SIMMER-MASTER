import json
import unittest
from datetime import datetime, timezone
from random import Random

from simmer_master.replay.strategy_rules import OfflineRuleStream, compile_replay_strategy, replay_rules
from simmer_master.strategy_rules import Observation
from simmer_master.replay.backtest import replay
from simmer_master.replay.tapes import TapeError, parse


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

    def test_the_terms_of_an_expression_count_for_the_limit(self):
        """#298 R1 3: 1500 quotes and 101 elements pass 150000, and one comparison alone does not."""
        self.tape["quotes"] = [[second, "m", 31, 32, 4, 4] for second in range(1, 1501)]
        wide = {"op": "ADD", "terms": [{"op": "ADD", "terms": [{"field": "ask_micros"}] * 32}] * 3}
        for left, refused in ((wide, True), (wide["terms"][0], False)):
            self.strategy["branches"][0]["condition"] = {"version": 1, "condition": {"op": "LT", "left": left, "right": {"value": 1}}}
            self.strategy["branches"] = self.strategy["branches"][:1]
            if refused:
                with self.assertRaisesRegex(TapeError, "offline limit"):
                    self.evaluate(1500)
            else:
                self.assertEqual(self.evaluate(1500)["replay"]["outcomes"], [])

    def test_the_catalogue_of_the_offline_management_tells_every_form(self):
        from simmer_master.strategy_management_stdio import _catalog
        known, name = _catalog(()), {"field": "ask_micros"}
        for op, fields in known["presence"].items():
            compile_replay_strategy(self.with_(({"op": op} | name | ({"max_gap_s": fields["max_gap_s"][1]} if "max_gap_s" in fields else {}))))
        for op, size in known["expressions"]["operations"].items():
            for count in size.values():
                compile_replay_strategy(self.with_({"op": "GT", "left": {"op": op, "terms": [name] * count}, "right": {"value": 1}}))
        for op in known["expressions"]["comparators"]:
            compile_replay_strategy(self.with_({"op": op, "left": name, "right": {"value": 1}}))

    def with_(self, condition):
        self.strategy["branches"][0]["condition"] = {"version": 1, "condition": condition}
        return self.strategy

    def test_golden_same_rule_reads_current_quote_fills_on_next(self):
        report = self.evaluate()
        self.assertEqual(self.evaluate(), report)
        # 2 × 43 + 1 charged on buy, 2 × 50 − 1 received on sell.
        replay = report["replay"]
        self.assertEqual(replay["outcomes"],
                         [(0, "virtual_fill", 2, 43, 2, 1),
                          (1, "virtual_fill", 4, 50, 2, 1)])  # and no sale of what has just been sold
        self.assertEqual(replay["ending_cash_micros"], 212)
        self.assertEqual(replay["fee_micros"], 2)
        self.assertEqual(replay["slippage_micros"], 4)
        self.assertEqual((report["gross_pnl_micros"], report["net_pnl_micros"]), (14, 12))
        self.assertEqual([x["signal_index"] for x in report["trace"]], [0, 1, None])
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

    def test_a_sale_without_shares_is_not_spent_and_stops_the_branches_below(self):
        """As in PAPER: a ONCE sale stays for the first position, and no purchase below it slips in."""
        sale = branch("exit", "GTE", "bid_micros", 40, "sell")
        sale["condition"]["condition"] = {"op": "ONCE", "condition": sale["condition"]["condition"]}
        self.strategy["branches"] = [sale, branch("entry", "GTE", "ask_micros", 1, "buy")]
        self.tape["quotes"] = [[1, "m", 45, 46, 4, 4], [2, "m", 30, 31, 4, 4], [3, "m", 41, 42, 4, 4], [4, "m", 41, 42, 4, 4], [5, "m", 42, 43, 4, 4]]
        report = self.evaluate(cutoff=6)
        self.assertEqual([x["signal_index"] for x in report["trace"]], [None, 0, 1, 2, 3])
        self.assertEqual([x.get("nothing_to_sell") for x in report["trace"]], [True, None, None, None, None])
        self.assertEqual([b["rule_id"] for b in report["trace"][0]["examined"]], ["exit"])
        self.assertEqual([(x[1], x[4]) for x in report["replay"]["outcomes"]],
                         [("virtual_fill", 2), ("virtual_fill", 2), ("virtual_fill", 2), ("censored", 0)])

    def test_the_shares_are_those_the_replay_reports(self):
        """The position seen by the rules must follow every way in which an instruction gets nothing."""
        self.strategy["branches"] = [branch("exit", "GTE", "bid_micros", 40, "sell"), branch("entry", "LTE", "ask_micros", 32, "buy")]
        rows = [[1, "m", 30, 31, 4, 4], [2, "m", 45, 46, 4, 4], [3, "m", 45, 46, 4, 4], [4, "m", 45, 46, 4, 4]]
        for change, state, sales in (({}, "virtual_fill", 1), ({"starting_cash_micros": 50}, "insufficient_cash", 0),
                                     ({"quotes": [rows[0], [2, "m", 45, 46, 4, 1], *rows[2:]]}, "no_liquidity", 0),
                                     ({"quotes": [rows[0], *([ts + 9, *rest] for ts, *rest in rows[1:])]}, "expired", 0),
                                     ({"starting_cash_micros": 95}, "virtual_fill", 1), ({"starting_cash_micros": 94}, "insufficient_cash", 0)):
            with self.subTest(change):
                self.tape |= {"quotes": rows, "starting_cash_micros": 200} | change
                report = replay_rules(json.dumps(self.tape).encode(), self.strategy, end_epoch_s=30, slippage_bps=100)
                self.assertEqual([x[1] for x in report["replay"]["outcomes"]][:1 + sales], [state] + ["virtual_fill"] * sales)
                self.assertEqual(len(report["replay"]["outcomes"]), 1 + sales)
                self.assertEqual(sum("nothing_to_sell" in x for x in report["trace"]), 2 if sales else 3)

    def test_at_every_row_the_rules_and_the_replay_agree_on_the_shares(self):
        draw, seen = Random(20261229), set()
        self.strategy["branches"] = [branch("entry", "LTE", "ask_micros", 32, "buy"), branch("exit", "GTE", "bid_micros", 0, "sell")]
        for _ in range(60):
            stamps = sorted(draw.sample(range(1, 40), 12))
            self.tape |= {"starting_cash_micros": draw.choice((66, 70, 90, 200)), "quotes": [
                [ts, "m", ask - 1, ask, draw.choice((1, 4, 4)), draw.choice((1, 4, 4))] for ts in stamps for ask in (draw.choice((28, 31, 32, 34, 60)),)]}
            for ts, row in zip(stamps, self.evaluate(cutoff=50)["trace"]):
                if len(row["examined"]) == 2:  # the purchase has declined: only the shares decide on the sale
                    held = bool(self.evaluate(cutoff=ts + 1)["replay"]["positions"])
                    self.assertEqual("nothing_to_sell" not in row, held)
                    seen.add(held)
        self.assertEqual(seen, {True, False})

    def test_the_second_purchase_needs_what_the_first_round_left(self):
        """63 for a purchase, 39 back from the sale, 65 for the next: 89 are enough, 88 are not."""
        self.strategy["branches"] = [branch("entry", "GTE", "bid_micros", 30, "buy"), branch("exit", "LTE", "bid_micros", 25, "sell")]
        self.tape["quotes"] = [[1, "m", 30, 31, 4, 4], [2, "m", 25, 31, 4, 4], [3, "m", 20, 40, 4, 4], [4, "m", 30, 32, 4, 4], [5, "m", 20, 32, 4, 4]]
        for cash, bought in ((89, True), (88, False)):
            self.tape["starting_cash_micros"] = cash
            report = replay_rules(json.dumps(self.tape).encode(), self.strategy, end_epoch_s=6)
            self.assertEqual([x[1] for x in report["replay"]["outcomes"]][:3], ["virtual_fill", "virtual_fill", "virtual_fill" if bought else "insufficient_cash"])
            self.assertEqual("nothing_to_sell" not in report["trace"][4], bought)

    def test_a_price_of_nothing_is_no_sale_and_slippage_is_checked_first(self):
        rows = json.dumps(self.tape | {"signals": [[1, "m", "buy", 2, 2], [2, "m", "sell", 2, 4]]}).encode()
        self.assertEqual([x[1] for x in replay(parse(rows), slippage_bps=10_000)["outcomes"]], ["virtual_fill", "no_liquidity"])
        self.tape["quotes"][1:] = [[2, "m", 40, 42, 4, 4], [4, "m", 0, 52, 4, 4]]
        rows = json.dumps(self.tape | {"signals": [[1, "m", "buy", 2, 2], [2, "m", "sell", 2, 4]]}).encode()
        self.assertEqual([x[1] for x in replay(parse(rows))["outcomes"]], ["virtual_fill", "no_liquidity"])
        for wrong in (-1, 10_001, True, "1"):
            with self.assertRaisesRegex(ValueError, "slippage"):
                replay_rules(json.dumps(self.tape).encode(), self.strategy, end_epoch_s=5, slippage_bps=wrong)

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
