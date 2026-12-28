"""Offline checks of the public Polymarket reads written for Node."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest


class TestPolymarketPublicNode(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node is required for the public Polymarket fixtures")
    def test_public_fixtures(self):
        root = Path(__file__).resolve().parents[1]
        for name, count in (("polymarket-reference.test.mjs", 10), ("public-stream.test.mjs", 10), ("public-stream-replay.test.mjs", 8)):
            with self.subTest(name=name):
                got = subprocess.run(
                    [shutil.which("node"), "--test", "--test-reporter=tap",
                     str(root / "integrations/polymarket-public" / name)],
                    cwd=root, env={"PATH": os.defpath}, capture_output=True, text=True, timeout=30,
                )
                self.assertEqual(got.returncode, 0, got.stdout + got.stderr)
                self.assertRegex(got.stdout, rf"# pass {count}(?:\r?\n|$)")
