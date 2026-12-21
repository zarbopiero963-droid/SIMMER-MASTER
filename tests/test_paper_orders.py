"""Offline-only PAPER lifecycle and shared accounting tests."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
import tempfile
import unittest

from simmer_master.execution.paper import PaperLedger, Snapshot


class Orders(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.book = Snapshot("T", 10_000, "a" * 40, "a" * 40, 10_000,
                             (("0.4", "5"),), (("0.5", "2"), ("0.6", "3")),
                             (("0.4", "5"),), (("0.6", "3"), ("0.5", "2")), "OPEN")

    def ledger(self, name="local"):
        return PaperLedger(self.root, name, mode="PAPER", opening_cash="10",
                           fee_rate="0.1", freshness_ms=50)

    def send(self, ledger, index=0, **kwargs):
        return ledger.submit_order(**(dict(order_id=f"paper_order_{index:05}", token="T",
            side="BUY", kind="LIMIT", quantity="8", limit_price="0.65",
            submitted_ms=9990, latency_ms=10) | kwargs))

    def test_limit_partial_reserves_and_restart(self):
        ledger = self.ledger()
        o = self.send(ledger)
        self.assertEqual(Fraction(ledger.reserved_state("T")["cash_reserved"]), Fraction("5.4"))
        ledger = self.ledger()
        a = ledger.advance_order(order_id=o["id"], snapshot=self.book, now_ms=10001)
        self.assertEqual((a["status"], a["remaining"], a["receipt"]["fee"], a["receipt"]["slippage"]),
                         ("OPEN", "3", "61/500", "3/10"))
        self.assertEqual(Fraction(ledger.reserved_state("T")["cash_reserved"]), Fraction("2.025"))
        self.assertEqual(self.ledger().advance_order(order_id=o["id"], snapshot=self.book,
                                                      now_ms=10002)["revision"], 1)
        self.assertEqual(ledger.audit()["receipt_count"], 1)

    def test_legacy_cannot_sell_reserved_and_race(self):
        ledger = self.ledger()
        o = self.send(ledger, kind="MARKET", quantity="4")
        ledger.advance_order(order_id=o["id"], snapshot=self.book, now_ms=10001)
        sell = self.send(ledger, 1, side="SELL", quantity="4", limit_price="0.35")
        with self.assertRaisesRegex(ValueError, "shares"):
            ledger.execute(key="legacy_paper_attempt", token="T", side="SELL", quantity="1",
                           limit_price="0.35", snapshot=self.book, now_ms=10002)
        with ThreadPoolExecutor(max_workers=2) as ex:
            a = ex.submit(lambda: self.ledger().advance_order(order_id=sell["id"], snapshot=self.book,
                                                               now_ms=10003))
            b = ex.submit(lambda: self.ledger().cancel_order(sell["id"]))
            self.assertEqual(a.result()["status"], b.result()["status"])
        self.assertEqual(ledger.reserved_state("T")["shares_reserved"], "0")
        self.assertEqual(self.ledger("different").state()["positions"], {})

    def test_explicit_resolved_void_and_ambiguous(self):
        for kind, payout, cash, pnl in (("RESOLVED", "1", "10.95", "0.95"), ("VOID", None, "10", "0")):
            with self.subTest(kind=kind):
                ledger = self.ledger(kind)
                o = self.send(ledger, kind="MARKET", quantity="2")
                ledger.advance_order(order_id=o["id"], snapshot=self.book, now_ms=10001)
                sale = ledger.cashout(order_id="cashout_order_001", token="T",
                                      kind="LIMIT", quantity="1", limit_price="0.4", submitted_ms=10001)
                args = dict(token="T", outcome=kind, evidence_id="explicit_fixture_001", payout=payout)
                self.assertEqual(ledger.settle_token(token="T", outcome="AMBIGUOUS",
                                                     evidence_id="explicit_fixture_000")["status"], "UNRESOLVED")
                self.assertEqual(ledger.reserved_state("T")["shares_reserved"], "1")
                with self.assertRaisesRegex(ValueError, "unresolved"):
                    self.ledger(kind).advance_order(order_id=sale["id"], snapshot=self.book, now_ms=10002)
                first = ledger.settle_token(**args)
                self.assertEqual(ledger.settle_token(**args), first)
                self.assertEqual(ledger.advance_order(order_id=sale["id"], snapshot=self.book,
                                                      now_ms=10002)["status"], "CANCELLED")
                with self.assertRaisesRegex(ValueError, "Conflicting"):
                    ledger.settle_token(**(args | {"evidence_id": "explicit_fixture_002"}))
                audit = self.ledger(kind).audit()
                self.assertEqual((Fraction(audit["cash"]), Fraction(audit["realized_net"])),
                                 (Fraction(cash), Fraction(pnl)))
                self.assertEqual(ledger.state()["positions"], {})

    def test_consumed_depth_shared_between_orders(self):
        ledger = self.ledger()
        a = self.send(ledger, kind="MARKET", quantity="4")
        b = self.send(ledger, 1, kind="MARKET", quantity="4")
        results = [ledger.advance_order(order_id=o["id"], snapshot=self.book, now_ms=10001)
                   for o in (a, b)]
        self.assertEqual([x["receipt"]["quantity"] for x in results], ["4", "1"])
        self.assertEqual([x["status"] for x in results], ["FILLED", "CANCELLED"])
        self.assertEqual(ledger.reserved_state("T")["cash_reserved"], "0")
        self.assertEqual(self.ledger("other").state()["positions"], {})

    def test_receipt_and_reserve_rollback_together(self):
        import sqlite3
        ledger = self.ledger()
        o = self.send(ledger, kind="MARKET", quantity="4")
        with sqlite3.connect(ledger.path / "paper.sqlite3") as db:
            db.execute("CREATE TRIGGER stop_order AFTER UPDATE ON paper_orders BEGIN SELECT RAISE(ABORT,'fixture'); END")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "fixture"):
            ledger.advance_order(order_id=o["id"], snapshot=self.book, now_ms=10001)
        self.assertEqual(ledger.audit()["receipt_count"], 0)
        self.assertEqual(Fraction(ledger.reserved_state("T")["cash_reserved"]), Fraction("2.7"))
        with sqlite3.connect(ledger.path / "paper.sqlite3") as db:
            db.execute("DROP TRIGGER stop_order")
        self.assertEqual(self.ledger().advance_order(order_id=o["id"], snapshot=self.book,
                                                      now_ms=10001)["receipt"]["quantity"], "4")
