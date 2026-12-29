"""Settings in a file, accounts side by side, automatic copies, one account put back alone. Offline and synthetic."""
import asyncio
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

from simmer_master import strategy_paper_backup as copies_module
from simmer_master import strategy_paper_service as service
from simmer_master.strategy_paper import EngineError
from simmer_master.strategy_paper_backup import BackupError, backup, backup_and_prune, copies, due, restore
from simmer_master.strategy_paper_service import PaperService, Room, ServiceError, load_config, main, open_accounts, operate, overview
from test_strategy_paper import CHEAP, branch, cond, recipe
from test_strategy_paper_management import McpTests

RULES = {"version": 1, "branches": [branch(CHEAP), branch(cond("GT", 0), "sell", name="out")]}
WHEN = {"series": ["KXS"], "side": "yes", "from_h": 1, "within_h": 48, "start": True}


class Base(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        for name in ("old", "new", "copies"):
            os.mkdir(self.home / name, 0o700)
        account = {"opening_cash": "100", "fee_rate": "0", "freshness_ms": 5000}
        self.config = {"version": 1, "mode": "PAPER", "root": str(self.home / "old"), "poll_ms": 1000, "accounts": [
            account | {"account": "a", "provider": "KALSHI"}, account | {"account": "b", "provider": "KALSHI"}, account | {"account": "p", "provider": "POLYMARKET"}]}

    def ask(self, account, action, now=1, **values):
        provider, _, engine = open_accounts(self.config, account)[account]
        return operate(engine, provider, {"action": action, **values}, now=now)

    def fill(self, account="a"):
        for market, side in (("yes", "yes"), ("no", "no"), ("other", "yes")):
            ticker = "O" if market == "other" else "T"
            self.ask(account, "add_market", market=market, token=f"kalshi.{side}.{ticker}", reference={"ticker": ticker})
        self.ask(account, "create", strategy="s", token="kalshi.yes.T", recipe=RULES | {"market": "yes"}, budget="10", max_quantity="5", max_positions=2,
                 stop_loss="0.2", entry_hours={"from": "18:00", "to": "20:00", "zone": "UTC"})
        self.ask(account, "switch_rule", strategy="s", rule="out", on=False)
        self.ask(account, "create_hedge", strategy="h", parent="s", token="kalshi.no.T", loss="0.2", ratio="0.5", budget="5", max_price="0.6")
        self.ask(account, "create_group", group="g", recipe=RULES, budget="20", market_budget="10", max_markets=3, max_quantity="5", max_positions=2)
        self.ask(account, "add_group_market", group="g", market="yes"), self.ask(account, "add_group_market", group="g", market="other")
        self.ask(account, "switch_group_rule", group="g", rule="out", on=False)
        self.ask(account, "create_hedge", strategy="gh", parent="g.yes", token="kalshi.no.T", loss="0.1", ratio="1", budget="3")
        self.ask(account, "select_markets", group="g", selection=WHEN)

    def view(self, account):
        """Everything chosen, without where and when it was written."""
        return {name: value for name, value in self.ask(account, "export_settings").items() if name not in ("account", "exported_ms")}


class TransferTests(Base):
    def test_all_the_settings_go_into_another_account_and_nothing_else(self):
        self.fill()
        self.ask("a", "start", strategy="s"), self.ask("a", "start_group", group="g")
        document = json.loads(json.dumps(self.ask("a", "export_settings", now=7)))
        self.assertEqual((document["account"], document["exported_ms"], [row["name"] for row in document["hedges"]]), ("a", 7, ["gh", "h"]))
        self.assertNotIn("take_profit", document["strategies"][0]["settings"])  # not set
        answer = self.ask("b", "import_settings", document=document)
        self.assertEqual(answer, {"imported": True, "state": "STOPPED", "strategies": ["s"], "groups": ["g"], "hedges": ["gh", "h"], "left_out": [],
                                  "from": {"account": "a", "provider": "KALSHI"}, "account": "b", "provider": "KALSHI"})
        self.assertEqual(self.view("b"), self.view("a"))
        report = self.ask("b", "report")
        self.assertEqual({row["state"] for row in report["strategies"]}, {"STOPPED"})
        self.assertEqual({(row["quantity"], row["realized_net"]) for row in report["strategies"]}, {("0", "0")})
        self.assertEqual(self.ask("b", "report")["groups"][0]["selection"], WHEN)
        self.assertEqual(self.ask("b", "settings_history", strategy="s")["changes"][0]["from"], {"account": "a", "provider": "KALSHI"})

    def test_a_choice_brings_its_own_hedge_and_markets_only(self):
        self.fill()
        document = self.ask("a", "export_settings", strategies=["s"])
        self.assertEqual(([row["name"] for row in document["strategies"]], document["groups"], [row["name"] for row in document["hedges"]], set(document["markets"])),
                         (["s"], [], ["h"], {"yes", "no"}))
        self.assertEqual([row["name"] for row in self.ask("a", "export_settings", groups=["g"])["hedges"]], ["gh"])
        for wrong, code in (({"strategies": ["h"]}, "ENGINE_HEDGE"), ({"strategies": ["g.yes"]}, "ENGINE_GROUP"), ({"strategies": ["x"]}, "ENGINE_STRATEGY_UNKNOWN"),
                            ({"groups": ["x"]}, "ENGINE_GROUP_UNKNOWN"), ({"strategies": ["s", "s"]}, "ENGINE_TRANSFER"), ({"groups": "g"}, "ENGINE_TRANSFER")):
            with self.subTest(wrong), self.assertRaisesRegex(EngineError, f"^{code}$"):
                self.ask("a", "export_settings", **wrong)

    def test_what_is_removed_or_finished_stays_behind(self):
        self.fill()
        self.ask("a", "remove", strategy="h"), self.ask("a", "remove", strategy="s")
        open_accounts(self.config, "a")["a"][2].settle("kalshi.yes.O", outcome="RESOLVED", payout="1", evidence_id="result-0001-abcdef", now_ms=2)
        document = self.ask("a", "export_settings")
        self.assertEqual((document["strategies"], document["groups"][0]["markets"], set(document["markets"])), ([], ["yes"], {"yes", "no"}))
        self.ask("a", "remove", strategy="gh")
        document = self.ask("a", "export_settings")
        self.assertEqual((document["hedges"], set(document["markets"])), ([], {"yes"}))
        self.ask("a", "remove", strategy="g.yes")
        self.assertEqual(self.ask("a", "export_settings")["groups"][0]["markets"], [])
        self.ask("a", "remove_group", group="g")
        self.assertEqual(self.ask("a", "export_settings")["groups"], [])

    def test_other_names_in_the_same_account(self):
        self.fill()
        document = self.ask("a", "export_settings")
        with self.assertRaisesRegex(EngineError, "^ENGINE_STRATEGY_EXISTS$"):
            self.ask("a", "import_settings", document=document)
        answer = self.ask("a", "import_settings", document=document, names={"s": "s2", "h": "h2", "g": "g2", "gh": "gh2"})
        self.assertEqual((answer["strategies"], answer["groups"], answer["hedges"]), (["s2"], ["g2"], ["gh2", "h2"]))
        parents = {row["strategy"]: row["settings"]["hedge"]["parent"] for row in self.ask("a", "report")["strategies"] if row["settings"]["hedge"]}
        self.assertEqual(parents, {"h": "s", "gh": "g.yes", "h2": "s2", "gh2": "g2.yes"})
        with self.assertRaisesRegex(EngineError, "^ENGINE_TRANSFER$"):
            self.ask("b", "import_settings", document=document, names={"typo": "x"})

    def test_all_or_nothing(self):
        self.fill()
        document = self.ask("a", "export_settings")
        empty = self.view("b"), len(self.ask("b", "events"))
        document["groups"][0]["settings"]["budget"] = "90"  # with ten for the strategy and five for its hedge: more than the account has
        with self.assertRaisesRegex(EngineError, "^ENGINE_BUDGET_UNFUNDED$"):
            self.ask("b", "import_settings", document=document)
        self.assertEqual((self.view("b"), len(self.ask("b", "events")), self.ask("b", "markets")), (*empty, {}))
        document["groups"][0]["settings"]["budget"] = "20"
        answer = self.ask("b", "import_settings", document=document, only_check=True)
        self.assertEqual((answer["imported"], answer["could_be"], answer["strategies"]), (False, True, ["s"]))
        self.assertEqual((self.view("b"), len(self.ask("b", "events")), self.ask("b", "markets")), (*empty, {}))

    def test_another_provider_needs_its_own_markets(self):
        self.fill()
        document = self.ask("a", "export_settings")
        answer = self.ask("p", "import_settings", document=document)
        self.assertEqual((answer["imported"], answer["markets_needed"]), (False, ["yes"]))
        self.assertEqual(self.view("p")["groups"], [])
        engine = open_accounts(self.config, "p")["p"][2]
        for market, token in (("mine", "11"), ("mine-no", "12")):
            engine.register_market(market, token=token, provider="POLYMARKET", reference={"condition": "c"}, now_ms=1)
        self.assertFalse(self.ask("p", "import_settings", document=document, markets={"yes": "nothing"})["imported"])
        answer = self.ask("p", "import_settings", document=document, markets={"yes": "mine", "no": "mine-no"})
        self.assertEqual((answer["imported"], answer["strategies"], answer["groups"], answer["hedges"]), (True, ["s"], ["g"], ["gh", "h"]))
        self.assertEqual(answer["left_out"], [{"group": "g", "market": "other"}, {"group": "g", "selection": WHEN}])
        report = self.ask("p", "report")
        self.assertEqual({(row["strategy"], row["token"]) for row in report["strategies"]}, {("s", "11"), ("h", "12"), ("g.mine", "11"), ("gh", "12")})
        self.assertIsNone(report["groups"][0]["selection"])
        self.assertEqual(next(row for row in report["strategies"] if row["strategy"] == "s")["settings"]["recipe"]["market"], "mine")

    def test_without_the_market_of_the_hedge_it_is_told(self):
        self.fill()
        open_accounts(self.config, "p")["p"][2].register_market("mine", token="11", provider="POLYMARKET", reference={"condition": "c"}, now_ms=1)
        document = self.ask("a", "export_settings", strategies=["s"])
        self.assertEqual(self.ask("p", "import_settings", document=document, markets={"yes": "mine"})["left_out"], [{"hedge": "h"}])

    def test_an_outcome_that_never_had_a_name(self):
        self.ask("p", "create", strategy="s", token="11", recipe=RULES | {"market": "11"}, budget="10", max_quantity="5", max_positions=2)
        document = self.ask("p", "export_settings")
        self.assertEqual(document["markets"], {})
        self.assertTrue(self.ask("p", "import_settings", document=document, names={"s": "s2"})["imported"])
        self.assertEqual(self.ask("a", "import_settings", document=document)["markets_needed"], ["11"])

    def test_a_document_is_checked_like_what_an_operator_types(self):
        self.fill()
        good = self.ask("a", "export_settings")

        def changed(*path, value):
            document = json.loads(json.dumps(good))
            place = document
            for step in path[:-1]:
                place = place[step]
            if value is None:
                del place[path[-1]]
            else:
                place[path[-1]] = value
            return document
        for document, code in (
                ([], "ENGINE_TRANSFER"), (good | {"more": 1}, "ENGINE_TRANSFER"), (good | {"version": 2}, "ENGINE_TRANSFER"), (good | {"version": True}, "ENGINE_TRANSFER"),
                (good | {"mode": "LIVE"}, "ENGINE_TRANSFER"), (good | {"groups": [good["groups"][0] | {"name": f"g{n}"} for n in range(1001)]}, "ENGINE_TRANSFER"), (good | {"format": "x"}, "ENGINE_TRANSFER"), (good | {"strategies": {}}, "ENGINE_TRANSFER"),
                (good | {"strategies": good["strategies"] * 2}, "ENGINE_TRANSFER"), (changed("strategies", 0, "state", value="RUNNING"), "ENGINE_TRANSFER"),
                (changed("strategies", 0, "settings", "group", value="g"), "ENGINE_TRANSFER"), (changed("strategies", 0, "settings", "hedge", value={}), "ENGINE_TRANSFER"),
                (changed("strategies", 0, "settings", "budget", value=None), "ENGINE_TRANSFER"), (changed("groups", 0, "settings", "budget", value=None), "ENGINE_TRANSFER"),
                (changed("strategies", 0, "settings", "secret", value="1"), "ENGINE_LIMITS"), (changed("strategies", 0, "settings", "budget", value="0"), "ENGINE_LIMITS"),
                (changed("strategies", 0, "settings", "off", value=["none"]), "ENGINE_RULE"), (changed("strategies", 0, "settings", "off", value="out"), "ENGINE_RULE"),
                (changed("strategies", 0, "token", value="kalshi.no.T"), "ENGINE_TRANSFER"), (changed("hedges", 0, "market", value=["no"]), "ENGINE_TRANSFER"),
                (good | {"account": 1}, "ENGINE_TRANSFER"), (good | {"exported_ms": "1"}, "ENGINE_TRANSFER"),
                *((changed(kind, 0, "name", value=name), "ENGINE_TRANSFER") for kind in ("strategies", "groups", "hedges") for name in ("", "with space", "a\nb", "x" * 300)),
                (changed("groups", 0, "markets", value="yes"), "ENGINE_TRANSFER"), (changed("hedges", 0, "parent", value={"token": "s"}), "ENGINE_TRANSFER"),
                (changed("hedges", 0, "loss", value="2"), "ENGINE_LIMITS"), (changed("markets", "yes", "x", value=1), "ENGINE_TRANSFER"),
                (changed("groups", 0, "selection", value={"tags": ["1"]}), "INVALID_SELECTION"), (changed("markets", "yes", "reference", value={"ticker": "X"}), "INVALID_MARKET")):
            with self.subTest(code=code, document=str(document)[-90:]), self.assertRaisesRegex(ValueError, f"^{code}$"):
                self.ask("b", "import_settings", document=document)
        self.assertEqual(self.ask("b", "markets"), {})
        for extra in ({"names": []}, {"names": {"s": ""}}, {"names": {"g": "a b"}}, {"names": {"h": "x" * 300}}, {"markets": {"yes": ""}}, {"names": {"s": 1}}, {"markets": {"x": "yes"}}, {"only_check": 1}):
            with self.subTest(extra), self.assertRaisesRegex(EngineError, "^ENGINE_TRANSFER$"):
                self.ask("b", "import_settings", document=good, **extra)

    def test_no_way_in_for_a_name_that_could_not_be_used_again(self):
        engine = open_accounts(self.config, "a")["a"][2]
        for write, spec in ((engine._insert, "{}"), (engine._insert_group, {})):
            with engine._ledger._connect() as con, self.assertRaisesRegex(ValueError, "^Invalid reference$"):
                write(con, "", *(("t", "t", spec) if write == engine._insert else (spec,)), 1)

    def test_the_settings_of_before(self):
        self.fill()
        settings = {name: value for name, value in self.ask("a", "settings_history", strategy="s")["settings"].items() if name != "off"}
        self.ask("a", "edit", strategy="s", **settings | {"budget": "12"})
        got = self.ask("a", "settings_history", strategy="s")
        self.assertEqual((got["settings"]["budget"], [row["kind"] for row in got["changes"]]), ("12", ["EDITED", "RULE_OFF", "CREATED"]))
        before = got["changes"][0]["before"]
        self.assertEqual((before["budget"], got["changes"][0]["rules_off_before"]), ("10", ["out"]))
        self.assertNotIn("off", before)
        self.ask("a", "edit", strategy="s", **before)
        self.assertEqual(self.ask("a", "settings_history", strategy="s", limit=1)["settings"], settings)
        self.assertEqual([row["kind"] for row in self.ask("a", "settings_history", group="g")["changes"]], ["SELECTION_CHANGED", "GROUP_RULE_OFF", "GROUP_CREATED"])
        for wrong in ({}, {"strategy": "s", "group": "g"}, {"strategy": "s", "limit": 0}, {"strategy": "s", "limit": 101}):
            with self.subTest(wrong), self.assertRaisesRegex(EngineError, "^ENGINE_PAGE$"):
                self.ask("a", "settings_history", **wrong)

    def test_the_accounts_side_by_side(self):
        self.fill()
        self.ask("b", "import_settings", document=self.ask("a", "export_settings", groups=["g"]))
        got = overview(self.config)
        self.assertEqual([(row["account"], row["budgets"], row["strategies"], row["groups"], row["cash"], row["open_cost"]) for row in got["accounts"]],
                         [("a", "35", 2, 1, "100", "0"), ("b", "20", 0, 1, "100", "0"), ("p", "0", 0, 0, "100", "0")])
        self.assertEqual([(row["group"], row["budgets_together"], [place["account"] for place in row["in"]]) for row in got["same_name"]], [("g", "40", ["a", "b"])])
        self.assertEqual([row["account"] for row in overview(self.config, only={"b"})["accounts"]], ["b"])


class CopyTests(Base):
    def setUp(self):
        Base.setUp(self)
        open_accounts(self.config)
        self.folder = self.home / "copies"

    def test_one_account_is_put_back_alone(self):
        self.fill()
        backup(self.config, self.folder / "one", now_ms=5)
        ledgers = {name: open_accounts(self.config, name)[name][2]._ledger.path for name in "abp"}
        with self.assertRaisesRegex(BackupError, "^LEDGER_EXISTS$"):
            restore(self.config, self.folder / "one", now_ms=9, account="a")
        self.ask("b", "halt", now=6)  # after the copy
        shutil.move(ledgers["a"], self.home / "aside")
        self.assertEqual(restore(self.config, self.folder / "one", now_ms=9, account="a"), {"backup_ms": 5, "accounts": ["a"]})
        self.assertEqual([row["strategy"] for row in self.ask("a", "report")["strategies"]], ["g.other", "g.yes", "gh", "h", "s"])
        self.assertTrue(self.ask("b", "report")["halted"])
        self.assertEqual([[row["kind"] for row in self.ask(name, "events") if row["kind"] == "SERVICE_RESTORED"] for name in "abp"], [["SERVICE_RESTORED"], [], []])

    def test_one_account_from_a_copy_of_more_or_fewer(self):
        backup(self.config, self.folder / "one", now_ms=5)
        ledger = open_accounts(self.config, "a")["a"][2]._ledger.path
        shutil.move(ledger, self.home / "aside")
        fewer = self.config | {"accounts": self.config["accounts"][:1]}
        with self.assertRaisesRegex(BackupError, "^BACKUP_OF_ANOTHER_CONFIGURATION$"):
            restore(fewer, self.folder / "one", now_ms=9)
        for config, name in ((self.config, "z"), (self.config | {"accounts": [self.config["accounts"][0] | {"opening_cash": "7"}]}, "a")):
            with self.assertRaisesRegex(BackupError, "^BACKUP_OF_ANOTHER_CONFIGURATION$"):
                restore(config, self.folder / "one", now_ms=9, account=name)
        alone = fewer | {"root": str(self.home / "new")}
        open_accounts(alone)
        backup(alone, self.folder / "small", now_ms=6)
        shutil.move(open_accounts(self.config, "b")["b"][2]._ledger.path, self.home / "aside-b")
        with self.assertRaisesRegex(BackupError, "^BACKUP_OF_ANOTHER_CONFIGURATION$"):  # that copy has no such account
            restore(self.config, self.folder / "small", now_ms=9, account="b")
        self.assertFalse(ledger.exists())
        restore(fewer, self.folder / "one", now_ms=9, account="a")
        self.assertTrue(ledger.exists())

    def test_one_at_a_time_nobody_is_born_empty(self):
        """#299 R1 B3: the mark of a whole restore that failed was taken away by the restore of one account."""
        self.fill()
        self.ask("b", "halt")
        backup(self.config, self.folder / "good", now_ms=5)
        ledgers = {name: open_accounts(self.config, name)[name][2]._ledger.path for name in "abp"}
        for failed_before in (True, False):
            with self.subTest(failed_before=failed_before):
                for name, path in ledgers.items():
                    shutil.move(path, self.home / f"aside-{name}-{failed_before}")
                if failed_before:
                    shutil.copytree(self.folder / "good", self.folder / "bad")
                    with open(self.folder / "bad" / ledgers["b"].name / "paper.sqlite3", "ab") as stream:
                        stream.write(b"x")
                    with self.assertRaisesRegex(BackupError, "^BACKUP_DAMAGED$"):
                        restore(self.config, self.folder / "bad", now_ms=9)
                for name, missing in (("a", ["b", "p"]), ("p", ["b"])):
                    self.assertEqual(restore(self.config, self.folder / "good", now_ms=9, account=name)["still_missing"], missing)
                    with self.assertRaisesRegex(ServiceError, "^RESTORE_INCOMPLETE$"):
                        open_accounts(self.config)
                    self.assertFalse(ledgers["b"].exists())
                self.assertNotIn("still_missing", restore(self.config, self.folder / "good", now_ms=9, account="b"))
                self.assertTrue(self.ask("b", "report")["halted"])
                self.assertEqual(len(self.ask("a", "report")["strategies"]), 5)
                self.assertEqual([name for name in os.listdir(self.home / "old") if name.startswith((".paper", "paper-restore"))], [])

    def test_one_account_is_refused_when_the_copy_cannot_give_back_another(self):
        alone = self.config | {"accounts": self.config["accounts"][:1]}
        backup(alone, self.folder / "small", now_ms=5)
        for name in "ab":
            shutil.move(open_accounts(self.config, name)[name][2]._ledger.path, self.home / f"aside-{name}")
        with self.assertRaisesRegex(BackupError, "^OTHER_LEDGERS_MISSING$"):
            restore(self.config, self.folder / "small", now_ms=9, account="a")
        self.assertFalse(copies_module.unfinished(self.config["root"]))

    def test_the_command_puts_one_back(self):
        backup(self.config, self.folder / "one", now_ms=5)
        path = self.home / "c.json"
        path.write_text(json.dumps(self.config))
        shutil.move(open_accounts(self.config, "b")["b"][2]._ledger.path, self.home / "aside")
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["restore", "--config", str(path), "--source", str(self.folder / "one"), "--account", "b"]), 0)
        self.assertEqual(json.loads(out.getvalue())["accounts"], ["b"])
        for wrong in (["run", "--account", "b"], ["overview", "--account", "b"], ["request", "--account", "b"], ["request", "--file", "x"]):
            with self.subTest(wrong), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                main([*wrong, "--config", str(path)])
        with redirect_stdout(out := io.StringIO()):
            self.assertEqual(main(["overview", "--config", str(path)]), 0)
        self.assertEqual(len(json.loads(out.getvalue())["accounts"]), 3)

    def test_no_more_copies_than_asked(self):
        hour = 3_600_000
        for other in ("mine", "copy-1", "copy-00000000000010"):
            (self.folder / other).mkdir()
        os.symlink(self.folder / "mine", self.folder / "copy-0000000000001")
        for turn in range(1, 5):
            self.assertEqual(backup_and_prune(self.config, self.folder, 2, now_ms=turn * hour), f"copy-{turn * hour:013d}")
        self.assertEqual(copies(self.folder), [f"copy-{turn * hour:013d}" for turn in (3, 4)])
        self.assertEqual(sorted(set(os.listdir(self.folder)) - set(copies(self.folder)))[1:], ["copy-0000000000001", "copy-00000000000010", "copy-1", "mine"])
        backup_and_prune(self.config, self.folder, 1, now_ms=5 * hour)
        self.assertEqual(copies(self.folder), [f"copy-{5 * hour:013d}"])
        self.assertEqual((backup_and_prune(self.config, self.folder, 1, now_ms=4 * hour), copies(self.folder)), (f"copy-{4 * hour:013d}", [f"copy-{4 * hour:013d}"]))  # a clock put back
        backup_and_prune(self.config, self.folder, 1, now_ms=5 * hour)
        for hours, now, expected in ((1, 6 * hour - 1, False), (1, 6 * hour, True), (2, 6 * hour, False), (1, 5 * hour - 1, True)):
            with self.subTest(hours=hours, now=now):
                self.assertEqual(due(self.config, self.folder, hours, now_ms=now), expected)

    def test_a_folder_that_only_looks_like_a_copy_is_not_removed(self):
        (self.folder / "copy-0000000000001").mkdir()
        for turn in (5, 6, 7):  # nor does it stop the others from going
            backup_and_prune(self.config, self.folder, 1, now_ms=turn)
        self.assertEqual(copies(self.folder), ["copy-0000000000001", "copy-0000000000007"])

    def spoiled(self, kind, name="copy-0000000000005"):
        """Something with the name of a copy that is not one, or no longer."""
        place = self.folder / name
        if kind == "file":
            return place.touch(0o600)
        if kind == "empty folder":
            return place.mkdir(0o700)
        backup(self.config, place, now_ms=int(name[5:]))
        ledger = place / open_accounts(self.config, "b")["b"][2]._ledger.path.name
        if kind == "manifest":
            (place / "manifest.json").write_text("{}")
        elif kind == "ledger missing":
            shutil.rmtree(ledger)
        elif kind == "ledger damaged":
            with open(ledger / "paper.sqlite3", "r+b") as stream:
                stream.seek(100)
                stream.write(b"xx")
        elif kind == "ledger open to others":
            (ledger / "paper.sqlite3").chmod(0o644)
        elif kind == "open to others":
            place.chmod(0o755)
        elif kind == "another time":
            place.rename(self.folder / "copy-0000000000006")

    def test_only_a_whole_copy_of_these_accounts_puts_off_the_next(self):
        """Codex 8195142689, on #299: any folder or file with the right name put it off, up to 31 days, and nobody was told."""
        for kind in ("file", "empty folder", "manifest", "ledger missing", "ledger damaged", "open to others", "ledger open to others", "another time", "whole"):
            with self.subTest(kind):
                self.spoiled(kind)
                self.assertEqual(due(self.config, self.folder, 744, now_ms=9), kind != "whole")
                if kind != "whole":
                    for turn in (10, 11):  # it is not one of the two, and it stays
                        backup_and_prune(self.config, self.folder, 2, now_ms=turn)
                    self.assertEqual(len(copies(self.folder)), 3)
                    self.assertFalse(due(self.config, self.folder, 744, now_ms=12))
                    for name in copies(self.folder):
                        (os.unlink if (self.folder / name).is_file() else shutil.rmtree)(self.folder / name)
        for accounts in (self.config["accounts"][:2], [self.config["accounts"][0] | {"fee_rate": "0.01"}, *self.config["accounts"][1:]]):
            self.assertTrue(due(self.config | {"accounts": accounts}, self.folder, 744, now_ms=9))

    def test_what_spoils_every_copy_does_not_fill_the_disk(self):
        """#300 R1 B2: a snapshot by hard links, or a job that opens them to others, and there was a new one at every look."""
        hour, linked = 3_600_000, self.home / "linked"
        linked.mkdir()

        def links():
            for name in copies(self.folder):
                for file in (self.folder / name).glob("*/paper.sqlite3"):
                    if file.lstat().st_nlink == 1:
                        os.link(file, linked / f"{name}-{file.parent.name}")

        def opens():
            for name in copies(self.folder):
                (self.folder / name).chmod(0o755)

        def takes():
            for name in copies(self.folder):
                shutil.rmtree(self.folder / name)
        for number, (spoil, left) in enumerate(((links, 3), (opens, 3), (takes, 1)), 1):
            made, told = [], 0
            for turn in range(6 * 24 * 5):  # five days, every ten minutes, one copy a day
                now = 10**12 * number + turn * hour // 6
                try:
                    if due(self.config, self.folder, 24, now_ms=now):
                        made.append(backup_and_prune(self.config, self.folder, 2, now_ms=now))
                        most = len(copies(self.folder))
                        self.assertLessEqual(most, left)
                except BackupError as exc:
                    self.assertEqual(str(exc), "COPY_NOT_WHOLE")
                    told += 1
                spoil()
            with self.subTest(spoil.__name__):
                self.assertEqual((len(made), told, most), (10, 710, left))
            takes()

    def test_two_programs_in_one_folder_leave_each_other_alone(self):
        """#300 R1 B2: each took away the copy of the other, which made it again at once."""
        other, made = self.config | {"accounts": self.config["accounts"][:1]}, []
        for turn in range(1, 100):
            for config in (self.config, other):
                if due(config, self.folder, 1, now_ms=turn * 60_000):
                    made.append(backup_and_prune(config, self.folder, 1, now_ms=turn * 60_000 + (config is other)))
        self.assertEqual((len(made), copies(self.folder)), (4, sorted(made[2:])))

    def test_a_manifest_with_another_number_of_events_does_not_put_off_the_next(self):
        self.spoiled("whole")
        file = self.folder / "copy-0000000000005" / "manifest.json"
        rows = json.loads(file.read_text())
        self.assertFalse(due(self.config, self.folder, 1, now_ms=9))
        rows["accounts"][1]["events"] += 1
        file.write_text(json.dumps(rows))
        self.assertTrue(due(self.config, self.folder, 1, now_ms=9))

    def test_two_faults_together_do_not_repeat_the_copies(self):
        """#300 R3 1: the copies are spoiled, and the record or the removal of the oldest fails."""
        record, rename = copies_module._made(self.config, self.folder)[0], os.rename

        def stuck(old, new):
            if "copy-" in str(old) and ".old-" in str(new):
                raise OSError("busy")
            rename(old, new)
        for name in ("record", "removal"):
            made, tried = [], 0
            backup_and_prune(self.config, self.folder, 1, now_ms=5)
            if name == "record":
                record.unlink()
                record.mkdir()
            for turn in range(48):
                now = 10**12 + turn * 900_000
                try:
                    if due(self.config, self.folder, 24, now_ms=now, known=made):
                        tried += 1
                        with patch.object(copies_module.os, "rename", stuck if name == "removal" else rename):
                            backup_and_prune(self.config, self.folder, 1, now_ms=now, made=made)
                except (BackupError, OSError):
                    pass
                for copy in copies(self.folder):
                    (self.folder / copy).chmod(0o755)
            with self.subTest(name):
                self.assertEqual((tried, len(made)), (2, 2))
                self.assertEqual(len(copies_module._made(self.config, self.folder)[1]), 0 if name == "record" else 3)
            shutil.rmtree(self.folder)
            self.folder.mkdir(0o700)

    def test_a_copy_that_failed_is_not_remembered_as_made(self):
        """#300 R4 4: two of them would have kept the program from trying again."""
        made = []
        with patch.object(copies_module, "backup", side_effect=OSError("full")), self.assertRaises(OSError):
            backup_and_prune(self.config, self.folder, 1, now_ms=5, made=made)
        self.assertEqual((made, copies_module._made(self.config, self.folder)[1]), ([], []))

    def test_a_record_that_cannot_be_written_does_not_stop_the_oldest_from_going(self):
        """#300 R2 5"""
        file = copies_module._made(self.config, self.folder)[0]
        file.mkdir()
        for turn in (5, 6, 7):
            with self.assertRaises(OSError):
                backup_and_prune(self.config, self.folder, 1, now_ms=turn)
        self.assertEqual(copies(self.folder), ["copy-0000000000007"])

    def test_a_record_of_the_copies_that_cannot_be_read_is_none(self):
        backup_and_prune(self.config, self.folder, 1, now_ms=5)
        file = next(self.folder.glob(".made-*"))
        self.assertEqual((json.loads(file.read_text()), copies_module.made_lately(self.config, self.folder, 1, now_ms=6)), ([5], [5]))
        for text in ("", "5", "{", '["x", null]'):
            file.write_text(text)
            self.assertEqual(copies_module.made_lately(self.config, self.folder, 1, now_ms=6), [])
        backup_and_prune(self.config, self.folder, 1, now_ms=7)
        self.assertEqual(json.loads(file.read_text()), [7])

    def test_a_copy_is_read_again_only_when_its_files_change(self):
        self.spoiled("whole")
        with patch.object(copies_module, "_checksum", side_effect=copies_module._checksum) as read:
            for now in (6, 7, 8):
                self.assertFalse(due(self.config, self.folder, 1, now_ms=now))
            self.assertEqual(read.call_count, 3)  # once for each account
            ledger = next((self.folder / "copy-0000000000005").glob("*/paper.sqlite3"))
            old = ledger.stat()
            with open(ledger, "r+b") as stream:
                stream.seek(100)
                stream.write(b"xx")
            os.utime(ledger, ns=(old.st_atime_ns, old.st_mtime_ns))  # as if nothing had happened
            self.assertTrue(due(self.config, self.folder, 1, now_ms=9))

    def test_what_a_cut_leaves_is_removed(self):
        backup_and_prune(self.config, self.folder, 1, now_ms=5)
        with patch.object(copies_module.shutil, "rmtree", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            backup_and_prune(self.config, self.folder, 1, now_ms=6)
        self.assertEqual(sorted(os.listdir(self.folder))[1:], [".old-copy-0000000000005", "copy-0000000000006"])
        now = 10**12
        for name, age in ((".paper-backup-abcdefgh", 86_401), (".paper-backup-ijklmnop", 86_399), (".paper-backup-x", 86_401)):
            (self.folder / name).mkdir()
            os.utime(self.folder / name, (now / 1000 - age,) * 2)
        os.symlink(self.home, self.folder / ".old-copy-0000000000001")
        (self.folder / ".old-copy-0000000000002").touch()
        backup_and_prune(self.config, self.folder, 1, now_ms=now)
        self.assertEqual(sorted(os.listdir(self.folder))[1:], [".old-copy-0000000000001", ".old-copy-0000000000002", ".paper-backup-ijklmnop", ".paper-backup-x", f"copy-{now:013d}"])

    def test_copies_of_a_clock_that_was_ahead_go_first(self):
        for now in (1000, 2000, 3000, 10, 20, 30):
            backup_and_prune(self.config, self.folder, 3, now_ms=now)
        self.assertEqual(copies(self.folder), [f"copy-{now:013d}" for now in (10, 20, 30)])

    def test_nothing_is_removed_when_the_new_copy_fails(self):
        backup_and_prune(self.config, self.folder, 1, now_ms=5)
        with patch.object(copies_module, "_check", side_effect=ValueError), self.assertRaises(ValueError):
            backup_and_prune(self.config, self.folder, 1, now_ms=6)
        self.assertEqual(copies(self.folder), ["copy-0000000000005"])

    def test_what_a_configuration_may_ask(self):
        path = self.home / "c.json"
        good = {"folder": str(self.folder), "every_hours": 24, "keep": 7}
        path.write_text(json.dumps(self.config | {"copies": good}))
        self.assertEqual(load_config(path)["copies"], good)
        path.write_text(json.dumps(self.config | {"copies": good, "copy": good}))
        with self.assertRaisesRegex(ServiceError, "^INVALID_CONFIGURATION$"):
            load_config(path)
        for wrong in ({}, [], good | {"x": 1}, good | {"folder": "copies"}, good | {"folder": 1}, good | {"folder": self.config["root"] + "/x"}, good | {"every_hours": 0},
                      good | {"every_hours": 745}, good | {"every_hours": 1.5}, good | {"keep": 0}, good | {"keep": 101}, good | {"keep": True}):
            path.write_text(json.dumps(self.config | {"copies": wrong}))
            with self.subTest(wrong), self.assertRaisesRegex(ServiceError, "^INVALID_CONFIGURATION$"):
                load_config(path)


class CopyProgramTests(unittest.IsolatedAsyncioTestCase):
    setUp, ask, spoiled = CopyTests.setUp, Base.ask, CopyTests.spoiled

    def told(self, account="a"):
        rows = open_accounts(self.config, account)[account][2].notifications(kinds=["BACKUP_DONE", "BACKUP_FAILED"])["notifications"]
        return [(row["kind"], row["level"], row.get("copy") or row.get("code")) for row in rows]

    async def run_for(self, rounds, *, now, disk=None, again=0, memory=0, **plan):
        config = self.config | {"copies": {"folder": str(self.folder), "every_hours": 1, "keep": 2} | plan}
        room, stop, left = Room(config["root"], disk=100, memory=memory), asyncio.Event(), [rounds]
        room.look = lambda: {"memory": memory + 1 if memory else None, "disk": 1000 if disk is None else disk}
        program = PaperService(open_accounts(config), poll_ms=1, readers={}, room=room, clock=lambda: now[0], copies=config)
        real = program._copy

        def copy():
            real()
            left[0] -= 1
            now[0] += now[1]
            if left[0] <= 0:
                stop.set()
        program._copy = copy
        with patch.object(service, "_CHECK_EVERY_S", 0), patch.object(service, "_COPY_AGAIN_S", again):
            await asyncio.wait_for(program.run(stop), 30)
        return program

    async def test_the_program_makes_a_copy_when_it_is_time(self):
        await self.run_for(20, now=[3_600_000, 0])
        self.assertEqual(self.told(), [("BACKUP_DONE", "ORDINARY", "copy-0000003600000")])
        self.assertEqual(self.told("p"), self.told())
        await self.run_for(20, now=[7_199_999, 0])  # another start: the last one is not old enough
        self.assertEqual(len(self.told()), 1)
        await self.run_for(20, now=[7_200_000, 0])
        self.assertEqual(copies(self.folder), ["copy-0000003600000", "copy-0000007200000"])

    async def test_a_copy_that_was_being_made_is_told_at_the_stop(self):
        await self.run_for(1, now=[3_600_000, 0])
        self.assertEqual(len(self.told()), 1)

    async def test_a_failure_is_told_once_and_again_after_it_worked(self):
        self.folder.chmod(0o755)
        await self.run_for(30, now=[3_600_000, 0])
        first = self.told()
        self.assertEqual([row[:2] for row in first], [("BACKUP_FAILED", "CRITICAL")])
        self.folder.chmod(0o700)
        await self.run_for(20, now=[3_600_000, 0])
        await self.run_for(20, now=[7_200_000, 0], disk=227)
        self.assertEqual([row[2] for row in self.told()[1:]], ["copy-0000003600000", "NO_ROOM_FOR_A_COPY"])
        with patch.object(service, "backup_and_prune", side_effect=sqlite3.OperationalError("secret")):
            await self.run_for(20, now=[7_200_000, 0])
        self.assertEqual(self.told()[-1][2], "BACKUP_NOT_WRITTEN")

    async def test_the_disk_is_looked_at_also_when_memory_is_short_and_with_the_size_of_the_ledgers(self):
        await self.run_for(20, now=[3_600_000, 0], disk=227, memory=100)
        self.assertEqual(self.told()[-1][2], "NO_ROOM_FOR_A_COPY")
        path = open_accounts(self.config, "a")["a"][2]._ledger.path / "large"
        path.touch(0o600)
        os.truncate(path, 50 << 20)
        self.addCleanup(path.unlink)
        await self.run_for(20, now=[3_600_000, 0], disk=270)
        self.assertEqual(copies(self.folder), [])
        await self.run_for(20, now=[3_600_000, 0], disk=290)
        self.assertEqual(len(copies(self.folder)), 1)

    async def test_an_account_that_is_busy_is_told_later_and_the_others_once(self):
        real, refused = PaperService.guard, []

        def guard(call, *args, **kw):
            if args[:1] == ("BACKUP_DONE",) and call.__self__._ledger.account == "a" and len(refused) < 3:
                refused.append(1)
                raise service.FeedError("LEDGER_BUSY")
            return real(call, *args, **kw)
        with patch.object(PaperService, "guard", staticmethod(guard)):
            await self.run_for(30, now=[3_600_000, 0])
        self.assertEqual((len(refused), [len(self.told(name)) for name in "abp"]), (3, [1, 1, 1]))

    async def test_an_account_still_busy_at_the_stop_is_told_too(self):
        real, refused = PaperService.guard, []

        def guard(call, *args, **kw):
            if args[:1] == ("BACKUP_DONE",) and call.__self__._ledger.account == "a" and len(refused) < 3:
                refused.append(1)
                raise service.FeedError("LEDGER_BUSY")
            return real(call, *args, **kw)
        with patch.object(PaperService, "guard", staticmethod(guard)):
            await self.run_for(1, now=[3_600_000, 0])
        self.assertEqual((len(refused), [len(self.told(name)) for name in "abp"]), (3, [1, 1, 1]))

    async def test_a_journal_that_goes_away_is_not_a_failure(self):
        """#299 R2 1"""
        path = open_accounts(self.config, "a")["a"][2]._ledger.path
        real = Path.iterdir
        with patch.object(Path, "iterdir", lambda place: [*real(place), *([path / "paper.sqlite3-journal"] if place == path else [])]):
            await self.run_for(20, now=[3_600_000, 0])
        self.assertEqual(self.told(), [("BACKUP_DONE", "ORDINARY", "copy-0000003600000")])

    async def test_what_only_looks_like_a_copy_does_not_keep_the_program_from_making_one(self):
        self.spoiled("ledger damaged", "copy-0000003599999")
        for _ in range(2):  # and again after a restart
            await self.run_for(20, now=[3_600_000, 0], every_hours=744)
        self.assertEqual(self.told(), [("BACKUP_DONE", "ORDINARY", "copy-0000003600000")])
        restored = self.config | {"root": str(self.home / "new")}
        self.assertEqual(restore(restored, self.folder / "copy-0000003600000", now_ms=9)["accounts"], ["a", "b", "p"])

    async def test_a_copy_that_is_spoiled_is_told_and_made_again_once(self):
        """#300 R1 B2"""
        await self.run_for(20, now=[3_600_000, 0])
        for turn in range(2):
            for name in copies(self.folder):
                (self.folder / name).chmod(0o755)
            await self.run_for(30, now=[3_600_001 + turn, 0])
        spoiled = "BACKUP_FAILED", "CRITICAL", "COPY_NOT_WHOLE"
        self.assertEqual(self.told(), [("BACKUP_DONE", "ORDINARY", "copy-0000003600000"), spoiled, ("BACKUP_DONE", "ORDINARY", "copy-0000003600001"), spoiled])
        await self.run_for(20, now=[7_300_000, 0])  # the next interval
        self.assertEqual(self.told()[4:], [("BACKUP_DONE", "ORDINARY", "copy-0000007300000")])

    async def test_who_empties_the_folder_is_told_too(self):
        """#300 R2 6: the record of the copies goes with them."""
        real = service.due

        def emptied(*args, **kw):
            for name in os.listdir(self.folder):
                (shutil.rmtree if (self.folder / name).is_dir() else os.unlink)(self.folder / name)
            return real(*args, **kw)
        with patch.object(service, "due", emptied):
            await self.run_for(60, now=[3_600_000, 1])
        self.assertEqual([row[::2] for row in self.told()], [("BACKUP_DONE", self.told()[0][2]), ("BACKUP_FAILED", "COPY_NOT_WHOLE"), ("BACKUP_DONE", self.told()[2][2]),
                                                             ("BACKUP_FAILED", "COPY_NOT_WHOLE")])

    async def test_the_disk_of_the_copies_counts_too(self):
        real = Room.look
        with patch.object(Room, "look", lambda room: {"memory": None, "disk": 200} if room.root == str(self.folder) else real(room)):
            await self.run_for(20, now=[3_600_000, 0])
        self.assertEqual((self.told()[-1][2], copies(self.folder)), ("NO_ROOM_FOR_A_COPY", []))

    async def test_after_a_failure_it_waits_before_trying_again(self):
        with patch.object(service, "backup_and_prune", side_effect=OSError) as made:
            await self.run_for(30, again=900, now=[3_600_000, 0])
        self.assertEqual(made.call_count, 1)

    async def test_the_protections_do_not_wait_for_a_copy(self):
        gate, rounds = Event(), []

        def slow(*_, **__):
            gate.wait(10)
            return "copy-0000003600000"
        with patch.object(service, "backup_and_prune", side_effect=slow) as made, patch.object(
                PaperService, "_arrange", side_effect=lambda: rounds.append(1) or len(rounds) == 15 and gate.set()):
            await self.run_for(20, now=[3_600_000, 0])
        self.assertGreaterEqual(len(rounds), 20)
        self.assertEqual(made.call_count, len([row for row in self.told() if row[0] == "BACKUP_DONE"]))


class TransferMcpTests(McpTests):
    async def test_a_client_moves_settings_only_where_it_may(self):
        for market, side in (("yes", "yes"), ("no", "no")):
            await self.ask("add_market", market=market, token=f"kalshi.{side}.T", reference={"ticker": "T"})
        await self.ask("create", strategy="s", token="kalshi.yes.T", recipe=RULES | {"market": "yes"}, budget="10", max_quantity="5", max_positions=2)
        document = await self.ask("export_settings")
        self.assertEqual(await self.ask("import_settings", account="z", document=document), "PAPER_DENIED")
        self.grant("strategies", account="z")
        self.assertTrue((await self.ask("import_settings", account="z", document=document))["imported"])
        self.assertEqual(await self.ask("export_settings", account="z"), "PAPER_DENIED")

    async def test_a_client_sees_side_by_side_only_its_own_accounts(self):
        from mcp import Client
        from simmer_master.strategy_paper_mcp import management_server
        async with Client(management_server(self.config, self.grants, "me", clock=lambda: self.now), mode="legacy") as client:
            out = await client.session.call_tool("sm_paper_overview", {})
        self.assertEqual([row["account"] for row in out.structured_content["result"]["accounts"]], ["k"])


for _name in [name for name in dir(McpTests) if name.startswith("test_")]:
    setattr(TransferMcpTests, _name, None)
del McpTests, _name

if __name__ == "__main__":
    unittest.main()
