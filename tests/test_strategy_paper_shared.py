"""One budget for different strategies, no purchase against another strategy, one kill switch for all accounts. Offline and synthetic."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import threading
from unittest.mock import patch
import unittest

from simmer_master import strategy_paper_service as service
from simmer_master.execution import paper
from simmer_master.execution.paper import PaperLedger
from simmer_master.strategy_paper import EngineError
from simmer_master.strategy_paper_service import halt_all, load_config, main, open_accounts, operate
from test_strategy_paper import EngineTests, book, branch, cond, recipe
from test_strategy_paper_management import McpTests

ONCE = recipe(branch({"op": "ONCE", "condition": cond("GT", 0)}, quantity=10))
ALWAYS = recipe(branch(cond("GT", 0), quantity=10))


class SharedTests(EngineTests):
    """Same fixture as the engine tests, which are not repeated here. Ten shares at 0.5 cost 5."""

    def both(self, rules=ONCE, budget="50"):
        for name in "st":
            self.add(name, rules, budget=budget, cap="1000")

    def share(self, budget="9.99", **kw):
        self.engine.share_budget("p", budget=budget, now_ms=1, **{"strategies": ["s", "t"]} | kw)

    def shared(self):
        return self.engine.report()["shared_budgets"]

    def outcomes(self, second):
        return sorted(row[0] for row in self.step(second).values())

    def test_two_strategies_spend_one_budget(self):
        self.both()
        self.share()
        self.step(1)
        self.assertEqual(self.outcomes(2), ["BUY_FILLED", "SHARED_BUDGET"])
        self.assertEqual(self.shared(), [{"pool": "p", "budget": "9.99", "strategies": ["s", "t"], "groups": [], "basis": "5", "realized_net": "0", "budget_left": "499/100"}])
        self.setUp()
        self.both()
        self.share("10")
        self.step(1)
        self.assertEqual(self.outcomes(2), ["BUY_FILLED", "BUY_FILLED"])

    def test_a_loss_uses_it_up_also_after_a_restart_and_a_gain_does_not_add(self):
        for bid, budget, want in (("0.4", "5.99", "SHARED_BUDGET"), ("0.4", "6", "BUY_FILLED"), ("0.9", "4.99", "SHARED_BUDGET")):
            with self.subTest(bid=bid, budget=budget):
                self.setUp()
                self.add("s", ONCE, budget="50", cap="1000"), self.add("t", ALWAYS, budget="50", cap="1000", start=False)
                self.step(1), self.step(2)
                self.engine.cashout("s", quantity="10", snapshot=book(3, bid=bid, ask="0.95"), now_ms=3000, request="a")
                self.share(budget)
                self.engine.change("t", "start", now_ms=4000)
                self.engine = self.reopen()
                self.engine.arm()
                self.step(5)
                self.assertEqual(self.step(6)["t"][0], want)

    def test_who_is_not_in_it_is_free(self):
        self.both(budget="20")
        self.add("u", ONCE, budget="20", cap="1000")
        self.share("0.01")
        self.step(1)
        self.assertEqual({name: row[0] for name, row in self.step(2).items()}, {"s": "SHARED_BUDGET", "t": "SHARED_BUDGET", "u": "BUY_FILLED"})
        self.setUp()
        self.both(budget="20")
        self.add("u", ONCE, budget="20", cap="1000", start=False)
        self.step(1), self.step(2)
        self.share("0.01")  # what they hold is already over it
        self.engine.change("u", "start", now_ms=2000)
        self.step(3)
        self.assertEqual(self.step(4)["u"][0], "BUY_FILLED")

    def test_more_than_one_and_the_first_that_is_full_refuses(self):
        self.both()
        self.share("100")
        self.engine.share_budget("q", budget="1", strategies=["t", "s"], now_ms=1)
        self.step(1)
        self.assertEqual(self.outcomes(2), ["SHARED_BUDGET"] * 2)

    def test_it_changes_while_they_run_and_is_removed(self):
        self.both(ALWAYS)
        self.share("5")
        self.step(1), self.step(2)
        self.assertEqual(self.outcomes(3), ["SHARED_BUDGET"] * 2)
        self.share("10")
        self.assertEqual(self.outcomes(4), ["BUY_FILLED", "SHARED_BUDGET"])
        self.engine.unshare_budget("p", now_ms=5000)
        self.assertEqual((self.outcomes(5), self.shared()), (["BUY_FILLED"] * 2, []))
        with self.assertRaisesRegex(EngineError, "^ENGINE_POOL$"):
            self.engine.unshare_budget("p", now_ms=6000)
        self.assertEqual([row["kind"] for row in self.engine.events(after=0, limit=100) if row["kind"].startswith("BUDGET_")],
                         ["BUDGET_SHARED", "BUDGET_SHARED", "BUDGET_UNSHARED"])

    def test_it_never_stops_a_sale(self):
        self.add("s", ONCE, budget="50", cap="1000", stop_loss="0.1"), self.add("t", ONCE, start=False)
        self.step(1, bid="0.49"), self.step(2, bid="0.49")
        self.assertEqual(self.of("s")["quantity"], "10")
        self.share("0.01")
        self.assertIn("STOP_LOSS", self.step(3, bid="0.1", ask="0.95")["s"])

    def market(self, name, token, ticker):
        self.engine.register_market(name, token=token, provider="kalshi", reference={"m": ticker}, now_ms=1)

    def test_a_group_and_a_strategy_with_their_hedges(self):
        for name, ticker in (("a", 1), ("b", 2)):
            self.market(name, "t" + name, ticker)
        self.market("other", "to", 2)
        self.engine.create_group("g", recipe={"version": 1, "branches": ONCE["branches"]}, budget="40", market_budget="20", max_markets=2,
                                 max_quantity="100", max_positions=1, now_ms=1)
        self.engine.add_group_market("g", market="a", now_ms=1)
        self.engine.change_group("g", "start", now_ms=1)
        self.engine.create("s", token="tb", recipe=ONCE | {"market": "b"}, budget="20", max_quantity="100", max_positions=1, now_ms=1)
        self.engine.create_hedge("h", parent="s", token="to", loss="0.1", ratio="1", budget="20", now_ms=1)
        for name in "sh":
            self.engine.change(name, "start", now_ms=1)
        self.engine.share_budget("p", budget="14.99", strategies=["s"], groups=["g"], now_ms=1)
        for n in (1, 2, 3):
            for token in ("ta", "tb"):
                self.engine.step(book(n, bid="0.49" if n < 3 else "0.4", token=token), now_ms=n * 1000)
        self.assertEqual(self.shared()[0]["basis"], "10")
        self.assertEqual(self.engine.step(book(4, token="to"), now_ms=4000)["results"][0]["outcome"], ["SHARED_BUDGET"])
        self.engine.share_budget("p", budget="15", strategies=["s"], groups=["g"], now_ms=4000)
        self.assertEqual(self.engine.step(book(5, token="to"), now_ms=5000)["results"][0]["outcome"], ["HEDGE_FILLED"])
        self.assertEqual(self.shared()[0]["basis"], "15")
        for wrong in ({"strategies": ["s", "h"]}, {"strategies": ["s", next(row["strategy"] for row in self.engine.report()["strategies"] if row["group"])]}):
            with self.subTest(wrong), self.assertRaisesRegex(EngineError, "^ENGINE_POOL$"):
                self.share(**wrong)

    def test_what_cannot_be_shared(self):
        self.both(budget="20")
        self.add("gone", ONCE, budget="20", start=False)
        self.engine.change("gone", "remove", now_ms=1)
        for kw in ({"strategies": ["s"]}, {"strategies": []}, {"strategies": ["s", "s"]}, {"strategies": "st"}, {"strategies": ["s", 1]}, {"strategies": ["s", "gone"]}):
            with self.subTest(kw), self.assertRaisesRegex(EngineError, "^ENGINE_POOL$"):
                self.share(**kw)
        for kw in ({"budget": "0"}, {"budget": 5}, {"strategies": ["s", "none"]}, {"groups": ["none"]}):
            with self.subTest(kw), self.assertRaises(ValueError):
                self.share(**kw)
        self.assertEqual(self.shared(), [])

    def test_a_new_amount_does_not_forget_who_was_removed(self):
        self.both(budget="30")
        self.add("u", ONCE, budget="30", cap="1000", start=False)
        self.share("6", strategies=["s", "t", "u"])
        self.engine.change("t", "stop", now_ms=1)
        self.step(1), self.step(2)
        self.engine.cashout("s", quantity="10", snapshot=book(3, bid="0.1", ask="0.95"), now_ms=3000, request="a")
        self.engine.change("s", "stop", now_ms=3000), self.engine.change("s", "remove", now_ms=3000)
        for names in (["t", "u"], ["s", "t", "u"], ["t"]):
            self.share("7", strategies=names)
            self.assertEqual((self.shared()[0]["strategies"], self.shared()[0]["realized_net"], self.shared()[0]["budget_left"]), (sorted({"s", *names}), "-4", "3"))
        for names in ([], ["s"]):
            with self.assertRaisesRegex(EngineError, "^ENGINE_POOL$"):
                self.share("7", strategies=names)
        with self.assertRaisesRegex(EngineError, "^ENGINE_POOL$"):
            self.engine.share_budget("q", budget="7", strategies=["s", "t"], now_ms=1)  # never in that one
        self.engine.unshare_budget("p", now_ms=1)
        self.share("7", strategies=["t", "u"])
        self.assertEqual(self.shared()[0]["realized_net"], "0")

    def test_a_removed_group_stays_in_it_too(self):
        self.both(budget="20")
        for name in ("g", "k"):
            self.engine.create_group(name, recipe={"version": 1, "branches": ONCE["branches"]}, budget="10", market_budget="5", max_markets=1, max_quantity="10", max_positions=1, now_ms=1)
        self.share(groups=["g"])
        for name in ("g", "k"):
            self.engine.change_group(name, "remove", now_ms=1)
        self.share(groups=[])
        self.assertEqual(self.shared()[0]["groups"], ["g"])
        with self.assertRaisesRegex(EngineError, "^ENGINE_POOL$"):
            self.share(groups=["k"])
        self.engine.unshare_budget("p", now_ms=1)
        self.engine.create_group("m", recipe={"version": 1, "branches": ONCE["branches"]}, budget="10", market_budget="5", max_markets=1, max_quantity="10", max_positions=1, now_ms=1)
        self.share(groups=["m"])
        self.share(groups=[])
        self.assertEqual(self.shared()[0]["groups"], [])  # that one is still there: it is only left out
        for name in "st":
            self.engine.change(name, "stop", now_ms=1), self.engine.change(name, "remove", now_ms=1)
        with self.assertRaisesRegex(EngineError, "^ENGINE_POOL$"):
            self.share(strategies=[])  # nobody left to limit

    def test_not_more_than_a_hundred_and_nothing_left_is_zero(self):
        for n in range(101):
            self.add(f"s{n}", ONCE, budget="0.5", cap="1000", start=False)
        with self.assertRaisesRegex(EngineError, "^ENGINE_POOL$"):
            self.share(strategies=[f"s{n}" for n in range(101)])
        self.share(strategies=[f"s{n}" for n in range(100)])
        self.setUp()
        self.both()
        self.step(1), self.step(2)
        self.share("1")
        self.assertEqual((self.shared()[0]["basis"], self.shared()[0]["budget_left"]), ("10", "0"))

    def test_the_hedge_of_a_market_of_a_group_counts(self):
        self.market("a", "ta", 1), self.market("other", "to", 1)
        self.engine.create_group("g", recipe={"version": 1, "branches": ONCE["branches"]}, budget="40", market_budget="20", max_markets=2, max_quantity="100", max_positions=1, now_ms=1)
        member = self.engine.add_group_market("g", market="a", now_ms=1)
        self.engine.create_hedge("h", parent=member, token="to", loss="0.1", ratio="1", budget="20", now_ms=1)
        self.engine.change_group("g", "start", now_ms=1)
        if next(row["state"] for row in self.engine.report()["strategies"] if row["strategy"] == "h") != "RUNNING":
            self.engine.change("h", "start", now_ms=1)
        self.add("s", ONCE, budget="20", cap="1000", start=False)
        self.share("50", strategies=["s"], groups=["g"])
        for n in (1, 2, 3):
            self.engine.step(book(n, bid="0.49" if n < 3 else "0.4", token="ta"), now_ms=n * 1000)
        self.assertEqual(self.engine.step(book(4, token="to"), now_ms=4000)["results"][0]["outcome"], ["HEDGE_FILLED"])
        self.assertEqual(self.shared()[0]["basis"], "10")

    def test_a_removed_strategy_leaves_its_losses(self):
        self.both()
        self.share("5.5")
        self.engine.change("t", "stop", now_ms=1)
        self.step(1), self.step(2)
        self.engine.cashout("s", quantity="10", snapshot=book(3, bid="0.4", ask="0.95"), now_ms=3000, request="a")
        self.engine.change("s", "stop", now_ms=3000), self.engine.change("s", "remove", now_ms=3000)
        self.engine.change("t", "start", now_ms=3000)
        self.step(4)
        self.assertEqual(self.step(5)["t"][0], "SHARED_BUDGET")

    def pair(self, bound=True, same=True):
        if bound:
            self.market("yes", "ty", 1), self.market("no", "tn", 1 if same else 2)
        for name, token, market in (("s", "ty", "yes" if bound else "ty"), ("t", "tn", "no" if bound else "tn")):  # without a binding the token is its name
            self.engine.create(name, token=token, recipe=ONCE | {"market": market}, budget="20", max_quantity="100", max_positions=1, now_ms=1)
            self.engine.change(name, "start", now_ms=1)

    def second(self):
        """s buys first, then t."""
        for n, token in ((1, "ty"), (2, "ty"), (3, "tn"), (4, "tn")):
            out = self.engine.step(book(n, token=token), now_ms=n * 1000)["results"][0]["outcome"][0]
        return out

    def test_no_purchase_against_what_another_strategy_holds(self):
        for limits, kw, want in (({}, {}, "BUY_FILLED"), ({"refuse_opposite": True}, {}, "OPPOSITE_HELD"),
                                 ({"refuse_opposite": True}, {"same": False}, "BUY_FILLED")):
            with self.subTest(limits=limits, kw=kw):
                self.setUp()
                self.pair(**kw)
                self.engine.limit_account(now_ms=1, **limits)
                self.assertEqual(self.second(), want)

    def test_the_same_outcome_is_not_opposite_and_a_closed_position_is_forgotten(self):
        self.pair()
        self.engine.create("u", token="tn", recipe=ONCE | {"market": "no"}, budget="20", max_quantity="100", max_positions=1, now_ms=1)
        self.engine.change("u", "start", now_ms=1)
        self.engine.limit_account(now_ms=1, refuse_opposite=True)
        for n in (1, 2):
            got = self.engine.step(book(n, token="tn"), now_ms=n * 1000)["results"]
        self.assertEqual([row["outcome"][0] for row in got], ["BUY_FILLED"] * 2)
        for name in "tu":
            self.engine.cashout(name, quantity="10", snapshot=book(3, token="tn"), now_ms=3000, request=name)
        for n in (4, 5):
            got = self.engine.step(book(n, token="ty"), now_ms=n * 1000)["results"]
        self.assertEqual(got[0]["outcome"][0], "BUY_FILLED")

    def test_a_hedge_holds_the_other_outcome_on_purpose(self):
        self.market("yes", "ty", 1), self.market("no", "tn", 1)
        self.engine.create("s", token="ty", recipe=recipe(branch(cond("EQ", 500000), quantity=10), market="yes"), budget="20", max_quantity="100", max_positions=9, now_ms=1)
        self.engine.create_hedge("h", parent="s", token="tn", loss="0.1", ratio="1", budget="20", now_ms=1)
        for name in "sh":
            self.engine.change(name, "start", now_ms=1)
        self.engine.limit_account(now_ms=1, refuse_opposite=True)
        for n, bid, ask in ((1, "0.49", "0.5"), (2, "0.49", "0.5"), (3, "0.4", "0.95")):
            self.engine.step(book(n, bid=bid, ask=ask, token="ty"), now_ms=n * 1000)
        self.assertEqual(self.engine.step(book(4, token="tn"), now_ms=4000)["results"][0]["outcome"], ["HEDGE_FILLED"])
        for n in (5, 6):
            got = self.engine.step(book(n, token="ty"), now_ms=n * 1000)["results"][0]["outcome"]
        self.assertEqual(got[0], "BUY_FILLED")  # nor does its hedge stop the parent

    def test_one_condition_is_one_market_on_both_protocols(self):
        for token, version, condition, want in (("tn", "v2", "c", "OPPOSITE_HELD"), ("tn", "v2", "d", "BUY_FILLED")):
            with self.subTest(condition):
                self.setUp()
                self.pair(bound=False)
                self.engine.register_market("a", token="ty", provider="POLYMARKET", reference={"condition": "c", "protocol_version": "v1"}, now_ms=1)
                self.engine.register_market("b", token=token, provider="POLYMARKET", reference={"condition": condition, "protocol_version": version}, now_ms=1)
                self.engine.limit_account(now_ms=1, refuse_opposite=True)
                self.assertEqual(self.second(), want)

    def test_one_market_that_is_bound_is_not_enough(self):
        for token in ("ty", "tn"):
            with self.subTest(token):
                self.setUp()
                self.pair(bound=False)
                self.market("one", token, 1)
                self.engine.limit_account(now_ms=1, refuse_opposite=True)
                self.assertEqual(self.second(), "OPPOSITE_UNKNOWN")

    def test_a_market_that_is_not_bound_cannot_be_told(self):
        self.pair(bound=False)
        self.engine.limit_account(now_ms=1, refuse_opposite=True)
        self.assertEqual(self.second(), "OPPOSITE_UNKNOWN")
        for value in (False, 1, None, "x"):
            with self.subTest(value), self.assertRaisesRegex(EngineError, "^ENGINE_LIMITS$"):
                self.engine.limit_account(now_ms=1, refuse_opposite=value)

    def test_the_requests_of_an_operator(self):
        self.both()
        operate(self.engine, "KALSHI", {"action": "share_budget", "pool": "p", "budget": "7", "strategies": ["s", "t"]}, now=1)
        self.assertEqual(self.shared()[0]["budget"], "7")
        operate(self.engine, "KALSHI", {"action": "unshare_budget", "pool": "p"}, now=1)
        self.assertEqual(self.shared(), [])


class HaltAllTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        os.mkdir(self.root / "ledger", 0o700)
        self.path = self.root / "c.json"
        self.path.write_text(json.dumps({"version": 1, "mode": "PAPER", "root": str(self.root / "ledger"), "poll_ms": 1000, "accounts": [
            {"account": name, "provider": "KALSHI", "opening_cash": "100", "fee_rate": "0", "freshness_ms": 5000} for name in "abc"]}))
        self.config = load_config(self.path)
        open_accounts(self.config)

    def ledger(self, account):
        return open_accounts(self.config, account)[account][2]._ledger.path

    def test_a_ledger_that_is_not_there_is_told_and_not_created(self):
        gone, empty = self.ledger("a"), self.ledger("b")
        gone.rename(self.root / "aside")
        (empty / "paper.sqlite3").write_bytes(b"")
        self.assertEqual(halt_all(self.config, now=1), {"halted": ["c"], "failed": [{"account": "a", "code": "LEDGER_MISSING"}, {"account": "b", "code": "LEDGER_MISSING"}], "all": False})
        self.assertEqual((gone.exists(), (empty / "paper.sqlite3").stat().st_size, self.command()), (False, 0, 1))

    def test_a_file_that_is_no_ledger_is_told_and_not_replaced(self):
        """#296 R1-4."""
        short, foreign = self.ledger("a") / "paper.sqlite3", self.ledger("b") / "paper.sqlite3"
        short.write_bytes(b"x"), foreign.unlink()
        con = sqlite3.connect(foreign)
        con.execute("PRAGMA user_version=1"), con.commit(), con.close()
        os.chmod(foreign, 0o600)
        before = short.read_bytes(), foreign.read_bytes()
        self.assertEqual(halt_all(self.config, now=1), {"halted": ["c"], "failed": [
            {"account": "a", "code": "LEDGER_MISSING"}, {"account": "b", "code": "LEDGER_MISSING"}], "all": False})
        self.assertEqual((short.read_bytes(), foreign.read_bytes()), before)

    def test_a_ledger_behind_a_link_or_held_by_the_program_is_not_opened(self):
        db = self.ledger("a") / "paper.sqlite3"
        db.rename(self.root / "aside")
        db.symlink_to(self.root / "aside")
        self.assertEqual([row["account"] for row in halt_all(self.config, now=1)["failed"]], ["a"])
        with self.assertRaises(OSError):
            PaperLedger.exists(self.root / "ledger", "a")
        ledger, held, asked = open_accounts(self.config, "b")["b"][2]._ledger, threading.Event(), threading.Event()
        def hold():
            with paper._LOCAL_CONNECTIONS:
                held.set()
                asked.wait(0.3)
        holder = threading.Thread(target=hold)
        holder.start(), held.wait()
        # Closing a file drops the locks of this process on it: never while another thread is using the ledger.
        with patch.object(paper.os, "open", side_effect=lambda *args, real=os.open, **kw: (self.assertFalse(holder.is_alive()), real(*args, **kw))[1]):
            self.assertTrue(PaperLedger.exists(ledger.root, "b"))
        holder.join()

    def test_during_a_restore_it_says_so(self):
        self.ledger("a").rename(self.root / "aside")
        (self.root / "ledger" / "paper-restore.unfinished").write_text("{}")
        self.assertEqual(halt_all(self.config, now=1)["failed"], [{"account": name, "code": "RESTORE_INCOMPLETE"} for name in "abc"])

    def halted(self):
        return {name: row[2].report()["halted"] for name, row in open_accounts(self.config).items()}

    def command(self):
        with redirect_stdout(io.StringIO()):
            return main(["halt-all", "--config", str(self.path)])

    def test_the_command_halts_every_account(self):
        self.assertEqual(self.command(), 0)
        self.assertEqual(self.halted(), dict.fromkeys("abc", True))
        open_accounts(self.config, "b")["b"][2].release(now_ms=5)
        self.assertEqual(self.halted(), {"a": True, "b": False, "c": True})

    def test_an_account_that_fails_does_not_stop_the_others_and_is_told(self):
        real, busy = service.open_accounts, sqlite3.OperationalError("busy")
        busy.sqlite_errorcode = sqlite3.SQLITE_BUSY
        for error, code in ((busy, "LEDGER_BUSY"), (sqlite3.DatabaseError("x"), "LEDGER_UNAVAILABLE"), (OSError(), "LEDGER_UNAVAILABLE"), (ZeroDivisionError(), "LEDGER_UNAVAILABLE"), (RecursionError(), "LEDGER_UNAVAILABLE"),
                            (EngineError("ENGINE_RECONCILIATION"), "ENGINE_RECONCILIATION")):
            def opened(config, only=None):
                if only == "a":
                    raise error
                return real(config, only)
            with self.subTest(code), patch.object(service, "open_accounts", opened):
                self.assertEqual(halt_all(self.config, now=1), {"halted": ["b", "c"], "failed": [{"account": "a", "code": code}], "all": False})
                self.assertEqual(self.command(), 1)
        self.assertEqual(self.halted(), {"a": False, "b": True, "c": True})

    def test_a_note_that_cannot_be_written_does_not_undo_the_switch(self):
        with patch.object(service.PaperStrategyEngine, "note", side_effect=OSError):
            self.assertEqual(halt_all(self.config, now=1, client="me"), {"halted": list("abc"), "failed": [], "all": True})


