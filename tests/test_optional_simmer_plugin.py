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
                        self.assertEqual(result.server_info.name, "simmer-master-core")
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

    def test_enabled_stdio_uses_real_rest_boundary_without_fallback(self):
        import anyio
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from tempfile import TemporaryDirectory

        script = """
import socket
import sys
from unittest.mock import patch
from simmer_master.rest_reads import HttpResponse
from simmer_master.multiprovider.stdio import main

calls = []
def unavailable(method, url, *_args, **_kwargs):
    assert (method, url) == ('GET', 'https://api.simmer.markets/api/sdk/health')
    calls.append(url)
    assert len(calls) == 1
    return HttpResponse(503, {}, b'')

def reject(*a, **k):
    raise AssertionError('Unexpected connection')
socket.socket.connect = socket.socket.connect_ex = socket.create_connection = reject
with patch('simmer_master.rest_reads._provider_https', unavailable):
    main(['--evidence-dir', sys.argv[1], '--build-sha', '1' * 40])
"""
        def spec(directory):
            root = Path(__file__).resolve().parents[1]
            return StdioServerParameters(command=sys.executable, args=["-c", script, directory],
                                         env={"PYTHONPATH": str(root / "src")}, cwd=root)

        async def handshake(directory):
            with anyio.fail_after(15):
                async with stdio_client(spec(directory)) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        self.assertIn("sm_get_health", [tool.name for tool in (await session.list_tools()).tools])
                        result = await session.call_tool("sm_get_health", {})
                        self.assertTrue(result.is_error)
                        self.assertEqual(result.structured_content["error"]["code"], "UPSTREAM_UNAVAILABLE")
                        self.assertNotIn("data", result.structured_content)

        with TemporaryDirectory() as directory:
            anyio.run(handshake, directory)

    def test_real_native_relay_stops_after_unavailable_preflight(self):
        from simmer_master.execution.sim_order import Order
        from simmer_master.multiprovider.simmer_plugin import SIMMER
        from simmer_master.policy import PROVIDER_ORIGIN
        from simmer_master.rest_reads import HttpResponse, ProviderError
        from unittest.mock import Mock

        read = Mock(return_value=HttpResponse(503, {}, b""))
        dispatch = Mock(side_effect=AssertionError("Unapproved write"))
        approved = Order.parse({"market_id": "offline", "side": "yes", "action": "buy",
                                "amount": "1", "venue": "sim", "dry_run": False,
                                "idempotency_key": "test-key-not-real"})
        relay = SIMMER.native_mcp_relay(approved=approved, agent="fixture-agent", read=read,
                                       dispatch=dispatch)
        with self.assertRaises(ProviderError) as failure:
            relay(method="GET", url=PROVIDER_ORIGIN + "/api/sdk/agents/me")
        self.assertEqual(failure.exception.code, "BLOCKED_PROVIDER_CONTRACT")
        with self.assertRaises(ProviderError) as denied:
            relay(method="POST", url=PROVIDER_ORIGIN + "/api/sdk/trade", body={})
        self.assertEqual(denied.exception.code, "BLOCKED_AUTHORIZATION")
        read.assert_called_once_with("/api/sdk/agents/me", {})
        dispatch.assert_not_called()

    def test_real_sdk_binding_rejects_bad_pin_without_rest_fallback(self):
        from simmer_master.adapters.sdk_read import SDKGuardError
        from simmer_master.multiprovider.simmer_plugin import SIMMER
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            archive = Path(directory, "not-the-sdk.tar.gz")
            archive.write_bytes(b"synthetic invalid archive")
            with patch("simmer_master.rest_reads._provider_https",
                       side_effect=AssertionError("Unexpected REST fallback")) as transport:
                with self.assertRaisesRegex(SDKGuardError, "does not match the pinned"):
                    SIMMER.rest_reads(pinned_sdk_sdist=archive)
                transport.assert_not_called()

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
