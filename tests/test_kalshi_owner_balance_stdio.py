"""Synthetic Kalshi balance checks; throwaway keys made here, no provider I/O."""
import asyncio
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa
import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from mcp_wire_clients import create_connected_server_and_client_session
from simmer_master.financial_policy import FinancialBoundaryError
from simmer_master.multiprovider import kalshi_owner_balance_stdio as mod
from simmer_master.multiprovider.kalshi_public import ReadError

KEY_ID = "00000000-aaaa-4bbb-8ccc-dddddddddddd"
ED = ed25519.Ed25519PrivateKey.generate()
RSA = rsa.generate_private_key(public_exponent=65537, key_size=2048)
CRED = mod.Credentials(KEY_ID, ED)
RAW = {"balance": 123456, "balance_dollars": "1234.567800", "portfolio_value": 5, "portfolio_value_dollars": "0.05",
       "updated_ts": 1766590000, "unlisted": "UNLISTED",
       "balance_breakdown": [{"exchange_index": 0, "balance": "1234.567800"}, {"exchange_index": 1, "balance": "0.00"}]}


def body(**change):
    return json.dumps(RAW | change).encode()


def without(*names):
    return json.dumps({k: v for k, v in RAW.items() if k not in names}).encode()


def pem(key, kind=serialization.PrivateFormat.PKCS8, lock=serialization.NoEncryption()):
    return key.private_bytes(serialization.Encoding.PEM, kind, lock).decode()


class Wire:
    def __init__(self, answer):
        self.calls, self.answer = 0, answer

    async def __call__(self, credentials):
        assert credentials is CRED
        self.calls += 1
        await asyncio.sleep(0)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def server(self):
        return mod.build_server(mod.BalanceReader(CRED, request=self))


