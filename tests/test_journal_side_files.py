"""The file check must not mistake a side file that SQLite just removed for an attack."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import os
import stat
import unittest
from unittest.mock import patch

from simmer_master.ops.replay_worker import ReplayWorker
from simmer_master.sim_catalog_book_archive import SimCatalogBookArchive
from simmer_master.sim_catalog_history_store import SimCatalogHistoryStore, _NAME as HISTORY
from simmer_master.storage import journal
from simmer_master.storage.journal import DB, JournalDenied, side_file, verify_files


class SideFileTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for suffix in ("", "-wal"):
            (self.root / (DB + suffix)).touch(mode=0o600)

    def seen_as(self, suffix, **changes):
        """lstat answers for one file as it does when that file is unlinked meanwhile."""
        real, target = Path.lstat, self.root / (DB + suffix)

        def lstat(path):
            info = real(path)
            if path != target:
                return info
            return SimpleNamespace(**({"st_mode": info.st_mode, "st_nlink": info.st_nlink} | changes))
        return patch.object(Path, "lstat", lstat)

    def test_a_side_file_removed_meanwhile_counts_as_absent(self):
        with self.seen_as("-wal", st_nlink=0):
            verify_files(self.root)

    def test_every_store_opens_while_a_side_file_disappears(self):
        stores = (
            ("offline-replay.sqlite3", lambda root: ReplayWorker(root, create=True), lambda store: store.connect()),
            (HISTORY, SimCatalogHistoryStore, lambda store: closing(store._connect())),
            ("sim-catalog-book.sqlite3", SimCatalogBookArchive, lambda store: closing(store._connect())),
        )
        for name, create, connect in stores:
            with self.subTest(name), TemporaryDirectory() as folder:
                root = Path(folder).resolve() / "private"
                root.mkdir(mode=0o700)
                store = create(root)
                side = root / (name + "-journal")
                real = Path.lstat

                def unlinked_during(path, *, gone=side):
                    info = real(path)
                    if path == gone:  # described once by the call, already unlinked
                        gone.unlink()
                        return os.stat_result((*info[:3], 0, *info[4:]))
                    return info

                def unlinked_before(path, *, gone=side):
                    if path == gone:
                        gone.unlink(missing_ok=True)
                    return real(path)

                def unlinked_after(path, *, gone=side):
                    info = real(path)
                    if path == gone:  # alive when described, removed right after
                        gone.unlink()
                    return info
                for vanishing in (unlinked_during, unlinked_before, unlinked_after):
                    side.touch(mode=0o600)
                    with patch.object(Path, "lstat", vanishing), connect(store):
                        pass
                side.touch(mode=0o644)
                side.chmod(0o644)
                with self.assertRaises(ValueError), connect(store):
                    pass

    def test_windows_keeps_the_strict_answer(self):
        wal = self.root / (DB + "-wal")
        with self.seen_as("-wal", st_nlink=0):
            self.assertIsNone(side_file(wal))
            with patch.object(journal, "os", SimpleNamespace(name="nt")):
                self.assertEqual(side_file(wal).st_nlink, 0)

    def test_the_database_itself_must_still_exist(self):
        with self.seen_as("", st_nlink=0), self.assertRaises(JournalDenied):
            verify_files(self.root)

    def test_other_unsafe_side_files_are_still_refused(self):
        with self.seen_as("-wal", st_nlink=0, st_mode=stat.S_IFLNK | 0o777), self.assertRaises(JournalDenied):
            verify_files(self.root)
        wal = self.root / (DB + "-wal")
        wal.chmod(0o640)
        with self.assertRaises(JournalDenied):
            verify_files(self.root)
        wal.chmod(0o600)
        os.link(wal, self.root / "second")
        with self.assertRaises(JournalDenied):
            verify_files(self.root)


if __name__ == "__main__":
    unittest.main()
