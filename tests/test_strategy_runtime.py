from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import unittest
from unittest.mock import patch

from simmer_master.execution.paper import PaperLedger, Snapshot
from simmer_master.strategy_runtime import PaperRuntime


def snap(token, ts, bid="0.4", ask="0.5", depth="10", status="OPEN"):
    bids, asks = ((bid, depth),), ((ask, depth),)
    return Snapshot(token, ts, f"obs-{ts}", f"obs-{ts}", ts, bids, asks, bids, asks, status)


def leg(token, ts, side="BUY", size="2", *, depth="10", status="OPEN",
        bid="0.4", ask="0.5", stop=None, profit=None):
    return (token, side, size, "1" if side == "BUY" else "0.01",
            snap(token, ts, bid, ask, depth, status), stop, profit)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ledger = self.reopen()
        self.runtime = PaperRuntime(self.ledger)
        for k in ("BATCH", "DUTCHING", "MONITOR", "MANUAL_EXIT"):
            self.runtime.grant(k, "s", k, expires=100, kind=k, version=1, interval_ms=1)

    def reopen(self):
        return PaperLedger(self.root, "fixture", mode="PAPER", opening_cash="25", fee_rate="0", freshness_ms=5)

    def run_tick(self, run, ts, legs, kind="BATCH"):
        return self.runtime.tick(grant=kind, principal=kind, strategy="s", run=run, version=1,
                                 now_ms=ts, interval_ms=1, kind=kind, legs=legs)

    def test_partial_dutching_and_independent_denials(self):
        self.runtime.enable(True)
        out = self.run_tick("a", 1, [leg("x", 1, depth="1"), leg("y", 1, status="RESOLVED"),
                                    leg("z", 1, status="SUSPENDED"), leg("w", 1)], kind="DUTCHING")
        self.assertEqual(["PARTIAL", "DENIED", "DENIED", "FILLED"], [x["status"] for x in out["legs"]])
        self.assertEqual(2, self.ledger.state()["receipt_count"])
        self.assertEqual("47/2", self.ledger.state()["cash"])

    def test_recovery_and_revocation(self):
        with self.assertRaisesRegex(ValueError, "disabled"):
            self.run_tick("a", 1, [leg("x", 1)])
        self.runtime.enable(True)
        out = self.run_tick("a", 1, [leg("x", 1)])
        self.runtime = PaperRuntime(self.reopen())
        self.assertEqual(out, self.runtime.result("s", "a"))
        self.assertEqual(out, self.run_tick("a", 1, [leg("x", 1)]))
        with self.assertRaisesRegex(ValueError, "already used"):
            self.run_tick("a", 1, [leg("x", 1, size="3")])
        self.runtime.revoke("BATCH")
        self.runtime = PaperRuntime(self.reopen())
        with self.assertRaisesRegex(ValueError, "grant"):
            self.run_tick("b", 2, [leg("x", 2)])
        with self.assertRaisesRegex(ValueError, "grant"):
            self.run_tick("m", 100, [leg("x", 100, "SELL")], "MANUAL_EXIT")
        self.assertEqual(1, self.ledger.state()["receipt_count"])
        self.assertEqual(out, self.runtime.result("s", "a"))

    def test_concurrent_threshold_and_manual_cashout(self):
        self.runtime.enable(True)
        self.run_tick("open", 1, [leg("x", 1)])
        with ThreadPoolExecutor(max_workers=2) as pool:
            stop = pool.submit(self.run_tick, "exit", 2, [leg("x", 2, "SELL", stop="0.1")], "MONITOR")
            manual = pool.submit(self.run_tick, "manual", 2, [leg("x", 2, "SELL")], "MANUAL_EXIT")
            records = [stop.result(), manual.result()]
        self.assertEqual(["DENIED", "FILLED"], sorted(r["legs"][0]["status"] for r in records))
        self.assertEqual(2, self.ledger.state()["receipt_count"])
        self.assertEqual({}, self.ledger.state()["positions"])

    def test_take_profit_and_manual_independent_of_switch(self):
        self.runtime.enable(True)
        self.run_tick("open", 1, [leg("x", 1), leg("y", 1)])
        r = self.run_tick("take", 2, [leg("x", 2, "SELL", bid="0.8", ask="0.9", profit="0.2")], "MONITOR")
        self.assertEqual("TAKE_PROFIT", r["legs"][0]["trigger"])
        self.runtime.enable(False)
        r = self.run_tick("manual", 3, [leg("y", 3, "SELL")], "MANUAL_EXIT")
        self.assertEqual("FILLED", r["legs"][0]["status"])

    def test_failure_after_match_then_restart_is_atomic(self):
        self.runtime.enable(True)
        match = self.ledger._match

        def fail(*args, **kwargs):
            match(*args, **kwargs)
            raise RuntimeError("simulated failure before commit")

        with patch.object(self.ledger, "_match", side_effect=fail):
            with self.assertRaises(RuntimeError):
                self.run_tick("crash", 1, [leg("x", 1)])
        self.runtime = PaperRuntime(self.reopen())
        self.assertIsNone(self.runtime.result("s", "crash"))
        self.assertEqual(0, self.ledger.state()["receipt_count"])
        self.assertEqual("25", self.ledger.state()["cash"])
        self.runtime.revoke("BATCH")
        with self.assertRaisesRegex(ValueError, "grant"):
            self.run_tick("crash", 2, [leg("x", 2)])
        self.assertEqual(0, self.ledger.state()["receipt_count"])

    @unittest.skipUnless(hasattr(os, "fork"), "requires POSIX process crash")
    def test_hard_exit_after_match_leaves_no_receipt_or_charge(self):
        self.runtime.enable(True)
        pid = os.fork()
        if pid == 0:
            try:
                match = self.ledger._match

                def die(*args, **kwargs):
                    match(*args, **kwargs)
                    os._exit(74)

                with patch.object(self.ledger, "_match", side_effect=die):
                    self.run_tick("hard-crash", 1, [leg("x", 1)])
            finally:
                os._exit(99)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(74, os.waitstatus_to_exitcode(status))
        self.runtime = PaperRuntime(self.reopen())
        self.assertIsNone(self.runtime.result("s", "hard-crash"))
        self.assertEqual(0, self.ledger.state()["receipt_count"])
        self.assertEqual("25", self.ledger.state()["cash"])

    def test_stop_and_take_profit_compete_for_same_position(self):
        self.runtime.enable(True)
        self.run_tick("open", 1, [leg("x", 1)])
        with ThreadPoolExecutor(max_workers=2) as pool:
            stop = pool.submit(self.run_tick, "stop", 2, [leg("x", 2, "SELL", stop="0.1")], "MONITOR")
            take = pool.submit(self.run_tick, "take", 2, [leg("x", 2, "SELL", bid="0.8", ask="0.9", profit="0.2")], "MONITOR")
            records = []
            for future in (stop, take):
                try:
                    records.append(future.result())
                except ValueError as exc:
                    self.assertRegex(str(exc), "not due")
        self.assertEqual(1, len(records))
        self.assertIn(records[0]["legs"][0]["trigger"], {"STOP_LOSS", "TAKE_PROFIT"})
        self.assertEqual(2, self.ledger.state()["receipt_count"])

    def test_grant_scope_and_dedicated_account(self):
        self.runtime.enable(True)
        with self.assertRaisesRegex(ValueError, "grant"):
            self.runtime.tick(grant="BATCH", principal="BATCH", strategy="other", run="a", version=1,
                              now_ms=1, interval_ms=1, kind="BATCH", legs=[leg("x", 1)])
        with self.assertRaisesRegex(ValueError, "admission path"):
            self.ledger.execute(key="different-engine-123", token="x", side="BUY", quantity="1",
                                limit_price="1", snapshot=snap("x", 1), now_ms=1)


if __name__ == "__main__":
    unittest.main()
