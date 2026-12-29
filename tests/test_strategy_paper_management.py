"""Incidents, suspension, edits, trailing stop, hedge and MCP management. Offline and synthetic."""
from fractions import Fraction as F
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from simmer_master import strategy_paper_mcp as mcp_module
from simmer_master.strategy_paper import EngineError, PaperStrategyEngine
from simmer_master.strategy_paper_mcp import ACTIONS, main, management_server, permissions
from simmer_master.strategy_paper_service import _REQUESTS, ServiceError
from test_strategy_paper import CHEAP, TOKEN, EngineTests, book, branch, cond, recipe

ALWAYS = recipe(branch(cond("GT", 0), quantity=1))


class ManagedTests(EngineTests):
    """Same fixture as the engine tests, which are not repeated here."""

    def kinds(self, engine=None):
        return [row["kind"] for row in (engine or self.engine).events()]

    def held(self, name="s", quantity="2", **kw):
        self.add(name, **kw)
        self.step(1), self.step(2)
        self.assertEqual(self.of(name)["quantity"], quantity)


for _name in [name for name in dir(EngineTests) if name.startswith("test_")]:
    setattr(ManagedTests, _name, None)


class IncidentTests(ManagedTests):
    def trouble(self, second, kind="TEMPORARY", code="X"):
        return self.engine.incident([TOKEN], kind, code=code, now_ms=second * 1000)

    def test_no_entry_until_three_good_books_and_a_decision_from_before_is_dropped(self):
        self.add("s", ALWAYS)
        self.assertEqual(self.step(1), {"s": ["DECIDED"]})
        self.trouble(2)
        got = [self.step(n)["s"] for n in range(3, 8)]
        self.assertEqual(got, [["ENTRY_BLOCKED"], ["ENTRY_BLOCKED"], ["DECIDED"], ["BUY_FILLED", "DECIDED"], ["BUY_FILLED", "DECIDED"]])
        self.assertEqual([kind for kind in self.kinds() if "INCIDENT" in kind],
                         ["INCIDENT_OPENED", "INCIDENT_RECONCILED", "INCIDENT_CLOSED"])
        self.assertEqual([row["duration_ms"] for row in self.engine.events() if row["kind"] == "INCIDENT_CLOSED"], [3000])

    def test_a_once_entry_is_not_spent_while_blocked(self):
        self.trouble(1)
        self.add("s")
        self.assertEqual([self.step(n)["s"] for n in range(2, 6)],
                         [["ENTRY_BLOCKED"], ["ENTRY_BLOCKED"], ["DECIDED"], ["BUY_FILLED"]])

    def test_protections_and_exits_work_on_the_first_good_book_and_only_once(self):
        self.held(stop_loss="0.5")
        self.trouble(3)
        self.assertEqual(self.engine.incidents()[0]["closed_ms"], None)
        self.assertEqual(self.engine.events()[-1]["unprotected"], ["s"])
        self.assertEqual(self.step(4, bid="0.1"), {"s": ["STOP_LOSS"]})
        self.assertEqual(self.step(5, bid="0.1"), {"s": ["NO_ACTION"]})
        self.assertEqual(self.kinds().count("STOP_LOSS"), 1)

    def test_a_decided_exit_survives_the_incident(self):
        sell = branch(cond("GTE", 400000, "bid_micros"), "sell", 2, "out")
        self.add("s", recipe(branch(CHEAP), sell))
        self.step(1), self.step(2)
        self.assertEqual(self.of("s")["quantity"], "2")
        self.assertTrue(self.of("s")["waiting"])
        self.trouble(3)
        self.assertEqual(self.step(4)["s"][0], "SELL_FILLED")

    def test_a_denial_is_dated_per_outcome(self):
        for token, kind in ((TOKEN, "TEMPORARY"), ("b", "RATE_LIMITED")):
            self.engine.incident([token], kind, code="X", now_ms=1000)
        self.assertEqual(self.engine.denied([TOKEN, "b"]), [])
        dated = []
        for token in (TOKEN, "b", TOKEN):  # the same denial again is a new denial
            self.engine.incident([token], "REFUSED", code="X", now_ms=2000)
            dated.append(self.engine.events()[-1]["seq"])
        self.assertEqual(self.engine.denied([TOKEN, "b"]), [(dated[2], "REFUSED", "X"), (dated[1], "REFUSED", "X")])

    def test_one_incident_stays_open_changes_class_and_starts_counting_again(self):
        self.add("s", ALWAYS)
        self.assertEqual(self.trouble(1), [TOKEN])
        self.assertEqual(self.trouble(1), [])
        self.step(2), self.step(3)
        self.trouble(4, "REFUSED", "Y")
        self.assertEqual([(row["class"], row["good_books"]) for row in self.engine.incidents()], [("REFUSED", 0)])
        self.assertEqual([kind for kind in self.kinds() if "INCIDENT" in kind],
                         ["INCIDENT_OPENED", "INCIDENT_RECONCILED", "INCIDENT_CHANGED"])
        with self.assertRaises(EngineError):
            self.trouble(5, "FINE")

    def test_the_same_book_twice_is_not_two_good_books(self):
        self.add("s", ALWAYS)
        self.trouble(1)
        for _ in range(5):
            self.step(2)
        self.assertEqual(self.engine.incidents()[0]["good_books"], 1)
        for name in "abc":  # R1 N3: a strategy that has seen nothing does not make it a new book
            self.add(name, ALWAYS)
            self.assertEqual(self.step(2)[name], ["ENTRY_BLOCKED"])
        self.assertEqual(self.engine.incidents()[0]["good_books"], 1)

    def test_an_incident_survives_a_restart_and_other_outcomes_go_on(self):
        self.add("s", ALWAYS)
        self.trouble(1)
        self.engine = self.reopen()
        self.engine.arm()
        self.assertEqual(self.step(2), {"s": ["ENTRY_BLOCKED"]})
        self.engine.create("o", token="other", recipe=recipe(branch(cond("GT", 0)), market="other"), budget="5",
                           max_quantity="5", max_positions=1, now_ms=1)
        self.engine.change("o", "start", now_ms=1)
        self.assertEqual(self.step(2, token="other"), {"o": ["DECIDED"]})
        self.assertEqual({row["strategy"]: row["incident"] for row in self.engine.report()["strategies"]}, {"s": True, "o": False})

    def test_accounts_that_do_not_add_up_stop_the_recovery(self):
        self.held(stop_loss="0.5")
        self.trouble(3)
        with self.ledger._connect() as con:
            con.execute("UPDATE ps_strategies SET fees='1'")  # only the rebuild from the receipts sees this
        with self.assertRaisesRegex(EngineError, "^ENGINE_RECONCILIATION$"):
            self.step(4, bid="0.1")

    def test_a_result_closes_the_incident(self):
        self.held()
        self.trouble(3)
        self.engine.settle(TOKEN, outcome="RESOLVED", payout="1", evidence_id="result-0001-abcdef", now_ms=9000)
        self.assertEqual(self.engine.incidents()[0]["closed_ms"], 9000)


