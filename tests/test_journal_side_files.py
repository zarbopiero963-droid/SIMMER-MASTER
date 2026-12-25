"""The file check must not mistake a side file that SQLite just removed for an attack."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import os
import stat
import unittest
from unittest.mock import patch

from simmer_master.storage.journal import DB, JournalDenied, verify_files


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
