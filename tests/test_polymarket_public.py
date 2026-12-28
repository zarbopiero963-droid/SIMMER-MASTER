"""U38 contract fixtures only. No provider traffic."""
from datetime import datetime, timezone, timedelta
from decimal import Decimal
import json
import unittest
from unittest.mock import ANY, patch, MagicMock

import httpx

from simmer_master.multiprovider.core import Environment, Market, MarketKey, Profile
from simmer_master.multiprovider.polymarket_public import (
    CLOB, DATA, GAMMA, MAX_BYTES, PAPER_PUBLIC, Cursor, PolymarketPublicRead, ReadError,
)

CONDITION = "0x" + "12" * 32
OTHER = "0x" + "ab" * 32
TX = "0x" + "45" * 32
RES_TS = "2026-12-19T13:22:30.123456789Z"
LOCAL = datetime(2026, 12, 21, 12, 4, tzinfo=timezone(timedelta(hours=1)))


def market_row(version="v2", **extra):
    return {"id": "123", "slug": "event-market", "question": "Did it happen?", "closed": True,
            "conditionId": CONDITION, "version": version, "outcomes": '["Yes","No"]',
            "outcomePrices": '["1","0"]', "clobTokenIds": '["1234567","7654321"]',
            "positionIds": ["56", "57"], **extra}


def book(**extra):
    return {"market": CONDITION, "asset_id": "56", "timestamp": "1794612345678",
            "bids": [{"price": "0.329000", "size": "12.12345"}], "asks": [],
            "tick_size": "0.01", "last_trade_price": "0.33", **extra}


def trade(**extra):
    return {"condition_id": CONDITION, "token_id": "56", "outcome_index": 0, "side": "BUY",
            "outcome": "Yes", "timestamp": 1794612345, "transaction_hash": TX, "size": 0.1,
            "price": 0.56, "proxy_wallet": "private-fixture-wallet", "name": "unneeded profile", **extra}


def page(rows, cursor=None):
    return {"data": rows, "pagination": {"limit": 20, "offset": 0, "has_more": cursor is not None, "next_cursor": cursor}}


def resolution(**extra):
    return {"condition_id": CONDITION, "status": "resolved", "resolved_at": RES_TS,
            "resolved_block": 2, "payouts": [500000, 500000], "resolution_source": "derived",
            "log_index": "0", "transaction_hash": TX, "last_update_timestamp": RES_TS, **extra}