class ProtectionTests(ManagedTests):
    def test_trailing_stop_follows_the_best_value_only_upwards(self):
        self.held(trailing_stop="0.25")
        prices = ["0.4", "0.8", "0.7", "0.61", "0.6"]
        got = [self.step(n, bid=price, ask="0.9")["s"] for n, price in enumerate(prices, 3)]
        self.assertEqual(got, [["NO_ACTION"]] * 4 + [["TRAILING_STOP"]])
        self.assertEqual((F(self.of("s")["realized_net"]), self.of("s")["quantity"]), (F("0.2"), "0"))
        self.assertIsNone(self.of("s")["last"]["peak_per_share"])

    def test_the_peak_is_per_share_survives_a_restart_and_ends_with_the_position(self):
        self.add("s", recipe(branch(cond("LTE", 500000), quantity=1)), trailing_stop="0.5")
        self.step(1), self.step(2)
        self.step(3, bid="0.8", ask="0.9")
        self.engine = self.reopen()
        self.engine.arm()
        self.assertEqual(F(self.of("s")["last"]["peak_per_share"]), F("0.8"))
        self.step(4, bid="0.45"), self.step(5, bid="0.45")  # buys one more: value doubles, the peak does not
        self.assertEqual((self.of("s")["quantity"], F(self.of("s")["last"]["peak_per_share"])), ("3", F("0.8")))
        self.assertIn("TRAILING_STOP", self.step(6, bid="0.4", ask="0.6")["s"])
        self.step(7), self.step(8)
        self.assertEqual(F(self.of("s")["last"]["peak_per_share"]), F("0.4"))

    def test_a_cashout_to_zero_also_ends_the_peak(self):
        self.held(trailing_stop="0.5")
        self.step(3, bid="0.8", ask="0.9")
        self.engine.cashout("s", quantity="2", snapshot=book(4, bid="0.8", ask="0.9"), now_ms=4000, request="out")
        self.step(5, bid="0.2", ask="0.9")
        self.assertIsNone(self.of("s")["last"]["peak_per_share"])

    def test_suspended_keeps_protecting_and_never_enters(self):
        self.held(rules=ALWAYS, quantity="1", stop_loss="0.5")
        self.engine.change("s", "suspend", now_ms=1)
        self.assertEqual(self.step(3), {"s": ["SUSPENDED"]})
        self.assertIn(TOKEN, self.engine.watched())
        self.assertTrue(self.engine.wants(TOKEN, 99000))
        self.assertEqual(self.step(4, bid="0.1"), {"s": ["STOP_LOSS"]})
        self.engine.change("s", "start", now_ms=1)
        self.assertEqual(self.step(5), {"s": ["DECIDED"]})
        self.engine.change("s", "suspend", now_ms=1)
        self.engine.change("s", "stop", now_ms=1)
        with self.assertRaises(EngineError):
            self.engine.change("s", "suspend", now_ms=1)

    def test_a_position_opened_on_the_book_that_closed_the_last_one_has_its_own_peak(self):
        """R1 B1."""
        self.add("s", ALWAYS, trailing_stop="0.25", positions=1)
        self.step(1), self.step(2), self.step(3, bid="0.8", ask="0.9")
        self.engine.ask_cashout("s", request="out", now_ms=3500, expires_after_s=60)
        again = book(4, bid="0.5", ask="0.51")
        self.engine.serve_cashouts(again, now_ms=4000)
        self.assertEqual(self.engine.step(again, now_ms=4000)["results"][0]["outcome"], ["BUY_FILLED", "DECIDED"])

    def test_a_budget_below_the_open_cost_frees_nothing(self):
        """R1 N1."""
        self.held(budget="10")
        self.engine.change("s", "stop", now_ms=1)
        self.engine.edit("s", recipe=ALWAYS, budget="0.1", max_quantity="30", max_positions=3, now_ms=3000)
        with self.assertRaisesRegex(EngineError, "UNFUNDED"):
            self.add("big", budget="99.5")  # 99 of cash
        self.add("fits", budget="99")

    def test_only_a_stopped_strategy_is_edited_and_its_accounts_stay(self):
        self.held(budget="10")
        new = dict(recipe=ALWAYS, budget="20", max_quantity="30", max_positions=3, stop_loss="0.5", now_ms=3000)
        with self.assertRaisesRegex(EngineError, "TRANSITION"):
            self.engine.edit("s", **new)
        self.engine.change("s", "stop", now_ms=1)
        self.engine.edit("s", **new)
        after = self.of("s")
        self.assertEqual((after["quantity"], after["basis"], after["budget"], after["settings"]["stop_loss"]), ("2", "1", "20", "0.5"))
        self.assertEqual(self.engine.events()[-1]["before"]["budget"], "10")
        self.engine.change("s", "start", now_ms=1)
        self.assertEqual(self.step(2), {"s": ["NOT_NEW"]})  # a book already used is not used again
        self.assertEqual(self.step(3), {"s": ["DECIDED"]})
        self.engine.change("s", "stop", now_ms=1)
        with self.assertRaisesRegex(EngineError, "UNFUNDED"):
            self.engine.edit("s", **new | {"budget": "101"})
        self.assertEqual(self.of("s")["budget"], "20")
        with self.assertRaisesRegex(EngineError, "ENGINE_MARKET"):
            self.engine.edit("s", **new | {"recipe": recipe(branch(CHEAP), market="other")})


