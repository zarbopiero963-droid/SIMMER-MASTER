"""Offline fixture checks for the Agent37 SIM chat extension."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest


class TestAgent37SimChat(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node is required for the Agent37 bridge fixtures")
    def test_scoped_bridge_fixtures(self):
        root = Path(__file__).resolve().parents[1]
        for name, count in (("extended.test.mjs", 5), ("universal.test.mjs", 20)):
            with self.subTest(name=name):
                got = subprocess.run(
                    [shutil.which("node"), "--test", "--test-reporter=tap",
                     str(root / "integrations/agent37-sim-chat" / name)],
                    cwd=root, env={"PATH": os.defpath}, capture_output=True, text=True, timeout=30,
                )
                self.assertEqual(got.returncode, 0, got.stdout + got.stderr)
                self.assertRegex(got.stdout, rf"# pass {count}(?:\r?\n|$)")