class PublicReadTests(unittest.TestCase):
    def setUp(self):
        self.calls, self.next = [], None
        self.reader = PolymarketPublicRead(self.transport, lambda: LOCAL)

    def transport(self, method, url, pairs):
        self.calls.append((method, url, dict(pairs)))
        assert self.next is not None, "Unexpected I/O"
        result, self.next = self.next, None
        return result

    def queue(self, result, status=200):
        self.next = status, result if isinstance(result, bytes) else json.dumps(result).encode()

    def deny(self, code, op, *, before_io=False, **kwargs):
        n = len(self.calls)
        with self.assertRaisesRegex(ReadError, "^" + code + "$") as caught:
            self.reader.read(op, **kwargs)
        if before_io:
            self.assertEqual(len(self.calls), n)
        return caught.exception

    def market(self):
        self.queue({"markets": [market_row()]})
        return self.reader.read("markets", version="v2").data["markets"][0]["market"]

    def test_event_cursor_provenance(self):
        self.queue({"events": [{"id": "4", "slug": "event", "title": "Public event", "ignored": "x"}],
                    "next_cursor": "opaque/+=="})
        row = self.reader.read("events", version="v2", limit=1)
        self.assertEqual(row.profile, PAPER_PUBLIC)
        self.assertEqual(row.source, "POLYMARKET_PUBLIC_REST_INJECTED")
        self.assertEqual(row.received_at, LOCAL.astimezone(timezone.utc))
        self.assertEqual(row.endpoint, GAMMA + "/events/keyset")
        self.assertEqual(row.data, {"events": ({"id": "4", "title": "Public event", "slug": "event"},)})
        self.queue({"events": [], "next_cursor": None})
        last = self.reader.read("events", version="v2", limit=1, cursor=row.cursor)
        self.assertIsNone(last.cursor)
        self.assertEqual(self.calls[-1], ("GET", GAMMA + "/events/keyset", {
            "version": "v2", "closed": "false", "limit": "1", "after_cursor": "opaque/+==",
        }))

    def test_gamma_version_selects_identity_not_other_field_or_final_quote(self):
        for version, assets in (("v1", ("1234567", "7654321")), ("v2", ("56", "57"))):
            with self.subTest(version=version):
                self.queue({"markets": [market_row(version)]})
                result = self.reader.read("markets", version=version, closed="any", condition=CONDITION)
                m = result.data["markets"][0]
                self.assertEqual(m["market"].key, MarketKey(PAPER_PUBLIC, CONDITION))
                self.assertEqual(tuple(x.native_id for x in m["market"].outcomes), assets)
                self.assertTrue(m["closed"])
                self.assertFalse({"outcomePrices", "resolved"} & m.keys())
                self.assertEqual(self.calls[-1], ("GET", GAMMA + "/markets/keyset", {
                    "version": version, "closed": "any", "condition_ids": CONDITION, "limit": "20",
                }))

    def test_gamma_partial_and_conflicts(self):
        for row in (market_row(None), market_row(positionIds=None), market_row(conditionId=None),
                    market_row(outcomes=None), market_row(positionIds=[])):
            self.queue({"markets": [row]})
            self.assertNotIn("market", self.reader.read("markets", version="v2").data["markets"][0])
        for row, expected in (
            (market_row("v1"), "PROTOCOL_MISMATCH"), (market_row(conditionId=OTHER), "INSTRUMENT_MISMATCH"),
            (market_row(positionIds=["56", "56"]), "INVALID_RESPONSE"),
            (market_row(positionIds='["56","57"]'), "INVALID_RESPONSE"),
            (market_row(positionIds=[str(2**256), "57"]), "INVALID_RESPONSE"),
            (market_row(outcomes='["x"," X "]'), "INVALID_RESPONSE"),
        ):
            self.queue({"markets": [row]})
            self.deny(expected, "markets", version="v2", condition=CONDITION)

    def test_cursor_keeps_filters_provider_and_exact_opaque_value(self):
        self.queue(page([trade()], "opaque .+#/&=%"))
        first = self.reader.read("trades", condition=CONDITION, limit=1)
        for kwargs in ({"condition": OTHER, "limit": 1}, {"condition": CONDITION, "limit": 2}):
            self.deny("CURSOR_SCOPE_DENIED", "trades", cursor=first.cursor, before_io=True, **kwargs)
        foreign = Cursor(Profile("other", Environment.PAPER), first.cursor.operation,
                         first.cursor.filters, first.cursor.token)
        self.deny("CURSOR_SCOPE_DENIED", "trades", condition=CONDITION, limit=1,
                  cursor=foreign, before_io=True)
        self.deny("CURSOR_SCOPE_DENIED", "events", cursor=first.cursor, before_io=True)
        self.queue(page([], None))
        z = self.reader.read("trades", condition=CONDITION, limit=1, cursor=first.cursor)
        self.assertEqual(z.data, {"trades": ()})
        self.assertEqual(self.calls[-1], ("GET", DATA + "/v2/trades", {
            "condition": CONDITION, "limit": "1", "taker_only": "true", "cursor": "opaque .+#/&=%",
        }))
        self.queue(page([], first.cursor.token))
        self.deny("INVALID_RESPONSE", "trades", condition=CONDITION, limit=1, cursor=first.cursor)
        self.queue({"data": [], "pagination": {"limit": 20, "offset": 0,
                                                  "next_cursor": "exists", "has_more": False}})
        self.deny("INVALID_RESPONSE", "trades", condition=CONDITION)

    def test_book_identity_price_precision_and_empty_side(self):
        m = self.market()
        self.queue(book())
        b = self.reader.read("book", market=m, asset_id="56")
        self.assertEqual(b.data["bids"], ({"price": Decimal("0.329000"), "size": Decimal("12.12345")},))
        self.assertEqual(b.data["asks"], ())
        self.assertEqual(b.data["timestamp"], "1794612345678")
        self.assertEqual(self.calls[-1], ("GET", CLOB + "/book", {"token_id": "56"}))
        self.queue(b'{"price":0.200000000000000001}')
        p = self.reader.read("price", market=m, asset_id="57", side="SELL")
        self.assertEqual(p.data, {"requested_condition_id": CONDITION, "requested_asset_id": "57",
                                  "requested_side": "SELL", "identity_evidence": "REQUEST_ONLY",
                                  "price": Decimal("0.200000000000000001")})
        self.assertEqual(self.calls[-1], ("GET", CLOB + "/price", {"token_id": "57", "side": "SELL"}))
        self.deny("INVALID_PARAMETERS", "book", market=m, asset_id="1234567", before_io=True)
        outside = Market(MarketKey(Profile("polymarket", Environment.LIVE), CONDITION),
                         "other scope", outcomes=m.outcomes)
        self.deny("INVALID_PARAMETERS", "book", market=outside, asset_id="56", before_io=True)
        for wrong in (book(asset_id="57"), book(market=OTHER)):
            self.queue(wrong)
            self.deny("INSTRUMENT_MISMATCH", "book", market=m, asset_id="56")

    def test_price_never_confirms_caller_fabricated_condition(self):
        genuine = self.market()
        fabricated = Market(MarketKey(PAPER_PUBLIC, OTHER), "other", outcomes=genuine.outcomes)
        self.queue({"price": 0.45})
        z = self.reader.read("price", market=fabricated, asset_id="56", side="BUY")
        self.assertEqual(z.data["requested_condition_id"], OTHER)
        self.assertEqual(z.data["requested_asset_id"], "56")
        self.assertEqual(z.data["identity_evidence"], "REQUEST_ONLY")
        self.assertNotIn("condition_id", z.data)
        self.assertNotIn("asset_id", z.data)
        self.assertEqual(self.calls[-1], ("GET", CLOB + "/price", {"token_id": "56", "side": "BUY"}))
        self.queue(book())
        self.deny("INSTRUMENT_MISMATCH", "book", market=fabricated, asset_id="56")

    def test_data_v2_terminal_may_omit_next_cursor_but_more_must_supply_it(self):
        self.queue({"data": [], "pagination": {"limit": 20, "offset": 0, "has_more": False}})
        snapshot = self.reader.read("trades", condition=CONDITION)
        self.assertIsNone(snapshot.cursor)
        for pagination in ({"has_more": True}, {"has_more": True, "next_cursor": None},
                           {"has_more": True, "next_cursor": ""}, {"next_cursor": None}):
            self.queue({"data": [], "pagination": {"limit": 20, "offset": 0, **pagination}})
            self.deny("INVALID_RESPONSE", "trades", condition=CONDITION)
        self.queue({"data": [], "pagination": {"limit": 20, "offset": False, "has_more": False}})
        self.deny("INVALID_RESPONSE", "trades", condition=CONDITION)

    def test_official_sdk_wire_variants_preserve_absence_and_exact_price(self):
        m = self.market()
        for value in (b'{"price":0.200000000000000001}', b'{"price":"0.200000000000000001"}'):
            self.queue(value)
            p = self.reader.read("price", market=m, asset_id="56", side="BUY")
            self.assertEqual(p.data["price"], Decimal("0.200000000000000001"))
        self.queue(book(timestamp=None, last_trade_price=""))
        b = self.reader.read("book", market=m, asset_id="56")
        self.assertIsNone(b.data["timestamp"])
        self.assertIsNone(b.data["last_trade_price"])
        self.queue({k: v for k, v in book().items() if k not in ("timestamp", "last_trade_price")})
        b = self.reader.read("book", market=m, asset_id="56")
        self.assertNotIn("timestamp", b.data)
        self.assertNotIn("last_trade_price", b.data)
        for row in (book(timestamp=""), book(timestamp=123), book(timestamp=" +123"),
                    book(last_trade_price=" ")):
            self.queue(row)
            self.deny("INVALID_RESPONSE", "book", market=m, asset_id="56")

    def test_invalid_decimal_and_orderbook_levels(self):
        m = self.market()
        for row in (book(bids=[{"price": "1.1", "size": "1"}]),
                    book(bids=[{"price": 0.1, "size": "1"}]),
                    book(bids=[{"price": "0.1", "size": "1"}, {"price": "0.10", "size": "2"}])):
            self.queue(row)
            self.deny("INVALID_RESPONSE", "book", market=m, asset_id="56")
        for raw in (b'{"price":" 0.5"}', b'{"price":-0.1}', b'{"price":NaN}',
                    b'{"price":0.8,"price":0.7}', b'{"price":1e9999}', b'{"price":1e-9999}'):
            self.queue(raw)
            self.deny("INVALID_RESPONSE", "price", market=m, asset_id="56", side="BUY")

    def test_trades_exact_and_never_participant_fields_or_dedup_by_tx(self):
        self.queue(page([trade(price=None), trade(outcome_index=999, outcome="", token_id="7654321")]))
        z = self.reader.read("trades", condition=CONDITION)
        a, b = z.data["trades"]
        self.assertEqual(set(a), {"condition_id", "token_id", "outcome_index", "timestamp",
                                  "transaction_hash", "side", "price", "size", "outcome"})
        self.assertEqual(a["price"], None)
        self.assertEqual(a["size"], Decimal("0.1"))
        self.assertEqual(a["transaction_hash"], b["transaction_hash"])
        self.assertEqual(b["outcome_index"], 999)
        self.assertEqual(b["token_id"], "7654321")
        self.assertNotIn("private-fixture-wallet", repr(z))
        self.queue(page([trade(condition_id=OTHER)]))
        self.deny("INSTRUMENT_MISMATCH", "trades", condition=CONDITION)

    def test_resolution_explicit_distinct_from_closed_quote_and_missing(self):
        for rows, expected in (
            ([], "UNKNOWN"), ([resolution(status="proposed", resolved_at=None,
                                           resolved_block=None, payouts=None)], "UNRESOLVED"),
            ([resolution()], "RESOLVED"),
        ):
            self.queue({"data": rows})
            z = self.reader.read("resolution", condition=CONDITION)
            self.assertEqual(z.data["state"], expected)
        self.assertEqual(z.data["record"]["payouts"], (500000, 500000))
        self.assertEqual(z.data["record"]["resolved_at"], RES_TS)
        self.assertEqual(z.data["record"]["resolution_source"], "derived")
        self.assertNotIn("winner", z.data["record"])
        self.assertEqual(self.calls[-1], ("GET", DATA + "/v2/resolutions", {"condition": CONDITION}))
        for invalid in (resolution(status="disputed"), resolution(status="guess"),
                        resolution(payouts=[1000000, True]), resolution(last_update_timestamp="17250")):
            self.queue({"data": [invalid]})
            self.deny("INVALID_RESPONSE", "resolution", condition=CONDITION)

    def test_resolution_condition_epoch_seconds_wire_form(self):
        stamp = "1794612345"
        row = {"condition_id": CONDITION, "status": "posed", "last_update_timestamp": stamp}
        self.queue({"data": [row]})
        reply = self.reader.read("resolution", condition=CONDITION)
        self.assertEqual(reply.data["state"], "UNRESOLVED")
        self.assertEqual(reply.data["record"]["last_update_timestamp"], stamp)
        self.queue({"data": [{**row, "condition_id": OTHER}]})
        self.deny("INSTRUMENT_MISMATCH", "resolution", condition=CONDITION)
        for invalid in ("179461234", "1794612345000", "0794612345", " 1794612345",
                        "1794612345\n", "179461234x", "2026-02-31T12:00:00Z",
                        1794612345, True, None):
            with self.subTest(invalid=invalid):
                self.queue({"data": [{**row, "last_update_timestamp": invalid}]})
                self.deny("INVALID_RESPONSE", "resolution", condition=CONDITION)
        self.queue({"data": [resolution(resolved_at=stamp, last_update_timestamp=stamp)]})
        self.deny("INVALID_RESPONSE", "resolution", condition=CONDITION)

    def test_game_facts_are_exact_or_absent(self):
        event = {"live": True, "ended": False, "period": "2H", "score": "10-2", "elapsed": "85", "updatedAt": "2026-12-28T16:41:43.918153Z"}
        calls = []

        def game(rows):
            def get(method, url, pairs):
                calls.append((url, dict(pairs)))
                return 200, json.dumps({"markets": rows}).encode()
            return PolymarketPublicRead(get, lambda: LOCAL).read("game", version="v2", condition=CONDITION).data

        def row(**change):
            return market_row(tags=[{"id": "9", "slug": "soccer"}], events=[event | change])
        self.assertEqual(game([row()]), {"tags": {"soccer"}, "live": True, "period": "2H", "score": (10, 2), "elapsed": 85, "updated_ms": 1798476103918,
                                         "starts_ms": None})
        self.assertEqual(calls, [(GAMMA + "/markets/keyset", {"closed": "any", "condition_ids": CONDITION, "include_tag": "true",
                                                              "limit": "2", "version": "v2"})])
        for change, field in (({"score": "1:0"}, "score"), ({"score": "1-0 "}, "score"), ({"score": 1}, "score"), ({"score": "-1-0"}, "score"),
                              ({"elapsed": "HT"}, "elapsed"), ({"elapsed": 85}, "elapsed"), ({"elapsed": ""}, "elapsed"), ({"elapsed": "120"}, "elapsed"), ({"elapsed": "999"}, "elapsed"),
                              ({"period": "PEN"}, "period"), ({"period": "ET"}, "period"), ({"period": ["2H"]}, "period"), ({"period": None}, "period"),
                              ({"updatedAt": "today"}, "updated_ms")):
            with self.subTest(change):
                self.assertIsNone(game([row(**change)])[field])
        for change in ({"live": "true"}, {"live": None}, {"ended": True}, {"ended": "false"}, {"ended": None}, {"finishedTimestamp": "2026-12-28T20:00:00Z"}):
            with self.subTest(change):
                self.assertFalse(game([row(**change)])["live"])
        self.assertEqual([game([row(elapsed=minute, period=period)])["elapsed"] for minute, period in (("1", "1H"), ("90", "2H"), ("119", "2H"))], [1, 90, 119])
        self.assertEqual(game([row(elapsed="", period="HT")])["score"], (10, 2))
        for market, event_start, found in (("2026-12-28 20:00:00+00", "2026-12-28T20:00:00Z", 1798488000000), ("2026-12-28 20:00:00+00", "2026-12-28T20:30:00Z", None),
                                           (None, "2026-12-28T20:00:00Z", None), ("2026-12-28 20:00:00+00", None, None), ("tonight", "tonight", None)):
            with self.subTest(market=market, event=event_start):
                self.assertEqual(game([row(startTime=event_start) | {"gameStartTime": market}])["starts_ms"], found)
        self.assertIsNone(game([row() | {"events": [], "gameStartTime": "2026-12-28 20:00:00+00"}])["starts_ms"])
        for rows in ([], [row(), row()], [row() | {"conditionId": OTHER}]):
            with self.subTest(len(rows)), self.assertRaisesRegex(ReadError, "INSTRUMENT_MISMATCH"):
                game(rows)

    def test_closed_surface_bounds_and_provider_denials(self):
        for op, args, expected in (
            ("execute", {}, "OPERATION_NOT_AVAILABLE"),
            ("https://attacker.invalid", {}, "OPERATION_NOT_AVAILABLE"),
            ("trades", {"condition": CONDITION, "offset": 1}, "UNKNOWN_PARAMETER"),
            ("trades", {"condition": CONDITION, "user": "0xa"}, "UNKNOWN_PARAMETER"),
            ("resolution", {"condition": CONDITION + "," + OTHER}, "INVALID_PARAMETERS"),
            ("events", {"limit": False}, "INVALID_PARAMETERS"),
            ("events", {"limit": 51}, "INVALID_PARAMETERS"),
            ("markets", {"limit": 101}, "INVALID_PARAMETERS"),
            ("games", {"tag": "306"}, "INVALID_PARAMETERS"),
            ("games", {"tag": "0", "type": "moneyline"}, "INVALID_PARAMETERS"),
            ("markets", {"closed": "any"}, "INVALID_PARAMETERS"),
        ):
            self.deny(expected, op, before_io=True, **args)
        for status, code in ((302, "PROVIDER_HTTP_ERROR"), (403, "PROVIDER_DENIED"),
                             (404, "PROVIDER_NOT_FOUND"), (429, "PROVIDER_RATE_LIMIT"),
                             (503, "PROVIDER_UNAVAILABLE")):
            self.queue(b'{"error":"untrusted secret"}', status=status)
            self.assertEqual(self.deny(code, "resolution", condition=CONDITION).http_status, status)
        self.queue(b"0" * (MAX_BYTES + 1))
        self.deny("INVALID_RESPONSE", "events")
        self.assertEqual(len(self.calls), 6)