class HaltAllMcpTests(McpTests):
    async def ask_all(self, **args):
        from mcp import Client
        from simmer_master.strategy_paper_mcp import management_server
        async with Client(management_server(self.config, self.grants, "me", clock=lambda: self.now), mode="legacy") as client:
            out = await client.session.call_tool("sm_paper_halt_all", args)
            return out.content[0].text if out.is_error else out.structured_content["result"]

    def allow(self, **accounts):
        self.grants.write_text(json.dumps({"version": 1, "grants": [
            {"client": "me", "account": account, "permissions": held, "expires_s": 200} for account, held in accounts.items()]}))

    async def test_a_client_halts_only_what_it_may(self):
        open_accounts(load_config(self.config))
        self.allow(k=["read", "halt"], z=["read"])
        self.assertEqual(await self.ask_all(), {"halted": ["k"], "failed": [], "all": False})
        self.assertEqual([(await self.ask("report", account=name))["halted"] for name in "kz"], [True, False])
        self.assertEqual([(row["client"], row["action"]) for row in await self.ask("events") if row["kind"] == "CLIENT_REQUEST"], [("me", "halt_all")])
        self.allow(k=["read", "halt"], z=["read", "halt"])
        self.assertEqual(await self.ask_all(), {"halted": ["k", "z"], "failed": [], "all": True})
        self.assertEqual(await self.ask_all(account="k"), "PAPER_DENIED")
        self.allow(k=["read", "run", "release", "strategies"])
        self.assertEqual(await self.ask_all(), "PAPER_DENIED")
        self.assertNotIn("halt_all", await self.tools())
        self.now = 200
        self.allow(k=["halt"])
        self.assertEqual(await self.ask_all(), "PAPER_DENIED")


for _base, _own in ((EngineTests, SharedTests), (McpTests, HaltAllMcpTests)):
    for _name in [name for name in dir(_base) if name.startswith("test_")]:
        setattr(_own, _name, None)
del EngineTests, McpTests, _base, _own

if __name__ == "__main__":
    unittest.main()