class HedgeTests(ManagedTests):
    def setUp(self):
        super().setUp()
        for market, token in (("yes", "y"), ("no", "n"), ("far", "f")):
            self.engine.register_market(market, token=token, provider="kalshi", reference={"ticker": "F" if token == "f" else "T"}, now_ms=1)
        self.engine.create("p", token="y", recipe=recipe(branch(CHEAP, quantity=4), market="yes"), budget="10",
                           max_quantity="4", max_positions=1, now_ms=1)
        self.hedge = dict(parent="p", token="n", loss="0.25", ratio="0.5", budget="5", now_ms=1)

    def go(self, second, yes="0.4", **kw):
        """Both outcomes of one market: the opposite price moves the other way."""
        no = f"{0.9 - float(yes):.2f}"
        first = self.step(second, token="y", bid=yes, ask=f"{float(yes) + 0.1:.2f}", **kw)
        return first | self.step(second, token="n", bid=no, ask=f"{float(no) + 0.1:.2f}", **kw)

    def start(self, **kw):
        self.engine.create_hedge("h", **self.hedge | kw)
        for name in ("p", "h"):
            self.engine.change(name, "start", now_ms=1)
        self.go(1), self.go(2)
        self.assertEqual(self.of("p")["quantity"], "4")

    def test_it_buys_the_opposite_once_after_the_loss_and_leaves_with_its_parent(self):
        self.start()
        self.assertEqual(self.of("h")["quantity"], "0")  # -20% so far
        self.step(4, token="y", bid="0.37", ask="0.47")
        self.assertEqual(self.step(3, token="n", bid="0.53", ask="0.63")["h"], ["NO_ACTION"])  # that book came before the loss
        self.assertEqual(self.step(4, token="n", bid="0.53", ask="0.63")["h"], ["HEDGE_FILLED"])
        self.assertEqual(self.go(5, "0.45")["h"], ["NO_ACTION"])
        self.assertEqual((self.of("h")["quantity"], self.of("p")["quantity"]), ("2", "4"))
        self.engine.cashout("p", quantity="4", snapshot=book(6, token="y"), now_ms=6000, request="out")
        self.assertEqual(self.go(7)["h"], ["HEDGE_CLOSED_FILLED"])
        self.assertEqual(self.go(8)["h"], ["NO_ACTION"])
        self.engine.report(), self.ledger.audit()

    def test_a_suspended_hedge_still_leaves_with_its_parent(self):
        """#257 R3-2."""
        self.start()
        self.step(4, token="y", bid="0.37", ask="0.47")
        self.assertEqual(self.step(4, token="n", bid="0.53", ask="0.63")["h"], ["HEDGE_FILLED"])
        self.engine.change("h", "suspend", now_ms=5000)
        self.engine.cashout("p", quantity="4", snapshot=book(6, token="y"), now_ms=6000, request="out")
        self.assertEqual(self.go(7)["h"], ["HEDGE_CLOSED_FILLED"])

    def test_no_loss_no_hedge(self):
        self.start(loss="0.9")
        self.assertEqual(self.go(3)["h"], ["NO_ACTION"])

    def test_its_budget_an_incident_and_a_suspension_hold_it_back(self):
        self.start(budget="0.5")
        self.assertEqual(self.go(3, "0.3")["h"], ["BUDGET"])
        self.assertEqual(self.of("h")["quantity"], "0")
        self.engine.change("h", "suspend", now_ms=1)
        self.assertEqual(self.go(4)["h"], ["ENTRY_BLOCKED"])
        self.engine.change("h", "start", now_ms=1)
        self.engine.incident(["n"], "REVOKED", code="X", now_ms=4500)
        self.assertEqual(self.go(5)["h"], ["ENTRY_BLOCKED"])

    def test_a_result_ends_both_and_a_new_position_starts_unhedged(self):
        self.start()
        self.go(3, "0.3")
        self.assertEqual(self.of("h")["quantity"], "2")
        for token, payout in (("y", "0"), ("n", "1")):
            self.engine.settle(token, outcome="RESOLVED", payout=payout, evidence_id="result-0001-abcdef", now_ms=9000)
        self.assertEqual((F(self.of("p")["realized_net"]), F(self.of("h")["realized_net"])), (-2, F("0.6")))
        with self.ledger._connect() as con:
            self.assertEqual(con.execute("SELECT active FROM ps_hedges").fetchone(), (0,))

    def test_a_new_position_never_inherits_the_hedge_or_the_loss_of_the_old_one(self):
        """R1 B1 and B2."""
        self.start()
        self.go(3, "0.3")
        self.assertEqual(self.of("h")["quantity"], "2")
        self.engine.change("p", "stop", now_ms=3000)  # a rule that buys again
        self.engine.edit("p", recipe=recipe(branch(cond("LTE", 500000), quantity=4), market="yes"), budget="10",
                         max_quantity="4", max_positions=1, now_ms=3000)
        self.engine.change("p", "start", now_ms=3000)
        self.step(4, token="y", bid="0.4", ask="0.5")
        self.engine.cashout("p", quantity="4", snapshot=book(5, token="y"), now_ms=5000, request="out")
        self.assertIn("BUY_FILLED", self.step(5, token="y")["p"])  # the same book opens the next one
        self.assertEqual(self.step(6, token="n", bids=(), ask="0.5")["h"], ["HEDGE_CLOSED_UNFILLED"])
        receipts = self.ledger.state()["receipt_count"]
        self.step(7, token="n", bids=(), ask="0.5")
        self.assertEqual(self.ledger.state()["receipt_count"], receipts)  # R1 N5
        self.assertEqual(self.step(8, token="n")["h"], ["HEDGE_CLOSED_FILLED"])
        self.assertEqual(self.go(9)["h"], ["NO_ACTION"])
        self.assertEqual((self.of("p")["quantity"], self.of("h")["quantity"]), ("4", "0"))
        self.assertEqual(self.go(10, "0.3")["h"], ["HEDGE_FILLED"])  # and its own loss is covered
        self.engine.report(), self.ledger.audit()

    def test_only_the_other_outcome_of_the_same_market_and_one_hedge(self):
        for wrong in ({"token": "f"}, {"token": "y"}, {"token": "tok"}, {"loss": "0"}, {"ratio": "1.1"}, {"budget": "0"}, {"budget": "91"},
                      {"parent": "none"}):
            with self.subTest(wrong), self.assertRaises(EngineError):
                self.engine.create_hedge("h", **self.hedge | wrong)
        self.engine.create_hedge("h", **self.hedge)
        for name, parent, token in (("h2", "p", "n"), ("h3", "h", "y")):
            with self.assertRaises(EngineError):
                self.engine.create_hedge(name, **self.hedge | {"parent": parent, "token": token})
        with self.assertRaises(EngineError):
            self.engine.change("p", "remove", now_ms=1)
        with self.assertRaises(EngineError):
            self.engine.edit("h", recipe=recipe(branch(CHEAP), market="no"), budget="1", max_quantity="1", max_positions=1, now_ms=1)
        self.engine.change("h", "remove", now_ms=1)
        self.engine.create_hedge("h2", **self.hedge)


