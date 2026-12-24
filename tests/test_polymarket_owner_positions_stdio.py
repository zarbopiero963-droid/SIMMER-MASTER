"""Synthetic owner positions checks; no provider I/O, no real wallet."""
import asyncio
import contextlib
from datetime import datetime, timezone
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
from simmer_master.multiprovider import polymarket_owner_positions_stdio as mod
from simmer_master.multiprovider import production_public as transport

WALLET = "0x" + "Ab" * 20
NOW = datetime(2026, 12, 24, 15, tzinfo=timezone.utc)
ROW = {"proxy_wallet": WALLET.lower(), "token_id": "56", "condition_id": "0x" + "cd" * 32, "status": "OPEN",
       "current_size": 86780.64, "avg_price": 0.5203, "entry_cost_usdc": 45159.4653, "entry_fees_usdc": 0,
       "total_cost_usdc": 45159.4653, "current_price": 0.0, "current_value": 0.0, "total_size": 86780.64,
       "realized_pnl": -1082.5533, "unrealized_pnl": -45159.4653, "total_pnl": -46242.0186,
       "percent_pnl": -100, "percent_realized_pnl": -100, "redeemable": True, "mergeable": False,
       "negative_risk": False, "metadata": {"free": "UNLISTED"}, "archived": False, "title": "Synthetic?",
       "slug": "synthetic", "icon": "https://UNLISTED", "event_id": "7", "event_slug": "e", "event_title": "",
       "group_item_title": "", "outcome": "Yes", "outcome_index": 0, "opposite_outcome": "No",
       "opposite_token_id": "57", "end_date": "1970-01-01", "last_event_at": 1766500000, "first_entry_at": 0,
       "name": "UNLISTED", "profile_image": "UNLISTED", "verified": True}


def page(*rows, cursor=None, **paging):
    return 200, json.dumps({"data": list(rows), "pagination": {
        "limit": 20, "offset": 0, "has_more": cursor is not None, "next_cursor": cursor, **paging}}).encode()


class Script:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, method, url, pairs):
        self.calls.append((method, url, pairs))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def reader(script):
    return mod.PositionsReader(WALLET, request=script, clock=lambda: NOW)


