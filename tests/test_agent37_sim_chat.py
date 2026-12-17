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
        for name, count in (("extended.test.mjs", 5), ("universal.test.mjs", 41), ("public-stream.test.mjs", 10), ("bridge-profiles.test.mjs", 5), ("public-stream-replay.test.mjs", 8)):
            with self.subTest(name=name):
                got = subprocess.run(
                    [shutil.which("node"), "--test", "--test-reporter=tap",
                     str(root / "integrations/agent37-sim-chat" / name)],
                    cwd=root, env={"PATH": os.defpath}, capture_output=True, text=True, timeout=30,
                )
                self.assertEqual(got.returncode, 0, got.stdout + got.stderr)
                self.assertRegex(got.stdout, rf"# pass {count}(?:\r?\n|$)")

    def test_preflight_sdk_http_allowlist(self):
        from runpy import run_path
        root = Path(__file__).resolve().parents[1]
        allowed = run_path(str(root / "integrations/agent37-sim-chat/preflight-python.py"))["allowed"]
        base = "https://api.simmer.markets/api/sdk/"
        for route in ("agents/me", "positions"):
            self.assertTrue(allowed("GET", base + route, None))
        # PR #96: briefing has no established effect-free provider contract,
        # so the fixed preflight interpreter withholds it (deny by default).
        for method, url, body in (
            ("GET", base + "briefing", None),
            ("POST", base + "positions", None),
            ("GET", base + "trade", None),
            ("GET", base + "positions?venue=polymarket", None),
            ("GET", "https://api.simmer.markets.invalid/api/sdk/positions", None),
            ("GET", base + "positions", "body"),
        ):
            self.assertFalse(allowed(method, url, body))
