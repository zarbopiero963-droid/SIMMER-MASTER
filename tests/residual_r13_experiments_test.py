from fractions import Fraction
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from simmer_master.replay.experiments import compare
from simmer_master.replay.tapes import TapeError, load

PIN = "e7c81510c2d75494ea42057eb5b09274ebe9e8db3a6b56c766fd2982c1ba370a"
BASE = {"version": 1, "tape_sha256": PIN, "start_epoch_s": 1000,
        "end_epoch_s": 1010, "fee_bps": [0, 100, 333]}


def encoded(data):
    return json.dumps(data).encode()


class ExperimentTest(unittest.TestCase):
    def test_exact_oracle_ignores_same_tick_and_quotes_after_window(self):
        report = compare(encoded(BASE))
        self.assertEqual(report["dataset_source"], "synthetic")
        self.assertEqual(report["provenance"], "local_model_not_provider_verified")
        self.assertEqual((report["quote_count"], report["signal_count"]), (3, 2))
        cost = 2 * 340000
        mark = 2 * 360000
        for scenario, fee in zip(report["scenarios"], BASE["fee_bps"], strict=True):
            expected_fee = -(-Fraction(cost * fee, 10000) // 1)
            self.assertEqual(scenario["fees_micros"], expected_fee)
            self.assertEqual(scenario["ending_cash_micros"], 2500000 - cost - expected_fee)
            self.assertEqual(scenario["open_mark_micros"], mark)
            self.assertEqual(scenario["marked_pnl_micros"], mark - cost - expected_fee)
            self.assertEqual(scenario["outcomes"],
                [(0, "virtual_fill", 1005, 340000, 2, expected_fee),
                 (1, "expired", None, None, 0, 0)])
        later = compare(encoded(dict(BASE, end_epoch_s=1011)))
        self.assertEqual([x["virtual_fills"] for x in later["scenarios"]], [2, 2, 2])
        self.assertNotEqual(report["comparison_sha256"], later["comparison_sha256"])

    def test_rejects_bad_manifests_before_loading_tape(self):
        invalid = [dict(BASE, version=True), dict(BASE, tape_sha256="../outside"),
                   dict(BASE, fee_bps=[True]), dict(BASE, fee_bps=[0, 0]),
                   dict(BASE, fee_bps=list(range(9))), dict(BASE, fee_bps=[1, 0]),
                   dict(BASE, fee_bps=[10001]), dict(BASE, end_epoch_s=1000),
                   dict(BASE, end_epoch_s=3000000), dict(BASE, script="not_allowed"),
                   dict(BASE, folder="not_allowed")]
        with patch("simmer_master.replay.experiments.load") as mocked_load:
            for item in [*map(encoded, invalid), b'{"a":1,"a":2}', b"x" * 4097, b"\xff"]:
                with self.subTest(item=item[:80]), self.assertRaises(TapeError):
                    compare(item)
            mocked_load.assert_not_called()
        for item in [dict(BASE, start_epoch_s=1011, end_epoch_s=1020),
                     dict(BASE, tape_sha256="a" * 64)]:
            with self.assertRaises(TapeError):
                compare(encoded(item))

    def test_bundled_pin_and_user_tape_content_address_are_separate(self):
        with patch("simmer_master.replay.tapes.files") as locator:
            locator.return_value.joinpath.return_value.read_bytes.return_value = b"{}"
            with self.assertRaisesRegex(TapeError, "Bundled tape digest mismatch"):
                load("pr14-synthetic-v1")
        with tempfile.TemporaryDirectory() as folder:
            body = {"version": 1, "source": "historical_import", "starting_cash_micros": 500000,
                    "fee_bps": 11, "quotes": [[1000,"a",200000,300000,2,2],[1005,"a",200000,300000,2,2]],
                    "signals": [[1000,"a","buy",1,1006]]}
            data = encoded(body)
            digest = hashlib.sha256(data).hexdigest()
            target = Path(folder) / (digest + ".json")
            target.write_bytes(data)
            report = compare(encoded(dict(BASE, tape_sha256=digest)), folder=folder)
            self.assertEqual(report["dataset_source"], "historical_import")
            self.assertEqual(report["provenance"], "local_model_not_provider_verified")
            target.write_bytes(data + b" ")
            with self.assertRaisesRegex(TapeError, "Dataset digest mismatch"):
                compare(encoded(dict(BASE, tape_sha256=digest)), folder=folder)

    def test_operator_budgets_are_validated_before_loading_and_do_not_change_receipt(self):
        expected = compare(encoded(BASE))
        self.assertEqual(compare(encoded(BASE), max_scenarios=3, max_window_seconds=10), expected)
        with patch("simmer_master.replay.experiments.load") as mocked_load:
            for limits in ({"max_scenarios": 2}, {"max_scenarios": True},
                           {"max_scenarios": 9}, {"max_window_seconds": 9},
                           {"max_window_seconds": 0}):
                with self.subTest(limits=limits), self.assertRaises(TapeError):
                    compare(encoded(BASE), **limits)
            mocked_load.assert_not_called()

    def test_cli_budget_rejects_without_output(self):
        command = [sys.executable, "-m", "simmer_master.replay.experiments"]
        bad = subprocess.run(command + ["--max-scenarios", "2"], input=encoded(BASE),
                             capture_output=True, timeout=10)
        self.assertEqual((bad.returncode, bad.stdout), (2, b""))
        good = subprocess.run(command + ["--max-scenarios", "3", "--max-window-seconds", "10"],
                              input=encoded(BASE), capture_output=True, check=True, timeout=10)
        self.assertEqual(json.loads(good.stdout), json.loads(encoded(compare(encoded(BASE)))))

    def test_cli_matches_python_and_reports_invalid_input_without_payload(self):
        command = [sys.executable, "-m", "simmer_master.replay.experiments"]
        results = [subprocess.run(command, input=encoded(BASE), capture_output=True,
                                  check=True, timeout=10) for _ in range(2)]
        self.assertEqual(results[0].stdout, results[1].stdout)
        expected = json.loads(encoded(compare(encoded(BASE))))
        self.assertEqual(json.loads(results[0].stdout), expected)
        bad = subprocess.run(command, input=b'{"private":"not-for-output"}',
                             capture_output=True, timeout=10)
        self.assertEqual(bad.returncode, 2)
        self.assertEqual(bad.stdout, b"")
        self.assertNotIn(b"not-for-output", bad.stderr)
