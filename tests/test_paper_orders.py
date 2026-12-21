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

    def test_depth_debt_survives_temporary_shrink_and_clock(self):
        ledger = self.ledger()
        def book(t, qty):
            return replace(self.book, event_ms=t, rest_event_ms=t,
                           ws_asks=(("0.5", qty),), rest_asks=(("0.5", qty),))
        def buy(i, t, depth, now=None):
            return ledger.execute(key=f"curve_paper_{i:05}", token="T", side="BUY", quantity="8",
                                  limit_price="0.5", snapshot=book(t, depth), now_ms=now or t)
        self.assertEqual(buy(0, 10000, "6")["quantity"], "6")
        self.assertEqual(buy(1, 10001, "2", 10040)["quantity"], "0")
        with self.assertRaisesRegex(ValueError, "clock"):
            buy(2, 10002, "10", 10005)
        self.assertEqual(buy(2, 10002, "10", 10041)["quantity"], "4")
        empty = replace(book(10003, "1"), ws_asks=(), rest_asks=())
        ledger.execute(key="empty_paper_book", token="T", side="BUY", quantity="1",
                       limit_price="0.5", snapshot=empty, now_ms=10042)
        self.assertEqual(buy(3, 10004, "1", 10043)["quantity"], "1")

    def test_replay_survives_ambiguous_and_terminal(self):
        ledger = self.ledger()
        o = self.send(ledger, kind="MARKET", quantity="2")
        ledger.advance_order(order_id=o["id"], snapshot=self.book, now_ms=10001)
        ledger.settle_token(token="T", outcome="AMBIGUOUS", evidence_id="paper_ambiguous1")
        self.assertEqual(self.send(ledger, kind="MARKET", quantity="2")["status"], "FILLED")
        ledger.settle_token(token="T", outcome="VOID", evidence_id="paper_void_00001")
        self.assertEqual(self.send(self.ledger(), kind="MARKET", quantity="2")["status"], "FILLED")
        with self.assertRaisesRegex(ValueError, "already used"):
            self.send(ledger, kind="MARKET", quantity="3")
        self.assertEqual(ledger.audit()["receipt_count"], 2)

    def test_schema_fence_is_visible_to_legacy_transactions(self):
        import sqlite3
        ledger = self.ledger()
        db_file = ledger.path / "paper.sqlite3"
        with sqlite3.connect(db_file, timeout=0) as previous:
            self.assertEqual(previous.execute("PRAGMA application_id").fetchone()[0], 0x50415031)
            previous.execute("BEGIN IMMEDIATE")
            with sqlite3.connect(db_file, timeout=0) as contending:
                with self.assertRaises(sqlite3.OperationalError):
                    contending.execute("BEGIN IMMEDIATE")
            previous.commit()
            self.send(ledger, quantity="1")
            previous.execute("BEGIN IMMEDIATE")
            self.assertNotEqual(previous.execute("PRAGMA application_id").fetchone()[0], 0x50415031)
            previous.rollback()
        self.assertEqual(self.ledger().reserved_state("T")["cash_reserved"], "27/40")

    def test_fill_matrix_and_cancel_orderings(self):
        for side in ("BUY", "SELL"):
            for kind in ("MARKET", "LIMIT"):
                for expected, depth in ((0, "0"), (2, "2"), (4, "5")):
                    with self.subTest(side=side, kind=kind, fill=expected):
                        ledger = self.ledger(f"{side}-{kind}-{expected}")
                        if side == "SELL":
                            b = replace(self.book, event_ms=9990, rest_event_ms=9990)
                            self.assertEqual(ledger.execute(key="prepare_paper_shares", side="BUY", token="T",
                                quantity="4", limit_price="0.65", snapshot=b, now_ms=9990)["quantity"], "4")
                        order = self.send(ledger, side=side, kind=kind, quantity="4",
                                          limit_price="0.65" if side == "BUY" else "0.35")
                        level = (("0.5" if side == "BUY" else "0.4", depth),) if expected else ()
                        book = replace(self.book, **({"ws_asks":level,"rest_asks":level} if side=="BUY"
                                                     else {"ws_bids":level,"rest_bids":level}))
                        result = ledger.advance_order(order_id=order["id"],snapshot=book,now_ms=10001)
                        self.assertEqual(int(result["receipt"]["quantity"]), expected)
                        self.assertEqual(result["status"], "FILLED" if expected==4 else
                                         ("CANCELLED" if kind=="MARKET" else "OPEN"))
                        reserved = ledger.reserved_state("T")
                        self.assertEqual(Fraction(reserved["cash_reserved" if side=="BUY" else "shares_reserved"]),
                            (4-expected)*(Fraction("0.675") if side=="BUY" else 1) if result["status"]=="OPEN" else 0)
                        ledger.cancel_order(order["id"])
                        self.assertEqual(ledger.reserved_state("T")["cash_reserved"],"0")
                        self.assertEqual(ledger.reserved_state("T")["shares_reserved"],"0")
                        self.assertEqual(ledger.audit()["receipt_count"],1+int(side=="SELL"))
        ledger = self.ledger("cancel-first")
        order = self.send(ledger)
        ledger.cancel_order(order["id"])
        self.assertEqual(ledger.advance_order(order_id=order["id"], snapshot=self.book,
                                              now_ms=10001)["status"], "CANCELLED")
        self.assertEqual(ledger.audit()["receipt_count"], 0)

    def test_cashout_partial_then_total_executes(self):
        ledger = self.ledger()
        b = self.send(ledger, kind="MARKET", quantity="4")
        ledger.advance_order(order_id=b["id"], snapshot=self.book, now_ms=10001)
        for key, qty, balance in (("paper_cashout_001", "1", "3"), ("paper_cashout_002", "3", "0")):
            order = ledger.cashout(order_id=key, token="T", kind="MARKET", quantity=qty,
                                   limit_price="0.4", submitted_ms=9999)
            result = ledger.advance_order(order_id=order["id"], snapshot=self.book, now_ms=10001)
            self.assertEqual(result["receipt"]["position_quantity"], balance)
        self.assertEqual(Fraction(ledger.audit()["realized_net"]), Fraction("1.504") - Fraction("2.298"))

    def test_existing_execute_cannot_spend_buy_reserves(self):
        ledger = self.ledger()
        o = self.send(ledger, quantity="14")  # 9.45 reserved before legacy immediate IOC
        immediate = ledger.execute(key="bounded_paper_legacy", side="BUY", token="T",
            quantity="3", limit_price="0.5", snapshot=self.book, now_ms=10001)
        self.assertEqual(Fraction(immediate["quantity"]), Fraction("1.047619047619047619"))
        self.assertEqual(Fraction(ledger.reserved_state("T")["cash_reserved"]), Fraction("9.45"))
        self.ledger().cancel_order(o["id"])
        self.assertEqual(ledger.reserved_state("T")["cash_reserved"], "0")

    def test_upgraded_namespace_is_still_inspectable(self):
        ledger = self.ledger()
        o = self.send(ledger, kind="MARKET", quantity="2")
        ledger.advance_order(order_id=o["id"],snapshot=self.book,now_ms=10001)
        view = PaperLedger.open_existing(self.root, "local", mode="PAPER", opening_cash="10",
                                         fee_rate="0.1", freshness_ms=50)
        self.assertEqual(view.audit()["receipt_count"],1)
        self.assertEqual(view.reserved_state("T")["shares_free"],"2")
        with self.assertRaisesRegex(ValueError,"inspection"):
            view.cancel_order(o["id"])
