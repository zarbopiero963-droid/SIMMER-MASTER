"""Backup and restore of the PAPER ledgers. Offline and synthetic."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import signal
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import patch

from simmer_master import strategy_paper_backup as module
from simmer_master.execution.paper import _DB, PaperLedger
from simmer_master.strategy_paper_backup import BackupError, backup, restore
from simmer_master.strategy_paper_service import EXIT_CONFIG, EXIT_RUNNING, ServiceError, main, open_accounts, read_status, single_instance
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

    def closed(self):
        """Whatever stopped a restore, nobody can open an account, so none can be born empty."""
        there = {path: path.read_bytes() for path in (self.home / "new").rglob("*") if path.is_file()}
        for account in (None, "a", "b"):  # run, recover, request and MCP all open the ledgers here
            with self.assertRaisesRegex(ServiceError, "^RESTORE_INCOMPLETE$"):
                open_accounts(self.moved, account)
        with self.assertRaisesRegex(BackupError, "^RESTORE_INCOMPLETE$"):
            backup(self.moved, self.copy.with_name("half"), now_ms=2)
        self.assertEqual(read_status(self.moved["root"], now=1), {"alive": False, "code": "RESTORE_INCOMPLETE"})
        self.assertEqual({path: path.read_bytes() for path in (self.home / "new").rglob("*") if path.is_file()}, there)

    def whole(self, spare=()):
        self.assertEqual(sorted(path.name for path in (self.home / "new").iterdir() if path.name not in spare), sorted(PaperLedger.folder(name) for name in "ab"))
        engines = self.open(self.moved)
        self.assertEqual(engines["a"].report()["strategies"][0]["quantity"], "2")
        self.assertEqual({engine.events()[-1]["kind"] for engine in engines.values()}, {"SERVICE_RESTORED"})

    def test_a_failure_half_way_stays_closed_until_a_restore_succeeds(self):
        backup(self.config, self.copy, now_ms=1)
        real, calls = module._publish, []

        def publish(scratch, target):
            calls.append(target)
            if len(calls) == 2:
                raise OSError("disk full")
            real(scratch, target)
        with patch.object(module, "_publish", publish), self.assertRaises(OSError):
            restore(self.moved, self.copy, now_ms=2)
        self.closed()
        with patch.object(module, "_publish", side_effect=OSError("disk full")), self.assertRaises(OSError):
            backup(self.config, self.copy.with_name("two"), now_ms=1)
        self.assertEqual([path.name for path in (self.home / "copies").iterdir()], ["one"])
        restore(self.moved, self.copy, now_ms=3)
        self.whole()

    def test_a_damaged_copy_never_opens_what_was_closed(self):
        """#271 R2 B1, third proof"""
        backup(self.config, self.copy, now_ms=1)
        backup(self.config, self.copy.with_name("good"), now_ms=1)
        self.killed(2)
        with open(self.copy / PaperLedger.folder("b") / _DB, "ab") as stream:
            stream.write(b"x")
        with self.assertRaisesRegex(BackupError, "^BACKUP_DAMAGED$"):
            restore(self.moved, self.copy, now_ms=2)
        self.closed()
        self.assertEqual(len(list((self.home / "new").glob(".paper-restore-*"))), 1)  # of the dead one, not of this one too
        self.assertEqual(sum(path.name.startswith("paper-v1-") for path in (self.home / "new").iterdir()), 1)  # #271 R3-3: not lost
        restore(self.moved, self.copy.with_name("good"), now_ms=3)
        self.whole()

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
        self.closed()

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
        self.assertFalse(any(path.name.startswith("paper-v1-") for path in (self.home / "new").iterdir()))

    def dying(self, prepare):
        """Restore in a process that really dies where ``prepare(kill)`` makes it."""
        child = os.fork()
        if not child:
            try:
                prepare(lambda: os.kill(os.getpid(), signal.SIGKILL))
                restore(self.moved, self.copy, now_ms=2)
            finally:
                os._exit(0)
        return os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) == -signal.SIGKILL

    def killed(self, at):
        """Dead when it is about to put the account number ``at`` in its place."""
        def prepare(kill):
            real, calls = module._publish, []

            def publish(scratch, target):
                calls.append(target)
                if len(calls) == at:
                    kill()
                real(scratch, target)
            module._publish = publish
        self.assertTrue(self.dying(prepare))

    def test_a_restore_killed_anywhere_never_becomes_an_empty_account(self):
        """#271 B1: before every single operation on the disk, in a first restore and in one that resumes."""
        backup(self.config, self.copy, now_ms=1)
        new = self.home / "new"

        def before(number):
            def prepare(kill):
                left = [number]

                def counted(real):
                    def call(*args, **kw):
                        left[0] -= 1
                        if not left[0]:
                            kill()
                        return real(*args, **kw)
                    return call
                for name in ("open", "rename", "unlink", "mkdir", "rmdir", "fsync"):
                    setattr(os, name, counted(getattr(os, name)))
            return prepare
        for resumed in (False, True):
            seen, number, orphans = {"nothing": 0, "closed": 0, "whole": 0}, 0, 0
            while True:
                number += 1
                if resumed:
                    self.killed(2)
                died = self.dying(before(number))
                if not list(new.iterdir()):
                    seen["nothing"] += 1  # not begun
                elif module.unfinished(new):
                    seen["closed"] += 1
                    if number % 5 == 0 or number < 12:
                        self.closed()
                        mark = (new / "paper-restore.unfinished").read_text()
                        spare = [path.name for path in new.glob(".paper-restore-*") if path.name not in mark]
                        self.assertLessEqual(len(spare), 1)  # dead before it could write its name: no account in it
                        self.assertFalse([path for name in spare for path in (new / name).rglob("*") if path.is_dir()])
                        orphans += len(spare)
                        restore(self.moved, self.copy, now_ms=3)
                        self.assertEqual([path.name for path in new.glob(".paper-restore-*")], spare)
                        self.whole(spare)
                else:
                    seen["whole"] += 1
                    self.whole()
                for path in list(new.iterdir()):
                    shutil.rmtree(path) if path.is_dir() else path.unlink()
                if not died:
                    break
            with self.subTest(resumed=resumed):
                self.assertGreater(orphans, 0)
                self.assertGreater(seen["closed"], 30)
                self.assertLessEqual(seen["nothing"], 0 if resumed else 3)

    def test_what_a_killed_restore_did_not_put_there_is_never_removed(self):
        backup(self.config, self.copy, now_ms=1)
        self.killed(2)
        root = self.home / "new"
        ours = next(path for path in root.iterdir() if path.name.startswith("paper-v1-"))
        other = root / next(PaperLedger.folder(name) for name in "ab" if PaperLedger.folder(name) != ours.name)

        def refused(code):
            def kept():  # all but the working folder of the dead restore
                return {path: data for path, data in self.files("new").items() if ".paper-restore-" not in path}
            there = kept()
            for _ in range(2):
                with self.assertRaisesRegex(BackupError, f"^{code}$"):
                    restore(self.moved, self.copy, now_ms=3)
            self.assertEqual(kept(), there)
            self.closed()
        (ours / "note").write_text("mine")  # #271 R2-6
        refused("RESTORE_INCOMPLETE")
        (ours / "note").unlink()
        good = (ours / _DB).read_bytes()
        with sqlite3.connect(ours / _DB) as con:
            con.execute("UPDATE ps_engine SET halted=1")
        con.close()
        refused("RESTORE_INCOMPLETE")
        (ours / _DB).write_bytes(good)
        other.mkdir(0o700)  # a client that had passed the check before the mark
        with self.assertRaisesRegex(BackupError, "^RESTORE_INCOMPLETE$"):
            restore(self.moved, self.copy, now_ms=3)
        self.assertTrue(other.is_dir())
        other.rmdir()
        other.write_text("x")  # #271 R3-4
        with self.assertRaisesRegex(BackupError, "^RESTORE_INCOMPLETE$"):
            restore(self.moved, self.copy, now_ms=3)
        other.unlink()
        other.mkdir(0o700)
        self.assertEqual((ours / _DB).read_bytes(), good)
        ours.rename(self.home / "first")
        mark = root / "paper-restore.unfinished"
        mark.write_text(json.dumps(json.loads(mark.read_text()) | {"placed": {}}))  # the same, had it died before naming any account
        with self.assertRaisesRegex(BackupError, "^LEDGER_EXISTS$"):
            restore(self.moved, self.copy, now_ms=3)
        self.assertTrue(other.is_dir())
        self.closed()
        other.rename(self.home / "aside")  # what the guide says to do
        restore(self.moved, self.copy, now_ms=3)
        self.whole()

    def test_a_damaged_copy_never_costs_the_last_good_one(self):
        """#272 R1-8: killed after taking back what it had placed, the whole ledger is only in the working folder."""
        backup(self.config, self.copy, now_ms=1)
        good = {path: path.read_bytes() for path in self.copy.glob("paper-v1-*/" + _DB)}
        self.killed(2)

        def prepare(kill):
            real = module._mark
            module._mark = lambda *args: real(*args) if len(args[2]) == 2 else kill()  # everything taken back, nothing placed yet
        self.dying(prepare)
        root = self.home / "new"
        def aside():
            return list(root.glob(".paper-restore-*/undone-*/paper-v1-*/" + _DB))
        self.assertEqual(len(aside()), 1)
        for path in good:
            path.write_bytes(b"x")
        with self.assertRaisesRegex(BackupError, "^BACKUP_DAMAGED$"):
            restore(self.moved, self.copy, now_ms=3)
        self.assertEqual(len(aside()), 1)
        for path, data in good.items():
            path.write_bytes(data)
        restore(self.moved, self.copy, now_ms=4)
        self.assertEqual(list(root.glob(".paper-restore-*")), [])

    def test_a_failure_after_taking_back_keeps_the_whole_copy(self):
        """#272 R2-1: a full disk, not a kill, when the ledger is only in the working folder."""
        for name in ("rmtree", "_mark", "_publish"):
            with self.subTest(name):
                backup(self.config, self.copy, now_ms=1)
                self.killed(2)
                real, calls = {"rmtree": shutil.rmtree}.get(name) or getattr(module, name), []

                def full(*args, **kw):
                    calls.append(args)
                    if len(calls) == {"_mark": 2}.get(name, 1):
                        raise OSError("disk full")
                    return real(*args, **kw)
                with patch.object(shutil if name == "rmtree" else module, name, full), self.assertRaises(OSError):
                    restore(self.moved, self.copy, now_ms=3)
                self.closed()
                kept = [path for path in (self.home / "new").glob(".paper-restore-*/paper-v1-*/" + _DB)]
                self.assertGreaterEqual(len(kept), 2)
                shutil.rmtree(self.copy)  # and then the backup is lost
                for path in kept:
                    con = sqlite3.connect(path)
                    self.assertEqual(con.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                    con.close()
                backup(self.config, self.copy, now_ms=4)
                restore(self.moved, self.copy, now_ms=5)
                self.whole()
                shutil.rmtree(self.copy)
                for path in list((self.home / "new").iterdir()):
                    shutil.rmtree(path)

    def test_what_a_restore_did_not_make_is_never_removed(self):
        """Codex, #181 8161260426: same prefix, or the very form of a working folder; the backup itself can be there."""
        backup(self.config, self.copy, now_ms=1)
        root = self.home / "new"
        source = root / ".paper-restore-aaaaaaaa"
        shutil.copytree(self.copy, source)
        for name in (".paper-restore-", ".paper-restore-mine", ".paper-restore-bbbbbbbb"):
            (root / name / "sub").mkdir(parents=True)
            (root / name / "sub" / "sentinel").write_bytes(os.urandom(64))
        (root / ".paper-restore-file").write_bytes(b"x")
        (root / ".paper-restore-link").symlink_to(self.copy)
        foreign = {path.name for path in root.iterdir()}

        def others():
            return {path: path.is_symlink() and os.readlink(path) or path.is_file() and path.read_bytes()
                    for path in root.rglob("*") if path.relative_to(root).parts[0] in foreign}
        there = others()

        def again():
            self.assertEqual(others(), there)
            for path in list(root.iterdir()):
                if path.name not in foreign:
                    shutil.rmtree(path) if path.is_dir() else path.unlink()
        for used in (self.copy, source):
            restore(self.moved, used, now_ms=2)
            self.whole(foreign)
            again()
            real = module._sync
            for fail in range(1, 40):
                calls = []

                def sync(path):
                    calls.append(path)
                    if len(calls) == fail:
                        raise OSError("disk full")
                    real(path)
                with patch.object(module, "_sync", sync):
                    try:
                        restore(self.moved, used, now_ms=2)
                    except OSError:
                        self.assertEqual(others(), there)
                        if module.unfinished(root):  # not so when only the very last step failed
                            restore(self.moved, used, now_ms=3)
                        done = False
                    else:
                        done = True
                self.whole({path.name for path in root.glob(".paper-restore-*") if not list(path.glob("paper-v1-*"))} | foreign)
                again()
                if done:
                    break
            self.assertTrue(done)
            self.assertGreater(fail, 10)

    def test_a_copy_put_in_a_working_folder_is_not_used_nor_lost(self):
        """#273 R1-3"""
        backup(self.config, self.copy, now_ms=1)
        self.killed(2)
        working, = (self.home / "new").glob(".paper-restore-*")
        shutil.copytree(self.copy, working / "mine")
        there = self.files("new")
        (self.home / "way").symlink_to(self.home / "new")
        for same in (working / "mine", self.home / "new" / ".." / "new" / working.name / "mine", self.home / "way" / working.name / "mine"):
            with self.subTest(same), self.assertRaisesRegex(BackupError, "^SOURCE_IN_WORKING_FOLDER$"):
                restore(self.moved, same, now_ms=3)
        self.assertEqual(self.files("new"), there)
        (working / "mine").rename(self.home / "mine")
        restore(self.moved, self.home / "mine", now_ms=4)
        self.whole()

    def test_a_mark_naming_what_is_not_a_working_folder_is_not_believed(self):
        backup(self.config, self.copy, now_ms=1)
        self.killed(2)
        root = self.home / "new"
        mark = root / "paper-restore.unfinished"
        good = json.loads(mark.read_text())
        (self.home / "victim").mkdir()
        (root / ".paper-restore-bbbbbbbb").symlink_to(self.home / "victim")
        (root / ".paper-restore-cccccccc").write_text("x")
        for name in ("../victim", str(self.home / "victim"), ".", "", 1, None, next(iter(good["placed"])), ".paper-restore-aaaaaaaa/..",
                     ".paper-restore-bbbbbbbb", ".paper-restore-cccccccc"):
            mark.write_text(json.dumps(good | {"scratch": [*good["scratch"], name]}))
            there = self.files("new")
            with self.subTest(name), self.assertRaisesRegex(BackupError, "^RESTORE_INCOMPLETE$"):
                restore(self.moved, self.copy, now_ms=3)
            self.assertEqual(self.files("new"), there)
        self.assertTrue((self.home / "victim").is_dir())

    def test_a_mark_that_cannot_be_read_stays(self):
        """#271 R2-3"""
        backup(self.config, self.copy, now_ms=1)
        self.killed(2)
        mark = self.home / "new" / "paper-restore.unfinished"
        good = mark.read_text()
        mine = json.loads(good)
        name, digest = next(iter(mine["placed"].items()))
        for text in ("[]", "null", "{}", '{"x', json.dumps({name: digest}), json.dumps({"placed": mine["placed"]}), json.dumps(mine | {"more": 1}),
                     json.dumps(mine | {"scratch": {}}), json.dumps(mine | {"scratch": None}), json.dumps(mine | {"placed": []}),
                     *(json.dumps(mine | {"placed": placed}) for placed in ({"other": "0" * 64}, {name: "x"}, {name: 1}))):
            mark.write_text(text)
            with self.subTest(text), self.assertRaisesRegex(BackupError, "^RESTORE_INCOMPLETE$"):
                restore(self.moved, self.copy, now_ms=3)
            self.assertEqual(mark.read_text(), text)
        mark.write_text(good)
        mark.chmod(0o644)
        with self.assertRaisesRegex(BackupError, "^RESTORE_INCOMPLETE$"):
            restore(self.moved, self.copy, now_ms=3)
        mark.chmod(0o600)
        restore(self.moved, self.copy, now_ms=3)
        self.whole()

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
        self.assertEqual(seen[:5], ["paper-restore.unfinished", "new"] + ["paper-restore.unfinished", "-> paper-restore.unfinished", "new"])  # before all the rest
        self.assertEqual(seen.count("-> paper-restore.unfinished"), 2)  # the working folder, then the accounts
        mark = len(seen) - 1 - seen[::-1].index("-> paper-restore.unfinished")
        self.assertEqual(seen[mark - 1:mark + 3], ["paper-restore.unfinished", "-> paper-restore.unfinished", "new", _DB])
        self.assertEqual(seen.count(_DB), 2)
        self.assertEqual(seen[-2:], ["new", "new"])  # the last account, then the end of the mark
        shutil.rmtree(self.home / "new")
        os.mkdir(self.home / "new", 0o700)
        self.killed(2)
        ours = next(path.name for path in (self.home / "new").iterdir() if path.name.startswith("paper-v1-"))
        seen.clear()
        with patch.object(module, "_sync", sync), patch.object(module.os, "rename", named):
            restore(self.moved, self.copy, now_ms=3)
        self.assertEqual(seen.count("-> paper-restore.unfinished"), 2)  # the working folder, then the accounts
        mark = len(seen) - 1 - seen[::-1].index("-> paper-restore.unfinished")
        self.assertEqual(seen[mark - 3:mark], ["-> " + ours, "new", "paper-restore.unfinished"])  # taken back, and on disk, before the new list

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

    def test_a_ledger_in_use_is_busy_not_cut_off(self):
        """#271 R2-4"""
        con = sqlite3.connect(self.engine._ledger.path / _DB)
        self.addCleanup(con.close)
        con.execute("PRAGMA cache_size=1")
        con.execute("BEGIN EXCLUSIVE")
        con.execute("CREATE TABLE big(x)")
        with self.assertRaises(sqlite3.OperationalError) as seen:
            backup(self.config, self.copy, now_ms=1)
        self.assertEqual(seen.exception.sqlite_errorcode & 0xFF, sqlite3.SQLITE_BUSY)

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
        shutil.rmtree(self.home / "new")
        os.mkdir(self.home / "new", 0o700)
        with patch.object(os, "geteuid", return_value=os.geteuid() + 1):  # #271 R3-1
            self.assertEqual(run("restore", "--config", new, "--source", copy), (EXIT_CONFIG, "NOT_THE_OWNER_OF_THE_LEDGERS\n"))
        self.assertEqual(list((self.home / "new").iterdir()), [])  # not even the lock
        for wrong in (("backup",), ("restore",), ("status", "--destination", "x"), ("run", "--source", "x")):
            with self.subTest(wrong), self.assertRaises(SystemExit):
                run(wrong[0], "--config", old, *wrong[1:])


if __name__ == "__main__":
    unittest.main()