class PositionsTests(unittest.IsolatedAsyncioTestCase):
    async def calls(self, script, *arguments):
        async with create_connected_server_and_client_session(mod.build_server(reader(script))) as client:
            return [await client.call_tool(mod.POSITIONS, a) for a in arguments]

    async def one(self, answer, arguments=None):
        return (await self.calls(Script(answer), arguments or {}))[0]

    def refused(self, result, code):
        self.assertTrue(result.is_error)
        self.assertEqual([c.text for c in result.content], [code])
        self.assertIsNone(result.structured_content)

    async def test_one_read_only_tool_and_exact_request(self):
        script = Script(page(ROW))
        async with create_connected_server_and_client_session(mod.build_server(reader(script))) as client:
            tools = (await client.list_tools()).tools
            self.assertEqual([t.name for t in tools], [mod.POSITIONS])
            self.assertTrue(tools[0].annotations.read_only_hint)
            self.assertEqual(set(tools[0].input_schema["properties"]), {"status", "include_archived", "limit", "cursor"})
            self.assertEqual(script.calls, [])
            result = await client.call_tool(mod.POSITIONS, {})
        self.assertFalse(result.is_error, result.content)
        self.assertEqual(script.calls, [("GET", "https://data-api.polymarket.com/v2/positions", (
            ("user", WALLET.lower()), ("status", "OPEN"), ("limit", "20")))])
        data = result.structured_content
        self.assertEqual({k: v for k, v in data.items() if k != "positions"}, {
            "provider": "polymarket", "environment": "PRODUCTION", "source": "ISOLATED_FIXTURE",
            "received_at": NOW.isoformat(), "wallet": "LOCAL_CONFIGURATION; OWNERSHIP_NOT_PROVEN_BY_PUBLIC_DATA",
            "status": "OPEN", "include_archived": False, "next_cursor": None,
            "coverage": "NON_ATOMIC_PROVIDER_PAGE; NOT_COMPLETE_PORTFOLIO; INACTIVE_MARKETS_EXCLUDED",
            "execution": "DISABLED", "certification": "NOT_RUN"})
        [row] = data["positions"]
        self.assertEqual((row["current_size"], row["realized_pnl"], row["current_value"]),
                         ("86780.64", "-1082.5533", "0.0"))
        self.assertEqual((row["end_date"], row["first_entry_at"], row["event_title"]), ("1970-01-01", 0, ""))
        for private in (WALLET[2:].lower(), "unlisted", "proxy_wallet", "profile", "percent_pnl"):
            self.assertNotIn(private, str(result).lower())

    async def test_null_missing_and_zero_stay_distinct(self):
        partial = {k: v for k, v in ROW.items() if k != "avg_price"} | {"current_value": None, "current_size": 0}
        [row] = (await self.one(page(partial))).structured_content["positions"]
        self.assertNotIn("avg_price", row)
        self.assertIsNone(row["current_value"])
        self.assertEqual(row["current_size"], "0")
        self.assertEqual((await self.one(page())).structured_content["positions"], [])

    async def test_numbers_are_exact_strings(self):
        for literal, expected in (("1e-7", "0.0000001"), ("0.1234567890123456789", "0.1234567890123456789"),
                                  ("123456789012345678", "123456789012345678")):
            body = page(ROW)[1].replace(b'"current_size": 86780.64', b'"current_size": ' + literal.encode())
            [row] = (await self.one((200, body))).structured_content["positions"]
            self.assertEqual(row["current_size"], expected)
        for literal in ("NaN", "Infinity", "-1", "1e400", "1e24", "1e-341", "0." + "1" * 55, '"5"', "true", "9" * 5000):
            body = page(ROW)[1].replace(b'"current_size": 86780.64', b'"current_size": ' + literal.encode())
            with self.subTest(literal=literal[:10]):
                self.refused(await self.one((200, body)), "INVALID_RESPONSE")

    async def test_another_wallet_rejects_the_whole_page(self):
        other = ROW | {"proxy_wallet": "0x" + "12" * 20, "token_id": "99"}
        self.refused(await self.one(page(ROW, other)), "OWNER_WALLET_MISMATCH")
        self.refused(await self.one(page(ROW | {"proxy_wallet": None})), "OWNER_WALLET_MISMATCH")
        self.refused(await self.one(page({k: v for k, v in ROW.items() if k != "proxy_wallet"})), "INVALID_RESPONSE")
        self.assertFalse((await self.one(page(ROW | {"proxy_wallet": WALLET}))).is_error)

    async def test_wallet_echoed_in_free_text_is_withheld(self):
        for text in (WALLET, WALLET[2:], WALLET[2:].upper()):
            self.refused(await self.one(page(ROW | {"title": "by " + text})), "INVALID_RESPONSE")

    async def test_malformed_pages(self):
        cases = {"duplicate": page(ROW, ROW), "has_more": page(ROW, has_more=True),
                 "cursor type": page(ROW, cursor=5), "null data": (200, b'{"data":null,"pagination":{}}'),
                 "no paging": (200, b'{"data":[]}'), "list": (200, b"[]"), "text": (200, b"no"),
                 "duplicate key": (200, page()[1].replace(b'"data": []', b'"data": [], "data": []')),
                 "nested key": (200, page(ROW)[1].replace(b'"slug": "synthetic"', b'"slug": "a", "slug": "b"')),
                 "deep": (200, b"[" * 100000), "date form": page(ROW | {"end_date": "20260101"}),
                 "archived": page(ROW | {"archived": True}),
                 "index": page(ROW | {"outcome_index": 2**31}), "body type": (200, "text"),
                 "too large": (200, page()[1] + b" " * mod.MAX_BYTES),
                 "token": page(ROW | {"token_id": 56}), "condition": page(ROW | {"condition_id": "0x1"}),
                 "status": page(ROW | {"status": "CLOSED"}), "bool": page(ROW | {"redeemable": 1}),
                 "date": page(ROW | {"end_date": "2026-13-01"}), "surrogate": page(ROW | {"title": "a\ud800"}),
                 "rows": page(*[ROW | {"token_id": str(n)} for n in range(1, 22)])}
        for name, answer in cases.items():
            with self.subTest(case=name):
                self.refused(await self.one(answer), "INVALID_RESPONSE")

    async def test_two_outcomes_or_two_markets_are_not_duplicates(self):
        for change in ({"token_id": "57"}, {"condition_id": "0x" + "ce" * 32}):
            result = await self.one(page(ROW, ROW | change))
            self.assertEqual(len(result.structured_content["positions"]), 2)

    async def test_unpublished_archived_flag_is_not_a_refusal(self):
        for row in (ROW | {"archived": None}, {k: v for k, v in ROW.items() if k != "archived"}):
            [out] = (await self.one(page(row))).structured_content["positions"]
            self.assertIsNone(out.get("archived"))
            self.assertEqual("archived" in out, "archived" in row)

    async def test_status_filters_and_archived(self):
        for asked, states in (("OPEN", {"OPEN", "REDEEMABLE", "REDEEMABLE_LOST", "MERGEABLE"}),
                              ("REDEEMABLE", {"REDEEMABLE", "REDEEMABLE_LOST"}), ("CLOSED", {"CLOSED"})):
            for state in ("OPEN", "REDEEMABLE", "REDEEMABLE_LOST", "MERGEABLE", "CLOSED", "UNKNOWN"):
                result = await self.one(page(ROW | {"status": state}), {"status": asked})
                with self.subTest(asked=asked, state=state):
                    self.assertEqual(result.is_error, state not in states)
        closed = page(ROW | {"archived": True, "status": "CLOSED"})
        self.assertFalse((await self.one(closed, {"status": "CLOSED"})).is_error)
        script = Script(page(ROW | {"archived": True}))
        [result] = await self.calls(script, {"include_archived": True, "limit": 5})
        self.assertTrue(result.structured_content["positions"][0]["archived"])
        self.assertEqual(script.calls[0][2][1:], (("status", "OPEN"), ("limit", "5"), ("include_archived", "true")))
        script = Script()
        [result] = await self.calls(script, {"status": "CLOSED", "include_archived": True})
        self.refused(result, "INVALID_PARAMETERS")

    async def test_arguments_never_choose_the_wallet_or_reach_the_provider(self):
        script = Script()
        wrong = ({"user": WALLET}, {"wallet": WALLET}, {"condition": "0x"}, {"limit": 0}, {"limit": 101},
                 {"limit": True}, {"limit": "5"}, {"status": "ALL"}, {"include_archived": "true"},
                 {"cursor": "provider-token"}, {"cursor": None})
        for result in await self.calls(script, *wrong):
            self.refused(result, "INVALID_PARAMETERS")
        [unknown] = await self.calls(script, {"cursor": "a" * 32})
        self.refused(unknown, "CURSOR_SCOPE_DENIED")
        async with create_connected_server_and_client_session(mod.build_server(reader(script))) as client:
            self.refused(await client.call_tool("sm_polymarket_order", {}), "POSITIONS_READ_DENIED")
        self.assertEqual(script.calls, [])

    async def test_walk_repeats_the_first_filters_and_hides_the_provider_token(self):
        token = "eyJ" + WALLET[2:]
        script = Script(page(ROW, cursor=token), page(cursor="second"), (503, b""), page(ROW | {"token_id": "9"}))
        async with create_connected_server_and_client_session(mod.build_server(reader(script))) as client:
            first = await client.call_tool(mod.POSITIONS, {"limit": 7, "include_archived": True})
            self.assertNotIn(token, str(first))
            handle = first.structured_content["next_cursor"]
            for extra in ({"limit": 7}, {"status": "CLOSED"}, {"include_archived": False}):
                self.refused(await client.call_tool(mod.POSITIONS, {"cursor": handle, **extra}), "CURSOR_SCOPE_DENIED")
            # An empty page is not the end of the walk.
            second = (await client.call_tool(mod.POSITIONS, {"cursor": handle})).structured_content
            self.assertEqual(second["positions"], [])
            self.assertIsNotNone(second["next_cursor"])
            self.refused(await client.call_tool(mod.POSITIONS, {"cursor": second["next_cursor"]}), "PROVIDER_UNAVAILABLE")
            last = (await client.call_tool(mod.POSITIONS, {"cursor": second["next_cursor"]})).structured_content
        self.assertIsNone(last["next_cursor"])
        self.assertTrue(last["include_archived"])
        common = (("user", WALLET.lower()), ("status", "OPEN"), ("limit", "7"), ("include_archived", "true"))
        self.assertEqual([c[2] for c in script.calls], [common, (*common, ("cursor", token)),
                                                        *[(*common, ("cursor", "second"))] * 2])

    async def test_cursor_cycle_expiry_and_bounded_store(self):
        script = Script(page(ROW, cursor="a"), page(ROW, cursor="b"), page(ROW, cursor="a"))
        async with create_connected_server_and_client_session(mod.build_server(reader(script))) as client:
            handle = None
            for _ in range(2):
                result = await client.call_tool(mod.POSITIONS, {"cursor": handle} if handle else {})
                handle = result.structured_content["next_cursor"]
            self.refused(await client.call_tool(mod.POSITIONS, {"cursor": handle}), "TRAVERSAL_CURSOR_CYCLE")
        source = reader(Script(*[page(ROW, cursor=str(n)) for n in range(3)]))
        with patch.object(mod, "MAX_PAGES", 2):
            handle = (await source.read({}))["next_cursor"]
            handle = (await source.read({"cursor": handle}))["next_cursor"]
            with self.assertRaisesRegex(mod.ReadDenied, "TRAVERSAL_LIMIT_INCOMPLETE"):
                await source.read({"cursor": handle})
        source = reader(Script(*[page(ROW, cursor="a")] * (mod.MAX_CURSORS + 1)))
        first = (await source.read({}))["next_cursor"]
        for _ in range(mod.MAX_CURSORS):
            last = (await source.read({}))["next_cursor"]
        self.assertEqual(len(source._cursors), mod.MAX_CURSORS)
        for expired in (False, True):
            stamp = mod.monotonic() + (mod.CURSOR_TTL + 1 if expired else 0)
            with patch.object(mod, "monotonic", return_value=stamp), \
                    self.assertRaisesRegex(mod.ReadDenied, "CURSOR_SCOPE_DENIED"):
                await source.read({"cursor": last if expired else first})

    async def test_answered_handle_can_be_repeated_and_is_kept_longest(self):
        source = reader(Script(*[page(ROW, cursor=str(n)) for n in range(mod.MAX_CURSORS + 3)]))
        handle = (await source.read({}))["next_cursor"]
        oldest = (await source.read({}))["next_cursor"]
        self.assertIsNotNone((await source.read({"cursor": handle}))["next_cursor"])
        for _ in range(mod.MAX_CURSORS - 2):
            await source.read({})
        self.assertNotIn(oldest, source._cursors)
        # The answer may have been lost: the same handle still reads its page.
        self.assertIsNotNone((await source.read({"cursor": handle}))["next_cursor"])

    async def test_clock_must_carry_a_time_zone(self):
        for clock in (lambda: datetime(2026, 12, 24), lambda: "now"):
            source = mod.PositionsReader(WALLET, request=Script(page(ROW)), clock=clock)
            with self.assertRaisesRegex(mod.ReadDenied, "INVALID_CLOCK"):
                await source.read({})

    async def test_provider_failures_are_sanitized_and_never_retried(self):
        cases = ((400, "PROVIDER_BAD_REQUEST"), (403, "PROVIDER_DENIED"), (429, "PROVIDER_RATE_LIMIT"),
                 (503, "PROVIDER_UNAVAILABLE"), (500, "PROVIDER_HTTP_ERROR"), (302, "PROVIDER_HTTP_ERROR"))
        cases = [((status, WALLET.encode()), code) for status, code in cases]
        cases += [(transport.ReadError("TRANSPORT_TIMEOUT"), "TRANSPORT_TIMEOUT"),
                  (RuntimeError(WALLET), "POSITIONS_READ_UNAVAILABLE"), (ValueError(WALLET), "INVALID_RESPONSE")]
        for answer, code in cases:
            script = Script(answer)
            [result] = await self.calls(script, {})
            with self.subTest(code=code):
                self.refused(result, code)
                self.assertEqual(len(script.calls), 1)

    async def test_financial_environment_is_denied_before_the_request(self):
        script = Script()
        source = reader(script)
        with patch.dict(os.environ, {"POLYMARKET_PRIVATE_KEY": ""}):
            with self.assertRaises(FinancialBoundaryError):
                mod.build_server(source)
            with self.assertRaises(FinancialBoundaryError):
                await source.read({})
        self.assertEqual(script.calls, [])


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_direct_request_has_no_credential_cookie_or_proxy(self):
        seen, options = [], []

        def answer(request):
            seen.append(request)
            return httpx.Response(200, stream=httpx.ByteStream(page(ROW)[1]), headers={"set-cookie": "a=b"})

        real = httpx.Client

        def client(**kwargs):
            options.append(kwargs)
            return real(transport=httpx.MockTransport(answer), **kwargs)
        source = mod.PositionsReader(WALLET)
        with patch.object(transport.httpx, "Client", client), patch.dict(os.environ, {"HTTPS_PROXY": "http://x"}):
            for _ in range(2):
                self.assertEqual((await source.read({}))["source"], "POLYMARKET_PUBLIC_REST_HTTPS")
        for request, kwargs in zip(seen, options, strict=True):
            self.assertEqual((request.method, request.url.scheme, request.url.host, request.url.path),
                             ("GET", "https", "data-api.polymarket.com", "/v2/positions"))
            self.assertFalse({"authorization", "cookie", "poly-address"} & set(request.headers))
            self.assertEqual((kwargs["verify"], kwargs["trust_env"], kwargs["follow_redirects"]), (True, False, False))

    async def test_rate_limit_pauses_the_following_reads(self):
        sent = []

        def limited(*args):
            sent.append(args)
            raise transport.ReadError("PROVIDER_RATE_LIMIT", 429, 120.0)
        source = mod.PositionsReader(WALLET)
        with patch.object(transport, "_bounded_get", limited):
            with self.assertRaisesRegex(transport.ReadError, "PROVIDER_RATE_LIMIT"):
                await source.read({})
            with self.assertRaisesRegex(mod.ReadDenied, "PROVIDER_RATE_LIMIT"):
                await source.read({})
        self.assertEqual(len(sent), 1)

    def test_only_the_pinned_request_leaves(self):
        good = (("user", WALLET),)
        with patch.object(transport, "_bounded_get", side_effect=AssertionError("sent")):
            for method, url, pairs in (("POST", mod.URL, good), ("GET", mod.URL + "/combos", good), ("GET", mod.URL, ()),
                                       ("GET", mod.URL, (*good, *good)), ("GET", mod.URL, (*good, ("condition", "x"))),
                                       ("GET", "https://clob.polymarket.com/order", good)):
                with self.assertRaisesRegex(mod.ReadDenied, "TRANSPORT_DENIED"):
                    mod._get(method, url, pairs)


