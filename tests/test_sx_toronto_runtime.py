"""No provider calls: synthetic HTTP transport, real MCP STDIO framing."""
import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from simmer_master.multiprovider import sx_toronto_runtime as tor
from simmer_master.multiprovider.sx_mcp import build_isolated_registry
from simmer_master.multiprovider.sx_v3_read import ORIGIN, ReadError

KEY = "synthetic-only-test-key"
PROXY = "0x" + "1" * 40
SAFE = "0x" + "2" * 40
MARKET = "0x" + "a" * 64


def reply(data):
    return 200, json.dumps({"status": "success", "data": data}).encode()


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.meta = {"chainId": 79479957, "domain": {"chainId": 79479957}}
        self.proxy = {"obv3ProxyWalletAddress": PROXY, "multisigSafeAddress": SAFE, "deployed": True}
        interval = patch.object(tor, "_MIN_INTERVAL_SECONDS", 0)
        interval.start()
        self.addCleanup(interval.stop)

    def request(self, url, key):
        self.calls.append((url, key))
        path = url.removeprefix(ORIGIN)
        if path == "/metadata/obv3":
            return reply(self.meta)
        if path == "/user/proxy":
            return reply(self.proxy)
        if path == "/sports":
            return reply([])
        if path.startswith("/markets/active?"):
            return reply({"markets": []})
        if path.startswith("/orders-v3/odds/best?"):
            return reply({"bestOdds": []})
        if path == "/user/balance-v3":
            return reply({"balances": []})
        if path == f"/user/multisig/{SAFE}/info":
            return reply({"safeAddress": SAFE, "owners": [PROXY], "threshold": 1, "pendingTransaction": None})
        raise AssertionError(path)

    def config(self, tmp):
        directory = Path(tmp) / "toronto"
        directory.mkdir(mode=0o700)
        path = directory / "read.env"
        path.write_text(f"# comment\n{tor.KEY}={KEY}\n{tor.PROXY}={PROXY}\n")
        path.chmod(0o600)
        return path

    def test_load_no_ambient_and_fail_closed_files(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {tor.KEY: "ambient"}):
            path = self.config(tmp)
            self.assertEqual(tor.load_read_env(path), tor.ReadConfig(KEY, PROXY))
            self.assertNotIn(KEY, repr(tor.load_read_env(path)))
            for key, pin in ((KEY, ""), (f'"{KEY}"', "''"), (f"'{KEY}'", f'"{PROXY}"')):
                path.write_text(f"{tor.KEY}={key}\n{tor.PROXY}={pin}\n")
                self.assertEqual(tor.load_read_env(path), tor.ReadConfig(KEY, PROXY if PROXY in pin else None))
            alias = Path(tmp) / "link"
            alias.symlink_to(path.parent, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, "UNSAFE"):
                tor.load_read_env(alias / "read.env")
            path.chmod(0o640)
            with self.assertRaisesRegex(ValueError, "UNSAFE"):
                tor.load_read_env(path)
            path.chmod(0o600)
            path.parent.chmod(0o750)
            with self.assertRaisesRegex(ValueError, "UNSAFE"):
                tor.load_read_env(path)
            path.parent.chmod(0o700)
            for raw in (f"{tor.KEY}=main\\nkey", f"{tor.KEY}=a\n{tor.KEY}=b",
                        "MAINNET_API_KEY=secret", f"{tor.KEY}=\"{KEY}\'", f"{tor.KEY}=a\n{tor.PROXY}=bad"):
                path.write_text(raw)
                with self.assertRaisesRegex(ValueError, "INVALID"):
                    tor.load_read_env(path)
            path.rename(path.parent / "moved")
            path.symlink_to(path.parent / "moved")
            with self.assertRaisesRegex(ValueError, "UNSAFE"):
                tor.load_read_env(path)

    def test_exact_published_tools_and_wallet_scope(self):
        public = build_isolated_registry(**tor._binding(None, self.request))
        self.assertEqual(len(public.tools()), 12)
        self.assertTrue(all(key is None for _, key in self.calls))
        registry = build_isolated_registry(**tor._binding(tor.ReadConfig(KEY, PROXY), self.request))
        self.assertEqual(len(registry.tools()), 25)
        self.assertFalse(any(fragment in name for name in registry.dispatch
                             for fragment in ("cancel", "register", "single_fixture", "rfq_qa", "write", "transfer")))
        market = registry.dispatch["sm_sx_get_active_markets"](sportIds=[5, 6], liveOnly=False)
        self.assertEqual(market["source"], "TORONTO_HTTPS_GET")
        self.assertEqual(self.calls[-1], (ORIGIN + "/markets/active?sportIds=5%2C6&liveOnly=false", None))
        registry.dispatch["sm_sx_get_best_odds_v3"](marketHashes=MARKET)
        self.assertEqual(self.calls[-1], (ORIGIN + "/orders-v3/odds/best?marketHashes=" + MARKET, KEY))
        status = registry.dispatch["sm_sx_toronto_wallet_status"]()
        self.assertEqual(status, {"proxyDeployed": True, "safePresent": True, "threshold": 1,
                                  "signerCount": 1, "pendingState": "NONE"})
        self.assertNotIn(PROXY, str(status))
        self.assertNotIn(SAFE, str(status))
        self.assertFalse(registry.accepts("sm_sx_get_user_balance_v3", "inputSchema", {"account": SAFE}))
        self.assertFalse(registry.accepts("sm_sx_toronto_wallet_status", "inputSchema", {"safeAddress": SAFE}))

    def test_chain_mismatch_blocks_before_secret_contact(self):
        self.meta["domain"]["chainId"] = 4162
        with self.assertRaisesRegex(ReadError, "CHAIN_MISMATCH"):
            tor._binding(tor.ReadConfig(KEY), self.request)
        self.assertEqual(self.calls, [(ORIGIN + "/metadata/obv3", None)])

    def test_mismatching_owner_and_later_changed_safe(self):
        with self.assertRaisesRegex(ReadError, "IDENTITY_MISMATCH"):
            tor._binding(tor.ReadConfig(KEY, SAFE), self.request)
        self.assertEqual([url for url, _ in self.calls], [ORIGIN + "/metadata/obv3", ORIGIN + "/user/proxy"])
        registry = build_isolated_registry(**tor._binding(tor.ReadConfig(KEY, PROXY), self.request))
        self.proxy["multisigSafeAddress"] = None
        with self.assertRaisesRegex(ReadError, "WALLET_CHANGED"):
            registry.dispatch["sm_sx_toronto_wallet_status"]()
        self.assertEqual(self.calls[-1], (ORIGIN + "/user/proxy", KEY))

    def test_transport_refuses_malformed_foreign_mutative_or_query_overrides(self):
        get = tor._transport(tor._PUBLIC, [tor.threading.Lock(), 0.0, 0.0], self.request)
        for url in (ORIGIN + "/sports?#", ORIGIN + ".invalid/sports", ORIGIN + "/sports/../user/proxy",
                    ORIGIN + "/%73ports", ORIGIN + "/orders-v3", "http://api.toronto.sx.bet/sports",
                    "https://api.sx.bet/sports", ORIGIN + "/user/proxy"):
            with self.assertRaisesRegex(ReadError, "ROUTE_DENIED"):
                get(url, ())
        with self.assertRaisesRegex(ReadError, "QUERY_TOO_LARGE"):
            get(ORIGIN + "/sports", (("query", "x" * 17000),))
        self.assertEqual(self.calls, [])

    def test_curl_secret_stdin_only_and_http_error_body_discarded(self):
        popen = tor.subprocess.Popen
        try:
            def fixture(args, **kw):
                self.assertEqual(args[:4], ["/usr/bin/curl", "-q", "--config", "-"])
                self.assertNotIn(KEY, " ".join(args))
                self.assertNotIn("--insecure", args)
                self.assertNotIn("--location", args)
                self.assertNotIn("--retry", args)
                self.assertIn("=https", args)
                self.assertEqual(kw["env"], {"LC_ALL": "C"})
                self.assertEqual(args[-2:], ["--url", ORIGIN + "/user/proxy"])
                source = f"import sys; assert sys.stdin.read() == {('header = ' + chr(34) + 'x-sx-api-key: ' + KEY + chr(34) + chr(10))!r}; print('private-body'); print('403')"
                return popen([sys.executable, "-c", source], **kw)
            with patch.object(tor.subprocess, "Popen", fixture):
                self.assertEqual(tor._curl_get(ORIGIN + "/user/proxy", KEY), (403, b"", None))
        finally:
            self.assertIs(tor.subprocess.Popen, popen)

    def test_rate_limit_blocks_further_network_without_resending(self):
        def limited(url, key):
            self.calls.append((url, key))
            return 429, b"", 120
        gate = [tor.threading.Lock(), 0.0, 0.0]
        public = tor._transport(tor._PUBLIC, gate, limited)
        scoped = tor._transport(tor._SCOPED, gate, self.request, KEY)
        self.assertEqual(public(ORIGIN + "/sports", ()), (429, b""))
        self.assertEqual(scoped(ORIGIN + "/user/balance-v3", ()), (429, b""))
        self.assertEqual(self.calls, [(ORIGIN + "/sports", None)])
        self.assertEqual(tor._retry_delay(b"120"), 120)
        self.assertEqual(tor._retry_delay(b""), tor._DEFAULT_RATE_LIMIT_SECONDS)

    def test_fresh_mcp_stdio_sessions_after_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = self.config(tmp)
            script = """
import json
from simmer_master.multiprovider import sx_toronto_runtime as tor
tor._MIN_INTERVAL_SECONDS = 0
def response(url, key):
    if url.endswith("/metadata/obv3"):
        assert key is None
        data = {"chainId": 79479957, "domain": {"chainId": 79479957}}
    elif url.endswith("/user/proxy"):
        assert key == "synthetic-only-test-key"
        data = {"obv3ProxyWalletAddress": "0x" + "1" * 40, "deployed": True}
    elif url.endswith("/user/balance-v3"):
        assert key == "synthetic-only-test-key"
        data = {"balances": []}
    else:
        raise AssertionError("Unexpected call")
    return 200, json.dumps({"status": "success", "data": data}).encode()
tor._curl_get = response
raise SystemExit(tor.main())
"""
            async def probe():
                args = StdioServerParameters(command=sys.executable, args=["-c", script, "--read-env", str(file)],
                                             env={"PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")})
                for _ in range(2):
                    async with stdio_client(args) as (read, write):
                        async with ClientSession(read, write) as session:
                            init = await session.initialize()
                            self.assertEqual(init.server_info.name, "simmer-master-sx-toronto-read")
                            self.assertEqual(len((await session.list_tools()).tools), 25)
                            result = await session.call_tool("sm_sx_get_user_balance_v3", {})
                            self.assertEqual(result.structured_content["data"], {"balances": []})
                            result = await session.call_tool("sm_sx_get_user_balance_v3", {"account":"wrong"})
                            self.assertTrue(result.is_error)
                            self.assertNotIn(KEY, str(result))
                            result = await session.call_tool("sm_sx_submit_order", {})
                            self.assertTrue(result.is_error)
            asyncio.run(probe())
