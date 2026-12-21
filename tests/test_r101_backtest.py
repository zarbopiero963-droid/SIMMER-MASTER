import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from simmer_master.replay.qualification import qualify
from simmer_master.replay.tapes import TapeError


class QualificationTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.tape = {
            "version": 1, "source": "synthetic", "starting_cash_micros": 200,
            "fee_bps": 0, "quotes": [[2, "m", 40, 42, 4, 4], [4, "m", 51, 52, 4, 4]],
            "signals": [[1, "m", "buy", 2, 2], [3, "m", "sell", 2, 4]],
        }
        self.manifest = {
            "version": 1, "start_epoch_s": 1, "end_epoch_s": 5,
            "fee_bps": 100, "slippage_bps": 100,
            # Manual oracle: paid 86 + 1 and received 100 - 1.
            "expected": {
                "outcomes": [[0, "virtual_fill", 2, 43, 2, 1],
                             [1, "virtual_fill", 4, 50, 2, 1]],
                "positions": [], "ending_cash_micros": 212,
                "open_mark_micros": 0, "fees_micros": 2, "slippage_micros": 4,
                "gross_pnl_micros": 14, "net_pnl_micros": 12,
            },
        }

    def run_case(self):
        tape_raw = json.dumps(self.tape).encode()
        digest = hashlib.sha256(tape_raw).hexdigest()
        (self.folder / (digest + ".json")).write_bytes(tape_raw)
        self.manifest["tape_sha256"] = digest
        return qualify(json.dumps(self.manifest).encode(), folder=self.folder)

    def test_round_trip_exact_and_reproducible(self):
        result = self.run_case()
        self.assertEqual(result["status"], "MATCH")
        self.assertEqual(result, self.run_case())
        self.assertEqual(result["environment"], "OFFLINE")

    def test_cutoff_excludes_quote_for_fill_and_mark(self):
        self.manifest["end_epoch_s"] = 4
        self.manifest["expected"] = {
            "outcomes": [[0, "virtual_fill", 2, 43, 2, 1],
                         [1, "censored", None, None, 0, 0]],
            "positions": [["m", 2]], "ending_cash_micros": 113,
            "open_mark_micros": 80, "fees_micros": 1, "slippage_micros": 2,
            "gross_pnl_micros": -6, "net_pnl_micros": -7,
        }
        initial = self.run_case()
        self.tape["quotes"][1][2:4] = [95, 98]
        self.tape["quotes"].append([5, "m", 99, 100, 4, 4])
        mutated = self.run_case()
        self.assertEqual(initial["status"], "MATCH")
        self.assertEqual(mutated["status"], "MATCH")
        self.assertEqual(initial["actual"], mutated["actual"])
        self.assertEqual(initial["marks"], [{"market": "m", "as_of_epoch_s": 2,
                                             "last_observed_bid_micros": 40}])
        self.assertNotEqual(initial["tape_sha256"], mutated["tape_sha256"])

    def test_signal_cannot_fill_at_own_timestamp(self):
        self.tape["quotes"].insert(0, [1, "m", 9, 10, 4, 4])
        self.assertEqual(self.run_case()["status"], "MATCH")

    def test_mismatch_and_unversioned_parameters(self):
        self.manifest["expected"]["net_pnl_micros"] = 13
        result = self.run_case()
        self.assertEqual(result["status"], "MISMATCH")
        self.assertEqual(result["mismatched_fields"], ["net_pnl_micros"])
        self.manifest["version"] = True
        with self.assertRaises(TapeError):
            self.run_case()

    def test_no_guessing_missing_market_quotes(self):
        self.manifest["end_epoch_s"] = 2
        with self.assertRaises(TapeError):
            self.run_case()

    def test_deadline_observed_without_quote_is_expired(self):
        self.tape["quotes"][1][0] = 5
        self.manifest["end_epoch_s"] = 6
        self.manifest["expected"] = {
            "outcomes": [[0, "virtual_fill", 2, 43, 2, 1],
                         [1, "expired", None, None, 0, 0]],
            "positions": [["m", 2]], "ending_cash_micros": 113,
            "open_mark_micros": 102, "fees_micros": 1, "slippage_micros": 2,
            "gross_pnl_micros": 16, "net_pnl_micros": 15,
        }
        self.assertEqual(self.run_case()["status"], "MATCH")

    def test_trusted_operator_window(self):
        from simmer_master.operator_policy import OperatorPolicy
        self.run_case()
        policy = OperatorPolicy(b'{"version":1,"general":{},"module":{"replay":{"replay_window_seconds":3}}}')
        with self.assertRaises(TapeError):
            qualify(json.dumps(self.manifest).encode(), folder=self.folder, policy=policy)