class DigestTests(ManagedTests):
    def digest(self, client="me", second=50):
        return self.engine.digest(client, now_ms=second * 1000)

    def test_it_sums_only_what_happened_since_the_last_confirmed_one(self):
        self.held(stop_loss="0.5")
        self.add("idle")
        first = self.digest()
        self.assertEqual(first["events"]["CREATED"], 2)  # both strategies together
        self.assertEqual((first["first"], first["after"], first["from_ms"], first["realized_net_change"]), (True, 0, None, "0"))
        self.assertEqual([(row["strategy"], row["quantity_before"], row["quantity"]) for row in first["strategies"]],
                         [("idle", "0", "0"), ("s", "0", "2")])
        self.assertEqual(self.digest(), first)  # not confirmed: the same again
        self.assertEqual(self.engine.digest_seen("me", first["through"], first["history"]), {"after": first["through"]})
        quiet = self.digest()
        self.assertEqual((quiet["first"], quiet["events"], quiet["strategies"]), (False, {}, []))
        self.assertIsNotNone(quiet["from_ms"])
        before = self.of("s")
        self.step(3, bid="0.1")
        after, second = self.of("s"), self.digest()
        self.assertEqual(second["events"], {"STOP_LOSS": 1})
        self.assertEqual(second["strategies"], [{
            "strategy": "s", "token": TOKEN, "state": "RUNNING", "events": {"STOP_LOSS": 1}, "quantity": "0", "quantity_before": "2",
            "realized_net_change": str(F(after["realized_net"]) - F(before["realized_net"])),
            "fees_change": str(F(after["fees"]) - F(before["fees"]))}])
        self.assertLess(F(second["realized_net_change"]), 0)
        self.assertEqual(second["realized_net_change"], second["strategies"][0]["realized_net_change"])
        self.engine.digest_seen("me", second["through"], second["history"])
        self.assertEqual((self.digest()["realized_net_change"], self.digest()["strategies"]), ("0", []))  # an old loss is not news
        self.assertEqual(self.digest("other")["after"], 0)  # each client has its own

    def test_it_says_first_of_all_what_is_wrong_now(self):
        self.held()
        first = self.digest()
        self.engine.digest_seen("me", first["through"], first["history"])
        self.engine.incident([TOKEN], "REVOKED", code="REST_DENIED", now_ms=5000)
        self.engine.halt(now_ms=8000)
        got = self.digest()
        self.assertTrue(got["halted"])
        self.assertEqual(got["open_incidents"], [{"token": TOKEN, "class": "REVOKED", "code": "REST_DENIED", "opened_ms": 5000}])
        self.assertEqual([row["strategy"] for row in got["unprotected"]], ["s"])
        self.engine.digest_seen("me", got["through"], got["history"])
        again = self.digest()  # still wrong: said again, although nothing new happened
        self.assertEqual((again["events"], again["halted"], len(again["open_incidents"]), len(again["unprotected"])), ({}, True, 1, 1))

    def test_an_unclean_stop_is_counted_once_however_the_program_came_back(self):
        """#268 R1-1: also after a recovery, and not once for every refused start."""
        self.engine.register_market("m", token="b", provider="KALSHI", reference={"ticker": "T"}, now_ms=1)
        clock = iter(range(1000, 99000, 1000))

        def stops(*steps):
            for step in steps:
                if step == "recover":
                    self.assertTrue(self.engine.recover(confirm=True, now_ms=next(clock))["confirmed"])
                else:
                    self.engine.note("SERVICE_" + step, now_ms=next(clock))
            got = self.digest()
            self.engine.digest_seen("me", got["through"], got["history"])
            return got["unclean_stops"]
        self.assertEqual(stops("STARTED", "STOPPED", "STARTED"), 0)
        self.assertEqual(stops("recover", "STARTED"), 1)  # at once, by hand or automatic
        self.assertEqual(stops("STARTED", "STARTED", "STARTED"), 1)  # refused three times
        self.assertEqual(stops("recover", "STARTED"), 0)  # already told
        self.assertEqual(stops("STOPPED", "STARTED", "STOPPED"), 0)
        self.assertEqual(stops("STARTED", "recover", "STARTED", "recover"), 2)

    def test_shares_whose_protections_are_off_are_named_with_the_reason(self):
        """#268 R1-2: a stopped strategy and a hedge that does not run, without any incident."""
        for market, token in (("y", "tok"), ("n", "na")):
            self.engine.register_market(market, token=token, provider="KALSHI", reference={"ticker": "T"}, now_ms=1)
        self.held(rules=recipe(branch(CHEAP), market="y"), stop_loss="0.5")
        self.assertEqual(self.digest()["unprotected"], [])
        self.engine.create_hedge("h", parent="s", token="na", loss="0.2", ratio="1", budget="5", now_ms=3000)
        row = {"strategy": "s", "token": TOKEN, "quantity": "2"}
        self.assertEqual(self.digest()["unprotected"], [{"why": "HEDGE_NOT_RUNNING", **row}])
        self.engine.change("h", "start", now_ms=3000)
        self.engine.incident(["na"], "TEMPORARY", code="REST_FAILED", now_ms=3000)  # only the outcome of the hedge
        self.assertEqual(self.digest()["unprotected"], [{"why": "HEDGE_INCIDENT", **row}])
        with self.engine._ledger._connect() as con:
            con.execute("UPDATE ps_incidents SET closed=3000")
        self.engine.change("s", "suspend", now_ms=3000)  # its protections still work
        self.assertEqual(self.digest()["unprotected"], [])
        self.engine.change("s", "stop", now_ms=3000)
        got = self.digest()
        self.assertEqual((got["unprotected"], got["open_incidents"]), ([{"why": "STOPPED", **row}], []))
        self.engine.digest_seen("me", got["through"], got["history"])
        self.assertEqual(self.digest()["unprotected"], got["unprotected"])  # said again until it is solved

    def test_a_confirmation_never_goes_back_or_beyond_what_exists(self):
        self.held()
        top, history = (self.digest()[name] for name in ("through", "history"))
        self.engine.digest_seen("me", top, history)
        self.assertEqual(self.engine.digest_seen("me", 1, history), {"after": top})
        for other in ("0" * 32, None, 7):
            with self.subTest(other=other), self.assertRaisesRegex(EngineError, "^ENGINE_HISTORY$"):
                self.engine.digest_seen("me", top, other)
        for wrong in (top + 1, -1, True, "1", None):
            with self.subTest(wrong=wrong), self.assertRaisesRegex(EngineError, "ENGINE_PAGE"):
                self.engine.digest_seen("me", wrong, history)
        self.assertEqual(type(self.engine)(self.engine._ledger).digest("me", now_ms=1)["after"], top)  # also after a restart

    def test_an_event_during_the_reading_is_in_the_next_one(self):
        self.held()
        read = self.digest()
        self.engine.halt(now_ms=9000)
        self.engine.digest_seen("me", read["through"], read["history"])
        got = self.digest()
        self.assertEqual((got["events"], got["strategies"]), ({"HALTED": 1}, []))  # the fill at the mark is not told twice


class McpTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        os.mkdir(self.root / "ledger", 0o700)
        self.config, self.grants, self.now = self.root / "c.json", self.root / "g.json", 100
        account = {"provider": "KALSHI", "opening_cash": "100", "fee_rate": "0", "freshness_ms": 5000}
        self.config.write_text(json.dumps({"version": 1, "mode": "PAPER", "root": str(self.root / "ledger"), "poll_ms": 1000,
                                           "accounts": [{"account": "k"} | account, {"account": "z"} | account]}))
        self.grant("read", "strategies", "run", "halt")

    def grant(self, *names, account="k", client="me", expires=200):
        self.grants.write_text(json.dumps({"version": 1, "grants": [
            {"client": client, "account": account, "permissions": list(names), "expires_s": expires}]}))
        self.grants.chmod(0o600)

    def files(self):
        return {str(path): path.read_bytes() for path in (self.root / "ledger").rglob("*") if path.is_file()}

    async def ask(self, action, account="k", **args):
        from mcp import Client
        async with Client(management_server(self.config, self.grants, "me", clock=lambda: self.now), mode="legacy") as client:
            out = await client.session.call_tool("sm_paper_" + action, {"account": account, **args})
            return out.content[0].text if out.is_error else out.structured_content["result"]

    async def tools(self):
        from mcp import Client
        async with Client(management_server(self.config, self.grants, "me", clock=lambda: self.now), mode="legacy") as client:
            return {row.name.removeprefix("sm_paper_") for row in (await client.session.list_tools()).tools}

    async def test_a_strategy_from_creation_to_removal(self):
        for token, market in (("kalshi.yes.T", "yes"), ("kalshi.no.T", "no")):
            await self.ask("add_market", market=market, token=token, reference={"ticker": "T"})
        settings = dict(strategy="s", recipe=recipe(branch(CHEAP), market="yes"), budget="10", max_quantity="5", max_positions=2)
        await self.ask("create", token="kalshi.yes.T", trailing_stop="0.1", **settings)
        await self.ask("create_hedge", strategy="h", parent="s", token="kalshi.no.T", loss="0.2", ratio="1", budget="5")
        await self.ask("edit", **settings | {"budget": "20"})
        for verb, state in (("start", "RUNNING"), ("suspend", "SUSPENDED"), ("stop", "STOPPED")):
            await self.ask(verb, strategy="s")
            row = next(row for row in (await self.ask("report"))["strategies"] if row["strategy"] == "s")
            self.assertEqual((row["state"], row["budget"]), (state, "20"))
        self.assertEqual(await self.ask("cashout", strategy="s", request="r", expires_after_s=5), "ENGINE_QUANTITY")
        for name in ("h", "s"):
            await self.ask("remove", strategy=name)
        self.assertEqual((await self.ask("incidents"), len(await self.ask("markets"))), ([], 2))
        self.assertEqual(await self.ask("status"), {"alive": False, "code": "NEVER_STARTED", "feeds": [], "selections": [], "without_feed": [],
                                                    "unprotected": []})
        asked = [(row["client"], row["action"]) for row in await self.ask("events") if row["kind"] == "CLIENT_REQUEST"]
        self.assertEqual(asked[0], ("me", "add_market"))
        self.assertEqual(len(asked), 11)

    async def test_a_client_that_comes_back_gets_one_summary(self):
        from mcp import Client
        self.grant("read")
        got = await self.ask("digest")
        self.assertEqual((got["first"], got["program"]["alive"], got["program"]["code"]), (True, False, "NEVER_STARTED"))
        self.assertEqual(await self.ask("digest_seen", through=got["through"], history=got["history"]), {"after": got["through"]})
        self.assertFalse((await self.ask("digest"))["first"])
        self.grants.write_text(self.grants.read_text().replace('"me"', '"you"'))
        async with Client(management_server(self.config, self.grants, "you", clock=lambda: self.now), mode="legacy") as client:
            other = await client.session.call_tool("sm_paper_digest", {"account": "k"})
        self.assertTrue(other.structured_content["result"]["first"])
        self.grant("read")
        self.assertEqual(await self.ask("digest", client="other"), "PAPER_DENIED")  # the name is the launcher's
        self.assertEqual(await self.ask("events"), [])  # asking is not an event
        async with Client(management_server(self.config, self.grants, "me", clock=lambda: self.now), mode="legacy") as client:
            self.assertIn("sm_paper_digest_seen", client.session.initialize_result.instructions
                          if hasattr(client.session, "initialize_result") else client.instructions)
            self.assertIn("'history'", client.session.initialize_result.instructions
                          if hasattr(client.session, "initialize_result") else client.instructions)
            hints = {row.name: row.annotations for row in (await client.session.list_tools()).tools}
        self.assertEqual([hints["sm_paper_" + name].read_only_hint for name in ("digest", "digest_seen")], [True, False])

    async def test_permissions_are_exact_and_revocable_at_once(self):
        self.assertEqual(await self.ask("halt"), None)
        self.assertEqual(await self.ask("release"), "PAPER_DENIED")
        self.assertEqual(await self.tools(), {name for name, row in ACTIONS.items() if row[0] != "release"})
        self.assertEqual(await self.ask("report", account="z"), "PAPER_DENIED")
        for change in (dict(client="other"), dict(account="z"), dict(expires=100)):
            self.grant("read", "strategies", "run", "halt", **change)
            self.assertEqual(await self.ask("report"), "PAPER_DENIED")
        self.grant("release")
        self.assertEqual(await self.ask("release"), None)
        self.assertEqual(await self.ask("report"), "PAPER_DENIED")
        self.grants.unlink()
        self.assertEqual((await self.ask("release"), await self.tools()), ("INVALID_REQUEST", set()))

    async def test_a_denied_request_changes_nothing(self):
        await self.ask("halt")
        before = self.files()
        self.grant("read")
        for action, extra in (("release", {}), ("start", {"strategy": "s"}), ("report", {"extra": 1}), ("submit_order", {})):
            self.assertEqual(await self.ask(action, **extra), "PAPER_DENIED")
        self.assertEqual(self.files(), before)

    async def test_the_guide_tells_every_permission(self):
        """#291 R1: who grants reads this table."""
        guide = (Path(__file__).parents[1] / "docs/Q4_PAPER_MANAGEMENT.md").read_text()
        for permission in {row[0] for row in ACTIONS.values()}:
            with self.subTest(permission):
                line = next(line for line in guide.splitlines() if line.startswith(f"| `{permission}` | "))
                self.assertEqual(set(line.split("|")[2].replace("`", "").replace(" ", "").split(",")),
                                 {name for name, row in ACTIONS.items() if row[0] == permission})
        self.grant("strategies")
        self.assertEqual(await self.ask("limit_account"), "PAPER_DENIED")

    async def test_only_run_may_let_a_group_choose_markets(self):
        """#258 R1-10: the search can start markets."""
        for held in ("read", "strategies", "halt", "release"):
            self.grant(held)
            self.assertNotIn("select_markets", await self.tools())
            self.assertEqual(await self.ask("select_markets", group="g", selection=None), "PAPER_DENIED")
        self.grant("run")
        self.assertIn("select_markets", await self.tools())
        self.assertEqual(await self.ask("select_markets", group="g", selection=None), "ENGINE_GROUP_UNKNOWN")

    async def test_errors_never_repeat_what_was_sent(self):
        for action, args, code in (("start", {"strategy": "se cret"}, "INVALID_REQUEST"), ("start", {}, "INVALID_REQUEST"),
                                   ("start", {"strategy": "x"}, "ENGINE_STRATEGY_UNKNOWN"), ("events", {"limit": 101}, "ENGINE_PAGE")):
            self.assertEqual(await self.ask(action, **args), code)
        error = sqlite3.OperationalError("path")
        for number, code in ((sqlite3.SQLITE_BUSY, "LEDGER_BUSY"), (sqlite3.SQLITE_FULL, "LEDGER_UNAVAILABLE")):
            error.sqlite_errorcode = number
            with patch.object(mcp_module, "open_accounts", side_effect=error):
                self.assertEqual(await self.ask("report"), code)

    async def test_another_accounts_feeds_are_not_shown(self):
        value = {"feeds": [{"account": "k", "market": "A"}, {"account": "z", "market": "B"}], "without_feed": {"z": ["t"]},
                 "unprotected": {"z": [{"strategy": "s"}]},
                 "selections": [{"account": "k", "group": "a"}, {"account": "z", "group": "b"}]}
        with patch.object(mcp_module, "read_status", return_value=value):
            self.assertEqual(await self.ask("status"), {"feeds": [{"account": "k", "market": "A"}], "without_feed": [], "unprotected": [],
                                                        "selections": [{"account": "k", "group": "a"}]})
        total = {"limit": "5", "left": "2"}
        with patch.object(mcp_module, "read_status", return_value=value | {"total_open_cost": total}):  # of all of them: only for who can read all
            self.assertIsNone((await self.ask("status"))["total_open_cost"])
            grants = {row["account"]: {"read"} for row in json.loads(self.config.read_text())["accounts"]}
            with patch.object(mcp_module, "permissions", return_value=grants):
                self.assertEqual((await self.ask("status"))["total_open_cost"], total)

    def test_the_grants_file_must_be_private_and_valid(self):
        self.grants.chmod(0o640)
        with self.assertRaisesRegex(ServiceError, "PRIVATE"):
            permissions(self.grants, "me", now_s=1)
        self.grants.chmod(0o600)
        link = self.root / "link"
        link.symlink_to(self.grants)
        with self.assertRaises(OSError):
            permissions(link, "me", now_s=1)
        with patch.object(mcp_module.os, "geteuid", return_value=os.geteuid() + 1), self.assertRaisesRegex(ServiceError, "PRIVATE"):
            permissions(self.grants, "me", now_s=1)
        self.grant("everything")
        with self.assertRaisesRegex(ServiceError, "INVALID"):
            permissions(self.grants, "me", now_s=1)
        with self.assertRaises(SystemExit), patch("sys.stderr"):
            main(["--config", str(self.config), "--grants", str(self.grants), "--client", "me"])

    def test_every_operator_action_has_one_tool_with_the_same_fields(self):
        self.assertEqual(set(ACTIONS) - {"status", "halt_all", "accounts", "fields", "overview"}, set(_REQUESTS))
        for action, (needed, optional) in _REQUESTS.items():
            _, _, fields, may = ACTIONS[action]
            self.assertEqual((set(fields) - set(may), set(may)), (needed, optional), action)

    def test_the_module_has_no_way_out(self):
        source = Path(mcp_module.__file__).read_text()
        for word in ("httpx", "socket", "urllib", "requests", "Authorization", ".arm("):
            self.assertNotIn(word, source)


del EngineTests, ManagedTests, PaperStrategyEngine
