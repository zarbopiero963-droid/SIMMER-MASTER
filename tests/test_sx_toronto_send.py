"""One Toronto test order, sent once. The provider is a fake function; the ledger and the signature are real."""
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from simmer_master.execution.sim_kill_switch import AutomationKillSwitch
from simmer_master.multiprovider import sx_single_journal as module
from simmer_master.multiprovider.ledger import Account
from simmer_master.multiprovider.sx_single_journal import JournalError, SendGrant, SingleIntent, SXSingleJournal
from simmer_master.multiprovider.sx_toronto_send import OrderCredentials, SendRefused, TorontoSender, load_order_env
from simmer_master.multiprovider.sx_toronto_signing import TorontoSigner
from simmer_master.multiprovider.sx_v3_read import TORONTO
from test_sx_toronto_signing import METADATA, metadata

SECRET = (1).to_bytes(32, "big")  # the public number 1, nobody's account
WALLET = "0x" + "5" * 40
NOW = 1_798_500_000
API_KEY = "synthetic-api-key"


class SendTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.path = self.root / "journal.sqlite3"
        self.journal = SXSingleJournal(self.path)
        self.account = Account(TORONTO, WALLET, WALLET, "USDC")
        self.journal.open_budget(self.account, "s", 50_000_000)
        self.switch = AutomationKillSwitch(self.root / "switch.json")
        self.switch.set(False)
        self.signer = TorontoSigner(SECRET)
        self.calls, self.metadata = [], METADATA
        self.reply = lambda sent: (200, {"status": "success", "data": {"orders": [{
            "orderId": self.journal.intent(self.account, "i1")["order_id"], "status": "SUBMITTED",
            "commandId": "c", "clientOrderId": sent["clientOrderId"]}]}})

    def request(self, url, key, method, body):
        self.assertEqual((url, key), ("https://api.toronto.sx.bet/orders-v3", API_KEY))
        self.calls.append((method, json.loads(body)["orders"]))
        status, document = self.reply(self.calls[-1][1][0])
        return status, document if type(document) is bytes else json.dumps(document).encode(), None

    def sender(self, **changes):
        return TorontoSender(self.journal, OrderCredentials(API_KEY, self.signer), changes.pop("switch", self.switch),
                             lambda: self.metadata, request=changes.pop("request", self.request), clock=lambda: NOW)

    def intent(self, name="i1", **changes):
        return SingleIntent(**({"account": self.account, "intent_id": name, "strategy": "s", "client_order_id": name,
                                "market_hash": "0x" + "ab" * 32, "outcome_one": True, "stake": 2_000_000,
                                "percentage_odds": 40 * 10**18, "tif": "GTC", "post_only": True, "min_resting": 100_000,
                                "user_address": self.signer.address, "wallet": WALLET} | changes))

    def grant(self, **changes):
        return SendGrant(**({"grant_id": "g", "strategy": "s", "max_orders": 2, "max_stake": 5_000_000,
                             "max_total_stake": 6_000_000, "not_after_ms": NOW * 1000 + 60_000} | changes))

    def refused(self, code, *, intent=None, grant=None, sender=None, ttl_s=60):
        with self.assertRaises(SendRefused) as caught:
            (sender or self.sender()).send(intent or self.intent(), grant or self.grant(), ttl_s=ttl_s)
        self.assertEqual((str(caught.exception), self.calls), (code, []))

    def report(self, name="i1"):
        return self.journal.intent(self.account, name)

    def test_one_order_is_signed_recorded_and_sent(self):
        self.assertEqual(self.sender().send(self.intent(), self.grant(), ttl_s=60), "INVIATO")
        (method, [sent]), = self.calls
        self.assertEqual((method, sent["maker"], sent["expiry"], sent["totalBetSize"], sent["percentageOdds"],
                          sent["timeInForce"], sent["postOnly"], sent["clientOrderId"], sent["isMakerBettingOutcomeOne"]),
                         ("POST", self.signer.address, NOW + 60, "2000000", str(40 * 10**18), "GTC", True, "i1", True))
        report = self.report()
        self.assertEqual((report["grant_id"], report["send_answer"], report["create_ack"], report["held"]),
                         ("g", "HTTP_200", "SUBMITTED", 2_000_000))
        from simmer_master.multiprovider.sx_toronto_signing import TorontoOrder
        again = TorontoOrder(sent["marketHash"], 2_000_000, 40 * 10**18, int(sent["salt"]), NOW + 60, sent["maker"], True)
        self.assertEqual((again.order_id, self.signer.sign(again)), (report["order_id"], sent["orderSignature"]))

    def test_an_intent_is_never_sent_twice(self):
        def lost(*_):
            self.calls.append("lost")
            raise OSError("synthetic")
        for name, request, answer in (("i1", lost, "NO_ANSWER"), ("i2", self.request, "HTTP_200")):
            self.reply = lambda sent: (200, b"not json")
            with self.subTest(name=name):
                sender = self.sender(request=request)
                self.assertEqual(sender.send(self.intent(name), self.grant(), ttl_s=60), "ESITO_INCERTO")
                self.assertEqual(self.report(name)["send_answer"], answer)
                self.assertRegex(self.report(name)["order_id"], "^0x[0-9a-f]{64}$")  # still can be looked up
                before = len(self.calls)
                for other in (self.sender(), TorontoSender(SXSingleJournal(self.path), OrderCredentials(API_KEY, self.signer),
                                                           self.switch, lambda: METADATA, request=self.request)):
                    with self.assertRaisesRegex(SendRefused, "INTENT_ALREADY_CLAIMED"):
                        other.send(self.intent(name), self.grant(), ttl_s=60)
                self.assertEqual(len(self.calls), before)

    def test_a_death_during_the_send_leaves_the_permission_consumed(self):
        def killed(*_):
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.sender(request=killed).send(self.intent(), self.grant(), ttl_s=60)
        report = self.report()
        self.assertEqual((report["status"], report["send_answer"], report["held"]), ("ESITO_INCERTO", None, 2_000_000))
        self.refused("INTENT_ALREADY_CLAIMED")

    def test_refusals_of_the_provider_stay_uncertain_and_say_why(self):
        for number, (status, body, expected) in enumerate((
                (400, {"message": "ODDS_NOT_ON_LADDER"}, "HTTP_400_ODDS_NOT_ON_LADDER"),
                (400, {"message": ["free text"]}, "HTTP_400_OTHER"), (401, {"message": "Not a code"}, "HTTP_401_OTHER"),
                (503, b"<html>", "HTTP_503_OTHER"), (429, b"", "HTTP_429_OTHER"))):
            with self.subTest(expected=expected):
                name = f"n{number}"
                self.reply = lambda _: (status, body)
                self.assertEqual(self.sender().send(self.intent(name), self.grant(grant_id=name), ttl_s=60), "ESITO_INCERTO")
                self.assertEqual((self.report(name)["send_answer"], self.report(name)["held"]), (expected, 2_000_000))

    def test_answers_about_something_else_prove_nothing(self):
        for number, rows in enumerate(([], [{"orderId": "0x" + "9" * 64, "status": "SUBMITTED", "commandId": "c"}],
                                       [{"orderId": "0x" + "9" * 64, "status": "SUBMITTED", "commandId": "c",
                                         "clientOrderId": "n2"}], "text", [None])):
            with self.subTest(rows=rows):
                name = f"n{number}"
                self.reply = lambda _: (200, {"status": "success", "data": {"orders": rows}})
                self.assertEqual(self.sender().send(self.intent(name), self.grant(grant_id=name), ttl_s=60), "ESITO_INCERTO")

    def test_kill_switch(self):
        self.switch.set(True)
        self.refused("KILL_SWITCH")
        self.switch.path.unlink()
        self.refused("KILL_SWITCH")

        class Late:  # engaged between the first look and the last moment before the send
            answers = [False, True]

            def halted(self):
                return self.answers.pop(0)
        self.refused("KILL_SWITCH", sender=self.sender(switch=Late()))
        self.switch.set(False)
        self.assertEqual(self.sender().send(self.intent(), self.grant(), ttl_s=60), "INVIATO")  # nothing was consumed

    def test_the_grant_is_cumulative_and_immutable(self):
        self.refused("GRANT_EXHAUSTED", intent=self.intent(stake=5_000_001))
        self.refused("GRANT_NOT_VALID", intent=self.intent(strategy="other"))
        self.refused("GRANT_NOT_VALID", grant=self.grant(not_after_ms=NOW * 1000 - 1))
        self.reply = lambda _: (503, b"")
        self.sender().send(self.intent("a", stake=4_000_000), self.grant(), ttl_s=60)
        self.calls.clear()
        self.refused("GRANT_EXHAUSTED", intent=self.intent("b", stake=2_000_001))  # a failed send still counts
        self.refused("GRANT_IS_IMMUTABLE", intent=self.intent("b"), grant=self.grant(max_orders=3))
        self.sender().send(self.intent("b"), self.grant(), ttl_s=60)
        self.calls.clear()
        self.refused("GRANT_EXHAUSTED", intent=self.intent("c", stake=1_000_000), grant=self.grant())
        self.refused("BUDGET_EXCEEDED", intent=self.intent("c", stake=45_000_000),
                     grant=self.grant(grant_id="h", max_stake=10**9, max_total_stake=10**9))

    def test_the_number_of_orders_counts_on_its_own(self):
        grant = self.grant(max_total_stake=50_000_000)
        self.reply = lambda _: (503, b"")
        for name in ("a", "b"):
            self.sender().send(self.intent(name), grant, ttl_s=60)
        self.calls.clear()
        self.refused("GRANT_EXHAUSTED", intent=self.intent("c"), grant=grant)

    def test_the_first_answer_is_kept(self):
        self.sender().send(self.intent(), self.grant(), ttl_s=60)
        self.journal.record_answer(self.account, "i1", "LATER")
        self.assertEqual(self.report()["send_answer"], "HTTP_200")
        with self.assertRaisesRegex(JournalError, "INVALID_ANSWER"):
            self.journal.record_answer(self.account, "i1", "free text")

    def test_another_network_signer_or_rule_is_refused(self):
        self.metadata = metadata(chainId=4162, domain__chainId=4162)
        self.refused("NOT_TORONTO")
        self.metadata = METADATA | {"bettingDelay": {"sportIdToMs": {"5": 58_000.5}}}
        self.refused("EXPIRY_WITHIN_BETTING_DELAY")
        self.metadata = METADATA | {"bettingDelay": "soon"}
        self.refused("METADATA_INVALID")
        self.metadata = METADATA
        self.refused("SIGNER_MISMATCH", intent=self.intent(user_address="0x" + "7" * 40))
        self.refused("ODDS_NOT_ON_LADDER", intent=self.intent(percentage_odds=401 * 10**17))
        self.refused("STAKE_BELOW_MINIMUM", intent=self.intent(stake=999_999))
        self.refused("PREPARATION_FAILED", ttl_s=0)
        self.refused("PREPARATION_FAILED", sender=TorontoSender(
            self.journal, OrderCredentials(API_KEY, self.signer), self.switch, lambda: 1 / 0, request=self.request))
        with self.assertRaisesRegex(JournalError, "UNKNOWN_INTENT"):
            self.report()  # a refusal leaves no trace

    def test_cancel_works_while_halted_and_proves_nothing_alone(self):
        self.sender().send(self.intent(), self.grant(), ttl_s=60)
        self.switch.set(True)
        order_id = self.report()["order_id"]
        self.reply = lambda _: (200, {"data": {"cancelled": [{"orderId": order_id}]}})
        self.assertEqual(self.sender().cancel(self.account, "i1"), "ACK_CANCELLED")
        self.assertEqual((self.calls[-1], self.report()["held"]), (("DELETE", [{"orderId": order_id}]), 2_000_000))
        for reply in ((500, b""), (200, b"x"), (200, {"data": {"cancelled": "no"}})):
            self.reply = lambda _, reply=reply: reply
            self.assertEqual(self.sender().cancel(self.account, "i1"), "UNKNOWN")

    def test_a_ledger_of_the_first_version_is_kept(self):
        with closing(sqlite3.connect(self.path, isolation_level=None)) as db:
            db.execute("DROP TABLE claim")
            db.execute("PRAGMA user_version=1")
        again = SXSingleJournal(self.path)
        self.assertEqual(again.strategy(self.account, "s")["opening"], 50_000_000)
        again.record_intent(self.intent(), sent_ms=1)
        self.assertEqual((again.intent(self.account, "i1")["grant_id"], again.intent(self.account, "i1")["send_answer"]), (None, None))
        self.refused("INTENT_ALREADY_CLAIMED")
        with self.assertRaisesRegex(JournalError, "UNKNOWN_CLAIM"):
            again.record_answer(self.account, "i1", "HTTP_200")
        self.assertEqual(module._SCHEMA_VERSION, 2)

    def test_credentials_are_private_and_named_for_toronto(self):
        path = self.root / "orders.env"
        self.root.chmod(0o700)

        def write(text, mode=0o600):
            path.write_text(text)
            os.chmod(path, mode)
        good = f"SX_TORONTO_ORDERS_API_KEY={API_KEY}\nSX_TORONTO_SIGNING_KEY=0x{SECRET.hex()}\n"
        write(good)
        loaded = load_order_env(path)
        self.assertEqual(loaded.signer.address, self.signer.address)
        self.assertNotIn(API_KEY, repr(loaded))
        self.assertNotIn(SECRET.hex(), repr(loaded))
        for text, mode in ((good, 0o644), (good.replace("TORONTO_SIGNING", "SIGNING"), 0o600), ("", 0o600),
                           (good.replace(SECRET.hex(), "12"), 0o600), (good + "OTHER=1\n", 0o600)):
            write(text, mode)
            with self.assertRaises(ValueError) as caught:
                load_order_env(path)
            self.assertNotIn(SECRET.hex(), str(caught.exception))


if __name__ == "__main__":
    unittest.main()
