"""Offline tests for the durable Toronto single-order journal. Synthetic data only."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from simmer_master.multiprovider.core import Environment, Profile
from simmer_master.multiprovider.ledger import Account
from simmer_master.multiprovider.sx_single_journal import (
    JournalError, SingleIntent, SXSingleJournal,
)
from simmer_master.multiprovider.sx_v3_read import TORONTO

USER, WALLET, MARKET = "0x" + "1" * 40, "0x" + "2" * 40, "0x" + "3" * 64
ORDER, OTHER_ORDER = "0x" + "a" * 64, "0x" + "b" * 64
ODDS = 5 * 10**19
ACCOUNT = Account(TORONTO, "test-account", "portfolio", "USDC")
INTENT = SingleIntent(ACCOUNT, "i1", "alpha", "c1", MARKET, True, 100, ODDS, "GTC", False, 10,
                      USER, WALLET)
V1, V2, V3, V4 = ("2026-12-20T09:00:0%dZ" % n for n in range(4))


def order(status="ACTIVE", remaining=100, reason=None, client="c1", oid=ORDER, **changes):
    return dict({"id": oid, "clientOrderId": client, "marketHash": MARKET, "userAddress": USER,
                 "wallet": WALLET, "isBettingOutcomeOne": True, "percentageOdds": str(ODDS),
                 "totalBetSize": "100", "remainingSize": str(remaining), "status": status,
                 "inactiveReason": reason, "updatedAt": V1}, **changes)


def fill(stake=50, status="LOCKED", suffix="1", client="c1", oid=ORDER, **changes):
    return dict({"id": "fill-" + suffix, "orderId": oid, "clientOrderId": client, "tradeId": "trade-1",
                 "matchId": "match-" + suffix, "marketHash": MARKET, "userAddress": USER, "wallet": WALLET,
                 "isBettingOutcomeOne": True, "fillAmount": str(stake), "status": status, "isMaker": True,
                 "isParlay": False, "usedBetCredits": False, "updatedAt": V1}, **changes)


def settled(stake, returned, fee="1", **changes):
    return fill(stake, "SETTLED", ceRefundAmount="0", updatedAt=V3,
                settlement={"settleReturnAmount": str(returned), "settleFeeAmount": fee}, **changes)


def ack(client="c1", oid=ORDER, status="SUBMITTED", **changes):
    return dict({"orderId": oid, "clientOrderId": client, "commandId": "cmd", "status": status}, **changes)


class SingleJournalTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "single.sqlite"
        self.journal = SXSingleJournal(self.path)
        self.journal.open_budget(ACCOUNT, "alpha", 250)

    def denied(self, code, call, *args, **kwargs):
        with self.assertRaises(JournalError) as caught:
            call(*args, **kwargs)
        self.assertEqual(str(caught.exception), code)

    def record(self, intent=INTENT, sent=20):
        return self.journal.record_intent(intent, sent_ms=sent)

    def observe(self, order_row, fills=(), at=30, intent="i1", **changes):
        args = dict(order=order_row, fills=list(fills), observed_ms=at, fresh_since_ms=0,
                    complete=True, now_ms=at)
        args.update(changes)
        return self.journal.observe(ACCOUNT, intent, **args)

    def status(self, intent="i1"):
        return self.journal.intent(ACCOUNT, intent)["status"]

    def money(self, strategy="alpha"):
        report = self.journal.strategy(ACCOUNT, strategy)
        return report["held"], report["realized_pnl"], report["available"]

    # Scope and input

    def test_only_toronto_and_valid_input(self):
        for changes in (dict(account=replace(ACCOUNT, profile=Profile("sx_bet", Environment.LIVE))),
                        dict(account=replace(ACCOUNT, profile=Profile("sim", Environment.SIM))),
                        dict(client_order_id=None), dict(client_order_id="bad id"), dict(stake=0),
                        dict(stake=1.0), dict(percentage_odds=0), dict(percentage_odds=10**20),
                        dict(tif="DAY"), dict(tif="IOC", post_only=True), dict(market_hash="0x1"),
                        dict(outcome_one=1)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(INTENT, **changes)
        live = replace(ACCOUNT, profile=Profile("sx_bet", Environment.LIVE))
        self.denied("TORONTO_ACCOUNT_REQUIRED", self.journal.open_budget, live, "alpha", 1)

    def test_no_network_or_dispatch_surface(self):
        with patch("socket.socket", side_effect=AssertionError("network not allowed")):
            self.record()
            self.observe(order())
        report = self.journal.intent(ACCOUNT, "i1")
        self.assertIs(report["executable"], False)
        self.assertEqual(report["evidence"], "CALLER_SUPPLIED")
        self.assertNotIn(USER, str(report))
        self.assertNotIn(WALLET, str(report))

    def test_file_is_private_and_recognized(self):
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        for mode in (0o644, 0o640, 0o604):
            self.path.chmod(mode)
            self.denied("JOURNAL_FILE_NOT_PRIVATE", self.journal.strategy, ACCOUNT, "alpha")
        self.path.chmod(0o600)
        with patch("os.geteuid", return_value=os.geteuid() + 1):
            self.denied("JOURNAL_FILE_NOT_PRIVATE", self.journal.strategy, ACCOUNT, "alpha")
        hard = self.path.with_name("hard")
        os.link(self.path, hard)
        self.denied("JOURNAL_FILE_NOT_PRIVATE", self.journal.strategy, ACCOUNT, "alpha")
        hard.unlink()
        link = self.path.with_name("link")
        link.symlink_to(self.path)
        self.denied("JOURNAL_FILE_NOT_PRIVATE", SXSingleJournal, link)
        foreign = self.path.with_name("foreign")
        os.close(os.open(foreign, os.O_CREAT | os.O_WRONLY, 0o600))
        db = sqlite3.connect(foreign)
        db.execute("CREATE TABLE mine (x)")
        db.commit()
        db.close()
        self.denied("JOURNAL_FILE_NOT_RECOGNIZED", SXSingleJournal, foreign)
        text = self.path.with_name("text")
        os.close(os.open(text, os.O_CREAT | os.O_WRONLY, 0o600))
        text.write_text("not a database, but long enough to look at " * 20)
        self.denied("JOURNAL_FILE_NOT_RECOGNIZED", SXSingleJournal, text)
        cut = self.path.with_name("cut")
        SXSingleJournal(cut)
        os.truncate(cut, 5000)
        self.denied("JOURNAL_FILE_NOT_RECOGNIZED", SXSingleJournal, cut)
        empty = self.path.with_name("tagged")
        os.close(os.open(empty, os.O_CREAT | os.O_WRONLY, 0o600))
        db = sqlite3.connect(empty)
        db.execute("PRAGMA application_id=7")
        db.close()
        self.denied("JOURNAL_FILE_NOT_RECOGNIZED", SXSingleJournal, empty)
        for pragma in ("user_version=2", "application_id=7"):
            other = self.path.with_name(pragma)
            SXSingleJournal(other)
            db = sqlite3.connect(other)
            db.execute("PRAGMA " + pragma)
            db.close()
            self.denied("JOURNAL_FILE_NOT_RECOGNIZED", SXSingleJournal, other)

    # Registration

    def test_record_is_idempotent_but_equal_parameters_are_allowed(self):
        for _ in range(2):
            self.assertEqual(self.record(), "ESITO_INCERTO")
        self.assertEqual(self.money(), (100, 0, 150))
        for call in ((replace(INTENT, percentage_odds=ODDS + 1), 20), (INTENT, 21)):
            self.denied("INTENT_REUSED_WITH_DIFFERENT_INPUT", self.journal.record_intent, call[0], sent_ms=call[1])
        self.denied("CLIENT_ORDER_ID_REUSED", self.record, replace(INTENT, intent_id="i2"))
        self.denied("CLIENT_ORDER_ID_REUSED", self.sibling_record, "c1")
        self.record(replace(INTENT, intent_id="i2", client_order_id="c2"))
        self.assertEqual(self.money(), (200, 0, 50))

    def sibling_record(self, client):
        # Client ids are unique per provider account, across portfolios.
        account = replace(ACCOUNT, portfolio="other")
        self.journal.open_budget(account, "alpha", 100)
        self.record(replace(INTENT, account=account, client_order_id=client))

    def test_restart_keeps_the_unknown_outcome(self):
        self.record()
        for journal in (self.journal, SXSingleJournal(self.path)):
            self.assertEqual(journal.intent(ACCOUNT, "i1")["status"], "ESITO_INCERTO")
            self.assertEqual(journal.record_intent(INTENT, sent_ms=20), "ESITO_INCERTO")
            self.assertEqual(journal.unresolved(ACCOUNT), ("i1",))
            self.assertEqual(journal.strategy(ACCOUNT, "alpha")["held"], 100)

    def test_process_killed_mid_observation_leaves_the_previous_state(self):
        self.record()
        code = ("import os,sys\n"
                "from test_l1_sx_single_journal import ACCOUNT, SXSingleJournal, fill, order\n"
                "from simmer_master.multiprovider import sx_single_journal as module\n"
                "module._accounting = lambda *args: os._exit(9)\n"
                "SXSingleJournal(sys.argv[1]).observe(ACCOUNT, 'i1', order=order(), fills=[], observed_ms=30,"
                " fresh_since_ms=0, complete=True, now_ms=30)\n")
        done = subprocess.run([sys.executable, "-c", code, str(self.path)], timeout=60,
                              env=dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path)))
        self.assertEqual(done.returncode, 9)
        self.assertEqual((self.status(), self.money()), ("ESITO_INCERTO", (100, 0, 150)))
        self.assertIsNone(self.journal.intent(ACCOUNT, "i1")["order_id"])
        self.assertEqual(self.observe(order()), "INVIATO")

    def test_concurrent_replays_record_one_intent_and_one_effect(self):
        def attempt(_):
            journal = SXSingleJournal(self.path)
            journal.record_intent(INTENT, sent_ms=20)
            return journal.observe(ACCOUNT, "i1", order=order("INACTIVE", 0, "FILLED"),
                                   fills=[settled(100, 180)], observed_ms=30, fresh_since_ms=0,
                                   complete=True, now_ms=30)

        with ThreadPoolExecutor(8) as pool:
            self.assertEqual(set(pool.map(attempt, range(16))), {"CONFERMATO"})
        self.assertEqual(self.money(), (0, 80, 330))

    def test_overcommitment_is_recorded_not_hidden(self):
        for number in (1, 2, 3):
            self.record(replace(INTENT, intent_id=f"i{number}", client_order_id=f"c{number}"))
        self.assertEqual(self.money(), (300, 0, -50))

    # Acknowledgements

    def test_ack_never_moves_money(self):
        self.record()
        self.assertEqual(self.journal.record_create_ack(ACCOUNT, "i1", []), "ESITO_INCERTO")
        self.assertEqual(self.journal.record_create_ack(
            ACCOUNT, "i1", [ack("other", OTHER_ORDER), ack(outcome={"state": "TIMEOUT"})]), "ESITO_INCERTO")
        self.assertEqual(self.journal.record_create_ack(
            ACCOUNT, "i1", [ack(outcome={"state": "FULLY_FILLED"})]), "INVIATO")
        self.assertEqual(self.money(), (100, 0, 150))
        self.assertEqual(self.journal.record_create_ack(ACCOUNT, "i1", [ack(outcome={"state": "TIMEOUT"})]),
                         "INVIATO")

    def test_failed_or_contradictory_ack_stays_uncertain(self):
        for number, statuses in enumerate((("FAILED",), ("SUBMITTED", "FAILED"), ("FAILED", "SUBMITTED"),
                                             ("FAILED", "SUBMITTED", "SUBMITTED")), 1):
            with self.subTest(statuses):
                account = replace(ACCOUNT, account=f"account-{number}")
                self.journal.open_budget(account, "alpha", 100)
                self.record(replace(INTENT, account=account))
                for status in statuses:
                    result = self.journal.record_create_ack(account, "i1", [ack(status=status)])
                self.assertEqual(result, "ESITO_INCERTO")
                self.assertEqual(self.journal.strategy(account, "alpha")["held"], 100)

    def test_malformed_ack_changes_nothing(self):
        self.record()
        before = self.journal.intent(ACCOUNT, "i1")
        for rows in ([ack(), ack()], [ack(oid="order-1")], [ack(status="MAYBE")], {}, [ack(commandId=None)]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.journal.record_create_ack(ACCOUNT, "i1", rows)
            self.assertEqual(self.journal.intent(ACCOUNT, "i1"), before)

    def test_provider_order_id_has_one_owner(self):
        self.record()
        self.journal.record_create_ack(ACCOUNT, "i1", [ack()])
        self.record(replace(INTENT, intent_id="i2", client_order_id="c2"))
        self.denied("ORDER_ID_ALREADY_ATTRIBUTED", self.journal.record_create_ack, ACCOUNT, "i2",
                    [ack("c2", ORDER.upper().replace("X", "x"))])
        self.assertEqual(self.status("i2"), "ESITO_INCERTO")

    def test_cancel_ack_does_not_release_and_late_fill_is_booked(self):
        self.record()
        self.denied("ORDER_ID_UNKNOWN", self.journal.record_cancel_ack, ACCOUNT, "i1", {})
        self.observe(order())
        for response, expected in (({"unconfirmed": [{"orderId": ORDER}]}, "PENDING"),
                                   ({"notCancelled": [{"orderId": ORDER, "reason": "CANCEL_AFTER_MATCH"}]},
                                    "PENDING"),
                                   ({"cancelled": [{"orderId": ORDER}]}, "ACK_CANCELLED")):
            self.assertEqual(self.journal.record_cancel_ack(ACCOUNT, "i1", response), expected)
            self.assertEqual((self.status(), self.money()), ("INVIATO", (100, 0, 150)))
        self.assertEqual(self.journal.record_cancel_ack(ACCOUNT, "i1", {}), "ACK_CANCELLED")
        closed = order("INACTIVE", 100, "USER_REQUESTED", updatedAt=V2)
        self.assertEqual(self.observe(closed, at=40), "CHIUSO_SENZA_ESECUZIONE")
        self.assertEqual(self.money(), (0, 0, 250))
        self.assertEqual(self.observe(closed, [fill(30)], at=50), "CONFERMATO")
        self.assertEqual(self.money(), (30, 0, 220))

    # Reconciliation and accounting

    def test_recovery_by_client_id_after_a_lost_ack(self):
        self.record()
        again = SXSingleJournal(self.path)
        self.assertEqual(again.observe(ACCOUNT, "i1", order=order(), fills=[], observed_ms=30,
                                       fresh_since_ms=0, complete=True, now_ms=30), "INVIATO")
        self.assertEqual(again.intent(ACCOUNT, "i1")["order_id"], ORDER)

    def test_unproven_identity_is_not_adopted(self):
        self.record()
        missing = order()
        del missing["clientOrderId"]
        self.denied("ORDER_IDENTITY_NOT_PROVEN", self.observe, missing)
        self.denied("ORDER_IDENTITY_NOT_PROVEN", self.observe, order(client="c9"))
        self.denied("ORDER_ODDS_MISMATCH", self.observe, order(percentageOdds=str(ODDS + 1)))
        with self.assertRaises(ValueError):
            self.observe(order(wallet=USER))
        self.assertIsNone(self.journal.intent(ACCOUNT, "i1")["order_id"])

    def test_absent_incomplete_or_stale_evidence_proves_nothing(self):
        self.record()
        for args in (dict(order_row=None), dict(order_row=order(), complete=False),
                     dict(order_row=order(), at=19), dict(order_row=order(), fresh_since_ms=31),
                     dict(order_row=order(updatedAt=None))):
            with self.subTest(args=args):
                self.assertEqual(self.observe(**args), "ESITO_INCERTO")
                self.assertIsNone(self.journal.intent(ACCOUNT, "i1")["order_id"])
                self.assertEqual(self.money(), (100, 0, 150))
        with self.assertRaises(ValueError):
            self.observe(order(), at=31, now_ms=30)

    def test_partial_fill_settlement_replay_and_restart(self):
        self.record()
        closed = order("INACTIVE", 60, "USER_REQUESTED", updatedAt=V2)
        steps = ((order(remaining=60), [fill(40, "MATCHED")], "INVIATO", (100, 0, 150)),
                 (closed, [fill(40, "MATCHED")], "INVIATO", (40, 0, 210)),
                 (closed, [fill(40, "LOCKED", updatedAt=V2)], "CONFERMATO", (40, 0, 210)),
                 (closed, [settled(40, 79)], "CONFERMATO", (0, 39, 289)))
        for at, (row, fills, status, money) in enumerate(steps, 30):
            for journal in (self.journal, SXSingleJournal(self.path)):
                result = journal.observe(ACCOUNT, "i1", order=row, fills=fills, observed_ms=at,
                                         fresh_since_ms=0, complete=True, now_ms=at)
                self.assertEqual((result, self.money()), (status, money))
        report = self.journal.strategy(ACCOUNT, "alpha")
        self.assertEqual((report["reported_fees"], report["accounting_complete"]), (1, True))
        self.assertEqual(self.journal.unresolved(ACCOUNT), ())

    def test_settlement_after_the_order_left_provider_retention(self):
        self.record()
        self.observe(order("INACTIVE", 0, "FILLED"), [fill(100)])
        self.assertEqual(self.journal.unresolved(ACCOUNT), ("i1",))
        self.assertEqual(self.observe(None, [settled(100, 0, "0")], at=40), "CONFERMATO")
        self.assertEqual(self.money(), (0, -100, 150))
        self.assertEqual(self.journal.unresolved(ACCOUNT), ())

    def test_missing_order_is_not_replayed_while_open(self):
        self.record()
        self.observe(order())
        self.assertEqual(self.observe(None, [fill(100)], at=40), "INVIATO")
        self.assertEqual(self.money(), (100, 0, 150))

    def test_failed_fill_returns_stake_and_missing_fee_is_not_zero(self):
        self.record()
        closed = order("INACTIVE", 0, "FILLED")
        ended = order("INACTIVE", 0, "USER_REQUESTED")
        self.assertEqual(self.observe(ended, [fill(60, "MATCHED"), fill(40, "MATCHED", "2")]), "INVIATO")
        self.assertEqual(self.money(), (100, 0, 150))
        changed = [fill(60, updatedAt=V2), fill(40, "FAILED", "2", updatedAt=V2)]
        self.assertEqual(self.observe(ended, changed, at=40), "CONFERMATO")
        self.assertEqual(self.money(), (60, 0, 190))
        rows = [fill(100, "SETTLED", ceRefundAmount="0", updatedAt=V3, settlement={"settleReturnAmount": "150"})]
        with self.subTest("missing fee"):
            account = replace(ACCOUNT, account="fee-account")
            self.journal.open_budget(account, "alpha", 100)
            self.record(replace(INTENT, account=account))
            self.journal.observe(account, "i1", order=closed, fills=rows, observed_ms=30, fresh_since_ms=0,
                                 complete=True, now_ms=30)
            report = self.journal.strategy(account, "alpha")
            self.assertEqual((report["realized_pnl"], report["accounting_complete"]), (50, False))

    def test_refund_without_its_fee_is_incomplete(self):
        self.record()
        self.observe(order("INACTIVE", 0, "FILLED"),
                     [settled(100, 150) | {"ceRefundAmount": "10"}])
        report = self.journal.strategy(ACCOUNT, "alpha")
        self.assertEqual((report["realized_pnl"], report["accounting_complete"]), (60, False))

    def test_conflict_is_uncertain_until_a_coherent_view(self):
        self.record()
        self.observe(order(remaining=50), [fill(50)])
        # Order read before a second fill: the two views disagree.
        racing = [fill(50), fill(30, suffix="2")]
        self.assertEqual(self.observe(order(remaining=50), racing, at=40), "ESITO_INCERTO")
        self.assertEqual(self.money(), (100, 0, 150))
        self.assertEqual(self.journal.unresolved(ACCOUNT), ("i1",))
        self.assertEqual(self.observe(order(remaining=20, updatedAt=V2), racing, at=50), "INVIATO")
        self.assertEqual(self.money(), (100, 0, 150))

    def assert_uncertain(self):
        report = self.journal.intent(ACCOUNT, "i1")
        self.assertEqual((report["status"], report["held"], report["accounting_complete"]),
                         ("ESITO_INCERTO", 100, False))
        self.assertEqual(self.journal.unresolved(ACCOUNT), ("i1",))

    def test_conflict_ends_only_with_a_newer_order_view_keeping_its_evidence(self):
        ended = order("INACTIVE", 100, "USER_REQUESTED", updatedAt=V2)
        two = [fill(60), fill(60, suffix="2")]
        for number, (row, fills) in enumerate(((order("INACTIVE", 0, "FILLED", updatedAt=V3), []),
                                               (order(updatedAt=V3), []), (ended, two)), 1):
            with self.subTest(number), tempfile.TemporaryDirectory() as folder:
                self.path = Path(folder) / "single.sqlite"
                self.journal = SXSingleJournal(self.path)
                self.journal.open_budget(ACCOUNT, "alpha", 250)
                self.record()
                self.assertEqual(self.observe(ended), "CHIUSO_SENZA_ESECUZIONE")
                self.assertEqual(self.journal.unresolved(ACCOUNT), ())
                self.observe(row, fills, at=50)
                self.assert_uncertain()
                self.journal = SXSingleJournal(self.path)
                # Missing order, exact replay, late delivery, same instant, then a newer
                # read that still lacks the contradicting revision or fills.
                for view, at in ((None, 60), (None, 40), (ended, 30), (ended, 40), (ended, 50), (ended, 60)):
                    self.assertEqual(self.observe(view, at=at, now_ms=99), "ESITO_INCERTO", (view, at))
                    self.assert_uncertain()

    def test_older_contradiction_does_not_weaken_a_newer_one(self):
        ended = order("INACTIVE", 100, "USER_REQUESTED", updatedAt=V1)
        self.record()
        self.observe(ended)
        self.observe(order("INACTIVE", 0, "FILLED", updatedAt=V3), at=60)
        self.observe(order("INACTIVE", 0, "FILLED", updatedAt=V2), at=40, now_ms=99)
        for view, at in ((dict(ended, updatedAt=V2), 70), (dict(ended, updatedAt=V3), 70),
                         (dict(ended, updatedAt=V4), 50), (dict(ended, updatedAt=V4), 60)):
            self.assertEqual(self.observe(view, at=at, now_ms=99), "ESITO_INCERTO")
        self.assertEqual(self.observe(dict(ended, updatedAt=V4), at=70), "CHIUSO_SENZA_ESECUZIONE")
        self.assertEqual(self.money(), (0, 0, 250))

    def test_later_contradiction_keeps_the_fills_already_seen(self):
        ended = order("INACTIVE", 100, "USER_REQUESTED", updatedAt=V1)
        self.record()
        self.observe(ended)
        self.observe(ended, [fill(60), fill(60, suffix="2")], at=40)
        self.observe(order("INACTIVE", 0, "FILLED", updatedAt=V2), at=50)
        self.assertEqual(self.observe(dict(ended, updatedAt=V2), at=60), "ESITO_INCERTO")
        self.assert_uncertain()

    def fresh(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "single.sqlite"
        self.journal = SXSingleJournal(self.path)
        self.journal.open_budget(ACCOUNT, "alpha", 250)
        self.record()

    def test_older_fill_content_never_closes(self):
        done = order("INACTIVE", 0, "USER_REQUESTED")
        win = settled(100, 180)
        two = [fill(60, updatedAt=V2), fill(60, suffix="2", updatedAt=V2)]
        failed = [fill(60, "FAILED"), fill(60, "FAILED", "2")]
        for number, (first, second, third, newer) in enumerate((
                ([fill(100, "FAILED")], [fill(100, updatedAt=V2)], [fill(100, "FAILED")],
                 [fill(100, "FAILED", updatedAt=V3)]),
                ([dict(win, updatedAt=V2)], [fill(100, "FAILED", updatedAt=V3)], [dict(win, updatedAt=V2)],
                 [dict(win, updatedAt=V4)]),
                (None, two, failed, [dict(row, updatedAt=V3) for row in failed])), 1):
            with self.subTest(number):
                self.fresh()
                if first is not None:
                    self.observe(done, first)
                self.assertEqual(self.observe(done, second, at=50), "ESITO_INCERTO")
                self.journal = SXSingleJournal(self.path)
                self.assertEqual(self.observe(done, third, at=60), "ESITO_INCERTO")
                self.assert_uncertain()
                self.assertEqual(self.money(), (100, 0, 150))
                self.assertNotEqual(self.observe(done, newer, at=70), "ESITO_INCERTO")

    def test_evidence_from_an_unaccepted_view_is_never_lost(self):
        ended = order("INACTIVE", 100, "USER_REQUESTED", updatedAt=V2)
        later = dict(ended, updatedAt=V3)
        found = [fill(100)]
        views = {"missing order": dict(order_row=None, at=60), "older order": dict(order_row=ended, at=60),
                 "late": dict(order_row=dict(ended, updatedAt=V4), at=45),
                 "partial": dict(order_row=later, at=60, complete=False),
                 "stale": dict(order_row=later, at=60, fresh_since_ms=61)}
        for conflict in (True, False):
            for name, view in views.items():
                with self.subTest(name, conflict=conflict):
                    self.fresh()
                    self.observe(ended)
                    if conflict:
                        self.observe(order(updatedAt=V3), at=50)
                    self.observe(fills=found, now_ms=99, **view)
                    self.journal = SXSingleJournal(self.path)
                    self.assertEqual(self.observe(dict(ended, updatedAt=V4), at=70), "ESITO_INCERTO")
                    self.assert_uncertain()
                    self.assertEqual(self.observe(dict(ended, updatedAt=V4), found, at=80), "CONFERMATO")
                    self.assertEqual(self.money(), (100, 0, 150))

    def test_fill_seen_before_any_accepted_order_is_remembered(self):
        ended = order("INACTIVE", 100, "USER_REQUESTED", updatedAt=V2)
        for view in (dict(order_row=None), dict(order_row=order(), complete=False),
                     dict(order_row=order(updatedAt=None))):
            with self.subTest(view):
                self.fresh()
                self.assertEqual(self.observe(fills=[fill(100)], **view), "ESITO_INCERTO")
                self.assertIsNone(self.journal.intent(ACCOUNT, "i1")["order_id"])
                self.assertEqual(self.observe(ended, at=40), "ESITO_INCERTO")
                self.assertEqual(self.observe(ended, [fill(100, updatedAt=None)], at=50), "ESITO_INCERTO")
                self.assertEqual(self.observe(ended, [fill(100)], at=60), "CONFERMATO")
        self.fresh()
        self.denied("ORDER_IDENTITY_NOT_PROVEN", self.observe, None, [fill(100, client="c9")])
        self.observe(order(), [fill(100, updatedAt=None)])
        self.assertEqual(self.observe(ended, at=40), "ESITO_INCERTO")
        # Undated evidence is superseded by any dated content of the same fill.
        self.assertEqual(self.observe(ended, [fill(100, "FAILED")], at=50), "CHIUSO_SENZA_ESECUZIONE")

    def test_partial_settlement_page_reopens_a_closed_order_until_covered(self):
        self.record()
        self.observe(order("INACTIVE", 0, "FILLED"), [fill(100)])
        self.assertEqual(self.observe(None, [settled(100, 180)], at=40, complete=False), "ESITO_INCERTO")
        self.assert_uncertain()
        # The provider no longer returns the order; a complete fills view is enough here.
        self.assertEqual(self.observe(None, [settled(100, 180)], at=50), "CONFERMATO")
        self.assertEqual(self.money(), (0, 80, 330))
        self.assertEqual(self.journal.unresolved(ACCOUNT), ())

    def test_newer_evidence_confirming_the_checkpoint_restores_it(self):
        self.record()
        done = order("INACTIVE", 0, "USER_REQUESTED")
        self.observe(done, [settled(100, 180)])
        self.observe(done, [fill(100, "FAILED", updatedAt=V4)], at=40, complete=False)
        self.assert_uncertain()
        again = [dict(settled(100, 180), updatedAt="2026-12-20T09:00:09Z")]
        self.assertEqual(self.observe(done, again, at=50, complete=False), "CONFERMATO")
        self.assertEqual(self.money(), (0, 80, 330))
        self.assertEqual(self.journal.unresolved(ACCOUNT), ())

    def test_another_order_with_the_same_client_id_never_closes_the_first(self):
        for first in (dict(order_row=order("INACTIVE", 0, "FILLED")),
                      dict(order_row=order("INACTIVE", 0, "FILLED"), complete=False),
                      dict(order_row=order("INACTIVE", 100, "USER_REQUESTED"), complete=False),
                      dict(order_row=None, fills=[fill(100)])):
            for acknowledged in (False, True):
                with self.subTest(first, acknowledged=acknowledged):
                    self.fresh()
                    self.assertEqual(self.observe(**first), "ESITO_INCERTO")
                    self.journal = SXSingleJournal(self.path)
                    if acknowledged:
                        self.journal.record_create_ack(ACCOUNT, "i1", [ack(oid=OTHER_ORDER)])
                    second = order("INACTIVE", 100, "USER_REQUESTED", oid=OTHER_ORDER, updatedAt=V2)
                    self.observe(second, at=40)
                    self.observe(second, [fill(100, "FAILED", oid=OTHER_ORDER, updatedAt=V3)], at=50)
                    report = self.journal.intent(ACCOUNT, "i1")
                    self.assertEqual((report["held"], report["accounting_complete"], report["detail"]),
                                     (100, False, None))
                    self.assertEqual(self.journal.unresolved(ACCOUNT), ("i1",))

    def test_repeated_rows_in_one_view_keep_the_newest(self):
        ended = order("INACTIVE", 100, "USER_REQUESTED")
        failed, locked = fill(100, "FAILED"), fill(100)
        newer = fill(100, updatedAt=V2)
        for rows in ([newer, failed], [failed, newer], [locked, failed], [failed, locked],
                     [locked, failed, failed], [failed, locked, failed]):
            for view in (dict(order_row=ended, complete=False), dict(order_row=None)):
                with self.subTest(rows=[(r["status"], r["updatedAt"]) for r in rows], view=view):
                    self.fresh()
                    self.observe(fills=rows, **view)
                    self.journal = SXSingleJournal(self.path)
                    self.assertEqual(self.observe(ended, [failed], at=40), "ESITO_INCERTO")
                    self.assert_uncertain()
                    self.assertEqual(self.observe(ended, [dict(failed, updatedAt=V3)], at=50),
                                     "CHIUSO_SENZA_ESECUZIONE")
        self.fresh()
        self.observe(ended, [locked])
        self.observe(None, [dict(settled(100, 0)), dict(settled(100, 180), updatedAt=V2)], at=40, complete=False)
        self.assertEqual(self.observe(None, [dict(settled(100, 180), updatedAt=V2)], at=50), "ESITO_INCERTO")

    def test_same_revision_order_views_must_agree(self):
        filled, ended = order("INACTIVE", 0, "FILLED"), order("INACTIVE", 0, "USER_REQUESTED")
        self.record()
        self.observe(filled)
        for at in (40, 50, 60):
            self.assertEqual(self.observe(ended, at=at), "ESITO_INCERTO")
        self.assert_uncertain()

    def test_vanished_fill_suspends_a_settled_result(self):
        self.record()
        done = order("INACTIVE", 0, "FILLED")
        self.observe(done, [settled(100, 180)])
        self.assertEqual(self.observe(done, at=40), "ESITO_INCERTO")
        self.assert_uncertain()
        self.assertEqual(self.money(), (100, 0, 150))

    def test_partial_view_of_another_order_is_rejected(self):
        self.record()
        self.observe(order())
        with self.assertRaises(ValueError):
            self.observe(order(oid=OTHER_ORDER), at=40, complete=False)

    def test_another_fill_of_the_same_match_does_not_replace_the_first(self):
        self.record()
        self.observe(order("INACTIVE", 100, "USER_REQUESTED"), [fill(100)], complete=False)
        other = fill(100, "FAILED", id="fill-9", updatedAt=V2)
        self.assertEqual(self.observe(order("INACTIVE", 100, "USER_REQUESTED", updatedAt=V2), [other], at=40),
                         "ESITO_INCERTO")
        self.assert_uncertain()

    def test_later_conflict_moves_the_required_observation_forward(self):
        ended = order("INACTIVE", 100, "USER_REQUESTED", updatedAt=V1)
        self.record()
        self.observe(ended)
        self.observe(order("INACTIVE", 0, "FILLED", updatedAt=V2), at=40)
        self.observe(order("INACTIVE", 0, "FILLED", updatedAt=V3), at=60)
        newest = dict(ended, updatedAt=V4)
        self.assertEqual(self.observe(newest, at=50, now_ms=99), "ESITO_INCERTO")
        self.assert_uncertain()
        self.assertEqual(self.observe(newest, at=70), "CHIUSO_SENZA_ESECUZIONE")

    def test_same_revision_fills_with_other_amounts_are_ambiguous(self):
        done = order("INACTIVE", 0, "FILLED")
        for first, second in ((settled(100, 180, fee="9"), settled(100, 180)), (fill(100), fill(10))):
            with self.subTest(second=second["status"]):
                self.fresh()
                self.observe(done, [first], complete=False)
                view = done if second["status"] == "SETTLED" else order("INACTIVE", 90, "USER_REQUESTED", updatedAt=V2)
                self.assertEqual(self.observe(view, [second], at=40), "ESITO_INCERTO")
                self.assert_uncertain()

    def test_every_fill_field_counts_at_the_same_revision(self):
        done, amounts = order("INACTIVE", 0, "FILLED"), {"settleReturnAmount": "180", "settleFeeAmount": "1"}
        base = dict(settled(100, 180), ceRefundAmount="5", ceRefundFeeAmount="1")
        changes = ({"tradeId": "trade-2"}, {"matchId": "match-2"}, {"isMaker": False}, {"ceRefundAmount": "9"},
                   {"ceRefundFeeAmount": "3"}, {"settlement": dict(amounts, settleReturnAmount="170")},
                   {"settlement": dict(amounts, settleCeRefundAmount="4")})
        for change in changes:
            with self.subTest(change=change):
                self.fresh()
                self.observe(done, [base], complete=False)
                self.assertEqual(self.observe(done, [base | change], at=40), "ESITO_INCERTO")
                self.assert_uncertain()

    def test_ambiguous_same_revision_needs_a_newer_one(self):
        self.record()
        for row in (order(), order(remaining=90)):
            self.observe(row, complete=False)
        self.assertEqual(self.observe(order(), at=40), "ESITO_INCERTO")
        self.assertEqual(self.observe(order(updatedAt=V2), at=50), "INVIATO")

    def test_conflict_suspends_profit_and_needs_a_real_order(self):
        self.record()
        done = order("INACTIVE", 0, "FILLED")
        self.observe(done, [settled(100, 180)])
        self.assertEqual(self.money(), (0, 80, 330))
        self.observe(done, [fill(100, "FAILED", updatedAt=V4)], at=40)
        self.assertEqual(self.money(), (100, 0, 150))
        self.assertEqual(self.journal.strategy(ACCOUNT, "alpha")["reported_fees"], 0)
        again = [dict(settled(100, 180), updatedAt="2026-12-20T09:00:09Z")]
        self.assertEqual(self.observe(None, again, at=50), "ESITO_INCERTO")
        self.assertEqual(self.observe(done, again, at=60), "CONFERMATO")
        self.assertEqual(self.money(), (0, 80, 330))

    def test_malformed_evidence_is_rejected_even_in_a_partial_view(self):
        self.record()
        for row, fills in ((order(status="GONE"), []), (order(inactiveReason=1), []), (order(totalBetSize="99"), []),
                           (order(wallet=USER), []), (order(), [fill(wallet=USER)]), (order(), ["x"]), (order(), "x"),
                           (order(), [fill(oid=OTHER_ORDER)])):
            with self.subTest(row=row, fills=fills), self.assertRaises(ValueError):
                self.journal.observe(ACCOUNT, "i1", order=row, fills=fills, observed_ms=30, fresh_since_ms=0,
                                     complete=False, now_ms=30)
        self.assertEqual(self.observe(order()), "INVIATO")

    def test_out_of_range_result_is_refused(self):
        self.record()
        huge = str(2**63 - 1)
        self.denied("ACCOUNTING_OUT_OF_RANGE", self.observe, order("INACTIVE", 0, "FILLED"),
                    [settled(100, huge) | {"ceRefundAmount": huge}])
        self.assertEqual(self.money(), (100, 0, 150))

    def test_second_ack_cannot_rebind_the_order(self):
        self.record()
        self.journal.record_create_ack(ACCOUNT, "i1", [ack()])
        with self.assertRaises(ValueError):
            self.journal.record_create_ack(ACCOUNT, "i1", [ack(oid=OTHER_ORDER)])
        self.assertEqual(self.journal.intent(ACCOUNT, "i1")["order_id"], ORDER)

    def test_open_order_conflict_survives_a_replay(self):
        self.record()
        self.observe(order(remaining=50), [fill(50)])
        self.observe(order(remaining=50), [fill(50), fill(30, suffix="2")], at=50)
        self.assertEqual(self.observe(order(remaining=50), [fill(50)], at=30), "ESITO_INCERTO")
        self.assertEqual(self.observe(order(remaining=50), [fill(50)], at=60), "ESITO_INCERTO")
        self.assert_uncertain()

    def test_accounting_is_final_only_after_a_coherent_terminal_view(self):
        def final():
            return self.journal.strategy(ACCOUNT, "alpha")["accounting_complete"]

        self.assertTrue(final())
        self.record()
        self.assertFalse(final())
        self.observe(order())
        self.assertFalse(final())
        closed = order("INACTIVE", 40, "USER_REQUESTED", updatedAt=V2)
        self.observe(closed, [fill(60)], at=40)
        self.assertFalse(final())
        # Terminal order state is replayed exactly, including its remaining amount.
        rows = [settled(60, 100, "3") | {"ceRefundAmount": "10", "ceRefundFeeAmount": "2"}]
        self.assertEqual(self.observe(None, rows, at=50), "CONFERMATO")
        self.assertEqual(self.observe(closed, rows, at=60), "CONFERMATO")
        report = self.journal.strategy(ACCOUNT, "alpha")
        self.assertEqual((report["reported_fees"], report["accounting_complete"]), (5, True))
        self.assertEqual(self.journal.unresolved(ACCOUNT), ())

    def test_settled_fill_without_payout_is_unresolved(self):
        self.record()
        self.observe(order("INACTIVE", 0, "FILLED"), [fill(100, "SETTLED", settlement={"settleFeeAmount": "1"},
                                                        ceRefundAmount="0", updatedAt=V3)])
        self.assertEqual(self.money(), (100, 0, 150))
        self.assertEqual(self.journal.unresolved(ACCOUNT), ("i1",))

    def test_missing_fee_stays_listed_and_order_is_oldest_first(self):
        self.record(replace(INTENT, intent_id="a", client_order_id="c2"), sent=25)
        self.record()
        self.observe(order("INACTIVE", 0, "FILLED"), [settled(100, 150, None)])
        self.assertEqual(self.journal.unresolved(ACCOUNT), ("i1", "a"))

    def test_extreme_stakes_do_not_break_the_report(self):
        self.record()
        self.record(replace(INTENT, intent_id="i2", client_order_id="c2", stake=2**63 - 1))
        self.assertEqual(self.money(), (2**63 + 99, 0, 250 - 2**63 - 99))
        self.record(replace(INTENT, intent_id="i3", client_order_id="c3"))

    def test_strategies_on_the_same_market_are_isolated(self):
        self.journal.open_budget(ACCOUNT, "beta", 100)
        self.record()
        self.observe(order("INACTIVE", 0, "FILLED"), [fill(100)])
        self.record(replace(INTENT, intent_id="i2", client_order_id="c2", strategy="beta"), sent=40)
        self.observe(order("INACTIVE", 0, "FILLED", "c2", OTHER_ORDER),
                     [settled(100, 180, suffix="2", client="c2", oid=OTHER_ORDER)], at=50, intent="i2")
        self.assertEqual(self.money("alpha"), (100, 0, 150))
        self.assertEqual(self.money("beta"), (0, 80, 180))
        self.denied("BUDGET_IS_IMMUTABLE", self.journal.open_budget, ACCOUNT, "beta", 500)
        self.denied("UNKNOWN_STRATEGY_BUDGET", self.record, replace(
            INTENT, intent_id="i3", client_order_id="c3", strategy="gamma"))


if __name__ == "__main__":
    unittest.main()