class BalanceTests(unittest.IsolatedAsyncioTestCase):
    async def call(self, wire, arguments=None):
        async with create_connected_server_and_client_session(wire.server()) as client:
            return await client.call_tool(mod.BALANCE, arguments or {})

    def refused(self, result, code):
        self.assertTrue(result.is_error)
        self.assertEqual([c.text for c in result.content], [code])
        self.assertIsNone(result.structured_content)

    async def test_one_read_only_tool_and_exact_result(self):
        wire = Wire(body())
        async with create_connected_server_and_client_session(wire.server()) as client:
            [tool] = (await client.list_tools()).tools
            self.assertEqual((tool.name, tool.annotations.read_only_hint, tool.input_schema["properties"]),
                             (mod.BALANCE, True, {}))
            self.assertIn("cover the primary account, or the one subaccount of a restricted key; "
                          "the breakdown sums all subaccounts", tool.description)
            self.assertEqual(wire.calls, 0)
            result = await client.call_tool(mod.BALANCE, {})
        self.assertFalse(result.is_error, result.content)
        self.assertEqual(wire.calls, 1)
        data = dict(result.structured_content)
        self.assertTrue(data.pop("received_at").endswith("+00:00"))
        self.assertEqual(data, {
            "provider": "kalshi", "environment": "PRODUCTION", "source": "ISOLATED_FIXTURE",
            "balance_dollars": {"state": "VALUE", "value": "1234.567800"},
            "portfolio_value_dollars": {"state": "VALUE", "value": "0.05"}, "updated_ts": 1766590000,
            "balance_breakdown": {"state": "VALUE", "rows": [
                {"exchange_index": 0, "balance": {"state": "VALUE", "value": "1234.567800"}},
                {"exchange_index": 1, "balance": {"state": "VALUE", "value": "0.00"}}]},
            "account_identity": "NOT_PUBLISHED_BY_PROVIDER", "key_scope": "NOT_CHECKED",
            "coverage": "BALANCE_AND_PORTFOLIO_VALUE_PRIMARY_ACCOUNT_OR_THE_ONE_SUBACCOUNT_OF_A_RESTRICTED_KEY; BREAKDOWN_SUMS_ALL_SUBACCOUNTS",
            "execution": "DISABLED", "certification": "NOT_RUN"})
        for private in (KEY_ID, "UNLISTED"):
            self.assertNotIn(private, str(result))

    async def test_missing_and_null_are_never_zero(self):
        data = (await self.call(Wire(without("portfolio_value_dollars", "balance_breakdown")))).structured_content
        self.assertEqual(data["portfolio_value_dollars"], {"state": "MISSING", "value": None})
        self.assertEqual(data["balance_breakdown"], {"state": "MISSING", "rows": None})
        answer = body(balance_dollars=None, balance_breakdown=None)
        data = (await self.call(Wire(answer))).structured_content
        self.assertEqual(data["balance_dollars"], {"state": "NULL", "value": None})
        self.assertEqual(data["balance_breakdown"], {"state": "NULL", "rows": None})
        data = (await self.call(Wire(body(balance_breakdown=[{"exchange_index": 3}], balance_dollars="-1.5")))).structured_content
        self.assertEqual(data["balance_breakdown"]["rows"], [{"exchange_index": 3, "balance": {"state": "MISSING", "value": None}}])
        self.assertEqual(data["balance_dollars"], {"state": "VALUE", "value": "-1.5"})

    async def test_malformed_answers(self):
        cases = {"list": b"[]", "text": b"no", "utf-8": b"\xff", "deep": b"[" * 100000,
                 "no balance": without("balance_dollars"), "no time": without("updated_ts"),
                 "repeated key": b'{"balance_dollars": "1", ' + body()[1:],
                 "infinite": body(unlisted=float("inf"))}
        for value in (5, "1,5", "", "1e5", "0.1234567", "\u0661", "9" * 19, True, "5\n", "$5"):
            cases[f"dollars {value!r:.9}"] = body(balance_dollars=value)
            cases[f"value {value!r:.9}"] = body(portfolio_value_dollars=value)
            cases[f"index {value!r:.9}"] = body(balance_breakdown=[{"exchange_index": 0, "balance": value}])
        for value in ("1", None, True, -1, 1.5, 2**63):
            cases[f"time {value!r}"] = body(updated_ts=value)
            cases[f"row {value!r}"] = body(balance_breakdown=[{"exchange_index": value, "balance": "1"}])
        for name, rows in (("object", {}), ("rows", [5]), ("twice", RAW["balance_breakdown"][:1] * 2), ("false", False),
                           ("many", [{"exchange_index": n, "balance": "1"} for n in range(101)])):
            cases["breakdown " + name] = body(balance_breakdown=rows)
        for name, answer in cases.items():
            with self.subTest(case=name):
                self.refused(await self.call(Wire(answer)), "INVALID_RESPONSE")

    async def test_source_label_and_zero_time(self):
        async def answer(_):
            return body(updated_ts=0)
        with patch.object(mod, "_https_get", answer):
            data = await mod.BalanceReader(CRED).read()
        self.assertEqual((data["source"], data["updated_ts"]), ("KALSHI_PRODUCTION_PRIVATE_HTTPS_GET", 0))

    async def test_arguments_and_other_tools_are_denied_before_any_request(self):
        wire = Wire(body())
        async with create_connected_server_and_client_session(wire.server()) as client:
            for name, args in ((mod.BALANCE, {"subaccount": 1}), ("sm_kalshi_create_order", {})):
                self.refused(await client.call_tool(name, args), "OWNER_READ_SCOPE_DENIED")
        self.assertEqual(wire.calls, 0)

    async def test_failures_are_sanitized_and_followed_by_a_pause(self):
        for answer, code, pause in ((ReadError("PROVIDER_RATE_LIMIT", 429, 120.0), "PROVIDER_RATE_LIMIT", 120),
                                    (ReadError("PROVIDER_UNAVAILABLE", 503, 90.0), "PROVIDER_UNAVAILABLE", 90),
                                    (ReadError(KEY_ID), "OWNER_READ_UNAVAILABLE", mod.MIN_CALL_GAP),
                                    (RuntimeError(KEY_ID), "OWNER_READ_UNAVAILABLE", mod.MIN_CALL_GAP)):
            wire, now = Wire(answer), [1000.0]
            with self.subTest(code=code), patch.object(mod, "monotonic", lambda: now[0]):
                reader = mod.BalanceReader(CRED, request=wire)
                with self.assertRaises(type(answer)):
                    await reader.read()
                now[0] += pause - 1
                with self.assertRaisesRegex(ReadError, "^PROVIDER_RATE_LIMIT$"):
                    await reader.read()
                self.assertEqual(wire.calls, 1)
                now[0] += 1
                wire.answer = body()
                self.assertEqual((await reader.read())["provider"], "kalshi")
            self.refused(await self.call(Wire(answer)), code)

    async def test_concurrent_reads_send_one_request(self):
        wire = Wire(body())
        reader = mod.BalanceReader(CRED, request=wire)
        done = await asyncio.gather(*(reader.read() for _ in range(4)), return_exceptions=True)
        self.assertEqual([getattr(r, "code", "OK") for r in done], ["OK"] + ["PROVIDER_RATE_LIMIT"] * 3)
        self.assertEqual(wire.calls, 1)

    async def test_financial_environment_is_denied(self):
        reader = mod.BalanceReader(CRED, request=Wire(body()))
        with patch.dict(os.environ, {"WALLET_PRIVATE_KEY": ""}):
            with self.assertRaises(FinancialBoundaryError):
                mod.build_server(reader)
            with self.assertRaises(FinancialBoundaryError):
                await reader.read()


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def get(self, answer, credentials=CRED):
        seen, options, real = [], [], httpx.AsyncClient

        def handler(request):
            seen.append(request)
            if isinstance(answer, Exception):
                raise answer
            return answer

        def client(**kwargs):
            options.append(kwargs)
            return real(transport=httpx.MockTransport(handler), **kwargs)
        with patch.object(mod.httpx, "AsyncClient", client), \
                patch.object(mod, "time_ns", lambda: 1766590000123_999_999):
            try:
                return await mod._https_get(credentials), seen, options
            except ReadError as exc:
                return exc, seen, options

    async def test_exact_request_signed_for_this_read_only(self):
        text = b"1766590000123GET/trade-api/v2/portfolio/balance"
        pss = padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32)
        for key, check in ((ED, lambda s: ED.public_key().verify(s, text)),
                           (RSA, lambda s: RSA.public_key().verify(s, text, pss, hashes.SHA256()))):
            answer = httpx.Response(200, stream=httpx.ByteStream(b"{}"))
            result, [request], [options] = await self.get(answer, mod.Credentials(KEY_ID, key))
            self.assertEqual((result, request.method, str(request.url), request.content),
                             (b"{}", "GET", "https://external-api-read.kalshi.com/trade-api/v2/portfolio/balance", b""))
            self.assertEqual((request.headers["kalshi-access-key"], request.headers["kalshi-access-timestamp"]),
                             (KEY_ID, "1766590000123"))
            check(base64.b64decode(request.headers["kalshi-access-signature"], validate=True))
            self.assertEqual((options["verify"], options["trust_env"], options["follow_redirects"]), (True, False, False))

    async def test_refusals_and_bounds(self):
        for answer, code, wait in (
                (httpx.Response(302, headers={"location": "https://x"}), "PROVIDER_HTTP_ERROR", 0),
                (httpx.Response(307, headers={"location": "https://external-api.kalshi.com/trade-api/v2/portfolio/balance"}),
                 "PROVIDER_HTTP_ERROR", 0),
                (httpx.Response(401), "PROVIDER_UNAUTHENTICATED", 0), (httpx.Response(403), "PROVIDER_DENIED", 0),
                (httpx.Response(429), "PROVIDER_RATE_LIMIT", 60),
                (httpx.Response(429, headers={"retry-after": "120"}), "PROVIDER_RATE_LIMIT", 120),
                (httpx.Response(503, headers={"retry-after": "120"}), "PROVIDER_UNAVAILABLE", 120),
                (httpx.Response(200, headers={"content-encoding": "gzip"}, stream=httpx.ByteStream(b"")), "INVALID_RESPONSE", 60),
                (httpx.Response(200, stream=httpx.ByteStream(b"x" * (256 * 1024 + 1))), "INVALID_RESPONSE", 60),
                (httpx.ConnectError(KEY_ID), "TRANSPORT_FAILED", 60), (httpx.ReadTimeout(KEY_ID), "TRANSPORT_TIMEOUT", 60)):
            result, seen, _ = await self.get(answer)
            with self.subTest(code=code):
                self.assertEqual((result.code, result.retry_after, len(seen)), (code, wait, 1))
                self.assertEqual((seen[0].method, str(seen[0].url)),
                                 ("GET", "https://external-api-read.kalshi.com/trade-api/v2/portfolio/balance"))


    async def test_whole_request_has_one_deadline(self):
        async def never(request):
            await asyncio.sleep(30)
        real = httpx.AsyncClient
        with patch.object(mod.httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(never), **k)), \
                patch.object(mod, "DEADLINE", 0.1), self.assertRaisesRegex(ReadError, "^TRANSPORT_TIMEOUT$"):
            await asyncio.wait_for(mod._https_get(CRED), 5)


