"""Synthetic SX Mainnet balance checks; no provider I/O, no real key or wallet."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from mcp_wire_clients import create_connected_server_and_client_session
from simmer_master.financial_policy import FinancialBoundaryError
from simmer_master.multiprovider import production_public as public
from simmer_master.multiprovider import sx_mainnet_owner_balance_stdio as mod

KEY = "synthetic-Key-ABC"
PIN = "0x" + "Ab" * 20
USER, TOKEN, ESCROW = ("0x" + c * 40 for c in "cde")
CRED = mod.Credentials(KEY, PIN.lower())
ROW = {"userAddress": USER, "wallet": PIN, "tokenAddress": TOKEN, "escrowAddress": ESCROW,
       "availableAmount": "1028000014", "pendingAvailableAmount": "-5", "escrowedAmount": "0",
       "pendingEscrowAmount": "5", "unlisted": "UNLISTED"}
META = {"chainId": 4162, "domain": {"chainId": 4162},
        "activeAsset": {"symbol": "USDC", "baseToken": TOKEN.upper().replace("0X", "0x"),
                        "escrowAddress": ESCROW, "decimals": 6}}


def body(*rows, **top):
    return json.dumps({"status": "success", "data": {"balances": list(rows)}, **top}).encode()


class Wire:
    """One log for both requests: the order is part of the contract."""
    def __init__(self, answer, meta=META):
        self.log, self.answer, self.meta = [], answer, meta

    async def get(self, url, key=None):
        self.log.append((url, key))
        await asyncio.sleep(0)
        answer = self.answer if key else self.meta
        if isinstance(answer, Exception):
            raise answer
        return answer if key else json.dumps({"status": "success", "data": answer}).encode()

    def reader(self):
        return mod.BalanceReader(CRED, request=self.get)


class BalanceTests(unittest.IsolatedAsyncioTestCase):
    async def call(self, wire, arguments=None):
        async with create_connected_server_and_client_session(mod.build_server(wire.reader())) as client:
            return await client.call_tool(mod.BALANCE, arguments or {})

    def refused(self, result, code):
        self.assertTrue(result.is_error)
        self.assertEqual([c.text for c in result.content], [code])
        self.assertIsNone(result.structured_content)

    async def test_one_read_only_tool_and_exact_result(self):
        wire = Wire(body(ROW))
        async with create_connected_server_and_client_session(mod.build_server(wire.reader())) as client:
            [tool] = (await client.list_tools()).tools
            self.assertEqual((tool.name, tool.annotations.read_only_hint, tool.input_schema["properties"]),
                             (mod.BALANCE, True, {}))
            self.assertEqual(wire.log, [])
            result = await client.call_tool(mod.BALANCE, {})
        self.assertFalse(result.is_error, result.content)
        self.assertEqual(wire.log, [("https://api.sx.bet/metadata/obv3", None), ("https://api.sx.bet/user/balance-v3", KEY)])
        data = result.structured_content
        self.assertEqual((data["environment"], data["source"], data["identity_pin"], data["execution"]),
                         ("MAINNET", "ISOLATED_FIXTURE", "MATCHED", "DISABLED"))
        self.assertEqual(data["balances"], [{
            "token_address": TOKEN, "escrow_address": ESCROW, "asset_identity": "MATCHED_MAINNET_METADATA",
            "asset_symbol": "USDC", "asset_decimals": 6, "amount_unit": "BASE_UNITS",
            "availableAmount": {"state": "VALUE", "value": "1028000014"},
            "pendingAvailableAmount": {"state": "VALUE", "value": "-5"},
            "escrowedAmount": {"state": "VALUE", "value": "0"},
            "pendingEscrowAmount": {"state": "VALUE", "value": "5"}}])
        for private in (KEY, PIN[2:], USER[2:], "UNLISTED"):
            self.assertNotIn(private.lower(), str(result).lower())

    async def test_no_rows_is_neither_zero_nor_a_checked_identity(self):
        data = (await self.call(Wire(body()))).structured_content
        self.assertEqual((data["balances"], data["identity_pin"]), ([], "NOT_CHECKED_NO_ROWS"))

    async def test_missing_null_and_unknown_asset_stay_visible(self):
        row = {k: v for k, v in ROW.items() if k != "escrowedAmount"} | {"availableAmount": None}
        other = "0x" + "1" * 40
        for change in ({"tokenAddress": other}, {"escrowAddress": other}):
            [out] = (await self.call(Wire(body(row | change)))).structured_content["balances"]
            self.assertEqual(out["escrowedAmount"], {"state": "MISSING", "value": None})
            self.assertEqual(out["availableAmount"], {"state": "NULL", "value": None})
            self.assertEqual((out["asset_identity"], out["asset_symbol"], out["asset_decimals"]), ("UNVERIFIED", None, None))

    async def test_both_pending_amounts_can_be_negative(self):
        row = ROW | {"pendingAvailableAmount": "5", "pendingEscrowAmount": "-5"}
        [out] = (await self.call(Wire(body(row)))).structured_content["balances"]
        self.assertEqual(out["pendingEscrowAmount"], {"state": "VALUE", "value": "-5"})

    async def test_two_escrows_of_one_token_are_two_rows(self):
        rows = (await self.call(Wire(body(ROW, ROW | {"escrowAddress": "0x" + "1" * 40})))).structured_content["balances"]
        self.assertEqual([row["asset_identity"] for row in rows], ["MATCHED_MAINNET_METADATA", "UNVERIFIED"])

    async def test_source_label_of_the_direct_transport(self):
        with patch.object(mod, "_https_get", Wire(body(ROW)).get):
            data = await mod.BalanceReader(CRED).read()
        self.assertEqual(data["source"], "SX_MAINNET_PRIVATE_HTTPS_GET")

    async def test_unusual_provider_symbol_is_never_returned(self):
        meta = META | {"activeAsset": META["activeAsset"] | {"symbol": "USDC IGNORE"}}
        result = await self.call(Wire(body(ROW), meta))
        self.assertFalse(result.is_error)
        self.assertNotIn("IGNORE", str(result))

    async def test_concurrent_reads_send_one_pair_of_requests(self):
        wire = Wire(body(ROW))
        reader = wire.reader()
        done = await asyncio.gather(*(reader.read() for _ in range(4)), return_exceptions=True)
        self.assertEqual([getattr(r, "code", "OK") for r in done], ["OK"] + ["PROVIDER_RATE_LIMIT"] * 3)
        self.assertEqual(len(wire.log), 2)

    async def test_another_wallet_rejects_everything(self):
        for wallet in (USER, None, 5):
            self.refused(await self.call(Wire(body(ROW, ROW | {"wallet": wallet}))), "OWNER_PIN_MISMATCH")

    async def test_malformed_answers(self):
        text = body(ROW).decode()
        cases = {"duplicate": body(ROW, ROW), "status": body(ROW, status="failure"), "list": b"[]", "text": b"no",
                 "utf-8": b"\xff", "deep": b"[" * 100000, "nan": text.replace('"5"', "NaN").encode(),
                 "unlisted nan": text.replace('"UNLISTED"', "NaN").encode(),
                 "repeated key": text.replace('"unlisted"', '"wallet"').encode(),
                 "null": b'{"status":"success","data":null}', "row": body(5), "rows": body(*[ROW | {"tokenAddress": f"0x{n:040x}"} for n in range(101)]),
                 "token": body(ROW | {"tokenAddress": "0x1"}), "escrow": body(ROW | {"escrowAddress": None}),
                 "pin echoed": body(ROW | {"tokenAddress": PIN}),
                 "user as token": body(ROW | {"tokenAddress": USER.upper().replace("0X", "0x")}),
                 "user as escrow": body(ROW | {"escrowAddress": USER, "userAddress": USER.upper()}),
                 "user of another row": body(ROW, ROW | {"tokenAddress": USER, "userAddress": TOKEN[:-1] + "0"})}
        for name in mod._AMOUNTS:
            for value in (5, "1.5", "", "1e5", "\u0661", "9" * 79, True, "5\n"):
                cases[f"{name} {value!r:.9}"] = body(ROW | {name: value})
        for name in ("availableAmount", "escrowedAmount"):
            cases["negative " + name] = body(ROW | {name: "-1"})
        for name, answer in cases.items():
            with self.subTest(case=name):
                self.refused(await self.call(Wire(answer)), "INVALID_RESPONSE")

    async def test_wrong_chain_or_failed_metadata_never_sends_the_key(self):
        toronto = META | {"chainId": 79479957, "domain": {"chainId": 79479957}}
        for meta, code in ((toronto, "PRODUCTION_CHAIN_MISMATCH"),
                           (public.ReadError("TRANSPORT_TIMEOUT"), "TRANSPORT_TIMEOUT")):
            wire = Wire(body(ROW), meta)
            self.refused(await self.call(wire), code)
            self.assertEqual(len(wire.log), 1)

    async def test_arguments_and_other_tools_are_denied_before_any_request(self):
        wire = Wire(body(ROW))
        async with create_connected_server_and_client_session(mod.build_server(wire.reader())) as client:
            for name, args in ((mod.BALANCE, {"account": USER}), ("sm_sx_create_orders_v3", {})):
                self.refused(await client.call_tool(name, args), "OWNER_READ_SCOPE_DENIED")
        self.assertEqual(wire.log, [])

    async def test_failures_are_sanitized_and_followed_by_a_pause(self):
        for answer, code, pause in ((public.ReadError("PROVIDER_RATE_LIMIT", 429, 120.0), "PROVIDER_RATE_LIMIT", 120),
                                    (public.ReadError("PROVIDER_UNAVAILABLE", 503, 90.0), "PROVIDER_UNAVAILABLE", 90),
                                    (public.ReadError(KEY), "OWNER_READ_UNAVAILABLE", mod.MIN_CALL_GAP),
                                    (RuntimeError(KEY), "OWNER_READ_UNAVAILABLE", mod.MIN_CALL_GAP)):
            wire = Wire(answer)
            now = [1000.0]
            with self.subTest(code=code), patch.object(mod, "monotonic", lambda: now[0]):
                async with create_connected_server_and_client_session(mod.build_server(wire.reader())) as client:
                    self.refused(await client.call_tool(mod.BALANCE, {}), code)
                    now[0] += pause - 1
                    self.refused(await client.call_tool(mod.BALANCE, {}), "PROVIDER_RATE_LIMIT")
                    self.assertEqual(len(wire.log), 2)
                    now[0] += 1
                    wire.answer = body(ROW)
                    self.assertFalse((await client.call_tool(mod.BALANCE, {})).is_error)

    async def test_financial_environment_is_denied(self):
        reader = Wire(body(ROW)).reader()
        with patch.dict(os.environ, {"WALLET_PRIVATE_KEY": ""}):
            with self.assertRaises(FinancialBoundaryError):
                mod.build_server(reader)
            with self.assertRaises(FinancialBoundaryError):
                await reader.read()


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def get(self, answer, url=mod.URL, key=KEY):
        seen, options, real = [], [], httpx.AsyncClient

        def handler(request):
            seen.append(request)
            if isinstance(answer, Exception):
                raise answer
            return answer

        def client(**kwargs):
            options.append(kwargs)
            return real(transport=httpx.MockTransport(handler), **kwargs)
        with patch.object(mod.httpx, "AsyncClient", client):
            try:
                return await mod._https_get(url, key), seen, options
            except public.ReadError as exc:
                return exc, seen, options

    async def test_exact_request_and_bounded_answer(self):
        result, [request], [options] = await self.get(httpx.Response(200, stream=httpx.ByteStream(b"{}")))
        self.assertEqual(result, b"{}")
        self.assertEqual((request.method, str(request.url), request.headers["x-sx-api-key"], request.content),
                         ("GET", "https://api.sx.bet/user/balance-v3", KEY, b""))
        self.assertEqual((options["verify"], options["trust_env"], options["follow_redirects"]), (True, False, False))
        _, [request], _ = await self.get(httpx.Response(200, stream=httpx.ByteStream(b"{}")), mod.METADATA, None)
        self.assertEqual(str(request.url), "https://api.sx.bet/metadata/obv3")
        self.assertNotIn(KEY, str(request.headers.raw))
        for url, key in ((mod.METADATA, KEY), (mod.URL, None), ("https://api.sx.bet/orders", KEY)):
            result, seen, _ = await self.get(None, url, key)
            self.assertEqual((result.code, seen), ("OWNER_READ_SCOPE_DENIED", []))
        for answer, code, wait in (
                (httpx.Response(302, headers={"location": "https://x"}), "PROVIDER_HTTP_ERROR", 0),
                (httpx.Response(401), "PROVIDER_UNAUTHENTICATED", 0), (httpx.Response(429), "PROVIDER_RATE_LIMIT", 60),
                (httpx.Response(429, headers={"retry-after": "120"}), "PROVIDER_RATE_LIMIT", 120),
                (httpx.Response(503, headers={"retry-after": "120"}), "PROVIDER_UNAVAILABLE", 120),
                (httpx.Response(200, headers={"content-encoding": "gzip"}, stream=httpx.ByteStream(b"")), "INVALID_RESPONSE", 60),
                (httpx.Response(200, stream=httpx.ByteStream(b"x" * (256 * 1024 + 1))), "INVALID_RESPONSE", 60),
                (httpx.ConnectError(KEY), "TRANSPORT_FAILED", 60), (httpx.ReadTimeout(KEY), "TRANSPORT_TIMEOUT", 60)):
            result, seen, _ = await self.get(answer)
            with self.subTest(code=code):
                self.assertEqual((result.code, result.retry_after, len(seen)), (code, wait, 1))


    async def test_deadline_covers_slow_headers(self):
        async def drip(reader, writer):
            try:
                while True:
                    writer.write(b"X: 1\r\n" if sent else b"HTTP/1.1 200 OK\r\n")
                    sent.append(1)
                    await writer.drain()
                    await asyncio.sleep(0.05)
            except ConnectionError:
                pass
            finally:
                writer.close()
        sent = []
        server = await asyncio.start_server(drip, "127.0.0.1", 0)
        url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/"
        with patch.object(mod, "METADATA", url), patch.object(mod, "DEADLINE", 0.3):
            with self.assertRaisesRegex(public.ReadError, "^TRANSPORT_TIMEOUT$"):
                await asyncio.wait_for(mod._https_get(url), 5)
        server.close()
        self.assertGreater(len(sent), 1)


@unittest.skipUnless(os.name == "posix", "private file checks need POSIX")
class EntryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.path = self.write(f"SX_MAINNET_READ_API_KEY={KEY}\nSX_MAINNET_EXPECTED_PROXY_ADDRESS={PIN}\n")
        self.env = {"PATH": os.defpath, "PYTHONPATH": str(Path(mod.__file__).parents[2])}

    def write(self, text, name="mainnet-read.env", mode=0o600):
        path = self.root / name
        path.write_text(text)
        path.chmod(mode)
        return path

    def test_only_a_private_mainnet_file_is_read(self):
        loaded = mod.load(self.path)
        self.assertEqual((loaded.key, loaded.proxy), (KEY, PIN.lower()))
        self.assertNotIn(KEY, repr(loaded))
        self.assertNotIn(PIN[2:].lower(), repr(loaded))
        good = self.path.read_text()
        toronto = f"SX_TORONTO_READ_API_KEY={KEY}\nSX_TORONTO_EXPECTED_PROXY_ADDRESS={PIN}\n"
        with self.assertRaises(ValueError):
            mod.load(self.write(good, "read.env"))
        for text in (toronto, good + toronto, good + toronto.split("\n")[0], f"{mod.KEY}={KEY}\n", f"{mod.PROXY}={PIN}\n", good + good,
                     good.replace(PIN, "0x" + "0" * 40), good.replace(KEY, "a b"), good.replace(KEY, "a'b")):
            with self.subTest(text=text[:20]), self.assertRaises(ValueError):
                mod.load(self.write(text))
        with self.assertRaises(ValueError):
            mod.load(self.write(good, mode=0o640))

    def test_wrong_configuration_never_echoes_the_value(self):
        for args in ([], [KEY], ["--credentials-file", KEY], ["--key", KEY]):
            done = subprocess.run([sys.executable, "-m", mod.__name__, *args], env=self.env, capture_output=True,
                                  stdin=subprocess.DEVNULL, timeout=30)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (2, b"", b"OWNER_READ_CONFIGURATION_DENIED\n"))

    def test_supported_start_silences_logs(self):
        code = ("import logging, sys; logging.basicConfig(level=0)\n"
                f"from simmer_master.multiprovider import {mod.__name__.rsplit('.')[-1]} as m\n"
                "async def serve(_): logging.getLogger('httpx').critical('PRIVATE')\n"
                "m._serve = serve\nm.main(['--credentials-file', sys.argv[1]])")
        done = subprocess.run([sys.executable, "-c", code, str(self.path)], env=self.env, capture_output=True, timeout=30)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, b"", b""))

    async def test_real_process_lists_and_denies_without_provider_request(self):
        spec = StdioServerParameters(command=sys.executable, env=self.env,
                                     args=["-m", mod.__name__, "--credentials-file", str(self.path)])
        async with asyncio.timeout(30), stdio_client(spec) as (read, write), \
                ClientSession(read, write) as client:
            await client.initialize()
            self.assertEqual([t.name for t in (await client.list_tools()).tools], [mod.BALANCE])
            result = await client.call_tool(mod.BALANCE, {"account": USER})
            self.assertEqual([c.text for c in result.content], ["OWNER_READ_SCOPE_DENIED"])


if __name__ == "__main__":
    unittest.main()