class DirectTransportTests(unittest.TestCase):
    def setUp(self):
        self.patch = patch("simmer_master.multiprovider.polymarket_public.httpx.Client")
        self.Client = self.patch.start()
        self.addCleanup(self.patch.stop)
        self.http = self.Client.return_value.__enter__.return_value
        self.response = MagicMock(status_code=200, headers={})
        self.response.iter_raw.return_value = iter((b'{"events":[]}',))
        self.http.stream.return_value.__enter__.return_value = self.response
        self.reader = PolymarketPublicRead.direct()

    def test_opt_in_pinned_https_no_env_redirect_or_ambient_credentials(self):
        self.Client.assert_not_called()
        z = self.reader.read("events")
        self.assertEqual(z.source, "POLYMARKET_PUBLIC_REST_HTTPS")
        self.http.stream.assert_called_once_with("GET", GAMMA + "/events/keyset",
                                                params=(("closed", "false"), ("limit", "20"), ("version", "v1")),
                                                extensions={"trace": ANY})
        kwargs = self.Client.call_args.kwargs
        self.assertTrue(kwargs["verify"])
        self.assertFalse(kwargs["trust_env"])
        self.assertFalse(kwargs["follow_redirects"])
        self.assertEqual(kwargs["headers"], {"Accept": "application/json", "Accept-Encoding": "identity"})
        self.assertGreater(kwargs["timeout"].read, 0)
        self.assertLessEqual(kwargs["timeout"].read, 5)

    def test_direct_transport_independent_route_and_method_deny(self):
        for method, url, query in (
            ("POST", GAMMA + "/events/keyset", ()),
            ("GET", "https://gamma-api.polymarket.com.evil.invalid/events/keyset", ()),
            ("GET", CLOB + "/order", ()),
            ("GET", DATA + "/v2/trades", (("user", "private"),)),
            ("GET", DATA + "/v2/trades", (("condition", CONDITION), ("condition", OTHER))),
        ):
            with self.assertRaisesRegex(ReadError, "^TRANSPORT_DENIED$"):
                self.reader.transport(method, url, query)
        self.Client.assert_not_called()

    def test_reject_redirect_refusal_and_compression_without_read_or_retry(self):
        for status in (302, 403, 429):
            self.response.status_code = status
            with self.assertRaises(ReadError) as err:
                self.reader.read("events")
            self.assertEqual(err.exception.http_status, status)
        self.assertEqual(self.http.stream.call_count, 3)
        self.response.status_code = 200
        self.response.headers = {"content-encoding": "gzip"}
        with self.assertRaisesRegex(ReadError, "^INVALID_RESPONSE$"):
            self.reader.read("events")
        self.response.iter_raw.assert_not_called()

    def test_direct_stream_size_and_timeout(self):
        self.response.iter_raw.return_value = iter((b"x" * MAX_BYTES, b"x"))
        with self.assertRaisesRegex(ReadError, "^INVALID_RESPONSE$"):
            self.reader.read("events")
        self.http.stream.side_effect = httpx.ReadTimeout("absolute private path")
        with self.assertRaisesRegex(ReadError, "^TRANSPORT_TIMEOUT$"):
            self.reader.read("events")
        self.assertEqual(self.http.stream.call_count, 2)


if __name__ == "__main__":
    unittest.main()