@unittest.skipUnless(os.name == "posix", "private file checks need POSIX")
class EntryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.path = self.write(f"KALSHI_PRODUCTION_READ_KEY_ID={KEY_ID}\n")
        self.write(pem(ED), "kalshi-production-read.key")
        self.env = {"PATH": os.defpath, "PYTHONPATH": str(Path(mod.__file__).parents[2])}

    def write(self, text, name="kalshi-production-read.env", mode=0o600):
        path = self.root / name
        path.write_text(text)
        path.chmod(mode)
        return path

    def test_only_private_production_files_are_read(self):
        pkcs1 = pem(RSA, serialization.PrivateFormat.TraditionalOpenSSL)
        for text, kind in ((pem(ED), ed25519.Ed25519PrivateKey), (pem(RSA), rsa.RSAPrivateKey), (pkcs1, rsa.RSAPrivateKey)):
            self.write(text, mod.KEY_FILE)
            loaded = mod.load(self.path)
            self.assertEqual(loaded.key_id, KEY_ID)
            self.assertIsInstance(loaded.key, kind)
            self.assertEqual(repr(loaded), "Credentials()")
        weak = rsa.generate_private_key(public_exponent=65537, key_size=1024)
        for text in ("", "x", pem(ED)[:-40], pem(ec.generate_private_key(ec.SECP256R1())), pem(weak),
                     pem(ED, lock=serialization.BestAvailableEncryption(b"x"))):
            self.write(text, mod.KEY_FILE)
            with self.subTest(key=text[:30]), self.assertRaisesRegex(ValueError, "^KALSHI_PRODUCTION_READ_ENV_INVALID$"):
                mod.load(self.path)
        self.write(pem(ED), mod.KEY_FILE, 0o640)
        with self.assertRaises(ValueError):
            mod.load(self.path)
        self.write(pem(ED), mod.KEY_FILE)
        good = self.path.read_text()
        for text in ("", good + good, good + "KALSHI_DEMO_KEY_ID=x\n", good.replace(KEY_ID, "a b")):
            with self.subTest(text=text[:20]), self.assertRaises(ValueError):
                mod.load(self.write(text))
        with self.assertRaises(ValueError):
            mod.load(self.write(good, "read.env"))
        self.write(good)
        (self.root / mod.KEY_FILE).rename(self.root / "elsewhere")
        (self.root / mod.KEY_FILE).symlink_to(self.root / "elsewhere")
        with self.assertRaises(ValueError):
            mod.load(self.path)

    def test_wrong_configuration_never_echoes_the_value(self):
        for args in ([], [KEY_ID], ["--credentials-file", KEY_ID], ["--key", KEY_ID]):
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
        async with asyncio.timeout(30), stdio_client(spec) as (read, write), ClientSession(read, write) as client:
            await client.initialize()
            self.assertEqual([t.name for t in (await client.list_tools()).tools], [mod.BALANCE])
            result = await client.call_tool(mod.BALANCE, {"subaccount": 1})
            self.assertEqual([c.text for c in result.content], ["OWNER_READ_SCOPE_DENIED"])


if __name__ == "__main__":
    unittest.main()
