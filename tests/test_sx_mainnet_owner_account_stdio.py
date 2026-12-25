"""Synthetic SX Mainnet account checks; no provider I/O, no real key, Safe or proxy."""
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
from simmer_master.multiprovider import sx_mainnet_owner_account_stdio as mod
from simmer_master.multiprovider import sx_mainnet_owner_balance_stdio as balance

KEY = "synthetic-Key-ABC"
SAFE, PROXY = "0x" + "Ab" * 20, "0x" + "Cd" * 20
USER, TOKEN, ESCROW = ("0x" + c * 40 for c in "e12")
HASH, OTHER = "0x" + "3" * 64, "0x" + "4" * 64
CRED = mod.Credentials(KEY, SAFE.lower())
META = {"chainId": 4162, "domain": {"chainId": 4162},
        "activeAsset": {"symbol": "USDC", "baseToken": TOKEN, "escrowAddress": ESCROW, "decimals": 6}}
OWNER = {"obv3ProxyWalletAddress": PROXY, "deployed": True, "multisigSafeAddress": SAFE}
AMOUNTS = {"availableAmount": "5", "pendingAvailableAmount": "-5", "escrowedAmount": "0", "pendingEscrowAmount": "0"}
WHO = {"userAddress": USER, "wallet": PROXY}
TIME = "2026-12-24T18:45:07.437Z"
BALANCE, POSITIONS, ORDERS, TRADES, LEDGER = mod.NAMES
# Shapes copied from the official examples read on 2026-12-24; values are synthetic.
ROWS = {
    BALANCE: WHO | {"tokenAddress": TOKEN, "escrowAddress": ESCROW} | AMOUNTS,
    POSITIONS: {"marketHash": HASH, "market": {"status": "ACTIVE", "marketHash": HASH, "teamOneName": "A", "type": 226,
                "gameTime": 1773453600, "line": 2.5, "__type": "Market"}, "totalStake": "300", "maxWin": "200",
                "netMaxWin": "198", "maxLoss": "-100", "isOutcomeOneMaxWin": True,
                "odds": {"outcomeOne": "40", "outcomeTwo": "50"}, "pnl": None, "tradeCount": 2, "betTime": TIME, "updatedAt": TIME},
    ORDERS: WHO | {"id": HASH, "marketHash": OTHER, "isBettingOutcomeOne": True, "percentageOdds": "40000000000000000000",
                   "totalBetSize": "2000000", "remainingSize": "1000000", "expiry": TIME, "status": "ACTIVE",
                   "inactiveReason": None, "eventId": "L12952568", "createdAt": TIME, "updatedAt": TIME},
    TRADES: WHO | {"tradeId": HASH, "marketHash": OTHER, "isBettingOutcomeOne": False, "isMaker": False, "isParlay": False,
                   "totalStake": "1", "totalReturn": "2", "netTotalReturn": "2", "weightedAverageOdds": "4",
                   "ceRefundAmount": "0", "ceRefundFeeAmount": "0", "usedBetCredits": False, "fillCount": 2,
                   "ownOrderIds": [OTHER], "status": "LOCKED", "betTime": TIME, "gameTime": TIME, "createdAt": TIME,
                   "updatedAt": TIME, "settlement": None, "externalUserId": "UNLISTED"},
    LEDGER: {"eventType": "DEPOSIT", "eventStatus": "SUCCESS", "tokenAddress": TOKEN, "escrowAddress": ESCROW, **AMOUNTS,
             "transactionHash": "0x" + "9" * 64, "depositType": "FROM_EOA", "createdAt": TIME},
}
ARGS = {POSITIONS: {"view": "OPEN"}}
URL = {name: "https://api.sx.bet" + spec.path for name, spec in mod.READS.items()}


def page(name, *rows, **data):
    return {mod.READS[name].rows: list(rows), **data}


def encode(data):
    return json.dumps({"status": "success", "data": data}).encode()


