"""Offline HARD: exact depth math, atomicity, restart and namespace isolation."""
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
import subprocess
import shutil
import sys
from threading import Barrier
from fractions import Fraction
from pathlib import Path
import tempfile
import unittest

from simmer_master.execution.paper import PaperLedger, Snapshot


class PaperTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.book = Snapshot("T", 10_000, "a" * 40, "a" * 40, 10_000,
                             (("0.4", "5"),), (("0.5", "2"), ("0.6", "3")),
                             (("0.40", "5.0"),), (("0.60", "3"), ("0.50", "2")), "OPEN")

    def ledger(self, account="p1", **overrides):
        return PaperLedger(self.root, account, **({"mode": "PAPER", "opening_cash": "10",
                           "fee_rate": "0.1", "freshness_ms": 50} | overrides))

    def trade(self, ledger, index=0, **overrides):
        return ledger.execute(**({"key": f"testkey{index:09d}", "token": "T", "side": "BUY",
                               "quantity": "9", "limit_price": "0.65", "snapshot": self.book,
                               "now_ms": 10_001} | overrides))

    def test_exact_depth_partial_spread_fee_and_recovery(self):
        ledger = self.ledger()
        buy = self.trade(ledger)
        self.assertEqual((buy["status"], buy["quantity"], buy["gross"], buy["fee"], buy["slippage"]),
                         ("PARTIAL", "5", "14/5", "61/500", "3/10"))
        self.assertEqual(Fraction(buy["cash"]), Fraction("7.078"))
        ledger = self.ledger()
        self.assertEqual(self.trade(ledger, snapshot=None, now_ms=90_000), buy)
        self.assertEqual(self.trade(ledger, 1)["status"], "UNFILLED")
        sale = self.trade(ledger, 2, side="SELL", quantity="2", limit_price="0.35")
        self.assertEqual(Fraction(sale["net_realized_delta"]), Fraction("0.752") - Fraction("2.922") * 2 / 5)
        end = self.trade(ledger, 3, side="SELL", quantity="3", limit_price="0.4")
        self.assertEqual(end["position_quantity"], "0")
        self.assertEqual(ledger.audit()["receipt_count"], 4)
        self.assertEqual(ledger.audit()["realized_net"], str(Fraction("1.88") - Fraction("2.922")))
        self.assertEqual(ledger.state()["positions"], {})

    def test_idempotency_collision_and_isolation(self):
        ledger = self.ledger()
        self.trade(ledger)
        with self.assertRaisesRegex(ValueError, "another intent"):
            self.trade(ledger, quantity="1")
        self.assertEqual(self.ledger("other").state()["receipt_count"], 0)
        with self.assertRaisesRegex(ValueError, "policy"):
            self.ledger(fee_rate="0.2")
        for mode in ("SIM", "LIVE", "", "paper"):
            with self.assertRaisesRegex(ValueError, "PAPER"):
                self.ledger(mode=mode)
        self.assertEqual(ledger.audit()["receipt_count"], 1)

    def test_existing_handle_rejects_replaced_foreign_database(self):
        alpha, beta = self.ledger("alpha"), self.ledger("beta")
        self.trade(beta)
        source = beta.path / "paper.sqlite3"
        target = alpha.path / "paper.sqlite3"
        shutil.copyfile(source, target)
        initial = target.read_bytes()
        for attempt in (alpha.state, alpha.audit, lambda: alpha.mark({}, now_ms=10_001),
                        lambda: self.trade(alpha, 1)):
            with self.assertRaisesRegex(ValueError, "policy or namespace"):
                attempt()
        self.assertEqual(target.read_bytes(), initial)
        self.assertEqual(beta.audit()["receipt_count"], 1)

    def test_bad_sources_are_not_booked(self):
        ledger = self.ledger()
        for bad in (replace(self.book, ws_hash="c"), replace(self.book, rest_event_ms=10_001),
                    replace(self.book, token="B"), replace(self.book, market_status="SUSPENDED"),
                    replace(self.book, ws_asks=(("0.51","2"),)),
                    replace(self.book, ws_bids=(("0.5","2"),), rest_bids=(("0.5","2"),))):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.trade(ledger, snapshot=bad)
        for t in (9_999, 10_051):
            with self.assertRaisesRegex(ValueError, "stale or future"):
                self.trade(ledger, now_ms=t)
        self.assertEqual(ledger.state()["receipt_count"], 0)

    def test_older_and_conflicting_snapshot_rejected_after_restart(self):
        self.trade(self.ledger())
        ledger = self.ledger()
        stale = replace(self.book, event_ms=9_999, rest_event_ms=9_999)
        conflicting = replace(self.book, ws_hash="c", rest_hash="c")
        for snapshot in (stale, conflicting):
            with self.assertRaisesRegex(ValueError, "Regressing or ambiguous"):
                self.trade(ledger, 1, snapshot=snapshot)
        later_same = replace(self.book, event_ms=10_010, rest_event_ms=10_010)
        self.assertEqual(self.trade(ledger, 1, now_ms=10_010, snapshot=later_same)["status"], "UNFILLED")
        later_new = replace(later_same, event_ms=10_011, rest_event_ms=10_011, ws_hash="c", rest_hash="c")
        self.assertEqual(self.trade(ledger, 2, now_ms=10_011, snapshot=later_new)["quantity"], "0")
        increased = (("0.5", "3"), ("0.6", "4"))
        later_deeper = replace(later_new, event_ms=10_012, rest_event_ms=10_012,
                               ws_asks=increased, rest_asks=increased)
        self.assertEqual(self.trade(ledger, 3, now_ms=10_012, snapshot=later_deeper)["quantity"], "2")

    def test_buy_never_overdraws_and_sell_never_overshoots(self):
        ledger = self.ledger(opening_cash="0.525")
        self.assertEqual(self.trade(ledger)["quantity"], "1")
        self.assertEqual(ledger.state()["cash"], "0")
        with self.assertRaisesRegex(ValueError, "Insufficient"):
            self.trade(ledger, 1, side="SELL", quantity="2")
        self.assertEqual(ledger.audit()["receipt_count"], 1)

    def test_concurrent_replay_and_distinct_intents_cannot_reuse_depth(self):
        ledger = self.ledger()
        arrived = Barrier(8)
        def run(index):
            arrived.wait()
            return self.trade(ledger, index % 4)
        with ThreadPoolExecutor(max_workers=8) as executor:
            rows = list(executor.map(run, range(8)))
        self.assertEqual(rows[:4], rows[4:])
        self.assertEqual(sum(Fraction(row["quantity"]) for row in rows[:4]), 5)
        self.assertEqual(ledger.audit()["receipt_count"], 4)

    def test_independent_process_recovers_and_reconciles(self):
        ledger = self.ledger()
        self.trade(ledger)
        probe = """import json,sys
from simmer_master.execution.paper import PaperLedger
ledger=PaperLedger(sys.argv[1], 'p1', mode='PAPER', opening_cash='10', fee_rate='0.1', freshness_ms=50)
result = ledger.execute(key='testkey000000000', token='T', side='BUY', quantity='9', limit_price='0.65', snapshot=None, now_ms=10**9)
print(json.dumps([result['quantity'], ledger.audit()['receipt_count']]))
"""
        result = subprocess.check_output([sys.executable, "-B", "-c", probe, str(self.root)], text=True)
        self.assertEqual(result.strip(), '["5", 1]')

    def test_marks_use_bid_without_creating_ledger_transaction(self):
        ledger = self.ledger()
        self.trade(ledger)
        value = ledger.mark({"T": self.book}, now_ms=10_001)
        self.assertEqual(Fraction(value["unrealized"]), Fraction("2") - Fraction("2.922"))
        self.assertEqual(ledger.audit()["receipt_count"], 1)
        with self.assertRaisesRegex(ValueError, "stale"):
            ledger.mark({"T": self.book}, now_ms=10_500)

    def test_audit_detects_unexplained_wallet_mutation(self):
        ledger = self.ledger()
        self.trade(ledger)
        with ledger._connect() as con:
            con.execute("UPDATE wallet SET cash='0'")
        with self.assertRaisesRegex(ValueError, "does not match"):
            ledger.audit()

    def test_transaction_rolls_back_after_receipt_write_error(self):
        ledger = self.ledger()
        with ledger._connect() as con:
            con.execute("CREATE TRIGGER broken BEFORE INSERT ON receipts BEGIN SELECT RAISE(ABORT, 'fixture'); END")
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError):
            self.trade(ledger)
        self.assertEqual(ledger.audit()["cash"], "10")
        self.assertEqual(ledger.state()["positions"], {})
        with ledger._connect() as con:
            con.execute("DROP TRIGGER broken")
        self.assertEqual(self.trade(ledger)["quantity"], "5")


if __name__ == "__main__":
    unittest.main()
