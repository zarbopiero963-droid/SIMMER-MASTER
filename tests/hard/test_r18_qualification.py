from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from simmer_master.ops.qualification import qualify


class RecoveryQualificationTests(unittest.TestCase):
    def test_isolated_recovery_and_teardown(self):
        with tempfile.TemporaryDirectory() as parent:
            sentinel = Path(parent, "unrelated kept")
            sentinel.write_bytes(b"untouched")
            result = qualify(parent)
            self.assertEqual(result["provenance"], "synthetic_offline")
            self.assertEqual(result["duplicate_slots"], 0)
            self.assertEqual(result["receipts"], 2)
            self.assertTrue(result["scratch_removed"])
            self.assertEqual(list(Path(parent).iterdir()), [sentinel])
            self.assertEqual(sentinel.read_bytes(), b"untouched")

    def test_fixture_teardown_when_qualification_errors(self):
        with tempfile.TemporaryDirectory() as parent:
            with patch("simmer_master.ops.qualification.snapshot", side_effect=OSError("test I/O failure")):
                with self.assertRaisesRegex(OSError, "test I/O failure"):
                    qualify(parent)
            self.assertEqual(list(Path(parent).iterdir()), [])


    def test_snapshot_larger_than_restore_limit_is_never_published(self):
        with tempfile.TemporaryDirectory() as parent:
            with patch("simmer_master.ops.rollback.MAX_SNAPSHOT", 1024):
                with self.assertRaisesRegex(ValueError, "Snapshot exceeds limit"):
                    qualify(parent)
            self.assertEqual(list(Path(parent).iterdir()), [])
