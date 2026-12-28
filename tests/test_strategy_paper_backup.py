"""Backup and restore of the PAPER ledgers. Offline and synthetic."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
import signal
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import patch

from simmer_master import strategy_paper_backup as module
from simmer_master.execution.paper import _DB, PaperLedger
from simmer_master.strategy_paper_backup import BackupError, backup, restore
from simmer_master.strategy_paper_service import EXIT_CONFIG, EXIT_RUNNING, ServiceError, main, open_accounts, single_instance
from test_strategy_paper import CHEAP, book, branch, cond, recipe


class BackupTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        for name in ("old", "new", "copies"):
            os.mkdir(self.home / name, 0o700)
        account = {"provider": "KALSHI", "opening_cash": "100", "fee_rate": "0", "freshness_ms": 5000}
        self.config = {"version": 1, "mode": "PAPER", "root": str(self.home / "old"), "poll_ms": 1000,
                       "accounts": [account | {"account": "a"}, account | {"account": "b"}]}
        self.moved = self.config | {"root": str(self.home / "new")}
        self.copy = self.home / "copies" / "one"
        self.engine = self.open(self.config)["a"]
        self.engine.arm()
        self.engine.register_market("m", token="tok", provider="KALSHI", reference={"ticker": "T"}, now_ms=1)
        self.engine.create("s", token="tok", recipe=recipe(branch(CHEAP), market="m"), budget="10", max_quantity="5", max_positions=5,
                           stop_loss="0.5", now_ms=1)
        self.engine.change("s", "start", now_ms=1)
        self.step(1), self.step(2)

    @staticmethod
    def open(config):
        return {name: engine for name, (_, _, engine) in open_accounts(config).items()}

    def step(self, second, engine=None, **kw):
        return (engine or self.engine).step(book(second, **kw), now_ms=second * 1000)

    def files(self, name):
        return {str(path.relative_to(self.home)): path.read_bytes() for path in (self.home / name).rglob("*") if path.is_file()}

    def test_the_position_comes_back_and_waits_for_the_operator_and_for_good_books(self):
        before = self.engine.report()
        old = self.files("old")
        made = backup(self.config, self.copy, now_ms=3000)
        self.assertEqual(self.files("old"), old)  # the program's own files are only read
        self.assertEqual([path.name for path in (self.home / "copies").iterdir()], ["one"])
        self.assertEqual({path.stat().st_mode & 0o077 for path in self.copy.rglob("*")} | {self.copy.stat().st_mode & 0o077}, {0})
        self.step(3, bid="0.1")  # after the copy: sold at a loss
        self.assertEqual(self.engine.report()["strategies"][0]["quantity"], "0")

        self.assertEqual(restore(self.moved, self.copy, now_ms=9000), {"backup_ms": 3000, "accounts": ["a", "b"]})
        engine = self.open(self.moved)["a"]
        self.assertEqual(engine.report() | {"armed": True}, before)
        note = engine.events(notices=True)[-1]
        self.assertEqual((note["kind"], note["backup_ms"], note["at_ms"]), ("SERVICE_RESTORED", 3000, 9000))
        found = engine.recover(confirm=False, now_ms=9000)
        self.assertEqual((found["needed"], found["holdings"][0]["quantity"]), (True, "2"))
        engine.recover(confirm=True, now_ms=9000)
        self.assertEqual(engine.incidents()[0]["code"], "UNCLEAN_STOP")
        engine.arm()
        self.assertEqual(self.step(10, engine, bid="0.1")["results"][0]["outcome"][0], "STOP_LOSS")  # protected at once
        self.assertEqual(made["accounts"][0]["account"], "a")
        self.assertEqual(sorted(path.name for path in (self.home / "new").iterdir()), sorted(PaperLedger.folder(name) for name in "ab"))

    def test_a_copy_made_while_the_ledger_is_written_is_one_moment_of_it(self):
        self.engine.create("w", token="tok", recipe=recipe(branch(cond("GT", 0), quantity=1), market="m"), budget="50", max_quantity="1000",
                           max_positions=1000, now_ms=1)
        self.engine.change("w", "start", now_ms=1)
        done = Event()

        def write():
            second = 3
            while not done.is_set() and second < 400:
                self.step(second)
                second += 1
        writer = Thread(target=write)
        writer.start()
        try:
            for number in range(5):
                backup(self.config, self.copy.with_name(str(number)), now_ms=1)  # audited and replayed inside
        finally:
            done.set()
            writer.join()
        self.engine._ledger.audit()

    def test_nothing_existing_is_ever_replaced(self):
        backup(self.config, self.copy, now_ms=1)
        kept = self.files("copies"), self.files("old")
        with self.assertRaisesRegex(BackupError, "^DESTINATION_EXISTS$"):
            backup(self.config, self.copy, now_ms=2)
        with self.assertRaisesRegex(BackupError, "^LEDGER_EXISTS$"):
            restore(self.config, self.copy, now_ms=2)
        self.assertEqual((self.files("copies"), self.files("old")), kept)
        self.assertEqual(len(list((self.home / "old").iterdir())), 2)
        self.open(self.moved | {"accounts": self.config["accounts"][1:]})  # only the second one exists there
        there = self.files("new")
        with self.assertRaisesRegex(BackupError, "^LEDGER_EXISTS$"):
            restore(self.moved, self.copy, now_ms=2)
        self.assertEqual(self.files("new"), there)

    def test_a_failure_half_way_leaves_nothing(self):
        backup(self.config, self.copy, now_ms=1)
        real, calls = module._publish, []

        def publish(scratch, target):
            calls.append(target)
            if len(calls) == 2:
                raise OSError("disk full")
            real(scratch, target)
        with patch.object(module, "_publish", publish), self.assertRaises(OSError):
            restore(self.moved, self.copy, now_ms=2)
        self.assertEqual(list((self.home / "new").iterdir()), [])
        with patch.object(module, "_publish", side_effect=OSError("disk full")), self.assertRaises(OSError):
            backup(self.config, self.copy.with_name("two"), now_ms=1)
        self.assertEqual([path.name for path in (self.home / "copies").iterdir()], ["one"])

    def test_a_damaged_or_foreign_copy_is_refused(self):
        backup(self.config, self.copy, now_ms=1)
        file = self.copy / PaperLedger.folder("a") / _DB
        good = file.read_bytes()
        with sqlite3.connect(file) as con:
            con.execute("UPDATE wallet SET cash='1000'")
        con.close()
        with self.assertRaisesRegex(BackupError, "^BACKUP_DAMAGED$"):
            restore(self.moved, self.copy, now_ms=2)
        file.write_bytes(good)
        for change in ({"opening_cash": "101"}, {"provider": "POLYMARKET"}, {"account": "c"}, {"fee_rate": "0.1"}):
            with self.subTest(change), self.assertRaisesRegex(BackupError, "^BACKUP_OF_ANOTHER_CONFIGURATION$"):
                restore(self.moved | {"accounts": [self.config["accounts"][0] | change, self.config["accounts"][1]]}, self.copy, now_ms=2)
        with self.assertRaisesRegex(BackupError, "^BACKUP_OF_ANOTHER_CONFIGURATION$"):
            restore(self.moved | {"accounts": self.config["accounts"][:1]}, self.copy, now_ms=2)
        manifest = self.copy / "manifest.json"
        kept = json.loads(manifest.read_text())
        first, second = kept["accounts"]
        for wrong in (None, [], {}, {"version": 1}, kept | {"version": 2}, kept | {"version": True}, kept | {"mode": "LIVE"},
                      kept | {"created_ms": "yesterday"}, kept | {"created_ms": 1.5}, {k: v for k, v in kept.items() if k != "created_ms"}, kept | {"accounts": [first, first]},
                      kept | {"accounts": [{k: v for k, v in first.items() if k != "sha256"}, second]}):
            manifest.write_text(json.dumps(wrong) if wrong is not None else "")
            with self.subTest(wrong), self.assertRaisesRegex(BackupError, "^BACKUP_INVALID$"):
                restore(self.moved, self.copy, now_ms=2)
        manifest.write_text(json.dumps(kept | {"accounts": [first | {"events": first["events"] + 1}, second]}))
        with self.assertRaisesRegex(BackupError, "^BACKUP_DAMAGED$"):
            restore(self.moved, self.copy, now_ms=2)
        manifest.write_text(json.dumps(kept))
        file.unlink()
        with self.assertRaisesRegex(BackupError, "^BACKUP_INVALID$"):
            restore(self.moved, self.copy, now_ms=2)
        self.assertEqual(list((self.home / "new").iterdir()), [])

    def test_accounts_that_do_not_add_up_are_not_copied(self):
        for change, undo, code in (
                ("UPDATE ps_strategies SET realized='5' WHERE id='s'", "UPDATE ps_strategies SET realized='0' WHERE id='s'", "ENGINE_RECONCILIATION"),
                ("UPDATE receipts SET chain='x'||chain", "UPDATE receipts SET chain=substr(chain,2)", "receipt chain")):
            with self.engine._ledger._connect() as con:
                con.execute(change)
            with self.subTest(code), self.assertRaisesRegex(ValueError, code):
                backup(self.config, self.copy, now_ms=1)
            self.assertEqual(list((self.home / "copies").iterdir()), [])
            with self.engine._ledger._connect() as con:
                con.execute(undo)
        backup(self.config, self.copy, now_ms=1)

    def test_a_folder_others_can_read_is_refused(self):
        (self.home / "copies").chmod(0o755)
        with self.assertRaises(ValueError):
            backup(self.config, self.copy, now_ms=1)
        self.assertEqual(list((self.home / "copies").iterdir()), [])

    def test_a_copy_others_can_read_or_reached_by_a_link_is_refused(self):
        backup(self.config, self.copy, now_ms=1)
        folder = self.copy / PaperLedger.folder("a")
        for path, wide, good in ((self.copy, 0o750, 0o700), (folder, 0o750, 0o700), (folder / _DB, 0o640, 0o600)):
            path.chmod(wide)
            with self.subTest(path.name), self.assertRaises(ValueError):
                restore(self.moved, self.copy, now_ms=2)
            path.chmod(good)
        for path in (self.copy, folder, folder / _DB):
            aside = self.home / "aside"
            path.rename(aside)
            path.symlink_to(aside)
            with self.subTest(link=path.name), self.assertRaises(ValueError):
                restore(self.moved, self.copy, now_ms=2)
            path.unlink()
            aside.rename(path)
        with patch.object(module.os, "geteuid", return_value=os.geteuid() + 1), self.assertRaisesRegex(BackupError, "^NOT_THE_OWNER"):
            restore(self.moved, self.copy, now_ms=2)
        self.assertEqual(list((self.home / "new").iterdir()), [])

    def killed(self, at):
        """A process that really dies when it is about to put the account number ``at`` in its place."""
        child = os.fork()
        if not child:
            real, calls = module._publish, []

            def publish(scratch, target):
                calls.append(target)
                if len(calls) == at:
                    os.kill(os.getpid(), signal.SIGKILL)
                real(scratch, target)
            try:
                with patch.object(module, "_publish", publish):
                    restore(self.moved, self.copy, now_ms=2)
            finally:
                os._exit(1)
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]), -signal.SIGKILL)

    def test_a_restore_killed_half_way_never_becomes_an_empty_account(self):
        """#271 B1"""
        backup(self.config, self.copy, now_ms=1)
        root = self.home / "new"
        for at in (1, 2):
            with self.subTest(at):
                self.killed(at)
                self.assertEqual(sum(path.name.startswith("paper-v1-") for path in root.iterdir()), at - 1)
                for account in (None, "a", "b"):  # run, recover, request and MCP all open the ledgers here
                    with self.assertRaisesRegex(ServiceError, "^RESTORE_INCOMPLETE$"):
                        open_accounts(self.moved, account)
                with self.assertRaisesRegex(BackupError, "^RESTORE_INCOMPLETE$"):
                    backup(self.moved, self.copy.with_name("half"), now_ms=2)
        restore(self.moved, self.copy, now_ms=3)
        self.assertEqual(sorted(path.name for path in root.iterdir()), sorted(PaperLedger.folder(name) for name in "ab"))
        engines = self.open(self.moved)
        self.assertEqual(engines["a"].report()["strategies"][0]["quantity"], "2")
        self.assertEqual({engine.events()[-1]["kind"] for engine in engines.values()}, {"SERVICE_RESTORED"})

    def test_what_a_killed_restore_did_not_put_there_is_never_removed(self):
        backup(self.config, self.copy, now_ms=1)
        self.killed(2)
        name = next(path for path in (self.home / "new").iterdir() if path.name.startswith("paper-v1-"))
        with sqlite3.connect(name / _DB) as con:
            con.execute("UPDATE ps_engine SET halted=1")
        con.close()
        there = (name / _DB).read_bytes()
        for _ in range(2):
            with self.assertRaisesRegex(BackupError, "^RESTORE_INCOMPLETE$"):
                restore(self.moved, self.copy, now_ms=3)
        self.assertEqual((name / _DB).read_bytes(), there)
        with self.assertRaisesRegex(ServiceError, "^RESTORE_INCOMPLETE$"):
            open_accounts(self.moved)

    def test_an_error_after_the_name_appeared_undoes_it_too(self):
        backup(self.config, self.copy, now_ms=1)
        root, real = self.home / "new", module._sync
        for account in "ab":
            done = []

            def sync(path):
                if not done and Path(path) == root and (root / PaperLedger.folder(account)).exists():
                    done.append(path)
                    raise OSError("disk error")
                real(path)
            with self.subTest(account), patch.object(module, "_sync", sync), self.assertRaises(OSError):
                restore(self.moved, self.copy, now_ms=2)
            self.assertEqual((len(done), list(root.iterdir())), (1, []))

    def test_every_file_is_on_disk_before_its_name_appears(self):
        seen, real, rename = [], module._sync, os.rename

        def sync(path):
            seen.append(Path(path).name)
            real(path)

        def named(old, new):
            seen.append("-> " + Path(new).name)
            rename(old, new)
        with patch.object(module, "_sync", sync), patch.object(module.os, "rename", named):
            backup(self.config, self.copy, now_ms=1)
            self.assertLess({_DB, "manifest.json"}, set(seen[:seen.index("-> one")]))
            seen.clear()
            restore(self.moved, self.copy, now_ms=2)
        mark = seen.index("-> paper-restore.unfinished")
        self.assertEqual(seen[mark - 1:mark + 3], ["paper-restore.unfinished", "-> paper-restore.unfinished", "new", _DB])
        self.assertEqual(seen.count(_DB), 2)

    def test_the_consent_to_recover_from_crashes_is_not_for_a_restore(self):
        """#271 R1-2"""
        backup(self.config, self.copy, now_ms=1)
        restore(self.moved, self.copy, now_ms=2)
        engines = self.open(self.moved)
        with self.assertRaisesRegex(ValueError, "^RESTORED_NEEDS_RECOVER$"):
            engines["a"].recover(confirm=True, automatic=True, now_ms=3)
        engines["a"].note("SERVICE_STARTED", now_ms=3)  # a refused start changes nothing
        with self.assertRaisesRegex(ValueError, "^RESTORED_NEEDS_RECOVER$"):
            engines["a"].recover(confirm=True, automatic=True, now_ms=4)
        self.assertFalse(engines["b"].recover(confirm=True, automatic=True, now_ms=4)["needed"])  # no market: nothing to protect
        self.assertTrue(engines["a"].recover(confirm=True, now_ms=5)["confirmed"])
        engines["a"].note("SERVICE_STARTED", now_ms=6)
        self.assertTrue(engines["a"].recover(confirm=True, automatic=True, now_ms=7)["confirmed"])  # a later crash

    def test_a_write_cut_off_asks_to_recover_first(self):
        """#271 R1-5"""
        file = self.engine._ledger.path / _DB
        child = os.fork()
        if not child:
            con = sqlite3.connect(file)
            con.execute("PRAGMA cache_size=1")
            con.execute("BEGIN IMMEDIATE")
            con.execute("CREATE TABLE big(x)")
            con.executemany("INSERT INTO big VALUES (?)", [("y" * 4000,)] * 300)  # more than the cache: the file has changed
            os.kill(os.getpid(), signal.SIGKILL)
        os.waitpid(child, 0)
        with self.assertRaisesRegex(BackupError, "^RECOVER_FIRST$"):
            backup(self.config, self.copy, now_ms=1)
        self.assertEqual(list((self.home / "copies").iterdir()), [])
        self.open(self.config)
        backup(self.config, self.copy, now_ms=1)

    def test_commands(self):
        for name, value in (("old", self.config), ("new", self.moved)):
            (self.home / (name + ".json")).write_text(json.dumps(value))

        def run(*args):
            with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
                return main(list(args)), out.getvalue() + err.getvalue()
        old, new, copy = str(self.home / "old.json"), str(self.home / "new.json"), str(self.copy)
        with single_instance(self.config["root"]) as mine:  # as while the program runs
            self.assertTrue(mine)
            self.assertEqual(run("backup", "--config", old, "--destination", copy)[0], 0)
        self.assertEqual(run("backup", "--config", old, "--destination", copy), (EXIT_CONFIG, "DESTINATION_EXISTS\n"))
        with single_instance(self.moved["root"]):
            self.assertEqual(run("restore", "--config", new, "--source", copy)[0], EXIT_RUNNING)
        self.assertEqual(run("restore", "--config", new, "--source", copy)[0], 0)
        self.assertEqual(run("recover", "--config", new)[0], 1)
        self.assertEqual(run("recover", "--config", new, "--confirm")[0], 0)
        for wrong in (("backup",), ("restore",), ("status", "--destination", "x"), ("run", "--source", "x")):
            with self.subTest(wrong), self.assertRaises(SystemExit):
                run(wrong[0], "--config", old, *wrong[1:])


if __name__ == "__main__":
    unittest.main()