@unittest.skipUnless(os.name == "posix", "private file checks need POSIX")
class EntryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "wallet"
        self.write(WALLET + "\n")

    def write(self, text, mode=0o600):
        self.path.write_text(text)
        self.path.chmod(mode)

    def test_wallet_file_must_be_private_and_exact(self):
        self.assertEqual(mod.load_wallet(self.path), WALLET.lower())
        self.assertNotIn(WALLET[2:].lower(), repr(mod.PositionsReader(WALLET)).lower())
        for text in ("", "0x", WALLET[:-1], WALLET + "0", WALLET + "\n" + WALLET, "0x" + "0" * 40,
                     "Ab" * 21, WALLET + " " * 300, "\u00e9" + WALLET):
            self.write(text)
            with self.subTest(text=text[:5]), self.assertRaisesRegex(mod.ReadDenied, "^OWNER_WALLET_INVALID$"):
                mod.load_wallet(self.path)
        self.write(WALLET, 0o640)
        link = self.root / "link"
        link.symlink_to(self.path)
        for path in (self.path, self.root, self.root / "absent", "wallet", self.root / ".." / "x"):
            with self.subTest(path=str(path)[-6:]), self.assertRaisesRegex(mod.ReadDenied, "UNAVAILABLE"):
                mod.load_wallet(path)
        self.write(WALLET)
        with self.assertRaisesRegex(mod.ReadDenied, "UNAVAILABLE"):
            mod.load_wallet(link)
        self.root.chmod(0o750)
        with self.assertRaisesRegex(mod.ReadDenied, "UNAVAILABLE"):
            mod.load_wallet(self.path)
        self.root.chmod(0o700)

    def test_wallet_file_path_type_and_owner(self):
        inner = self.root / "inner"
        inner.mkdir(mode=0o700)
        (self.root / "alias").symlink_to(inner)
        (inner / "wallet").write_text(WALLET)
        (inner / "wallet").chmod(0o600)
        pipe = self.root / "pipe"
        os.mkfifo(pipe, 0o600)
        # The pipe must be refused at once, not wait for a writer.
        code = "import sys; from simmer_master.multiprovider import polymarket_owner_positions_stdio as m; m.load_wallet(sys.argv[1])"
        done = subprocess.run([sys.executable, "-c", code, str(pipe)], capture_output=True, timeout=30,
                              env={"PATH": os.defpath, "PYTHONPATH": str(Path(mod.__file__).parents[2])})
        self.assertIn(b"OWNER_WALLET_UNAVAILABLE", done.stderr)
        with contextlib.chdir(self.root), self.assertRaisesRegex(mod.ReadDenied, "UNAVAILABLE"):
            mod.load_wallet("wallet")
        for path in (self.root / "alias" / "wallet", inner / ".." / "wallet"):
            with self.subTest(path=str(path)[-15:]), self.assertRaisesRegex(mod.ReadDenied, "UNAVAILABLE"):
                mod.load_wallet(path)
        real, uid = os.fstat, os.geteuid()

        def foreign(info):
            return os.stat_result([*info[:4], uid + 1, *info[5:10]])
        with patch.object(mod.os, "fstat", lambda fd: foreign(real(fd))), \
                self.assertRaisesRegex(mod.ReadDenied, "UNAVAILABLE"):
            mod.load_wallet(self.path)
        folder = foreign(os.lstat(self.root))
        with patch.object(mod.os, "lstat", lambda path: folder), \
                self.assertRaisesRegex(mod.ReadDenied, "UNAVAILABLE"):
            mod.load_wallet(self.path)

    def test_supported_start_silences_the_url_log(self):
        code = ("import logging, sys; logging.basicConfig(level=0)\n"
                "from simmer_master.multiprovider import polymarket_owner_positions_stdio as m\n"
                "async def serve(_): logging.getLogger('httpx').critical('URL-WITH-WALLET')\n"
                "m._serve = serve\nm.main(['--wallet-file', sys.argv[1]])")
        done = subprocess.run([sys.executable, "-c", code, str(self.path)], capture_output=True, timeout=30,
                              env={"PATH": os.defpath, "PYTHONPATH": str(Path(mod.__file__).parents[2])})
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, b"", b""))

    async def test_real_process_lists_and_rejects_without_provider_request(self):
        spec = StdioServerParameters(command=sys.executable, args=["-m", mod.__name__, "--wallet-file", str(self.path)],
                                     env={"PATH": os.defpath, "PYTHONPATH": str(Path(mod.__file__).parents[2])})
        async with asyncio.timeout(30), stdio_client(spec) as (read, write), ClientSession(read, write) as client:
            await client.initialize()
            self.assertEqual([t.name for t in (await client.list_tools()).tools], [mod.POSITIONS])
            result = await client.call_tool(mod.POSITIONS, {"user": WALLET})
            self.assertEqual([c.text for c in result.content], ["INVALID_PARAMETERS"])

    def test_wrong_configuration_never_echoes_the_value(self):
        env = {"PATH": os.defpath, "PYTHONPATH": str(Path(mod.__file__).parents[2])}
        short = self.root / "short"
        short.write_text("0x12")
        short.chmod(0o600)
        for args in ([], [WALLET], ["--wallet-file", WALLET], ["--wallet", str(self.path)], ["--wallet-file", str(short)]):
            result = subprocess.run([sys.executable, "-m", mod.__name__, *args], env=env, capture_output=True,
                                    stdin=subprocess.DEVNULL, timeout=30)
            self.assertEqual((result.returncode, result.stdout, result.stderr),
                             (2, b"", b"POSITIONS_READ_CONFIGURATION_DENIED\n"))


if __name__ == "__main__":
    unittest.main()
