from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import unittest
from unittest.mock import patch

from simmer_master.execution.paper import PaperLedger, Snapshot
from simmer_master.strategy_runtime import PaperRuntime
from simmer_master.strategy_config import ConfigStore


def snap(token, ts, bid="0.4", ask="0.5", depth="10", status="OPEN"):
    bids, asks = ((bid, depth),), ((ask, depth),)
    return Snapshot(token, ts*1000, f"obs-{ts}", f"obs-{ts}", ts*1000, bids, asks, bids, asks, status)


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
        self.config = ConfigStore(self.root / "r101.sqlite", provider="local", environment="paper",
                                  account="fixture", capabilities={"entry", "exit"})
        self.spec = dict(sport="fixture", competition="fixture", market="fixture", entry=[{"field":"price_bps","op":"gte","value":0}], exit=[{"field":"price_bps","op":"gte","value":0}],
                         actions=[{"kind":"entry","fraction_bps":10000},{"kind":"exit","fraction_bps":10000}],
                         budget_units=25, stake_units=25, max_positions=3, interval_seconds=1)
        self.config.create("s", "manual", self.spec, at=1)
        self.config.change("s","start",expected_version=1,expected_state="draft",expected_revision=1,at=2)
        self.runtime = PaperRuntime(self.ledger, self.config)
        for k in ("BATCH", "DUTCHING", "MONITOR", "MANUAL_EXIT"):
            self.runtime.grant(k, "s", k, expires=100000, kind=k, version=1, interval_ms=1000)

    def reopen(self, fee="0"):
        return PaperLedger(self.root, "fixture", mode="PAPER", opening_cash="25", fee_rate=fee, freshness_ms=5000)

    def run_tick(self, run, ts, legs, kind="BATCH"):
        return self.runtime.tick(grant=kind, principal=kind, strategy="s", run=run, version=1,
                                 now_ms=ts*1000, interval_ms=1000, kind=kind, legs=legs)

    def test_partial_dutching_and_independent_denials(self):
        self.runtime.enable(True)
        out = self.run_tick("a", 1, [leg("x", 1, depth="1"), leg("y", 1, status="RESOLVED"),
                                    leg("z", 1, status="SUSPENDED"), leg("w", 1)], kind="DUTCHING")
        self.assertEqual(["PARTIAL", "DENIED", "DENIED", "FILLED"], [x["status"] for x in out["legs"]])
        self.assertEqual(2, self.ledger.state()["receipt_count"])
        self.assertEqual("47/2", self.ledger.state()["cash"])

    def configure(self, *, fee="0", **changes):
        """Replace the fixture strategy with one that has different limits."""
        self.root = Path(self.root) / "limits"
        self.root.mkdir(mode=0o700)
        self.ledger = self.reopen(fee)
        self.config = ConfigStore(self.root / "r101.sqlite", provider="local", environment="paper",
                                  account="fixture", capabilities={"entry", "exit"})
        self.config.create("s", "manual", self.spec | changes, at=1)
        self.config.change("s", "start", expected_version=1, expected_state="draft", expected_revision=1, at=2)
        self.runtime = PaperRuntime(self.ledger, self.config)
        for kind in ("BATCH", "DUTCHING"):
            self.runtime.grant(kind, "s", kind, expires=100000, kind=kind, version=1, interval_ms=1000)
        self.runtime.enable(True)

    def statuses(self, run, ts, legs, kind="BATCH"):
        return [row["status"] for row in self.run_tick(run, ts, legs, kind)["legs"]]

    def test_configured_conditions_decide_entry_and_exit(self):
        self.configure(entry=[{"field": "price_bps", "op": "lte", "value": 4500}],
                       exit=[{"field": "price_bps", "op": "gt", "value": 6000}])
        self.assertEqual(self.statuses("a", 1, [leg("x", 1)]), ["DENIED"])
        self.assertEqual(self.statuses("b", 2, [leg("x", 2, bid="0.4", ask="0.45")]), ["FILLED"])
        self.assertEqual(self.statuses("c", 3, [leg("x", 3, "SELL", bid="0.6", ask="0.7")]), ["DENIED"])
        self.assertEqual(self.statuses("d", 4, [leg("x", 4, "SELL", bid="0.61", ask="0.7")]), ["FILLED"])

    def test_every_configured_condition_must_hold(self):
        self.configure(entry=[{"field": "price_bps", "op": "gte", "value": 4000}, {"field": "price_bps", "op": "lte", "value": 6000}])
        for run, price, status in (("a", "0.39", "DENIED"), ("b", "0.61", "DENIED"), ("c", "0.5", "FILLED")):
            second = ord(run) - 96
            self.assertEqual(self.statuses(run, second, [leg("x", second, bid="0.3", ask=price)]), [status])

    def test_conditions_and_position_limit_also_bind_dutching(self):
        self.configure(entry=[{"field": "price_bps", "op": "gte", "value": 5000}], max_positions=1)
        legs = [leg("x", 1, ask="0.49"), leg("y", 1), leg("z", 1)]
        self.assertEqual(self.statuses("a", 1, legs, "DUTCHING"), ["DENIED", "FILLED", "DENIED"])

    def test_a_book_without_a_price_denies(self):
        self.configure()
        empty = Snapshot("x", 1000, "o", "o", 1000, (("0.4", "10"),), (), (("0.4", "10"),), (), "OPEN")
        self.assertEqual(self.statuses("a", 1, [("x", "BUY", "2", "1", empty, None, None)]), ["DENIED"])

    def test_the_fee_counts_in_the_stake(self):
        self.configure(fee="0.04", stake_units=1)
        self.assertEqual(self.statuses("a", 1, [leg("x", 1), leg("y", 1, size="1.9")]), ["DENIED", "FILLED"])

    def test_a_condition_that_cannot_be_observed_denies(self):
        self.configure(entry=[{"field": "price_bps", "op": "gte", "value": 0}, {"field": "score", "op": "gte", "value": 0}])
        self.assertEqual(self.statuses("a", 1, [leg("x", 1)]), ["DENIED"])

    def test_budget_stake_and_position_limits(self):
        self.configure(budget_units=2, stake_units=1, max_positions=2)
        self.assertEqual(self.statuses("a", 1, [leg("x", 1, size="3"), leg("x", 1), leg("y", 1, size="1"), leg("z", 1, size="1")]),
                         ["DENIED", "FILLED", "FILLED", "DENIED"])
        self.assertEqual(self.statuses("b", 2, [leg("x", 2, size="1"), leg("y", 2, size="1")]), ["FILLED", "DENIED"])
        self.assertEqual((self.ledger.state()["cash"], self.ledger.audit()["receipt_count"]), ("23", 3))

    def test_recovery_and_revocation(self):
        with self.assertRaisesRegex(ValueError, "disabled"):
            self.run_tick("a", 1, [leg("x", 1)])
        self.runtime.enable(True)
        out = self.run_tick("a", 1, [leg("x", 1)])
        self.runtime = PaperRuntime(self.reopen(), self.config)
        self.assertEqual(out, self.runtime.result("s", "a"))
        self.assertEqual(out, self.run_tick("a", 1, [leg("x", 1)]))
        with self.assertRaisesRegex(ValueError, "already used"):
            self.run_tick("a", 1, [leg("x", 1, size="3")])
        self.runtime.revoke("BATCH")
        self.runtime = PaperRuntime(self.reopen(), self.config)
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
        self.runtime = PaperRuntime(self.reopen(), self.config)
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
        self.runtime = PaperRuntime(self.reopen(), self.config)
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
        outcome = records[0]["legs"][0]
        if outcome["status"] == "DENIED":
            self.assertEqual(1, self.ledger.state()["receipt_count"])
        else:
            self.assertIn(outcome["trigger"], {"STOP_LOSS", "TAKE_PROFIT"})
            self.assertEqual(2, self.ledger.state()["receipt_count"])

    def test_suspension_terminal_and_same_epoch_conflict_survive_restart(self):
        self.runtime.enable(True)
        self.run_tick("first", 1, [leg("x", 1), leg("y", 1), leg("z", 1)])
        self.runtime.enable(False)
        with self.assertRaisesRegex(ValueError, "disabled"):
            self.run_tick("observed", 2, [leg("x", 2, status="SUSPENDED"),
                                          leg("y", 2, status="RESOLVED"),
                                          leg("z", 1, bid="0.3")])
        self.runtime = PaperRuntime(self.reopen(), self.config)
        self.runtime.enable(True)
        result = self.run_tick("later", 3, [leg("x", 1), leg("y", 3), leg("z", 1)])
        self.assertEqual(["DENIED"]*3, [r["status"] for r in result["legs"]])
        self.assertEqual(3, self.ledger.state()["receipt_count"])
        result = self.run_tick("fresh", 4, [leg("x", 4), leg("z", 4)])
        self.assertEqual(["FILLED"]*2, [r["status"] for r in result["legs"]])

    def test_denied_expiry_advances_clock_even_without_grant(self):
        self.runtime.enable(True)
        args = dict(grant="missing", principal="BATCH", strategy="s", run="a", version=1,
                    now_ms=100000, interval_ms=1000, kind="BATCH", legs=[leg("x", 100)])
        with self.assertRaisesRegex(ValueError, "grant"):
            self.runtime.tick(**args)
        self.runtime = PaperRuntime(self.reopen(), self.config)
        with self.assertRaisesRegex(ValueError, "Regressing"):
            self.run_tick("b", 99, [leg("x", 99)])
        with self.assertRaisesRegex(ValueError, "grant"):
            self.run_tick("b", 100, [leg("x", 100)])
        self.assertEqual(0, self.ledger.state()["receipt_count"])

    def test_persisted_r101_suspension_and_edit_block_old_version(self):
        self.runtime.enable(True)
        self.run_tick("open", 1, [leg("x", 1)])
        self.config.change("s","suspend",expected_version=1,expected_state="selected",expected_revision=2,at=3)
        with self.assertRaisesRegex(ValueError, "not current and selected"):
            self.run_tick("blocked", 2, [leg("x", 2)])
        manual = self.run_tick("manual", 2, [leg("x", 2, "SELL")], "MANUAL_EXIT")
        self.assertEqual("FILLED", manual["legs"][0]["status"])
        self.config.change("s","edit",expected_version=1,expected_state="suspended",expected_revision=3,
                           at=4,spec=dict(self.spec,interval_seconds=2))
        self.config.change("s","resume",expected_version=2,expected_state="suspended",expected_revision=4,at=5)
        with self.assertRaisesRegex(ValueError, "not current and selected"):
            self.run_tick("old", 3, [leg("x", 3)])
        self.runtime.grant("v2","s","BATCH",expires=100000,kind="BATCH",version=2,interval_ms=2000)
        record = self.runtime.tick(grant="v2",principal="BATCH",strategy="s",run="new",version=2,
                                   now_ms=3000,interval_ms=2000,kind="BATCH",legs=[leg("x",3)])
        self.assertEqual("FILLED",record["legs"][0]["status"])

    def test_canonical_scope_and_physical_store_are_immutable(self):
        self.runtime.enable(True)
        out = self.run_tick("booked", 1, [leg("x", 1)])
        for provider in ("polymarket", "local"):
            other = ConfigStore(self.root / f"{provider}-alternate.sqlite",
                                provider=provider, environment="paper", account="fixture",
                                capabilities={"entry", "exit"})
            with self.assertRaisesRegex(ValueError, "binding mismatch"):
                PaperRuntime(self.reopen(), other)
        reopened = ConfigStore(self.config.path, provider="local", environment="paper",
                               account="fixture", capabilities={"entry", "exit"})
        self.assertEqual(out, PaperRuntime(self.reopen(), reopened).result("s", "booked"))
        self.config.path.rename(self.root / "prior.sqlite")
        replaced = ConfigStore(self.config.path, provider="local", environment="paper",
                               account="fixture", capabilities={"entry", "exit"})
        with self.assertRaisesRegex(ValueError, "binding mismatch"):
            PaperRuntime(self.reopen(), replaced)
        with self.assertRaisesRegex(ValueError, "binding mismatch"):
            self.runtime.result("s", "booked")
        with self.assertRaisesRegex(ValueError, "binding mismatch"):
            self.run_tick("attempt", 2, [leg("x", 2, "SELL")], "MANUAL_EXIT")
        self.assertEqual(1, self.ledger.state()["receipt_count"])

    def test_grant_scope_and_dedicated_account(self):
        self.runtime.enable(True)
        with self.assertRaisesRegex(ValueError, "grant"):
            self.runtime.tick(grant="BATCH", principal="other", strategy="s", run="a", version=1,
                              now_ms=1000, interval_ms=1000, kind="BATCH", legs=[leg("x", 1)])
        with self.assertRaisesRegex(ValueError, "admission path"):
            self.ledger.execute(key="different-engine-123", token="x", side="BUY", quantity="1",
                                limit_price="1", snapshot=snap("x", 1), now_ms=1000)


if __name__ == "__main__":
    unittest.main()