class Wire:
    """One log for every request: the order is part of the contract."""
    def __init__(self, *answers, meta=META, owner=OWNER):
        self.log, self.answers, self.meta, self.owner = [], list(answers), meta, owner

    async def get(self, url, key=None, pairs=()):
        self.log.append((url, key, tuple(pairs)))
        await asyncio.sleep(0)
        answer = self.meta if url == mod.METADATA else self.owner if url == mod.PROXY_URL else self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer if type(answer) is bytes else encode(answer)

    def pages(self):
        return [entry for entry in self.log if entry[0] not in (mod.METADATA, mod.PROXY_URL)]


class AccountTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now = 1000.0
        clock = patch.object(mod, "monotonic", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    async def calls(self, wire, *requests):
        """The same process answers every request, far enough apart."""
        out, server = [], mod.build_server(mod.AccountReader(CRED, request=wire.get))
        async with create_connected_server_and_client_session(server) as client:
            for name, args in requests:
                args = args(out[-1].structured_content) if callable(args) else args
                out.append(await client.call_tool(name, args))
                self.now += mod.MIN_CALL_GAP
        return out

    async def one(self, wire, name, args=None):
        [result] = await self.calls(wire, (name, ARGS.get(name, {}) if args is None else args))
        return result

    def refused(self, result, code):
        self.assertTrue(result.is_error, result.structured_content)
        self.assertEqual([c.text for c in result.content], [code])
        self.assertIsNone(result.structured_content)

    async def test_five_read_only_tools_and_exact_requests(self):
        wire = Wire()
        server = mod.build_server(mod.AccountReader(CRED, request=wire.get))
        async with create_connected_server_and_client_session(server) as client:
            tools = (await client.list_tools()).tools
        self.assertEqual([t.name for t in tools], list(mod.NAMES))
        self.assertTrue(all(t.annotations.read_only_hint and not t.annotations.destructive_hint for t in tools))
        self.assertTrue(all(t.input_schema["additionalProperties"] is False for t in tools))
        self.assertEqual(wire.log, [])
        size = ("perPage", "50")
        for name, args, pairs in (
                (BALANCE, {}, ()), (POSITIONS, {"view": "OPEN"}, (size, ("status", "MATCHED,LOCKED"))),
                (POSITIONS, {"view": "SETTLED"}, (size, ("status", "SETTLED"))), (ORDERS, {}, (size,)),
                (TRADES, {}, (size, ("sortAsc", "false"))),
                (TRADES, {"status": "LOCKED"}, (size, ("sortAsc", "false"), ("status", "LOCKED"))),
                (LEDGER, {}, (size,)), (LEDGER, {"event_type": "DEPOSIT"}, (size, ("eventType", "DEPOSIT")))):
            wire = Wire(page(name, ROWS[name]))
            with self.subTest(name=name, args=args):
                result = await self.one(wire, name, args)
                self.assertFalse(result.is_error, result.content)
                self.assertEqual(wire.log, [("https://api.sx.bet/metadata/obv3", None, ()),
                                            ("https://api.sx.bet/user/proxy", KEY, ()), (URL[name], KEY, pairs)])
                data = result.structured_content
                self.assertEqual((data["environment"], data["source"], data["identity_pin"], data["execution"], data["certification"]),
                                 ("MAINNET", "ISOLATED_FIXTURE", "SAFE_MATCHED_PROXY_DERIVED", "DISABLED", "NOT_RUN"))
                self.assertEqual(len(data[mod.READS[name].rows]), 1)
                for private in (KEY, SAFE[2:], PROXY[2:], USER[2:], "UNLISTED", "9" * 64):
                    self.assertNotIn(private.lower(), str(result).lower())

    async def test_published_values_null_and_absent_stay_different(self):
        [row] = (await self.one(Wire(page(POSITIONS, ROWS[POSITIONS])), POSITIONS)).structured_content["positions"]
        self.assertEqual((row["pnl"], row["maxLoss"], row["market"]["line"], row["market_link"]), (None, "-100", "2.5", "SAME_HASH"))
        self.assertEqual(row["not_returned"], ["market." + k for k in mod._MARKET if k not in ROWS[POSITIONS]["market"]])
        [row] = (await self.one(Wire(page(TRADES, ROWS[TRADES])), TRADES)).structured_content["trades"]
        self.assertEqual((row["settlement"], row["ceRefundAmount"], row["ownOrderIds"]), (None, "0", [OTHER]))
        entry = {k: v for k, v in ROWS[LEDGER].items() if k != "escrowedAmount"}
        [row] = (await self.one(Wire(page(LEDGER, entry)), LEDGER)).structured_content["entries"]
        self.assertNotIn("escrowedAmount", row)
        self.assertEqual(row["not_returned"], ["escrowedAmount", "tradeId", "orderId", "marketHash", "withdrawalType"])
        self.assertEqual((row["availableAmount"], row["pendingAvailableAmount"], row["asset_symbol"], row["asset_decimals"]),
                         ("5", "-5", "USDC", 6))
        [row] = (await self.one(Wire(page(ORDERS, ROWS[ORDERS])), ORDERS)).structured_content["orders"]
        self.assertEqual((row["remainingSize"], row["expiryState"], row["settlement"]), ("1000000", "VALUE", "NOT_INFERRED"))
        self.assertEqual((row["inactiveReason"], row["not_returned"], "clientOrderId" in row), (None, ["clientOrderId"], False))
        order = {k: v for k, v in ROWS[ORDERS].items() if k != "inactiveReason"} | {"clientOrderId": "mine"}
        [row] = (await self.one(Wire(page(ORDERS, order)), ORDERS)).structured_content["orders"]
        self.assertEqual((row["clientOrderId"], row["not_returned"], "inactiveReason" in row), ("mine", ["inactiveReason"], False))
        market = ROWS[POSITIONS]["market"] | {"line": None}
        [row] = (await self.one(Wire(page(POSITIONS, ROWS[POSITIONS] | {"market": market})), POSITIONS)).structured_content["positions"]
        self.assertEqual((row["market"]["line"], "market.line" in row["not_returned"]), (None, False))
        for name, change, absent in ((POSITIONS, {"odds": {"outcomeOne": "4"}}, "odds.outcomeTwo"),
                                     (TRADES, {"settlement": {"outcome": 0}}, "settlement.settleDate")):
            data = (await self.one(Wire(page(name, ROWS[name] | change)), name)).structured_content
            self.assertIn(absent, data[mod.READS[name].rows][0]["not_returned"])

    async def test_a_position_without_its_own_market_stays_readable(self):
        own = "0x" + "fA" * 32
        bare = {k: v for k, v in ROWS[POSITIONS].items() if k != "market"} | {"marketHash": own}
        for row, link, listed in ((bare, "NOT_PROVIDED", True), (bare | {"market": None}, "NOT_PROVIDED", False),
                                  (bare | {"market": {"type": 1}}, "NOT_PROVIDED", False),
                                  (bare | {"market": {"marketHash": OTHER}}, "DIFFERENT_HASH", False),
                                  (bare | {"market": {"marketHash": own.lower()}}, "SAME_HASH", False)):
            with self.subTest(market=row.get("market", "absent")):
                [out] = (await self.one(Wire(page(POSITIONS, row)), POSITIONS)).structured_content["positions"]
                self.assertEqual((out["market_link"], "market" in out["not_returned"], "market" in out), (link, listed, not listed))
                self.assertEqual((out["marketHash"], out["totalStake"]), (own, "300"))

    async def test_a_published_name_with_a_tab_does_not_hide_the_page(self):
        market = ROWS[POSITIONS]["market"]
        names = {"leagueLabel": "Sail GP\t", "teamOneName": "a\r\nb", "outcomeVoidName": None}
        [row] = (await self.one(Wire(page(POSITIONS, ROWS[POSITIONS] | {"market": market | names})), POSITIONS)).structured_content["positions"]
        self.assertEqual({key: row["market"][key] for key in names}, names)
        # Text is the published type; a number keeps leaving as a string, as before.
        [row] = (await self.one(Wire(page(POSITIONS, ROWS[POSITIONS] | {"market": market | {"group1": 1.5}})), POSITIONS)).structured_content["positions"]
        self.assertEqual(row["market"]["group1"], "1.5")
        for change in ({"leagueLabel": "a\x1bb"}, {"leagueLabel": "a\ud800"}, {"leagueLabel": SAFE + "\tb"},
                       {"leagueLabel": "a\t" * 257}, {"status": "ACTIVE\t"}, {"sportXeventId": "e\t"}):
            with self.subTest(change=change):
                self.refused(await self.one(Wire(page(POSITIONS, ROWS[POSITIONS] | {"market": market | change})), POSITIONS),
                             "INVALID_RESPONSE")

    async def test_another_token_is_never_named_as_the_active_asset(self):
        for change in ({"tokenAddress": USER}, {"escrowAddress": USER}):
            [row] = (await self.one(Wire(page(LEDGER, ROWS[LEDGER] | change)), LEDGER)).structured_content["entries"]
            self.assertEqual((row["asset_identity"], row["asset_symbol"], row["asset_decimals"]), ("UNVERIFIED", None, None))

    async def test_no_rows_is_a_checked_owner_with_an_empty_page(self):
        for name in mod.NAMES[1:]:
            data = (await self.one(Wire(page(name)), name)).structured_content
            self.assertEqual((data[mod.READS[name].rows], data["identity_pin"], data["page_state"], data["next_cursor"]),
                             ([], "SAFE_MATCHED_PROXY_DERIVED", "LAST_PAGE", None))

    async def test_wrong_owner_stops_before_any_account_data(self):
        for change in ({"multisigSafeAddress": USER}, {"multisigSafeAddress": None}, {"deployed": False}, {"deployed": 1},
                       {"obv3ProxyWalletAddress": None}, {"obv3ProxyWalletAddress": SAFE}, {"obv3ProxyWalletAddress": "0x" + "0" * 40}):
            wire = Wire(owner=OWNER | change)
            with self.subTest(change=change):
                self.refused(await self.one(wire, TRADES), "OWNER_PIN_MISMATCH")
                self.assertEqual(wire.pages(), [])
        for name in (BALANCE, ORDERS, TRADES):
            for wallet in (USER, SAFE, None):
                self.refused(await self.one(Wire(page(name, ROWS[name] | {"wallet": wallet})), name), "OWNER_PIN_MISMATCH")

    async def test_wrong_chain_never_sends_the_key(self):
        toronto = META | {"chainId": 79479957, "domain": {"chainId": 79479957}}
        for meta, code in ((toronto, "PRODUCTION_CHAIN_MISMATCH"), (public.ReadError("TRANSPORT_TIMEOUT"), "TRANSPORT_TIMEOUT")):
            wire = Wire(meta=meta)
            self.refused(await self.one(wire, ORDERS), code)
            self.assertEqual(wire.log, [(mod.METADATA, None, ())])

    async def test_pages_are_followed_with_a_local_token(self):
        for name, spec in list(mod.READS.items())[1:]:
            wire = Wire(page(name, ROWS[name], nextKey="cHJvdmlkZXI="), page(name, ROWS[name]))
            first, second = await self.calls(wire, (name, ARGS.get(name, {})), (name, lambda d: {"cursor": d["next_cursor"]}))
            with self.subTest(name=name):
                one, two = first.structured_content, second.structured_content
                self.assertEqual((one["page_state"], two["page_state"], two["next_cursor"]), ("MORE_PAGES", "LAST_PAGE", None))
                self.assertNotIn("cHJvdmlkZXI", str(first))
                before, after = (entry[2] for entry in wire.pages())
                self.assertEqual(after, (*before, ("nextKey", "cHJvdmlkZXI=")))
                self.assertEqual((one["filter"], two["filter"]), (("OPEN",) * 2 if name == POSITIONS else (None, None)))
                self.assertEqual(two["rows_repeated_from_earlier_pages"], 1 if spec.row_id else None)

    async def test_cursor_limits(self):
        follow = lambda d: {"cursor": d["next_cursor"]}
        more = page(TRADES, ROWS[TRADES], nextKey="k1")
        # A provider that hands back a cursor already used would loop for ever.
        *_, last = await self.calls(Wire(more, more), (TRADES, {}), (TRADES, follow))
        self.refused(last, "PAGINATION_DRIFT")
        # The whole path is remembered, not just the previous page; ids ignore case.
        rows = [ROWS[TRADES] | {"tradeId": "0x" + c * 64} for c in "abA"]
        steps = [page(TRADES, row, nextKey=key) for row, key in zip([*rows, rows[1]], ("k1", "k2", "k3", "k1"))]
        *done, last = await self.calls(Wire(*steps), (TRADES, {}), *[(TRADES, follow)] * 3)
        self.refused(last, "PAGINATION_DRIFT")
        self.assertEqual([d.structured_content["rows_repeated_from_earlier_pages"] for d in done], [0, 0, 1])
        wire = Wire(more)
        _, last = await self.calls(wire, (TRADES, {}), (ORDERS, follow))
        self.refused(last, "CURSOR_UNAVAILABLE")
        self.assertEqual(len(wire.pages()), 1)
        reader = mod.AccountReader(CRED, request=Wire(more).get)
        token = (await reader.read(TRADES))["next_cursor"]
        self.now += mod.CURSOR_TTL
        with self.assertRaisesRegex(public.ReadError, "^CURSOR_UNAVAILABLE$"):
            await reader.read(TRADES, {"cursor": token})
        reader = mod.AccountReader(CRED, request=Wire(*[more] * (mod.MAX_CURSORS + 5)).get)
        tokens = []
        for _ in range(mod.MAX_CURSORS + 5):
            tokens.append((await reader.read(TRADES))["next_cursor"])
            self.now += mod.MIN_CALL_GAP
        self.assertEqual(list(reader._cursors), tokens[-mod.MAX_CURSORS:])  # the oldest go first
        data = (await self.one(Wire(page(TRADES, nextKey=None)), TRADES)).structured_content
        self.assertEqual((data["page_state"], data["next_cursor"]), ("END_NOT_PROVEN", None))
        for key in ("", 5, "a b", "\u00e9", "x" * 4097):
            self.refused(await self.one(Wire(page(TRADES, nextKey=key)), TRADES), "INVALID_RESPONSE")

    async def test_malformed_answers(self):
        nameless = {k: v for k, v in ROWS[POSITIONS].items() if k != "marketHash"}
        good = {name: encode(page(name, ROWS[name])).decode() for name in mod.NAMES}
        cases = [(TRADES, answer) for answer in (b"[]", b"no", b"\xff", b"[" * 100000, b'{"status":"success","data":null}',
                 good[TRADES].replace('"success"', '"failure"').encode(), good[TRADES].replace('"UNLISTED"', "NaN").encode(),
                 good[TRADES].replace('"externalUserId"', '"wallet"').encode())]
        cases += [(POSITIONS, page(POSITIONS, nameless)), (POSITIONS, page(POSITIONS, nameless | {"market": None}))]
        for name in mod.NAMES[1:]:
            row = ROWS[name]
            cases += [(name, {}), (name, page(name, 5)), (name, {mod.READS[name].rows: {}}),
                      (name, page(name, *[row] * 51)), (name, page(name, row | {"marketHash": "0x1"}))]
            if name != LEDGER:
                cases += [(name, page(name, row, row)), (name, page(name, row | {mod.READS[name].row_id: None}))]
        cases += [(name, page(name, ROWS[name] | change)) for name, change in (
            (POSITIONS, {"market": 5}), (POSITIONS, {"market": {"marketHash": "0x1"}}), (POSITIONS, {"totalStake": 300}),
            (POSITIONS, {"isOutcomeOneMaxWin": "true"}), (POSITIONS, {"betTime": "x" + SAFE}),
            (ORDERS, {"status": "INACTIVE"}), (ORDERS, {"remainingSize": "3000000"}), (ORDERS, {"totalBetSize": "1e6"}),
            (ORDERS, {"eventId": "L" + PROXY[2:].lower()}), (ORDERS, {"eventId": "L" + USER[2:]}), (TRADES, {"totalStake": "1e6"}), (TRADES, {"fillCount": "2"}),
            (TRADES, {"ownOrderIds": ["x"]}), (TRADES, {"settlement": []}), (TRADES, {"status": KEY}),
            (LEDGER, {"tokenAddress": None}), (LEDGER, {"tokenAddress": SAFE}), (LEDGER, {"escrowAddress": PROXY}),
            (LEDGER, {"availableAmount": 5}))]
        for number, (name, answer) in enumerate(cases):
            with self.subTest(number=number, name=name, answer=str(answer)[:90]):
                self.refused(await self.one(Wire(answer), name), "INVALID_RESPONSE")
        self.refused(await self.one(Wire(page(TRADES, ROWS[TRADES])), TRADES, {"status": "SETTLED"}), "INVALID_RESPONSE")
        self.refused(await self.one(Wire(page(LEDGER, ROWS[LEDGER])), LEDGER, {"event_type": "PAYOUT"}), "INVALID_RESPONSE")

    async def test_requests_outside_the_contract_send_nothing(self):
        wire = Wire()
        for name, args in ((BALANCE, {"cursor": "a" * 24}), (BALANCE, {"wallet": USER}), (POSITIONS, {}), (POSITIONS, {"view": "ALL"}),
                           (POSITIONS, {"status": "SETTLED"}), (POSITIONS, {"view": "OPEN", "cursor": "a" * 24}), (TRADES, {"status": None}),
                           (TRADES, {"status": "LOCKED,SETTLED"}), (TRADES, {"status": ["LOCKED"]}), (TRADES, {"cursor": 5}),
                           (TRADES, {"cursor": "short"}), (ORDERS, {"marketHash": HASH}), (LEDGER, {"event_type": "deposit"}),
                           ("sm_sx_create_orders_v3", {}), (balance.BALANCE, {})):
            with self.subTest(name=name, args=args):
                self.refused(await self.one(wire, name, args), "OWNER_READ_SCOPE_DENIED")
        self.refused(await self.one(wire, TRADES, {"cursor": "a" * 24}), "CURSOR_UNAVAILABLE")
        self.assertEqual(wire.log, [])

    async def test_failures_are_sanitized_and_followed_by_a_pause(self):
        for error, code, pause in ((public.ReadError("PROVIDER_RATE_LIMIT", 429, 120.0), "PROVIDER_RATE_LIMIT", 120),
                                   (public.ReadError("PROVIDER_DENIED", 403, 0.0), "PROVIDER_DENIED", mod.MIN_CALL_GAP),
                                   (public.ReadError(KEY), "OWNER_READ_UNAVAILABLE", mod.MIN_CALL_GAP),
                                   (RuntimeError(KEY), "OWNER_READ_UNAVAILABLE", mod.MIN_CALL_GAP)):
            wire = Wire(error, page(ORDERS))
            with self.subTest(code=code):
                server = mod.build_server(mod.AccountReader(CRED, request=wire.get))
                async with create_connected_server_and_client_session(server) as client:
                    self.refused(await client.call_tool(TRADES, {}), code)
                    self.now += pause - 1
                    # The pause belongs to the account, not to one tool.
                    self.refused(await client.call_tool(ORDERS, {}), "PROVIDER_RATE_LIMIT")
                    self.assertEqual(len(wire.log), 3)
                    self.now += 1
                    self.assertFalse((await client.call_tool(ORDERS, {})).is_error)

    async def test_concurrent_reads_send_one_set_of_requests(self):
        wire = Wire(page(ORDERS))
        reader = mod.AccountReader(CRED, request=wire.get)
        done = await asyncio.gather(*(reader.read(ORDERS) for _ in range(4)), return_exceptions=True)
        self.assertEqual([getattr(r, "code", "OK") for r in done], ["OK"] + ["PROVIDER_RATE_LIMIT"] * 3)
        self.assertEqual(len(wire.log), 3)

    async def test_financial_environment_is_denied(self):
        reader = mod.AccountReader(CRED, request=Wire().get)
        with patch.dict(os.environ, {"WALLET_PRIVATE_KEY": ""}):
            with self.assertRaises(FinancialBoundaryError):
                mod.build_server(reader)
            with self.assertRaises(FinancialBoundaryError):
                await reader.read(ORDERS)

    async def test_direct_transport_only_reaches_the_fixed_urls(self):
        seen, real = [], httpx.AsyncClient

        def handler(request):
            seen.append(request)
            return httpx.Response(200, stream=httpx.ByteStream(b"x" * size))

        def client(**kwargs):
            self.assertEqual((kwargs["verify"], kwargs["trust_env"], kwargs["follow_redirects"]), (True, False, False))
            return real(transport=httpx.MockTransport(handler), **kwargs)
        pairs = (("perPage", "50"), ("status", "MATCHED,LOCKED"), ("nextKey", "a+/=&x"))
        with patch.object(balance.httpx, "AsyncClient", client):
            size = mod.MAX_BYTES
            for url, key, query in ((mod.METADATA, None, ()), (mod.PROXY_URL, KEY, ()), (URL[POSITIONS], KEY, pairs)):
                self.assertEqual(len(await mod._https_get(url, key, query)), size)
            self.assertEqual([(r.method, r.url.scheme, r.url.host, r.url.path, r.headers.get("x-sx-api-key"), r.content) for r in seen],
                             [("GET", "https", "api.sx.bet", path, key, b"") for path, key in
                              (("/metadata/obv3", None), ("/user/proxy", KEY), ("/positions-v3", KEY))])
            self.assertEqual(tuple(seen[2].url.params.multi_items()), pairs)
            for url, key, query in ((mod.METADATA, KEY, ()), (mod.PROXY_URL, None, ()), (mod.PROXY_URL, KEY, pairs),
                                    (URL[ORDERS], None, ()), (URL[ORDERS] + "/cancel", KEY, ()), ("https://api.toronto.sx.bet/orders-v3", KEY, ())):
                with self.assertRaisesRegex(public.ReadError, "^OWNER_READ_SCOPE_DENIED$"):
                    await mod._https_get(url, key, query)
            self.assertEqual(len(seen), 3)
            size += 1
            with self.assertRaisesRegex(public.ReadError, "^INVALID_RESPONSE$"):
                await mod._https_get(URL[ORDERS], KEY)
        with patch.object(mod, "_https_get", Wire(page(ORDERS)).get):
            self.assertEqual((await mod.AccountReader(CRED).read(ORDERS))["source"], "SX_MAINNET_PRIVATE_HTTPS_GET")


@unittest.skipUnless(os.name == "posix", "private file checks need POSIX")
class EntryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.good = f"{mod.KEY}={KEY}\n{mod.SAFE}={SAFE}\n"
        self.path = self.write(self.good)
        self.env = {"PATH": os.defpath, "PYTHONPATH": str(Path(mod.__file__).parents[2])}

    def write(self, text, name=mod.FILE, mode=0o600):
        path = self.root / name
        path.write_text(text)
        path.chmod(mode)
        return path

    def test_only_a_private_file_with_the_safe_is_read(self):
        loaded = mod.load(self.path)
        self.assertEqual((loaded.key, loaded.safe), (KEY, SAFE.lower()))
        for private in (KEY, SAFE[2:].lower()):
            self.assertNotIn(private, repr(loaded))
        proxy = f"{balance.PROXY}={PROXY}\n"
        for text in (f"{mod.KEY}={KEY}\n", f"{mod.SAFE}={SAFE}\n", f"{mod.KEY}={KEY}\n{proxy}", self.good + proxy, self.good * 2,
                     self.good.replace(SAFE, "0x" + "0" * 40), self.good.replace(KEY, "a b")):
            with self.subTest(text=text[-60:]), self.assertRaises(ValueError):
                mod.load(self.write(text))
        # The two readers never accept each other's file.
        with self.assertRaises(ValueError):
            mod.load(self.write(self.good, balance.FILE))
        with self.assertRaises(ValueError):
            balance.load(self.write(self.good))
        with self.assertRaises(ValueError):
            mod.load(self.write(self.good, mode=0o640))

    def test_the_two_original_files_are_read_without_a_copy(self):
        key = self.write(KEY, mod.KEY_FILE)
        with self.assertRaises(ValueError):
            mod.load(key)  # the Safe beside it is not optional
        for end in ("", "\n", "\r\n"):
            with self.subTest(end=end):
                self.write(KEY + end, mod.KEY_FILE)
                safe = self.write(SAFE + end, mod.SAFE_FILE)
                loaded = mod.load(key)
                self.assertEqual((loaded.key, loaded.safe), (KEY, SAFE.lower()))
        for name, text in ((mod.KEY_FILE, SAFE + "\n\n"), (mod.KEY_FILE, KEY + "\n" + KEY), (mod.KEY_FILE, KEY + "\n\n"),
                           (mod.KEY_FILE, " " + KEY), (mod.KEY_FILE, ""), (mod.KEY_FILE, "\u00e9"), (mod.KEY_FILE, f"{mod.KEY}={KEY}\n"), (mod.KEY_FILE, self.good),
                           (mod.SAFE_FILE, KEY), (mod.SAFE_FILE, "0x" + "0" * 40), (mod.SAFE_FILE, f"{SAFE}\n{SAFE}"), (mod.SAFE_FILE, "")):
            with self.subTest(name=name, text=text[-50:]):
                self.write(KEY, mod.KEY_FILE), self.write(SAFE, mod.SAFE_FILE)
                with self.assertRaises(ValueError) as caught:
                    mod.load(self.write(text, name).with_name(mod.KEY_FILE))
                self.assertRegex(str(caught.exception), "^SX_[A-Z_]+$")
        for name in (mod.KEY_FILE, mod.SAFE_FILE):
            for unsafe in ("mode", "symlink", "hardlink"):
                with self.subTest(name=name, unsafe=unsafe):
                    self.write(KEY, mod.KEY_FILE), self.write(SAFE, mod.SAFE_FILE)
                    path, other = self.root / name, self.root / "elsewhere"
                    if unsafe == "mode":
                        path.chmod(0o640)
                    elif unsafe == "symlink":
                        path.rename(other), path.symlink_to(other)
                    else:
                        os.link(path, other)
                    with self.assertRaisesRegex(ValueError, "^SX_TORONTO_READ_ENV_UNSAFE$"):
                        mod.load(key)
                    path.unlink(), other.unlink(missing_ok=True)
        # The Safe alone, or a relative path, never starts a read.
        self.write(KEY, mod.KEY_FILE)
        for path in (self.write(SAFE, mod.SAFE_FILE), Path(mod.KEY_FILE)):
            with self.assertRaises(ValueError):
                mod.load(path)

    def test_a_wallet_value_in_the_unlabelled_key_file_is_refused(self):
        self.write(SAFE, mod.SAFE_FILE)
        for digits in ("aB" * 32, "1f" * 20):
            for value in (digits, "0x" + digits, "0X" + digits, digits + "\n", digits + ",", digits + ";", "key:" + digits,
                          "#" + digits, "x" + digits, "0x0x" + digits, digits * 2, "zz" + digits + "zz", digits + "a",
                          "-".join(digits), ":".join(digits[n:n + 2] for n in range(0, len(digits), 2))):
                with self.subTest(size=len(value)), self.assertRaisesRegex(ValueError, "^SX_MAINNET_READ_ENV_INVALID$"):
                    mod.load(self.write(value, mod.KEY_FILE))
        for value in ("a" * 39, "g" * 64, "0x" + "a" * 32, "12345678-90ab-cdef-1234-567890abcdef", "a" * 39 + "z" + "a" * 39):
            with self.subTest(accepted=len(value)):
                self.assertEqual(mod.load(self.write(value, mod.KEY_FILE)).key, value)
        self.assertEqual(mod.load(self.write(self.good.replace(KEY, "a" * 64))).key, "a" * 64)  # a label says what it is

    def test_wrong_configuration_never_echoes_the_value(self):
        for args in ([], [KEY], ["--credentials-file", KEY]):
            done = subprocess.run([sys.executable, "-m", mod.__name__, *args], env=self.env, capture_output=True,
                                  stdin=subprocess.DEVNULL, timeout=30)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (2, b"", b"OWNER_READ_CONFIGURATION_DENIED\n"))

    async def test_real_process_lists_and_denies_without_provider_request(self):
        spec = StdioServerParameters(command=sys.executable, env=self.env, args=["-m", mod.__name__, "--credentials-file", str(self.path)])
        async with asyncio.timeout(30), stdio_client(spec) as (read, write), ClientSession(read, write) as client:
            await client.initialize()
            self.assertEqual([t.name for t in (await client.list_tools()).tools], list(mod.NAMES))
            result = await client.call_tool(TRADES, {"wallet": USER})
            self.assertEqual([c.text for c in result.content], ["OWNER_READ_SCOPE_DENIED"])


if __name__ == "__main__":
    unittest.main()
