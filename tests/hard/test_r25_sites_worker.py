"""A real loopback MCP request from the offline JS adapter, never a Site deploy."""
import os
from pathlib import Path
import shutil
import unittest

import anyio

from hard.test_pr16_http import running
from hard.test_r24_private_gateway import app, info


class SitesLoopbackTests(unittest.TestCase):
    def test_worker_calls_real_python_mcp_and_preserves_correlation(self):
        node = shutil.which("node")
        if not node and os.environ.get("SIMMER_REQUIRE_NODE") != "1":
            self.skipTest("Node not installed; R25 CI requires it")
        self.assertIsNotNone(node)
        script = Path(__file__).resolve().parents[2] / "adapters/sites/worker/loopback-proof.mjs"

        async def run():
            async def introspect(token):
                return info() if token == b"fixture-http-token" else None

            async with running(lambda p: app(p, introspect)) as base:
                with anyio.fail_after(10):
                    proc = await anyio.run_process([node, str(script), base.rsplit(":", 1)[1]], check=False)
                self.assertEqual(proc.returncode, 0, proc.stderr.decode())
                self.assertIn(b"provider fixture only", proc.stdout)

        anyio.run(run)
