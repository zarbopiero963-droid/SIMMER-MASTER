from pathlib import Path
import sys
import unittest
from unittest.mock import patch


class CoreStartupTests(unittest.TestCase):
    def test_cold_mcp_handshake_without_provider_credentials_or_network(self):
        script = """
import asyncio
import importlib.abc
import os
import socket
import sys

class RejectSimmer(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name.startswith(('simmer_sdk', 'simmer_master.mcp_stdio')):
            raise AssertionError('Unexpected import: ' + name)
sys.meta_path.insert(0, RejectSimmer())
from simmer_master.multiprovider.stdio import main
real_getitem = type(os.environ).__getitem__
def read(env, key):
    if key.startswith(('SIMMER_', 'SIMMER_MASTER_')):
        raise AssertionError('Unexpected credential/config lookup: ' + key)
    return real_getitem(env, key)
type(os.environ).__getitem__ = read
def reject(*a, **k):
    raise AssertionError('Unexpected connection')
socket.socket.connect = socket.socket.connect_ex = socket.create_connection = reject
main(sys.argv[1:])
"""
        import anyio
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        root = Path(__file__).resolve().parents[1]
        async def handshake(options):
            spec = StdioServerParameters(command=sys.executable, args=["-c", script, *options],
                                         env={"PYTHONPATH": str(root / "src")}, cwd=root)
            with anyio.fail_after(15):
                async with stdio_client(spec) as (read, write):
                    async with ClientSession(read, write) as session:
                        result = await session.initialize()
                        self.assertEqual(result.server_info.name, "simmer-master-core")
                        self.assertEqual((await session.list_tools()).tools, [])

        for options in ([], ["--without-simmer"]):
            with self.subTest(options):
                anyio.run(handshake, options)

    def test_the_old_flag_changes_nothing_and_options_of_the_removed_provider_are_refused(self):
        from simmer_master.multiprovider.stdio import main
        for removed in (["--build-sha", "fixture"], ["--without-simmer", "--pinned-sdk-sdist", "external"]):
            with self.subTest(removed), self.assertRaises(SystemExit) as exc, patch("sys.stderr"):
                main(removed)
            self.assertEqual(exc.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
