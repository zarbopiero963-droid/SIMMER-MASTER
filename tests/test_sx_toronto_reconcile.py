"""Reading Toronto orders back. The provider is a fake function; ledger, transport gate and reducer are real."""
import contextlib
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit

from simmer_master.multiprovider import sx_toronto_reconcile as module
from simmer_master.multiprovider import sx_toronto_runtime as runtime
from simmer_master.multiprovider.ledger import Account
from simmer_master.multiprovider.sx_safe import TORONTO_CHAIN_ID
from simmer_master.multiprovider.sx_single_journal import JournalError, SingleIntent, SXSingleJournal
from simmer_master.multiprovider.sx_v3_read import ORIGIN, TORONTO

WALLET, USER, MARKET = "0x" + "5a" * 20, "0x" + "7e" * 20, "0x" + "ab" * 32
KEY = "synthetic-read-key"
NOW = 1_798_500_000
STAKE = 2_000_000


def oid(number):
    return "0x" + f"{number:064x}"


class ReconcileTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.journal = SXSingleJournal(self.root / "journal.sqlite3")
        self.account = Account(TORONTO, WALLET, WALLET, "USDC")
        self.journal.open_budget(self.account, "s", 50_000_000)
        self.now, self.calls, self.orders, self.fills, self.override = NOW, [], {}, {}, {}
        gate = patch.object(runtime, "_MIN_INTERVAL_SECONDS", 0)
        gate.start()
        self.addCleanup(gate.stop)

    # A small provider: orders by id and by client id, fills by order id, two per page

    def request(self, url, key):
        parts = urlsplit(url)
        path, query = parts.path, dict(parse_qsl(parts.query))
        self.assertEqual(f"{parts.scheme}://{parts.netloc}", ORIGIN)
        self.assertEqual(key, None if path == "/metadata/obv3" else KEY)
        self.calls.append(path)
        if path in self.override:
            status, value = self.override[path](query) if callable(self.override[path]) else self.override[path]
            return (status, b"") if value is None else (status, json.dumps({"status": "success", "data": value}).encode())
        if path == "/metadata/obv3":
            data = {"chainId": TORONTO_CHAIN_ID, "domain": {"chainId": TORONTO_CHAIN_ID}}
        elif path == "/user/proxy":
            data = {"obv3ProxyWalletAddress": WALLET, "multisigSafeAddress": None, "deployed": True}
        elif path == "/fills-v3":
            self.assertEqual((query["perPage"], query["sortAsc"]), ("100", "true"))
            rows = self.fills.get(query["orderId"], [])
            start = int(query.get("nextKey", 0))
            data = {"fills": rows[start:start + 2]} | ({"nextKey": str(start + 2)} if start + 2 < len(rows) else {})
        else:
            name = path.removeprefix("/orders-v3/").removeprefix("client/")
            order = next((o for o in self.orders.values() if name in (o["id"], o["clientOrderId"])
                          and ("client/" in path) == (name != o["id"])), None)
            if order is None:
                return 404, b""
            data = {"order": order}
        return 200, json.dumps({"status": "success", "data": data}).encode()

    def reconciler(self, **changes):
        return module.TorontoReconciler(self.journal, runtime.ReadConfig(KEY, None),
                                        request=self.request, clock=changes.get("clock", lambda: self.now))

    def add(self, number, *, known=True, tif="GTC", **changes):
        name = f"i{number}"
        self.journal.record_intent(SingleIntent(
            self.account, name, "s", f"c{number}", MARKET, True, STAKE, 40 * 10**18, tif, False, 100_000, USER, WALLET),
            sent_ms=(NOW - 100 + number) * 1000)
        if known:
            self.journal.record_create_ack(self.account, name, [
                {"orderId": oid(number), "clientOrderId": f"c{number}", "commandId": "k", "status": "SUBMITTED"}])
        return self.order(number, **changes)

    def order(self, number, status="ACTIVE", reason=None, remaining=STAKE, revision=0, **changes):
        self.orders[number] = {
            "id": oid(number), "clientOrderId": f"c{number}", "marketHash": MARKET, "userAddress": USER, "wallet": WALLET,
            "isBettingOutcomeOne": True, "percentageOdds": str(40 * 10**18), "totalBetSize": str(STAKE),
            "remainingSize": str(remaining), "status": status, "inactiveReason": reason,
            "updatedAt": f"2026-12-28T01:00:{revision:02d}.000Z"} | changes
        return f"i{number}"

    def fill(self, number, name, amount, status="LOCKED", revision=0, settlement=None, **changes):
        self.fills.setdefault(oid(number), []).append({
            "id": name, "matchId": "m" + name, "tradeId": "t", "orderId": oid(number), "marketHash": MARKET,
            "isParlay": False, "userAddress": USER, "wallet": WALLET, "fillAmount": str(amount),
            "isBettingOutcomeOne": True, "isMaker": True, "status": status, "ceRefundAmount": "0",
            "ceRefundFeeAmount": "0", "usedBetCredits": False, "settlement": settlement,
            "updatedAt": f"2026-12-28T01:00:{revision:02d}.000Z"} | changes)

    def one(self, name="i1"):
        """Run once, a second later, and return (read, status, detail, held)."""
        self.now += 1
        report, = (r for r in self.reconciler().run() if r["intent_id"] == name)
        return report["read"], report["status"], report["detail"], report["held"]

    def test_an_order_is_followed_from_the_book_to_settlement(self):
        self.add(1)
        self.assertEqual(self.one(), ("READ", "INVIATO", "OPEN", STAKE))
        for name in ("a", "b", "c"):  # two pages
            self.fill(1, name, 500_000)
        self.order(1, remaining=500_000, revision=1)
        self.assertEqual(self.one(), ("READ", "INVIATO", "OPEN", STAKE))
        self.order(1, "INACTIVE", "USER_REQUESTED", 500_000, revision=2)
        self.assertEqual(self.one(), ("READ", "CONFERMATO", "TERMINAL_PARTIAL", 1_500_000))
        # The provider forgets the order, then settles its fills.
        self.orders.clear()
        self.assertEqual(self.one(), ("ORDER_NOT_FOUND", "CONFERMATO", "TERMINAL_PARTIAL", 1_500_000))
        self.fills.clear()
        for name in ("a", "b", "c"):
            self.fill(1, name, 500_000, "SETTLED", 5, {
                "outcome": 1, "settleReturnAmount": "1250000", "settleFeeAmount": "6250", "settleCeRefundAmount": "0"})
        self.now += 1
        report, = self.reconciler().run()
        self.assertEqual((report["held"], report["realized_pnl"], report["reported_fees"], report["accounting_complete"]),
                         (0, 2_250_000, 18_750, True))
        self.calls.clear()
        self.assertEqual(self.reconciler().run(), ())  # settled: no longer asked for
        self.assertEqual(self.calls, ["/metadata/obv3", "/user/proxy"])

    def test_a_closed_order_waits_for_all_its_fills(self):
        """The order says 1.5 were filled; an empty or partial list must not free the stake."""
        self.add(1, status="INACTIVE", reason="EXPIRED", remaining=500_000)
        self.assertEqual(self.one(), ("FILLS_INCOMPLETE", "INVIATO", None, STAKE))
        self.fill(1, "a", 1_000_000)
        self.assertEqual(self.one(), ("FILLS_INCOMPLETE", "INVIATO", None, STAKE))
        self.fill(1, "b", 500_000)
        self.assertEqual(self.one(), ("READ", "CONFERMATO", "TERMINAL_PARTIAL", 1_500_000))
        self.add(2, remaining=500_000)  # still open: the same doubt
        self.assertEqual(self.one("i2"), ("FILLS_INCOMPLETE", "INVIATO", None, STAKE))
        self.add(3, status="INACTIVE", reason="FILLED", remaining=20_000)  # the dust is stated: nothing to guess
        self.fill(3, "c", STAKE - 90_000)
        self.assertEqual(self.one("i3"), ("FILLS_INCOMPLETE", "INVIATO", None, STAKE))

    def test_a_failed_fill_does_not_stand_for_a_missing_one(self):
        self.add(1, status="INACTIVE", reason="USER_REQUESTED", remaining=1_500_000)
        self.fill(1, "a", 500_000, "FAILED")
        self.assertEqual(self.one(), ("FILLS_INCOMPLETE", "INVIATO", None, STAKE))
        self.fill(1, "b", 500_000)
        self.assertEqual(self.one(), ("READ", "CONFERMATO", "TERMINAL_PARTIAL", 500_000))

    def test_a_forgotten_order_still_has_to_be_explained(self):
        """The failed fill was accepted as matched; the one that replaced it is not published yet."""
        for number, seen_failed in ((1, True), (2, False)):
            with self.subTest(seen_failed=seen_failed):
                name = self.add(number, status="INACTIVE", reason="USER_REQUESTED", remaining=1_500_000)
                self.fill(number, "a", 500_000, "MATCHED")
                self.assertEqual(self.one(name), ("READ", "INVIATO", "AWAITING_LOCK", 500_000))
                self.fills.clear()
                self.fill(number, "a", 500_000, "FAILED", 1)
                if seen_failed:
                    self.assertEqual(self.one(name), ("FILLS_INCOMPLETE", "ESITO_INCERTO", "AWAITING_LOCK", STAKE))
                self.orders.clear()
                self.assertEqual(self.one(name), ("FILLS_INCOMPLETE", "ESITO_INCERTO", "AWAITING_LOCK", STAKE))
                self.fill(number, "b", 500_000)
                self.assertEqual(self.one(name), ("ORDER_NOT_FOUND", "CONFERMATO", "TERMINAL_PARTIAL", 500_000))

    def test_only_one_round_at_a_time(self):
        self.add(1)
        first, second = self.reconciler(), self.reconciler()
        inner = first.reconcile

        def overlapping(intent_id):
            with self.assertRaisesRegex(JournalError, "ROUND_ALREADY_RUNNING"):
                second.run()
            return inner(intent_id)
        first.reconcile = overlapping
        self.assertEqual(first.run()[0]["read"], "READ")
        self.now += 1
        self.assertEqual(second.run()[0]["read"], "READ")  # released

    def test_a_partial_list_does_not_undo_what_was_proven(self):
        """Once the order is forgotten, a contradiction could never be settled again."""
        settlement = {"outcome": 1, "settleReturnAmount": "2500000", "settleFeeAmount": "0", "settleCeRefundAmount": "0"}
        for number, forgotten, changed in ((1, True, False), (2, False, False), (3, True, True)):
            with self.subTest(forgotten=forgotten, changed=changed):
                name = self.add(number, status="INACTIVE", reason="FILLED", remaining=0)
                self.fill(number, "a", 1_000_000)
                self.fill(number, "b", 1_000_000)
                proven = ("CONFERMATO", "TERMINAL_FULL", STAKE)
                self.assertEqual(self.one(name), ("READ", *proven))
                if forgotten:
                    del self.orders[number]
                complete = self.fills[oid(number)]
                settled = [row | {"status": "SETTLED", "settlement": settlement,
                                  "updatedAt": "2026-12-28T02:00:00.000Z"} for row in complete]
                for partial in ([], complete[:1], complete[1:], settled[:1])[slice(3) if not changed else slice(3, 4)]:
                    self.fills[oid(number)] = partial
                    expected = ("ESITO_INCERTO", "TERMINAL_FULL", STAKE) if changed else proven
                    self.assertEqual(self.one(name), ("FILLS_INCOMPLETE", *expected))
                self.fills[oid(number)] = complete if not changed else settled
                if not changed:
                    self.assertEqual(self.one(name), ("ORDER_NOT_FOUND" if forgotten else "READ", *proven))
                    self.fills[oid(number)] = settled
                self.now += 1
                self.reconciler().run()
                report = self.journal.intent(self.account, name)
                self.assertEqual((report["held"], report["realized_pnl"], report["accounting_complete"]),
                                 (0, 3_000_000, True))

    def test_a_view_the_ledger_does_not_accept_is_not_called_read(self):
        self.add(1)
        self.now += 3600  # a clock ahead, then corrected
        self.assertEqual(self.one()[0], "READ")
        self.now -= 3600
        self.order(1, "INACTIVE", "EXPIRED", revision=1)
        self.assertEqual(self.one(), ("NOT_ACCEPTED", "INVIATO", "OPEN", STAKE))
        self.add(3, status="INACTIVE", reason="FILLED", remaining=0)
        self.fill(3, "a", STAKE, "MATCHED")
        self.now += 3600
        self.assertEqual(self.one("i3")[0], "READ")
        self.now -= 3600
        del self.orders[3]  # forgotten as well: not a normal absence
        self.assertEqual(self.one("i3")[0], "NOT_ACCEPTED")
        self.add(2, status="INACTIVE", reason="SOMETHING_NEW")
        self.assertEqual(self.one("i2"), ("NOT_ACCEPTED", "INVIATO", None, STAKE))

    def test_a_refused_view_is_not_called_read_because_of_its_time(self):
        """Codex 8136361522: two rounds in the same millisecond, and the second contradicts the first."""
        self.add(1, status="INACTIVE", reason="FILLED", remaining=0)
        self.fill(1, "a", STAKE)
        self.assertEqual(self.one()[0], "READ")
        self.now -= 1  # ``one`` moves on by a second: the same instant again
        self.assertEqual(self.one()[0], "READ")  # the same view is accepted again
        self.order(1, remaining=STAKE)
        self.now -= 1
        self.assertEqual(self.one(), ("NOT_ACCEPTED", "ESITO_INCERTO", "TERMINAL_FULL", STAKE))
        self.order(1, "INACTIVE", "FILLED", 0, revision=1)
        self.assertEqual(self.one(), ("READ", "CONFERMATO", "TERMINAL_FULL", STAKE))

    def test_open_orders_are_read_before_those_waiting_for_settlement(self):
        for number in (1, 2):
            self.add(number, status="INACTIVE", reason="FILLED", remaining=0)
            self.fill(number, f"f{number}", STAKE)
        self.reconciler().run()
        self.add(3)
        self.now += 1
        self.assertEqual([r["intent_id"] for r in self.reconciler().run()], ["i3", "i1", "i2"])

    def test_an_order_closed_without_fills_frees_the_stake(self):
        self.add(1, status="INACTIVE", reason="NO_LIQUIDITY", tif="IOC")
        self.assertEqual(self.one(), ("READ", "CHIUSO_SENZA_ESECUZIONE", "TERMINAL_ZERO", 0))

    def test_a_discarded_remainder_is_not_a_missing_fill(self):
        self.add(1, status="INACTIVE", reason="FILLED", remaining=0)
        self.fill(1, "a", STAKE - 50_000)
        self.assertEqual(self.one(), ("READ", "CONFERMATO", "TERMINAL_PARTIAL", STAKE - 50_000))

    def test_a_failed_fill_is_not_taken_for_a_discarded_remainder(self):
        """Below the dust limit too: the replacement of the failed fill is not published yet."""
        paid = {"outcome": 1, "settleReturnAmount": "4875000", "settleFeeAmount": "0", "settleCeRefundAmount": "0"}
        self.add(1, status="INACTIVE", reason="FILLED", remaining=0)
        self.fill(1, "a", STAKE - 50_000, "SETTLED", settlement=paid)
        self.fill(1, "b", 50_000, "FAILED")
        for _ in range(2):  # still asked for at every round
            self.assertEqual(self.one(), ("FILLS_INCOMPLETE", "INVIATO", None, STAKE))
        self.fill(1, "c", 50_000)
        self.assertEqual(self.one(), ("READ", "CONFERMATO", "TERMINAL_FULL", 50_000))

    def test_a_long_list_of_fills_is_read_up_to_twenty_pages(self):
        self.add(1, remaining=STAKE - 40)
        for number in range(40):  # two per page
            self.fill(1, f"f{number}", 1)
        self.assertEqual(self.one(), ("READ", "INVIATO", "OPEN", STAKE))
        self.assertEqual(self.calls.count("/fills-v3"), 20)
        self.fill(1, "g", 1)
        self.assertEqual(self.one()[0], "TOO_MANY_FILL_PAGES")

    def test_a_lost_answer_is_found_by_client_id(self):
        self.add(1, known=False)
        self.assertEqual(self.one(), ("READ", "INVIATO", "OPEN", STAKE))
        self.assertIn("/orders-v3/client/c1", self.calls)
        self.assertEqual(self.journal.intent(self.account, "i1")["order_id"], oid(1))

    def test_a_missing_order_proves_nothing(self):
        for number, known in ((1, True), (2, False)):
            name = self.add(number, known=known)
            self.orders.clear()
            before = self.journal.intent(self.account, name)
            self.assertEqual(self.one(name)[0], "ORDER_NOT_FOUND")
            self.assertEqual(self.journal.intent(self.account, name), before)
            self.assertEqual(before["held"], STAKE)
        self.fill(1, "a", 500_000)  # forgotten, but its fills are not: kept, still open
        self.assertEqual(self.one("i1")[0], "ORDER_NOT_FOUND")
        self.assertEqual(self.journal.intent(self.account, "i1")["held"], STAKE)

    def test_a_refusal_for_everyone_stops_the_round(self):
        for number in (1, 2, 3, 4):
            self.add(number)
        path = "/orders-v3/"

        def codes(*refused, status):
            self.override = {path + oid(n): (status, None) for n in refused}
            self.calls.clear()
            self.now += 1
            reports = self.reconciler().run()
            self.assertEqual({r["held"] for r in reports}, {STAKE})
            return [r["read"] for r in reports]
        for status, code in ((401, "PROVIDER_UNAUTHENTICATED"), (429, "PROVIDER_RATE_LIMIT")):
            self.assertEqual(codes(2, status=status), ["READ", code, "NOT_READ", "NOT_READ"])
            self.assertNotIn(path + oid(3), self.calls)
        for status, code in ((403, "PROVIDER_DENIED"), (503, "PROVIDER_UNAVAILABLE")):
            # One order alone must not keep all the younger ones from being read, round after round.
            self.assertEqual(codes(1, 3, status=status), [code, "READ", code, "READ"])
            self.assertEqual(codes(1, 2, 3, status=status), [code, code, "NOT_READ", "NOT_READ"])
            self.assertNotIn(path + oid(3), self.calls)
        self.override = {"/fills-v3": (503, None)}
        self.assertEqual([r["read"] for r in self.reconciler().run()], ["PROVIDER_UNAVAILABLE"] * 2 + ["NOT_READ"] * 2)
        self.override = {}
        for code in ("TORONTO_TRANSPORT_FAILED", "TRANSPORT_FAILED"):
            reconciler = self.reconciler()
            with patch.object(reconciler, "reconcile", side_effect=runtime.ReadError(code)):
                self.assertEqual([r["read"] for r in reconciler.run()], [code] * 2 + ["NOT_READ"] * 2)
        reconciler = self.reconciler()
        reconciler._request = lambda *_: (_ for _ in ()).throw(runtime.ReadError("TORONTO_TRANSPORT_FAILED"))
        self.assertEqual([r["read"] for r in reconciler.run()], ["TORONTO_TRANSPORT_FAILED"] * 2 + ["NOT_READ"] * 2)

    def test_an_unusable_ledger_is_not_an_answer_of_the_provider(self):
        self.add(1)
        with patch.object(self.journal, "accept_view", side_effect=sqlite3.OperationalError("database is locked")):
            with self.assertRaises(sqlite3.OperationalError):
                self.reconciler().run()

    def test_a_bad_answer_about_one_order_does_not_stop_the_others(self):
        for number in (1, 2):
            self.add(number)
        first = "/orders-v3/" + oid(1)
        good = dict(self.orders[1])
        page = {"fills": [], "nextKey": "k"}
        self.fill(1, "a", 500_000)
        row = self.fills.pop(oid(1))[0]
        changed = {None: {"fills": [row], "nextKey": "1"}, "1": {"fills": [row | {"status": "SETTLED"}]}}

        def fills(answer):
            return {"/fills-v3": lambda q: (200, answer(q) if q["orderId"] == oid(1) else {"fills": []})}
        for code, override in (
                ("PROVIDER_HTTP_ERROR", {first: (500, None)}), ("INVALID_RESPONSE", {first: (200, [])}),
                ("ORDER_LOOKUP_MISMATCH", {first: (200, {"order": good | {"id": oid(9)}})}),
                ("ORDER_LOOKUP_MISMATCH", {first: (200, {})}),
                ("ORDER_ODDS_MISMATCH", {first: (200, {"order": good | {"percentageOdds": "1"}})}),
                ("EVIDENCE_REJECTED", {first: (200, {"order": good | {"wallet": USER}})}),
                ("EVIDENCE_REJECTED", {first: (200, {"order": good | {"remainingSize": None}})}),
                ("EVIDENCE_REJECTED", fills(lambda _: {"fills": [row | {"orderId": oid(2)}]})),
                ("INVALID_RESPONSE", fills(lambda _: {})), ("INVALID_RESPONSE", fills(lambda _: {"fills": [{}]})),
                ("FILLS_CURSOR_REPEATED", fills(lambda _: page)),
                ("TOO_MANY_FILL_PAGES", fills(lambda q: {"fills": [], "nextKey": q.get("nextKey", "") + "k"})),
                ("FILLS_CHANGED_WHILE_READING", fills(lambda q: changed[q.get("nextKey")]))):
            with self.subTest(code=code):
                self.override, self.now = override, self.now + 1
                before = self.journal.intent(self.account, "i1")
                reports = self.reconciler().run()
                self.assertEqual([r["read"] for r in reports], [code, "READ"])
                self.assertEqual(reports[0], before | {"read": code})

    def test_overlapping_pages_are_merged(self):
        self.add(1, remaining=1_500_000)
        self.fill(1, "a", 500_000)
        row = self.fills[oid(1)][0]
        self.override = {"/fills-v3": lambda q: (200, {"fills": [row]} | ({} if "nextKey" in q else {"nextKey": "k"}))}
        self.assertEqual(self.one(), ("READ", "INVIATO", "OPEN", STAKE))

    def test_the_view_is_as_old_as_its_first_request(self):
        """An answer read while the order was being sent must not count as seen after it."""
        self.add(1)
        self.now = NOW - 1000

        def slow(_):
            self.now = NOW + 1000
            return 200, {"order": self.orders[1]}
        self.override = {"/orders-v3/" + oid(1): slow}
        report, = self.reconciler().run()
        self.assertEqual((report["read"], report["detail"], self.now), ("NOT_ACCEPTED", None, NOW + 1000))

    def test_every_request_waits_for_the_previous_one(self):
        self.add(1)
        waits = []
        with patch.object(runtime, "_MIN_INTERVAL_SECONDS", 1.0), patch.object(runtime.time, "sleep", waits.append):
            self.reconciler().run()
        self.assertEqual((len(self.calls), len(waits)), (4, 3))
        self.assertGreater(min(waits), 0.5)

    def test_only_the_owner_of_the_key_and_only_reads(self):
        self.journal.open_budget(Account(TORONTO, USER, USER, "USDC"), "s", STAKE)
        self.assertEqual(self.reconciler().run(), ())
        with self.assertRaises(ValueError):
            module.TorontoReconciler(self.journal, None, request=self.request)
        self.add(1)
        with patch.object(runtime.subprocess, "Popen", side_effect=OSError) as popen:
            with self.assertRaises(ValueError):
                module.TorontoReconciler(self.journal, runtime.ReadConfig(KEY, None))
        self.assertEqual(popen.call_args.args[0][popen.call_args.args[0].index("--request") + 1], "GET")

    def test_command(self):
        self.add(1)
        env = self.root / "read.env"
        env.write_text(f"SX_TORONTO_READ_API_KEY={KEY}\n")
        env.chmod(0o600)

        def run(journal):
            out, err = io.StringIO(), io.StringIO()
            bound = module.TorontoReconciler
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), patch.object(
                    module, "TorontoReconciler", lambda j, c: bound(j, c, request=self.request, clock=lambda: self.now)):
                return module.main(["--read-env", str(env), "--journal", str(journal)]), out.getvalue(), err.getvalue()
        status, out, _ = run(self.root / "journal.sqlite3")
        self.assertEqual((status, json.loads(out)[0]["read"]), (0, "READ"))
        for private in (KEY, WALLET, USER, str(self.root)):
            self.assertNotIn(private, out)
        self.override = {"/fills-v3": (500, None)}
        self.assertEqual(run(self.root / "journal.sqlite3")[0], 1)
        self.override = {}
        self.order(1, remaining=500_000)
        self.now += 1
        self.assertEqual(run(self.root / "journal.sqlite3")[0], 0)  # fills incomplete: nothing failed
        self.orders.clear()
        self.assertEqual((run(self.root / "journal.sqlite3")[0], self.one()[0]), (0, "ORDER_NOT_FOUND"))
        self.order(1, "INACTIVE", "SOMETHING_NEW")
        self.now += 1
        self.assertEqual(run(self.root / "journal.sqlite3")[0], 1)
        with patch.object(SXSingleJournal, "accept_view", side_effect=sqlite3.OperationalError):
            self.assertEqual(run(self.root / "journal.sqlite3"), (2, "", "SX_TORONTO_RECONCILE_BLOCKED\n"))
        self.assertEqual(run(self.root / "mistyped"), (2, "", "SX_TORONTO_RECONCILE_BLOCKED\n"))
        self.assertFalse((self.root / "mistyped").exists())


if __name__ == "__main__":
    unittest.main()
