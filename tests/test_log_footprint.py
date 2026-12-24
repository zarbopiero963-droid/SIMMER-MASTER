"""Synthetic local-only tests of bounded metadata inventory."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from simmer_master.ops import product_ops as ops, product_setup as setup


class LogFootprintTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.directory = self.root / "private-sensitive-log-dir"
        self.directory.mkdir(mode=0o700)

    def file(self, name="private-sensitive-name", data=b"private-sensitive-content"):
        p = self.directory / name
        p.write_bytes(data)
        p.chmod(0o600)
        return p

    def inspect(self, limit=1 << 20):
        return ops.inspect_log_footprint(self.directory, max_bytes=limit)

    def cli(self, limit):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = ops.main(["inspect-log-footprint", "--log-dir", str(self.directory),
                             "--max-bytes", str(limit)])
        output = stdout.getvalue() + stderr.getvalue()
        self.assertNotIn("private-sensitive", output)
        self.assertNotIn(str(self.root), output)
        return code, json.loads(output)

    def test_metadata_only_and_cli(self):
        p = self.file()
        q = self.file("another-private-name", b"x")
        sizes = [x.stat() for x in (p, q)]
        original_open = os.open
        def guarded_open(path, flags, *args, **kwargs):
            self.assertTrue(flags & os.O_DIRECTORY)
            return original_open(path, flags, *args, **kwargs)
        with patch.object(os, "open", side_effect=guarded_open), patch.object(
                setup, "_file", side_effect=AssertionError("CONTENT_READ")):
            code, report = self.cli(1 << 20)
        self.assertEqual(code, 0)
        self.assertEqual(report["file_count"], 2)
        self.assertEqual(report["logical_bytes"], sum(s.st_size for s in sizes))
        self.assertEqual(report["allocated_bytes"], sum(s.st_blocks * 512 for s in sizes))
        self.assertEqual(report["footprint_assessment"], "WITHIN_LIMIT")
        self.assertFalse(report["log_contents_read"])
        self.assertFalse(report["atomic_snapshot"])
        self.assertFalse(report["service_started"])
        self.assertEqual(report["provider_calls"], 0)
        self.assertEqual(report["h24"], "NOT_RUN")

    def test_empty(self):
        self.assertEqual(self.inspect(1)["file_count"], 0)

    def test_exact_threshold_and_over(self):
        info = self.file().stat()
        cap = max(info.st_size, info.st_blocks * 512)
        self.assertEqual(self.cli(cap)[0], 0)
        code, report = self.cli(cap - 1)
        self.assertEqual(code, 2)
        self.assertEqual(report["footprint_assessment"], "LIMIT_EXCEEDED")

    def test_sparse_logical_limit(self):
        p = self.file(data=b"")
        with p.open("r+b") as f:
            f.truncate(1 << 24)
        self.assertEqual(self.inspect(1 << 20)["footprint_assessment"], "LIMIT_EXCEEDED")

    def test_bad_limit(self):
        for limit in (0, -1, True, 1 << 63):
            with self.subTest(limit=limit), self.assertRaisesRegex(setup.SetupError, "LOG_THRESHOLD_INVALID"):
                self.inspect(limit)

    def test_bad_file_mode(self):
        self.file().chmod(0o644)
        code, report = self.cli(1 << 20)
        self.assertEqual((code, report.get("mode"), report.get("code")),
                         (2, "BLOCKED", "LOG_ENTRY_NOT_PRIVATE_REGULAR"))

    def test_bad_directory_mode(self):
        self.directory.chmod(0o755)
        code, report = self.cli(1 << 20)
        self.assertEqual((code, report.get("mode")), (2, "BLOCKED"))

    def test_symlink_hardlink_special_subdir_denied(self):
        for kind in ("symlink", "hardlink", "fifo", "directory"):
            with self.subTest(kind=kind):
                p = self.directory / "private-sensitive-name"
                target = self.root / "outside-private"
                target.write_bytes(b"synthetic")
                target.chmod(0o600)
                if kind == "symlink":
                    p.symlink_to(target)
                elif kind == "hardlink":
                    p.hardlink_to(target)
                elif kind == "fifo":
                    os.mkfifo(p, mode=0o600)
                else:
                    p.mkdir(mode=0o700)
                try:
                    code, report = self.cli(100)
                    self.assertEqual(code, 2)
                    self.assertEqual(report["mode"], "BLOCKED")
                finally:
                    if kind == "directory":
                        p.rmdir()
                    else:
                        p.unlink()

    def test_symlink_directory_denied(self):
        link = self.root / "link"
        link.symlink_to(self.directory, target_is_directory=True)
        with self.assertRaises(OSError):
            ops.inspect_log_footprint(link, max_bytes=100)

    def test_entry_limit(self):
        self.file("a")
        self.file("b")
        with patch.object(ops, "_LOG_ENTRY_LIMIT", 1):
            code, report = self.cli(1 << 20)
        self.assertEqual((code, report.get("mode"), report.get("code")),
                         (2, "BLOCKED", "LOG_ENTRY_LIMIT_OR_DUPLICATE"))

    def test_change_between_passes(self):
        p = self.file()
        original = ops._log_snapshot
        def changed(fd, origin):
            result = original(fd, origin)
            p.write_bytes(b"x")
            return result
        with patch.object(ops, "_log_snapshot", side_effect=changed):
            code, report = self.cli(100)
            self.assertEqual(code, 2)
            self.assertEqual(report.get("code"), "LOG_ENTRIES_CHANGED")

    def test_replaced_directory(self):
        self.file()
        original = ops._log_snapshot
        def replaced(fd, origin):
            result = original(fd, origin)
            self.directory.rename(self.root / "old")
            self.directory.mkdir(mode=0o700)
            return result
        with patch.object(ops, "_log_snapshot", side_effect=replaced):
            code, report = self.cli(100)
            self.assertEqual(code, 2)
            self.assertEqual(report["code"], "LOG_DIRECTORY_CHANGED")

    def test_disappearing_entry(self):
        self.file()
        with patch.object(os, "stat", side_effect=FileNotFoundError):
            code, report = self.cli(100)
            self.assertEqual(code, 2)
            self.assertEqual(report["mode"], "BLOCKED")

    def test_owner_device_and_counter_denied(self):
        path = self.file()
        original = os.stat
        info = path.stat()
        attributes = {key: getattr(info, key) for key in
                      ("st_dev", "st_ino", "st_mode", "st_uid", "st_gid", "st_nlink",
                       "st_size", "st_blocks", "st_mtime_ns", "st_ctime_ns")}
        for mutation in ({"st_uid": os.geteuid() + 1}, {"st_dev": info.st_dev + 1},
                         {"st_size": -1}, {"st_blocks": -1}, {"st_size": 1 << 63}):
            def mocked(name, *args, **kwargs):
                if name == path.name and kwargs.get("dir_fd") is not None:
                    return SimpleNamespace(**(attributes | mutation))
                return original(name, *args, **kwargs)
            with self.subTest(mutation=mutation), patch.object(os, "stat", side_effect=mocked):
                code, report = self.cli(100)
                self.assertEqual(code, 2)
                self.assertEqual(report["mode"], "BLOCKED")

    def test_duplicate_inode_denied(self):
        path = self.file("a")
        self.file("b")
        same = path.stat()
        original = os.stat
        def mocked(name, *args, **kwargs):
            if name in ("a", "b") and kwargs.get("dir_fd") is not None:
                return same
            return original(name, *args, **kwargs)
        with patch.object(os, "stat", side_effect=mocked):
            code, report = self.cli(100)
        self.assertEqual(code, 2)
        self.assertEqual(report["code"], "LOG_ENTRY_IDENTITY_DUPLICATE")

    def test_financial_guard_rejects_before_directory(self):
        with patch.object(setup, "_financial_guard", side_effect=setup.SetupError("FINANCIAL_CONFIGURATION_DENIED")), patch.object(setup, "_directory") as access:
            code, report = self.cli(100)
        access.assert_not_called()
        self.assertEqual(code, 2)
        self.assertEqual(report["code"], "FINANCIAL_CONFIGURATION_DENIED")
