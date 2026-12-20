from pathlib import Path
import sys
import unittest
from unittest.mock import patch


class OptionalSimmerTests(unittest.TestCase):
    def test_cold_mcp_handshake_without_simmer(self):
        script = """
import asyncio
import importlib.abc
import os
import socket
import sys

class RejectSimmer(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name.startswith(('simmer_sdk', 'simmer_master.mcp_stdio',
                            'simmer_master.rest_reads', 'simmer_master.adapters.',
                            'simmer_master.execution.native_mcp_relay',
                            'simmer_master.multiprovider.simmer_plugin')):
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
main(['--without-simmer'])
"""
        import anyio
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        root = Path(__file__).resolve().parents[1]
        spec = StdioServerParameters(command=sys.executable, args=["-c", script],
                                     env={"PYTHONPATH": str(root / "src")}, cwd=root)

        async def handshake():
            with anyio.fail_after(15):
                async with stdio_client(spec) as (read, write):
                    async with ClientSession(read, write) as session:
                        result = await session.initialize()
                        self.assertEqual(result.serverInfo.name, "simmer-master-core")
                        self.assertEqual((await session.list_tools()).tools, [])

        anyio.run(handshake)

    def test_reject_mixed_modes_before_loading_legacy(self):
        from simmer_master.multiprovider.stdio import main
        with self.assertRaises(SystemExit) as exc:
            main(["--without-simmer", "--pinned-sdk-sdist", "external"])
        self.assertEqual(exc.exception.code, 2)

    def test_legacy_forwards_args_and_failure_does_not_fall_back(self):
        from simmer_master.multiprovider.stdio import main
        with patch("simmer_master.mcp_stdio.main", side_effect=RuntimeError("unavailable")) as legacy:
            with self.assertRaisesRegex(RuntimeError, "unavailable"):
                main(["--build-sha", "fixture"])
            legacy.assert_called_once_with(["--build-sha", "fixture"])

    def test_plugin_lazy_binds_each_existing_surface(self):
        from simmer_master.multiprovider.simmer_plugin import SIMMER
        cases = [
            ("rest_reads.SimmerRestReads", SIMMER.rest_reads, {"transport": object()}),
            ("adapters.sdk_read.GuardedSdkRouteReads", SIMMER.sdk_reads, {"sdist": Path("fixture")}),
            ("execution.native_mcp_relay.make_native_mcp_relay", SIMMER.native_mcp_relay, {"approved": object()}),
        ]
        for name, binding, options in cases:
            with self.subTest(name=name), patch(f"simmer_master.{name}") as original:
                self.assertIs(binding(**options), original.return_value)
                original.assert_called_once_with(**options)


if __name__ == "__main__":
    unittest.main()
