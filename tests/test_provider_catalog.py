"""The catalogue of the providers: pages, new and missing things, prices, interruptions, clients. Offline and synthetic."""
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal
import errno
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread, Timer
from time import perf_counter
import unittest
from unittest.mock import patch

from simmer_master import provider_catalog as module
from simmer_master import provider_catalog_service as service
from simmer_master.multiprovider.production_public import ReadError
from simmer_master.multiprovider.sx_paper_read import Page, SXPaperRead
from simmer_master.provider_catalog import Catalog, CatalogError, Item, Kalshi, SXBet, read_all, running, single_writer
from simmer_master.provider_catalog_service import Keeper, answer, catalog_server, main
from test_strategy_paper_sx import SXWorld, row as sx_row

HOUR = 3_600_000
START = "2027-01-10T18:00:00Z"
START_MS = 1799604000000


def market(ticker, event, state="active", bid="0.40", **kw):
    return {"ticker": ticker, "event_ticker": event, "market_type": "binary", "status": state, "title": "T " + ticker, "yes_sub_title": "Home", "no_sub_title": "Not Home",
            "yes_bid_dollars": bid, "yes_ask_dollars": "0.45", "volume_24h_fp": "10.00"} | kw


def event(ticker, series="KXA", markets=("1",), **kw):
    return {"event_ticker": ticker, "series_ticker": series, "title": "Event " + ticker, "markets": [market(f"{ticker}-{name}", ticker, **kw) for name in markets]}


class FakeKalshi:
    """Pages of events as given; a cursor is the number of the next one."""

    def __init__(self, *pages, series=None):
        self.series = series or [{"ticker": "KXA", "title": "Serie A", "tags": ["Soccer"]}, {"ticker": "KXB", "title": "Bundesliga", "tags": ["Soccer"]},
                                 {"ticker": "KXN", "title": "NBA", "tags": ["Basketball"]}]
        self.list, self.named, self.asked, self.fail = list(pages), {}, [], {}

    def read(self, operation, **values):
        self.asked.append((operation, values))
        if (error := self.fail.get(len(self.asked))) is not None:
            raise error
        if operation == "GetSeriesList":
            return Page({"series": self.series}, None)
        if operation == "GetMarkets":
            return Page({"markets": [self.named[name] for name in values["tickers"].split(",") if name in self.named]}, None)
        at = int(values.get("cursor", 0))
        rows = self.list[at] if self.list else []
        stones = [{"id": row["event_ticker"], "type": "soccer", "start_date": START, "primary_event_tickers": [row["event_ticker"]]} for row in rows]
        return Page({"events": rows, "milestones": stones}, str(at + 1) if at + 1 < len(self.list) else None)


def sx_market(name, league=30, sport=5, status="ACTIVE", event="L1", **kw):
    return {"marketHash": "0x" + name * 64, "status": status, "leagueId": league, "sportId": sport, "sportLabel": "Soccer", "leagueLabel": "Serie A", "gameTime": 1799604000,
            "teamOneName": "Roma", "teamTwoName": "Lazio", "outcomeOneName": "Over 2.5", "outcomeTwoName": "Under 2.5", "sportXeventId": event, "type": 2, "line": Decimal("2.5")} | kw


class FakeSX:
    def __init__(self, *pages):
        self.list, self.named = list(pages), {}

    def read(self, operation, **values):
        if operation == "getSports":
            return Page([{"sportId": 5, "label": "Soccer"}, {"sportId": 1, "label": "Basketball"}], None)
        if operation == "getActiveLeagues":
            return Page([{"leagueId": 30, "label": "Serie A", "sportId": 5}, {"leagueId": 1, "label": "NBA", "sportId": 1}], None)
        if operation == "findMarkets":
            return Page([self.named[name] for name in values["marketHashes"] if name in self.named], None)
        at = int(values.get("paginationKey", 0))
        return Page({"markets": self.list[at]}, str(at + 1) if at + 1 < len(self.list) else None)


class Base(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve() / "catalog"
        self.folder.mkdir(0o700)
        self.catalog, self.now = Catalog(self.folder, write=True), HOUR

    def read(self, rest, provider="KALSHI", **kw):
        self.now += HOUR
        return read_all(self.catalog, provider, (Kalshi if provider == "KALSHI" else SXBet)(rest), clock=lambda: self.now, **kw)

    def ids(self, kind, **kw):
        return [row["id"] for row in Catalog(self.folder).search(kind, **kw)["items"]]

    def last(self, provider="KALSHI"):
        return next(row for row in self.catalog.status() if row["provider"] == provider)["lists"][0]["last"]


class ReadingTests(Base):
    def test_every_page_of_kalshi_with_names_prices_and_start(self):
        rest = FakeKalshi([event("E1", markets=("1", "2"))], [event("E2", "KXN"), event("P1", "KXPOLITICS")])
        self.assertIsNone(self.read(rest))
        self.assertEqual((self.ids("SPORT"), self.ids("LEAGUE"), self.ids("EVENT"), self.ids("MARKET")),
                         (["basketball", "soccer"], ["KXA", "KXB", "KXN"], ["E1", "E2"], ["E1-1", "E1-2", "E2-1"]))  # another category is outside this list
        self.assertEqual((self.ids("LEAGUE", sport="SOCCER"), self.ids("EVENT", sport="basketball"), self.ids("MARKET", league="KXA"), self.ids("MARKET", event="E2")),
                         (["KXA", "KXB"], ["E2"], ["E1-1", "E1-2"], ["E2-1"]))
        row = Catalog(self.folder).search("MARKET", event="E2")["items"][0]
        self.assertEqual((row["league_name"], row["event_name"], row["starts_ms"], row["state"], row["over"], row["observed"], row["last_ms"]),
                         ("NBA", "Event E2", START_MS, "active", False, "OBSERVED", self.now))
        self.assertEqual(row["outcomes"][0], {"name": "Home", "side": "yes", "token": "kalshi.yes.E2-1", "bid": "0.40", "ask": "0.45"})
        self.assertEqual((row["outcomes"][1]["bid"], row["native"]["volume_24h_fp"]), (None, "10.00"))  # not published is not zero
        self.assertEqual({name: self.last()[name] for name in ("complete", "code", "pages", "seen", "added", "absent")},
                         {"complete": True, "code": None, "pages": 3, "seen": 10, "added": 10, "absent": 0})

    def test_an_event_without_one_clear_start_has_none(self):
        class Two(FakeKalshi):
            def read(self, operation, **values):
                page = super().read(operation, **values)
                if operation == "GetEvents":
                    page.data["milestones"] = [{"id": "a", "type": "soccer", "start_date": START, "primary_event_tickers": ["E1"]},
                                               {"id": "b", "type": "soccer", "start_date": "2027-01-11T18:00:00Z", "primary_event_tickers": ["E1"]},
                                               {"id": "c", "start_date": START, "primary_event_tickers": ["E2"]},
                                               {"id": "d", "type": "soccer", "start_date": START, "primary_event_tickers": ["E4"]},
                                               {"id": "e", "type": "game", "start_date": START, "primary_event_tickers": ["E4"]}]
                return page
        self.read(Two([event("E1"), event("E2"), event("E3"), event("E4")]))
        self.assertEqual({row["id"]: (row["starts_ms"], row["type"]) for row in self.catalog.search("EVENT")["items"]},
                         {"E1": (None, "soccer"), "E2": (None, None), "E3": (None, None), "E4": (START_MS, None)})

    def test_sx_bet_says_that_prices_need_a_key(self):
        self.assertIsNone(self.read(FakeSX([sx_market("a"), sx_market("b", 77, event="L2", leagueLabel="Coppa")], [sx_market("c")]), "SX_BET"))
        self.assertEqual((self.ids("LEAGUE"), self.ids("LEAGUE", sport="Soccer"), self.ids("EVENT"), self.ids("EVENT", sport="Soccer")), (["1", "30", "77"], ["30", "77"], ["L1", "L2"], ["L1", "L2"]))
        row = self.catalog.search("MARKET", league="30")["items"][0]
        self.assertEqual((row["prices"], row["outcomes"], row["native"]["line"], row["starts_ms"], row["event_name"], row["name"]),
                         ("NEED_A_READ_KEY", [{"name": "Over 2.5", "bid": None, "ask": None}, {"name": "Under 2.5", "bid": None, "ask": None}], "2.5", 1799604000000, "Roma - Lazio", "Over 2.5 / Under 2.5"))
        self.assertEqual(self.last("SX_BET")["seen"], 10)  # an event in two pages is one, and no sign of a list that moved

    def test_new_changed_and_missing_things(self):
        self.read(FakeKalshi([event("E1"), event("E2")]))
        first = self.now
        self.assertEqual(self.ids("MARKET", new_since_ms=0), [])  # everything is new the first time, so nothing is
        rest = FakeKalshi([event("E1", bid="0.60"), event("E3", "KXC")])
        rest.series += [{"ticker": "KXC", "title": "Ligue 1", "tags": ["Soccer"]}]
        self.read(rest)
        self.assertEqual((self.ids("LEAGUE", new_since_ms=first), self.ids("MARKET", new_since_ms=first), self.ids("MARKET", new_since_ms=self.now + 1)), (["KXC"], ["E3-1"], []))
        self.assertEqual((self.ids("MARKET"), self.ids("MARKET", observed=False), self.ids("MARKET", observed=None)), (["E1-1", "E3-1"], ["E2-1"], ["E1-1", "E2-1", "E3-1"]))
        row = self.catalog.search("MARKET", event="E1")["items"][0]
        self.assertEqual((row["outcomes"][0]["bid"], row["first_ms"], row["last_ms"], row["state_ms"]), ("0.60", first, self.now, first))
        gone = self.catalog.search("MARKET", observed=False)["items"][0]
        self.assertEqual((gone["observed"], gone["state"], gone["over"], gone["last_ms"]), ("NOT_OBSERVED", "active", False, first))  # not called closed
        self.assertEqual(self.last()["absent"], 2)
        self.assertEqual(self.ids("MARKET", new_since_ms=self.now), ["E3-1"])
        self.read(rest)
        self.assertEqual(self.last()["absent"], 0)  # told once
        self.read(FakeKalshi([event("E1"), event("E2")]))
        self.assertEqual(self.ids("MARKET", new_since_ms=first + 1), [])  # E2 came back and is not new; E3 is not there

    def test_a_missing_market_is_asked_for_by_name(self):
        self.read(FakeKalshi([event("E1"), event("E2"), event("E3")]))
        rest = FakeKalshi([event("E1")])
        rest.named = {"E2-1": market("E2-1", "E2", "finalized", result="yes")}
        self.read(rest)
        self.assertEqual(rest.asked[-1], ("GetMarkets", {"tickers": "E2-1,E3-1"}))
        rows = {row["id"]: row for row in self.catalog.search("MARKET", observed=False)["items"]}
        self.assertEqual([(rows[name]["state"], rows[name]["over"], rows[name]["league"], rows[name]["starts_ms"], rows[name]["native"].get("result")) for name in ("E2-1", "E3-1")],
                         [("finalized", True, "KXA", START_MS, "yes"), ("active", False, "KXA", START_MS, None)])
        self.assertEqual(rows["E2-1"]["state_ms"], self.now)
        self.read(rest)
        self.assertEqual(rest.asked[-1], ("GetMarkets", {"tickers": "E3-1"}))  # what is over is not asked again

    def test_those_never_asked_for_come_first(self):
        self.read(FakeKalshi([event("E1", markets=[str(n) for n in range(5)])]))
        with patch.object(module, "_LOOKED_AT", 2):
            self.assertEqual(self.catalog.unexplained("KALSHI", 2), [])
            self.read(FakeKalshi([event("E9")]))
        self.assertEqual(self.catalog.unexplained("KALSHI", 4), ["E1-2", "E1-3", "E1-4", "E1-0"])
        with self.assertRaisesRegex(CatalogError, "^INVALID_PAGE$"):
            self.catalog.explain("KALSHI", ["E1-0"], [Item("MARKET", "other")], now_ms=5)

    def test_sx_bet_tells_the_result_of_a_missing_market(self):
        self.read(FakeSX([sx_market("a"), sx_market("b")]), "SX_BET")
        rest = FakeSX([sx_market("a")])
        rest.named = {"0x" + "b" * 64: sx_market("b", status="INACTIVE", outcome=1, reportedDate=1799610000)}
        self.read(rest, "SX_BET")
        row = self.catalog.search("MARKET", observed=False)["items"][0]
        self.assertEqual((row["state"], row["over"], row["native"]["outcome"]), ("INACTIVE", True, 1))

    def test_a_reading_that_is_not_complete_removes_nothing(self):
        self.read(FakeKalshi([event("E1")], [event("E2")]))
        rest = FakeKalshi([event("E1", bid="0.50")], [event("E2")])
        rest.fail[3] = ReadError("TRANSPORT_TIMEOUT")
        with self.assertRaises(ReadError):
            self.read(rest)
        self.assertEqual((self.ids("MARKET"), self.last()["complete"], self.last()["code"], self.last()["ended_ms"]), (["E1-1", "E2-1"], False, "TRANSPORT_TIMEOUT", self.now))
        self.assertEqual(self.catalog.search("MARKET", event="E1")["items"][0]["outcomes"][0]["bid"], "0.50")  # what was read is good
        self.assertEqual(self.catalog.status()[0]["lists"][0]["complete_ms"], self.now - HOUR)
        for code, kw in (("STOPPED", {"pause": lambda: True}), ("DISK_BELOW_FLOOR", {"room": lambda: "DISK_BELOW_FLOOR"})):
            self.assertEqual(self.read(FakeKalshi([]), **kw), code)
            self.assertEqual((self.ids("MARKET"), self.last()["code"]), (["E1-1", "E2-1"], code))
        self.read(FakeKalshi([event("E1")]))
        rest = FakeKalshi([event("E1")])
        self.read(rest, pause=lambda: True)
        self.assertNotIn("GetMarkets", [name for name, _ in rest.asked])  # E2 waits for a whole reading
        for looks, enough in ((0, 5), (1, 6)):  # before and after each of two pages, once more at the end; then before a look, and before it is written
            left = [None] * enough + ["DISK_BELOW_FLOOR"]
            with patch.object(Catalog, "explain") as wrote:
                self.assertEqual(self.read(rest, room=lambda: left.pop(0)), "DISK_BELOW_FLOOR")
            self.assertTrue(self.last()["complete"])  # the list is whole: what is missing is the look at E2
            self.assertEqual(([name for name, _ in rest.asked].count("GetMarkets"), left, wrote.call_count), (looks, [], 0))
        self.read(FakeKalshi([event("E1")], [event("E2")]))
        with patch.object(module, "_PAGES", 2):
            self.assertEqual(self.read(FakeKalshi([event("E1")], [event("E3")])), "PAGE_BUDGET")
        self.assertEqual(self.ids("MARKET"), ["E1-1", "E2-1"])

    def test_a_list_that_moved_while_it_was_read_removes_nothing(self):
        self.read(FakeKalshi([event("E1")], [event("E2")]))
        self.assertEqual(self.read(FakeKalshi([event("E1")], [event("E1")])), "LIST_CHANGED_WHILE_READ")
        self.assertEqual((self.ids("MARKET"), self.last()["complete"], self.last()["seen"]), (["E1-1", "E2-1"], False, 7))

    def test_an_empty_list_of_competitions_is_no_list(self):
        self.read(FakeKalshi([event("E1")]))
        rest = FakeKalshi()
        rest.series = []
        with self.assertRaisesRegex(CatalogError, "^LIST_EMPTY$"):
            self.read(rest)
        self.assertEqual((self.ids("LEAGUE"), self.last()["code"]), (["KXA", "KXB", "KXN"], "LIST_EMPTY"))

        class NoLeagues(FakeSX):
            def read(self, operation, **values):
                return Page([], None) if operation == "getActiveLeagues" else super().read(operation, **values)
        with self.assertRaisesRegex(CatalogError, "^LIST_EMPTY$"):
            self.read(NoLeagues([]), "SX_BET")

    def test_a_page_that_comes_back_is_not_the_end_of_the_list(self):
        """#297, 8189992753, here too: what was not seen would have been told as gone."""
        for provider, fake, name, first, second in (("KALSHI", FakeKalshi, "cursor", [event("E1")], [event("E2")]),
                                                    ("SX_BET", FakeSX, "paginationKey", [sx_market("a")], [sx_market("b", event="L2")])):
            self.assertIsNone(self.read(fake(first, second), provider))
            for back in ("1", "0"):  # the same page at once, or after a longer turn
                class Turning(fake):
                    def read(self, operation, **values):
                        page = super().read(operation, **values)
                        return Page(page.data, back) if values.get(name) == "1" else page
                with self.subTest(provider=provider, back=back):
                    self.now += HOUR
                    with self.assertRaisesRegex(CatalogError, "^PAGES_REPEATED$"):
                        self.read(Turning(first, []), provider)
                    self.assertEqual(self.last(provider)["code"], "PAGES_REPEATED")
                    self.assertEqual(self.catalog.unexplained(provider, 10), [])

    def test_two_lists_of_one_provider_do_not_deny_each_other(self):
        def reading(scope, *names, code=None):
            self.now += 1
            number = self.catalog.begin("KALSHI", scope, now_ms=self.now)
            self.catalog.page(number, [Item("MARKET", name, name) for name in names], now_ms=self.now)
            return self.catalog.end(number, now_ms=self.now, code=code)
        reading("one", "a", "b"), reading("two", "b", "c")
        self.assertEqual((reading("one", "a"), self.ids("MARKET")), (1, ["a", "b", "c"]))  # b is still in the other
        self.assertEqual((reading("two", "c"), self.ids("MARKET"), self.ids("MARKET", observed=False)), (1, ["a", "c"], ["b"]))
        self.now += 40 * 24 * HOUR
        reading("one", "a")
        self.assertEqual(self.ids("MARKET", observed=None), ["a", "c"])  # c is old, but its own list still has it
        reading("three", "d")
        self.assertEqual(self.ids("MARKET", new_since_ms=0), [])  # the first of its own list
        self.assertEqual({row["scope"] for row in self.catalog.status()[0]["lists"]}, {"one", "two", "three"})

    def test_an_older_copy_does_not_replace_a_newer_one(self):
        self.now = START_MS
        self.read(FakeKalshi([event("E1", bid="0.60", updated_time="2027-01-02T00:00:00Z")]))
        self.read(FakeKalshi([event("E1", bid="0.10", updated_time="2027-01-01T00:00:00Z")]))
        row = self.catalog.search("MARKET")["items"][0]
        self.assertEqual((row["outcomes"][0]["bid"], row["last_ms"]), ("0.60", self.now))
        self.read(FakeKalshi([event("E1", bid="0.70", updated_time="2027-01-02T00:00:00Z")]))
        self.assertEqual(self.catalog.search("MARKET")["items"][0]["outcomes"][0]["bid"], "0.70")
        self.read(FakeKalshi([event("E1", bid="0.75", updated_time="2099-01-01T00:00:00Z")]))  # a date that has not come yet is no newer copy
        self.read(FakeKalshi([event("E1", bid="0.80", updated_time="2027-01-03T00:00:00Z")]))
        self.assertEqual(self.catalog.search("MARKET")["items"][0]["outcomes"][0]["bid"], "0.80")

    def test_a_full_catalogue_goes_on_when_older_things_are_gone(self):
        """#300 R1 B1: it stopped for ever, with half of the file free."""
        def day(number, count=400):  # half of the markets are new every day
            return FakeKalshi(*([event(f"E{number * count // 2 + n}") for n in range(start, start + 100)] for start in range(0, count, 100)))

        def most(mib):
            return {"room": lambda: None if self.catalog.make_room(int(mib * 2**20), now_ms=self.now, keep_days=30) else "CATALOG_FULL"}
        codes, sizes = [], []
        for number in range(12):
            self.now += 23 * HOUR
            codes.append(self.read(day(number), **most(0.7)))
            self.assertLess(self.catalog.size(), 0.8 * 2**20)
            sizes.append(self.catalog.path.stat().st_size)
        self.assertEqual(codes, [None] * 12)
        self.assertGreater(sizes[-1], 0.7 * 2**20)  # the file itself stays above the limit
        self.assertEqual(self.catalog.search("MARKET", event="E2599")["items"][0]["last_ms"], self.now)
        self.assertEqual(self.ids("MARKET", event="E0", observed=None), [])  # forgotten before its thirty days: the oldest first
        self.assertEqual(self.last()["code"], None)

    def full(self, mib, keep_days=30):
        return lambda: None if self.catalog.make_room(int(mib * 2**20), now_ms=self.now, keep_days=keep_days) else "CATALOG_FULL"

    def test_a_full_catalogue_goes_on_after_a_stop_or_a_crowded_day(self):
        """#300 R2 B1-bis: what a reading had to write no longer fitted beside what only its end could take away."""
        def listed(at, more=0):  # each stays for sixteen readings, two days
            first = max(at - 15, 0) * 10
            rows = [event(f"E{n}") for n in range(first, at * 10 + 10)] + [event(f"M{at}-{n}") for n in range(more)]
            return FakeKalshi(*(rows[start:start + 50] for start in range(0, len(rows), 50)))
        for stop, crowd in ((8, 0), (24, 0), (0, 100)):  # the list takes 0.23 MiB, a crowded one far more than the limit
            with self.subTest(stop=stop, crowd=crowd):
                codes, at = [], 0
                for turn in range(120):
                    at += 1 + (stop if turn == 40 else 0)
                    self.now += 2 * HOUR + (stop * 3 * HOUR if turn == 40 else 0)
                    codes.append(self.read(listed(at, crowd if 40 <= turn < 48 else 0), room=self.full(0.3), keep_days=30))
                self.assertEqual([turn for turn, code in enumerate(codes) if code], list(range(40, 48)) if crowd else [])  # and at once again after it
                self.assertLessEqual(set(codes), {None, "CATALOG_FULL"})
                self.assertEqual(len(self.ids("MARKET", limit=200)), 160)

    def test_a_catalogue_too_small_for_what_is_listed_says_so_and_recovers(self):
        many = FakeKalshi(*([event(f"E{n}") for n in range(start, start + 100)] for start in range(0, 600, 100)))
        for _ in range(3):
            self.assertEqual(self.read(many, room=self.full(0.3)), "CATALOG_FULL")
            self.assertLess(self.catalog.size(), 0.45 * 2**20)
        self.assertIsNone(self.read(many, room=self.full(2)))
        self.assertIsNone(self.read(FakeKalshi([event("F1")]), room=self.full(0.3)))
        self.assertEqual(self.ids("MARKET"), ["F1-1"])

    def test_who_is_forgotten_first_and_how_many(self):
        def reading(provider, *names, end=True):
            self.now += 1
            number = self.catalog.begin(provider, "s", now_ms=self.now)
            self.catalog.page(number, [Item("MARKET", name, "x" * 400) for name in names], now_ms=self.now)
            return end and self.catalog.end(number, now_ms=self.now)
        gone, kept, other = ([f"{letter}{n:03d}" for n in range(200)] for letter in "zma")
        reading("SX_BET", *other)
        self.now += 25 * HOUR  # seen longer ago than anything else, but listed
        for start in range(0, 200, 50):
            reading("KALSHI", *gone[::-1][start:start + 50])  # the names of the oldest do not come first
        reading("KALSHI", *kept)
        used, held = self.catalog.size(), lambda: {row["id"] for row in self._all()}
        with patch.object(module, "_GONE", 7):
            self.assertTrue(self.catalog.make_room(used, now_ms=self.now, keep_days=1))  # a tenth of the limit, not all there is
        left = held()
        self.assertTrue({*kept, *other, *gone[:50]} <= left)
        self.assertFalse(set(gone[150:]) & left)
        self.assertTrue(400 < len(left) < 560, len(left))
        self.assertFalse(self.catalog.make_room(10, now_ms=self.now, keep_days=1))  # nothing is being read: what is listed stays
        self.assertEqual(held(), {*kept})
        reading("SX_BET", *other)
        reading("KALSHI", *kept[:20], end=False)
        self.assertFalse(self.catalog.make_room(10, now_ms=self.now, keep_days=1))  # what this reading has not met goes, and nothing of another provider
        self.assertEqual(held(), {*kept[:20], *other})
        self.assertFalse(self.catalog.make_room(10, now_ms=self.now + 25 * HOUR, keep_days=1))
        self.assertEqual(held(), set())

    def test_making_room_is_quick_and_seldom(self):
        """#300 R3: every look compared each thing with all the others, and was repeated at every page."""
        def names(letter):
            return [module.hashlib.sha256(f"{letter}{n}".encode()).hexdigest() for n in range(6000)]  # in no order, as those of a provider

        def reading(rows, room=lambda: None):
            self.now += 1
            number, taken = self.catalog.begin("SX_BET", "s", now_ms=self.now), 0
            for start in range(0, len(rows), 100):
                began = perf_counter()
                self.assertIsNone(room())
                taken += perf_counter() - began
                self.catalog.page(number, [Item("MARKET", name, "x" * 200) for name in rows[start:start + 100]], now_ms=self.now)
            self.catalog.end(number, now_ms=self.now)
            return taken
        old, new = names("a"), names("b")
        reading(old)
        limit, forgotten, real = int(self.catalog.size() * 1.1), [], Catalog._forget
        with patch.object(Catalog, "_forget", staticmethod(lambda con, rows: (forgotten.append(len(rows)), real(con, rows)))):
            taken = reading(new, lambda: None if self.catalog.make_room(limit, now_ms=self.now, keep_days=30) else "CATALOG_FULL")
        self.assertLess(taken, 5)  # a tenth of it is usual; it was minutes
        self.assertLess(len([count for count in forgotten if count]), 15)
        self.assertLess(sum(forgotten), 6500)
        self.assertLess(self.catalog.size(), limit * 1.15)
        self.assertEqual(self.catalog.status()[0]["held"]["MARKET"]["observed"], 6000)

    def test_what_was_still_listed_and_is_forgotten_is_counted(self):
        """#300 R3 2, 4"""
        self.read(FakeSX([sx_market("a"), sx_market("b", event="L2")]), "SX_BET")
        self.read(FakeKalshi([event("E1", markets="1234567"), event("E2")]))
        self.read(FakeKalshi([event("E2")], [event("E3")]))
        self.assertEqual(self.last()["forgotten"], 0)
        with patch.object(Catalog, "end", side_effect=CatalogError("DISK_FULL")), self.assertRaises(CatalogError):
            self.read(FakeSX([sx_market("a")]), "SX_BET")  # one whose end is not written is not under way
        held = self.ids("MARKET"), self.ids("EVENT"), self.ids("LEAGUE")
        number = self.catalog.begin("KALSHI", Kalshi.scope, now_ms=self.now + 1)
        while self.ids("MARKET", observed=False) + self.ids("EVENT", observed=False):  # those of no list go first, and are not counted
            self.assertEqual(((self.ids("MARKET"), self.ids("EVENT"), self.ids("LEAGUE")), self.last()["forgotten"]), (held, 0))
            with patch.object(Catalog, "size", side_effect=[100, 1]):
                self.assertTrue(self.catalog.make_room(98, now_ms=self.now, keep_days=30))
        self.catalog.end(number, now_ms=self.now + 2, code="STOPPED")
        kept = self.catalog.search("MARKET", provider="KALSHI")["items"]
        self.assertNotIn(None, [row["event_name"] for row in kept])  # no market without its event, when they are of the same page
        gone = len(sum(held, [])) - len(self.ids("MARKET") + self.ids("EVENT") + self.ids("LEAGUE"))
        self.assertEqual((gone > 0, self.last()["forgotten"], self.catalog.readings(provider="KALSHI")["readings"][0]["forgotten"]), (True, gone, gone))
        self.assertEqual(len(self.ids("MARKET", provider="SX_BET")), 2)

    def test_a_reading_that_could_not_end_does_not_expose_its_provider(self):
        """#300 R3 4"""
        self.read(FakeSX([sx_market("a"), sx_market("b")]), "SX_BET")
        with patch.object(Catalog, "_changing", side_effect=CatalogError("DISK_FULL")), self.assertRaises(CatalogError):
            self.catalog.end(self.catalog.begin("SX_BET", SXBet.scope, now_ms=self.now), now_ms=self.now)
        number = self.catalog.begin("SX_BET", SXBet.scope, now_ms=self.now)
        with patch.object(Catalog, "_changing", side_effect=CatalogError("DISK_FULL")), self.assertRaises(CatalogError):
            self.catalog.end(number, now_ms=self.now)
        self.assertFalse(self.catalog.make_room(10, now_ms=self.now, keep_days=30))
        self.assertEqual(len(self.ids("MARKET")), 2)

    def test_a_market_told_in_two_ways_stays_as_it_was(self):
        """#300 R3 5"""
        self.read(FakeSX([sx_market("a"), sx_market("b")]), "SX_BET")
        over, name = sx_market("b", status="INACTIVE", outcome=1), "0x" + "b" * 64
        for told, expected in (([over, sx_market("b")], False), ([sx_market("b"), over], False), ([over, over], True)):
            rest = FakeSX([sx_market("a")])
            real = rest.read
            rest.read = lambda operation, **values: Page(told, None) if operation == "findMarkets" else real(operation, **values)
            self.read(rest, "SX_BET")
            row = next(row for row in self._all() if row["id"] == name)
            self.assertEqual((row["over"], row["observed"]), (expected, "NOT_OBSERVED"))

    def test_a_good_market_after_a_double_one_does_not_hide_it(self):
        rows = [sx_market("a"), sx_market("a"), sx_market("b")]
        self.assertEqual(self.read(FakeSX(rows), "SX_BET"), "LIST_CHANGED_WHILE_READ")

    def test_a_page_with_nothing_of_sport_still_waits(self):
        waits = []
        self.assertIsNone(self.read(FakeKalshi([event("E1")], [event("P1", "KXPOLITICS")], [event("E2")]), pause=lambda: waits.append(1)))
        self.assertEqual((len(waits), self.last()["pages"]), (4, 4))

    def _all(self):
        found, cursor = [], None
        while True:
            page = self.catalog.search("MARKET", observed=None, limit=200, cursor=cursor)
            found += page["items"]
            if (cursor := page["next"]) is None:
                return found

    def test_a_client_that_reads_does_not_make_more_be_forgotten(self):
        """#300 R2 2"""
        self.read(FakeKalshi([event(f"E{n}") for n in range(300)]))
        self.read(FakeKalshi([event("F1")]))
        con = sqlite3.connect(self.catalog.path, isolation_level=None)
        self.addCleanup(con.close)
        con.execute("BEGIN")
        con.execute("SELECT count(*) FROM items").fetchone()  # held open while things are forgotten
        used = self.catalog.size()
        self.assertTrue(self.catalog.make_room(used, now_ms=self.now, keep_days=30))
        self.assertGreater(len(self._all()), 200)
        self.assertGreater(self.catalog._pending(), 0)
        with patch.object(Catalog, "_pending", return_value=used):  # but the disk it takes has a limit too
            self.assertFalse(self.catalog.make_room(used, now_ms=self.now, keep_days=30))

    def test_a_market_twice_in_one_page_is_no_complete_list(self):
        """Codex 8196766324: the second hid the first, and what was missing was told as gone."""
        for provider in ("SX_BET", "SX_BET_TORONTO"):
            self.now += HOUR

            def listed(*pages, provider=provider):  # the real reader, with an invented provider behind it
                world = SXWorld(provider)

                def get(method, url, pairs):
                    if url.endswith("/sports"):
                        data = [{"sportId": 5, "label": "Soccer"}]
                    elif url.endswith("/leagues/active"):
                        data = [{"leagueId": 30, "label": "Serie A", "sportId": 5}]
                    else:
                        return world(method, url, pairs)
                    return 200, json.dumps({"status": "success", "data": data}).encode()
                world.pages = {str(n or ""): {"markets": rows} | ({"nextKey": str(n + 1)} if n + 1 < len(pages) else {}) for n, rows in enumerate(pages)}
                return SXPaperRead(provider, get, get, False)
            one, two = (sx_row("0x" + name * 64, sportXeventId="L" + name) for name in "ab")
            loud = one | {"marketHash": "0x" + "A" * 64}
            for pages, code in (([[one, two]], None), ([[one], [one]], "LIST_CHANGED_WHILE_READ"), ([[one, one]], "LIST_CHANGED_WHILE_READ"),
                                ([[one, one | {"line": 3.5}]], "LIST_CHANGED_WHILE_READ"), ([[one, loud]], "LIST_CHANGED_WHILE_READ"),
                                ([[loud], [one]], "LIST_CHANGED_WHILE_READ"), ([[one, two | {"sportXeventId": "La"}]], None)):
                with self.subTest(provider=provider, pages=len(pages), code=code):
                    self.assertEqual(self.read(listed(*pages), provider), code)
                    self.assertEqual(self.ids("MARKET", provider=provider), ["0x" + name * 64 for name in "ab"])
                    if code:
                        self.assertEqual((self.ids("EVENT", provider=provider), self.last(provider)["absent"]), (["La", "Lb"], 0))
        self.read(FakeKalshi([event("E1"), event("E2")]))
        self.assertEqual(self.read(FakeKalshi([event("E1"), event("E1")])), "LIST_CHANGED_WHILE_READ")
        self.assertEqual(self.read(FakeKalshi([event("E1", markets=())], [event("E1", markets=())])), "LIST_CHANGED_WHILE_READ")
        self.assertEqual(self.ids("EVENT", provider="KALSHI"), ["E1", "E2"])

    def test_a_large_page_is_written_in_parts_and_one_too_large_is_asked_smaller(self):
        with patch.object(module, "_MOST_ROWS", 3):
            self.assertIsNone(self.read(FakeKalshi([event("E1", markets="1234567")], [event("E2")])))
        self.assertEqual((len(self.ids("MARKET")), self.last()["pages"]), (8, 6))  # two of competitions, three of the first page, one

        class Large(FakeKalshi):
            def read(self, operation, **values):
                if values.get("limit", 0) > 4:
                    self.asked.append((operation, values))
                    raise ReadError("INVALID_RESPONSE", detail="RESPONSE_TOO_LARGE")
                return super().read(operation, **values)
        rest = Large([event("E1")])
        adapter = Kalshi(rest)
        for _ in range(2):
            with self.assertRaises(ReadError):
                read_all(self.catalog, "KALSHI", adapter, clock=lambda: self.now)
        self.assertIsNone(read_all(self.catalog, "KALSHI", adapter, clock=lambda: self.now))
        self.assertEqual([values["limit"] for name, values in rest.asked if name == "GetEvents"], [100, 20, 4])
        rest.read = lambda *a, **kw: Page({"series": rest.series}, None) if a[0] == "GetSeriesList" else (_ for _ in ()).throw(ReadError("INVALID_RESPONSE", detail="RESPONSE_TOO_LARGE"))
        for _ in range(3):
            with self.assertRaises(ReadError):
                read_all(self.catalog, "KALSHI", adapter, clock=lambda: self.now)
        self.assertEqual(adapter.limit, 1)

    def test_no_event_at_all_is_no_list(self):
        for provider, full, none in (("KALSHI", FakeKalshi([event("E1")]), FakeKalshi([event("P1", "KXPOLITICS")])), ("SX_BET", FakeSX([sx_market("a")]), FakeSX([], []))):
            with self.subTest(provider):
                self.read(full, provider)
                with self.assertRaisesRegex(CatalogError, "^LIST_EMPTY$"):
                    self.read(none, provider)
                self.assertEqual((len(self.ids("MARKET", provider=provider)), self.last(provider)["complete"]), (1, False))

    def test_the_words_of_the_provider_stay_as_they_are(self):
        self.read(FakeKalshi([event("E1", state="closed"), event("E2", state="finalized")]))
        self.assertEqual([(row["state"], row["over"]) for row in self.catalog.search("MARKET")["items"]], [("closed", False), ("finalized", True)])  # closed is not over
        self.read(FakeSX([sx_market("a", gameTime=0)]), "SX_BET")
        self.assertIsNone(self.catalog.search("MARKET", provider="SX_BET")["items"][0]["starts_ms"])

    def test_what_the_disk_refuses_for_a_while(self):
        """#300 R2 1"""
        for name, told in (("SQLITE_FULL", "DISK_FULL"), ("SQLITE_IOERR_SHMSIZE", "DISK_FULL"), ("SQLITE_IOERR_WRITE", "DISK_FULL"), ("SQLITE_IOERR_READ", "DISK_ERROR"),
                           ("SQLITE_BUSY", "FILE_BUSY"), ("SQLITE_CANTOPEN", "FILE_NOT_OPENED"),
                           ("SQLITE_NOTADB", None), ("SQLITE_CORRUPT", None)):
            error = sqlite3.DatabaseError("secret")
            error.sqlite_errorcode = getattr(sqlite3, name)
            for use, otherwise in ((self.catalog.status, "CATALOG_UNREADABLE"), (lambda: single_writer(self.folder).__enter__(), "LOCK_UNREADABLE")):
                if name == "SQLITE_BUSY" and otherwise == "LOCK_UNREADABLE":
                    continue  # another program is at work
                with self.subTest(name, otherwise=otherwise), patch.object(module.sqlite3, "connect") as made, self.assertRaisesRegex(CatalogError, f"^{told or otherwise}$"):
                    made.return_value.execute.side_effect = error
                    use()

    def test_a_lock_that_cannot_be_opened(self):
        """#300 R4 1"""
        error = sqlite3.OperationalError("secret")
        error.sqlite_errorcode = sqlite3.SQLITE_CANTOPEN
        with patch.object(module.sqlite3, "connect", side_effect=error), self.assertRaisesRegex(CatalogError, "^FILE_NOT_OPENED$"), single_writer(self.folder):
            pass

    def test_what_is_forgotten_is_told_to_its_own_provider(self):
        """#300 R4 3, 4: also with several goes, and when nothing is being read."""
        self.read(FakeSX([sx_market("a"), sx_market("b", event="L2")]), "SX_BET")
        held = sum(len(self.ids(kind)) for kind in ("SPORT", "LEAGUE", "EVENT", "MARKET"))
        self.now += 40 * 24 * HOUR
        self.read(FakeKalshi([event("E1")]))
        with patch.object(module, "_GONE", 2):
            for _ in range(20):
                with patch.object(Catalog, "size", side_effect=[100, 1]):
                    self.assertIn(self.catalog.make_room(95, now_ms=self.now, keep_days=30), (True, False))
        self.assertEqual([len(self.ids(kind, provider="SX_BET")) for kind in ("LEAGUE", "EVENT", "MARKET")], [0, 0, 0])
        self.assertEqual((self.last("SX_BET")["forgotten"], self.last()["forgotten"]), (held, 0))
        self.assertEqual(self.ids("MARKET"), ["E1-1"])
        self.read(FakeSX([sx_market("a")]), "SX_BET")
        with patch.object(Catalog, "size", side_effect=[100, 0]):  # both at once
            self.assertTrue(self.catalog.make_room(1, now_ms=self.now + 40 * 24 * HOUR, keep_days=30))
        self.assertEqual(self._all(), [])
        self.assertEqual((self.last("SX_BET")["forgotten"], self.last()["forgotten"]), (6, 7))

    def test_a_file_that_cannot_be_made(self):
        """#300 R3 3"""
        self.catalog.path.unlink()
        for number, told in ((errno.ENOSPC, "DISK_FULL"), (errno.EACCES, "FILE_NOT_OPENED")):
            with patch.object(module.os, "open", side_effect=OSError(number, "secret")), self.assertRaisesRegex(CatalogError, f"^{told}$"):
                Catalog(self.folder, write=True)

    def test_a_wait_that_cannot_be_written(self):
        for code in ("DISK_FULL", "DISK_ERROR", "FILE_BUSY", "FILE_NOT_OPENED"):
            keeper = Keeper(self.catalog, {"KALSHI": FakeKalshi()}, every_ms=1, clock=lambda: self.now, spacing=0)
            self.now += 100 * HOUR
            with patch.object(Catalog, "again", side_effect=CatalogError(code)):
                self.assertEqual(keeper.turn(), {"KALSHI": "LIST_EMPTY"})

    def test_a_full_disk_is_not_a_broken_file(self):
        real = sqlite3.connect
        self.read(FakeKalshi([event("E1")]))
        full = [True]

        def small(*args, **kw):
            con = real(*args, **kw)
            if full[0]:
                con.execute("PRAGMA max_page_count=1")
            return con
        keeper = Keeper(self.catalog, {"KALSHI": FakeKalshi([event(f"E{n}") for n in range(500)])}, every_ms=1, clock=lambda: self.now, spacing=0)
        with patch.object(module.sqlite3, "connect", small):
            self.now += HOUR
            self.assertEqual(keeper.turn(), {"KALSHI": "DISK_FULL"})
        self.assertEqual(self.ids("MARKET"), ["E1-1"])
        with patch.object(Catalog, "page", side_effect=CatalogError("DISK_FULL")), patch.object(Catalog, "end", side_effect=CatalogError("DISK_FULL")), patch.object(
                Catalog, "again", side_effect=CatalogError("DISK_FULL")):  # not even how it ended can be written
            self.now += HOUR
            self.assertEqual(keeper.turn(), {"KALSHI": "DISK_FULL"})
        full[0] = False
        self.now += HOUR
        self.assertEqual(keeper.turn(), {"KALSHI": None})
        self.assertNotIn(None, [row["ended_ms"] for row in self.catalog.readings(provider="KALSHI")["readings"]])

    def test_an_interrupted_reading_is_told_at_the_next_start(self):
        self.read(FakeKalshi([event("E1")]))
        number = self.catalog.begin("KALSHI", Kalshi.scope, now_ms=5)
        self.catalog.page(number, [Item("MARKET", "E9-1", "x")], now_ms=5)
        self.assertIsNone(self.last()["ended_ms"])
        again = Catalog(self.folder, write=True)
        self.assertEqual((again.status()[0]["lists"][0]["last"]["code"], self.ids("MARKET")), ("INTERRUPTED", ["E1-1", "E9-1"]))

    def test_a_page_with_an_error_is_not_written_at_all(self):
        number = self.catalog.begin("KALSHI", "s", now_ms=5)
        for wrong in (Item("OTHER", "a"), Item("MARKET", ""), Item("MARKET", "a" * 513), Item("MARKET", "\ud800"), Item("MARKET", "a", starts_ms="1"), Item("MARKET", None)):
            with self.subTest(wrong), self.assertRaisesRegex(CatalogError, "^INVALID_PAGE$"):
                self.catalog.page(number, [Item("MARKET", "good"), wrong], now_ms=5)
        with self.assertRaisesRegex(CatalogError, "^INVALID_PAGE$"):
            self.catalog.page(number, [Item("MARKET", str(n)) for n in range(5001)], now_ms=5)
        self.assertEqual(self.ids("MARKET"), [])
        self.catalog.page(number, [Item("LEAGUE", "a", "\ud800", sports=("\ud800",)), Item("LEAGUE", "b", "  ")], now_ms=5)
        self.assertEqual([row["name"] for row in self.catalog.search("LEAGUE")["items"]], [None, None])

    def test_what_is_in_no_list_is_forgotten_after_a_while(self):
        self.read(FakeKalshi([event("E1"), event("E2")]))
        self.now += 2 * 24 * HOUR
        self.read(FakeKalshi([event("E1")], series=[{"ticker": "KXA", "title": "Serie A", "tags": ["Soccer"]}]), keep_days=3)
        self.assertEqual(self.ids("MARKET", observed=None), ["E1-1", "E2-1"])
        self.now += 24 * HOUR
        rest = FakeKalshi([event("E1")], series=[{"ticker": "KXA", "title": "Serie A", "tags": ["Soccer"]}])
        self.read(rest, keep_days=3)
        self.assertEqual((self.ids("MARKET", observed=None), self.ids("LEAGUE", observed=None)), (["E1-1"], ["KXA"]))
        with sqlite3.connect(self.folder / module._FILE) as con:
            self.assertEqual([con.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in ("items", "sightings", "sports")], [4, 4, 1])

    def test_old_readings_go_but_the_last_complete_one_stays(self):
        self.read(FakeKalshi([event("E1")]))
        good = self.now
        with patch.object(module, "_KEPT_READINGS", 2):
            for _ in range(4):
                self.read(FakeKalshi([]), pause=lambda: True)
        with sqlite3.connect(self.folder / module._FILE) as con:
            self.assertEqual(con.execute("SELECT count(*) FROM readings").fetchone()[0], 3)
        self.assertEqual(self.catalog.status()[0]["lists"][0]["complete_ms"], good)


class SearchTests(Base):
    def test_pages_do_not_skip_or_repeat(self):
        self.read(FakeKalshi([event(f"E{n:02d}", markets=("1", "2")) for n in range(9)]))
        self.read(FakeSX([sx_market("a")]), "SX_BET")
        found, cursor = [], None
        while True:
            page = self.catalog.search("MARKET", limit=4, cursor=cursor)
            found += [row["id"] for row in page["items"]]
            cursor = page["next"]
            if cursor is None:
                break
        self.assertEqual((len(found), len(set(found)), found), (19, 19, self.ids("MARKET", limit=200)))
        exact = self.catalog.search("MARKET", limit=19)
        self.assertIsNone(exact["next"])
        cursor = self.catalog.search("MARKET", limit=4)["next"]
        for wrong in ({"cursor": cursor, "provider": "KALSHI"}, {"cursor": "x"}, {"cursor": "é"}, {"cursor": 1}, {"cursor": "W10="}):
            with self.subTest(wrong), self.assertRaisesRegex(CatalogError, "^INVALID_CURSOR$"):
                self.catalog.search("MARKET", **wrong)

    def test_filters(self):
        self.read(FakeKalshi([event("E1"), event("E2", "KXB", state="inactive")]))
        self.read(FakeSX([sx_market("a")]), "SX_BET")
        self.assertEqual(sorted(self.ids("LEAGUE", text="serie a")), ["30", "KXA"])  # the same name at two providers: two things
        self.assertEqual((self.ids("LEAGUE", text="SERIE", provider="KALSHI"), self.ids("LEAGUE", league="KXB"), self.ids("EVENT", event="E2"), self.ids("SPORT", sport="Soccer", provider="KALSHI")),
                         (["KXA"], ["KXB"], ["E2"], ["soccer"]))
        self.assertEqual((self.ids("MARKET", state="inactive"), self.ids("EVENT", from_ms=START_MS, provider="KALSHI"), self.ids("EVENT", to_ms=START_MS), self.ids("EVENT", from_ms=START_MS + 1)),
                         (["E2-1"], ["E1", "E2"], [], []))
        self.assertEqual(self.ids("LEAGUE", text="%"), [])
        for wrong in ({"kind": "X"}, {"kind": []}, {"kind": "MARKET", "limit": 0}, {"kind": "MARKET", "limit": 201}, {"kind": "MARKET", "limit": True}, {"kind": "MARKET", "text": " "},
                      {"kind": "MARKET", "text": 1}, {"kind": "MARKET", "league": "x" * 513}, {"kind": "MARKET", "from_ms": -1}, {"kind": "MARKET", "from_ms": 2**53}, {"kind": "MARKET", "observed": 1},
                      {"kind": "MARKET", "text": "\ud800"}):
            with self.subTest(wrong), self.assertRaisesRegex(CatalogError, "^INVALID_REQUEST$"):
                self.catalog.search(**wrong)

    def test_a_reader_never_writes_and_needs_a_file(self):
        reader = Catalog(self.folder)
        with self.assertRaisesRegex(CatalogError, "^CATALOG_UNREADABLE$"):
            reader.begin("KALSHI", "s", now_ms=1)
        with sqlite3.connect(self.folder / module._FILE) as con:
            con.execute("PRAGMA user_version=2")
        for write in (False, True):
            with self.assertRaisesRegex(CatalogError, "^CATALOG_OF_ANOTHER_VERSION$"):
                Catalog(self.folder, write=write).status()
        empty = self.folder / "empty"
        empty.mkdir(0o700)
        with self.assertRaisesRegex(CatalogError, "^NEVER_READ$"):
            Catalog(empty)
        self.assertEqual(os.listdir(empty), [])
        (empty / module._FILE).write_bytes(b"not a database at all" * 100)
        with self.assertRaisesRegex(CatalogError, "^CATALOG_UNREADABLE$"):
            Catalog(empty).status()

    @unittest.skipUnless(os.name == "posix", "permissions of this system")
    def test_the_folder_is_private(self):
        self.assertEqual((self.folder / module._FILE).stat().st_mode & 0o077, 0)
        for mode in (0o755, 0o750, 0o710):
            self.folder.chmod(mode)
            with self.assertRaisesRegex(CatalogError, "^FOLDER_NOT_PRIVATE$"):
                Catalog(self.folder)
        self.folder.chmod(0o700)
        for name, use in ((module._FILE, lambda: Catalog(self.folder, write=True)), (module._LOCK, lambda: single_writer(self.folder).__enter__())):
            os.replace(self.folder / name, self.folder.parent / name) if name == module._FILE else (self.folder.parent / name).touch()
            os.symlink(self.folder.parent / name, self.folder / name)  # somebody else's database
            with self.subTest(name), self.assertRaisesRegex(CatalogError, "^FILE_NOT_REGULAR$"):
                use()
        os.symlink(self.folder, self.folder.parent / "link")
        with self.assertRaisesRegex(CatalogError, "^FOLDER_NOT_PRIVATE$"):
            Catalog(self.folder.parent / "link")
        with self.assertRaisesRegex(CatalogError, "^FOLDER_UNAVAILABLE$"):
            Catalog(self.folder / "none")


class KeeperTests(Base):
    def keeper(self, readers, **kw):
        return Keeper(self.catalog, readers, **{"every_ms": 30 * 60000, "clock": lambda: self.now, "spacing": 0} | kw)

    def test_each_provider_in_its_own_time_and_one_error_is_not_everybodys(self):
        bad, good = FakeKalshi([event("E1")]), FakeSX([sx_market("a")])
        bad.fail[1] = ReadError("TRANSPORT_FAILED")
        keeper = self.keeper({"KALSHI": bad, "SX_BET": good})
        self.assertEqual((keeper.turn(), keeper.turn()), ({"KALSHI": "TRANSPORT_FAILED", "SX_BET": None}, {}))
        self.now += 15 * 60000 - 1
        self.assertEqual(keeper.turn(), {})
        self.now += 1
        self.assertEqual(keeper.turn(), {"KALSHI": None})
        self.now += 15 * 60000
        good.list = [[sx_market("a")], [sx_market("a")]]
        self.assertEqual(keeper.turn(), {"SX_BET": "LIST_CHANGED_WHILE_READ"})
        self.now += 15 * 60000
        self.assertEqual(keeper.turn(), {"KALSHI": None})  # a list that moved is read again in its time, not before

    def test_a_refusal_is_not_asked_again_and_a_limit_is_respected(self):
        for status, retry, after, expected in ((403, 60, 86400, {}), (451, 60, 86400, {}), (401, 60, 86400, {}), (429, 3600, 3599, {}), (429, 3600, 3600, {"KALSHI": None}),
                                               (429, float("inf"), 86400, {"KALSHI": None}), (429, 1, 899, {}), (429, 1, 900, {"KALSHI": None}),
                                               (503, 3600, 3599, {}), (500, 3600, 900, {"KALSHI": None}), (None, 60, 86400, {})):
            rest = FakeKalshi([event("E1")])
            rest.fail[1] = ReadError("PROVIDER_X", status, retry, detail=None if status else "TLS_UNVERIFIED")
            with self.subTest(status=status, retry=retry, after=after):
                self.now += 100 * 24 * HOUR
                keeper = self.keeper({"KALSHI": rest}, every_ms=24 * HOUR)
                self.assertEqual(keeper.turn(), {"KALSHI": "PROVIDER_X"})
                self.now += after * 1000
                self.assertEqual(keeper.turn(), expected)

    def test_another_start_does_not_ask_again_before_time(self):
        rest = FakeKalshi([event("E1")])
        self.keeper({"KALSHI": rest}).turn()
        self.now += 30 * 60000 - 1
        self.assertEqual(self.keeper({"KALSHI": rest}).turn(), {})
        self.now += 1
        self.assertEqual(self.keeper({"KALSHI": rest}).turn(), {"KALSHI": None})
        rest.fail[len(rest.asked) + 1] = ReadError("TRANSPORT_FAILED")
        self.now += HOUR
        self.keeper({"KALSHI": rest}).turn()
        self.now += 15 * 60000 - 1
        self.assertEqual(self.keeper({"KALSHI": rest}).turn(), {})
        self.now += 1
        self.assertEqual(self.keeper({"KALSHI": rest}).turn(), {"KALSHI": None})
        self.now -= 10 * HOUR  # a clock put back does not stop it for ten hours
        self.assertEqual(self.keeper({"KALSHI": rest}).turn(), {"KALSHI": None})

    def test_the_wait_a_provider_asks_for_outlives_a_start_and_a_short_interval(self):
        """#300 R1 1"""
        for again in (False, True):
            rest = FakeKalshi([event("E1")])
            rest.fail[1] = ReadError("PROVIDER_RATE_LIMIT", 429, 6 * 3600)
            self.now += 100 * HOUR
            keeper = self.keeper({"KALSHI": rest})
            self.assertEqual(keeper.turn(), {"KALSHI": "PROVIDER_RATE_LIMIT"})
            self.assertEqual(self.last()["again_ms"], self.now + 6 * HOUR)
            for after, expected in ((5000, {}), (6 * HOUR - 5001, {}), (1, {"KALSHI": None})):
                self.now += after
                with self.subTest(again=again, after=after):
                    self.assertEqual((self.keeper({"KALSHI": rest}) if again else keeper).turn(), expected)

    def test_the_wait_asked_for_after_a_complete_list_outlives_a_start_too(self):
        """#300 R2 3"""
        self.keeper({"KALSHI": FakeKalshi([event("E1"), event("E2")])}).turn()
        rest = FakeKalshi([event("E1")])
        rest.fail[3] = ReadError("PROVIDER_RATE_LIMIT", 429, 6 * 3600)  # the market that is missing, asked for by name
        self.now += HOUR
        self.assertEqual(self.keeper({"KALSHI": rest}).turn(), {"KALSHI": "PROVIDER_RATE_LIMIT"})
        self.assertTrue(self.last()["complete"])
        self.now += 6 * HOUR - 1
        self.assertEqual(self.keeper({"KALSHI": rest}).turn(), {})
        self.now += 1
        self.assertEqual(self.keeper({"KALSHI": rest}).turn(), {"KALSHI": None})

    def test_a_clock_put_back_while_it_runs(self):
        keeper = self.keeper({"KALSHI": FakeKalshi([event("E1")])})
        keeper.turn()
        self.now -= 10 * HOUR
        self.assertEqual(keeper.turn(), {"KALSHI": None})

    def test_an_answer_of_another_shape_is_told(self):
        rest = FakeKalshi([{"event_ticker": "E1"}])
        self.assertEqual((self.keeper({"KALSHI": rest}).turn(), self.last()["code"]), ({"KALSHI": "INVALID_RESPONSE"}, "INVALID_RESPONSE"))

    def test_the_file_itself_is_not_a_provider(self):
        keeper = self.keeper({"KALSHI": FakeKalshi([event("E1")])})
        with patch.object(Catalog, "page", side_effect=CatalogError("CATALOG_UNREADABLE")), self.assertRaisesRegex(CatalogError, "^CATALOG_UNREADABLE$"):
            keeper.turn()

    def test_it_ends_between_two_requests(self):
        stop, rest = Event(), FakeKalshi([event("E1")], [event("E2")])
        real = rest.read
        rest.read = lambda *a, **kw: (stop.set(), real(*a, **kw))[1]
        told = []
        self.keeper({"KALSHI": rest, "SX_BET": FakeSX([])}, stop=stop).run(told.append)
        self.assertEqual(([(row["provider"], row["code"]) for row in told], len(rest.asked)), ([("KALSHI", "STOPPED")], 1))

    def test_without_room_nothing_is_asked_forgotten_or_written(self):
        floors = {"memory_mib": 1536, "disk_mib": 1536, "most_mib": 1024, "keep_days": 30}
        self.read(FakeKalshi([event("E1")]))
        for short in ("MEMORY_BELOW_FLOOR", "MEMORY_UNKNOWN", "DISK_BELOW_FLOOR"):
            for enough, asked, pages in ((0, 0, 0), (1, 1, 0), (2, 1, 1), (3, 2, 1), (4, 2, 2)):  # a request, its page, the next request
                with self.subTest(short, enough=enough):
                    looked, rest = [], FakeKalshi([event("E1")], [event("E2")])

                    def memory():
                        looked.append(1)
                        good = len(looked) <= enough or short[:4] == "DISK"
                        return None, 4 << 30 if good else None if short == "MEMORY_UNKNOWN" else 1 << 30
                    usage = lambda _: type("U", (), {"free": 4 << 30 if len(looked) <= enough or short[:4] != "DISK" else 1 << 30})
                    keeper = self.keeper({"KALSHI": rest}, room=lambda: service.room(self.folder, self.catalog, **floors))
                    keeper.at.clear()
                    with patch.object(service, "host_memory_counters", memory), patch.object(service.shutil, "disk_usage", usage), patch.object(
                            Catalog, "make_room", return_value=True) as forgot:
                        self.assertEqual(keeper.turn(), {"KALSHI": short})
                        self.assertEqual(keeper.turn(), {})  # it waits before it looks again
                    self.assertEqual((len(rest.asked), self.last()["pages"], self.last()["code"], forgot.call_count), (asked, pages, short, enough))
                    self.assertEqual(self.ids("MARKET")[0], "E1-1")
        self.now += HOUR
        self.assertEqual((self.read(FakeKalshi([event("E1")], [event("E2")])), self.ids("MARKET")), (None, ["E1-1", "E2-1"]))
        self.read(FakeKalshi([event("E1")]))
        known = lambda: len(self.catalog.search("MARKET", observed=None)["items"])
        self.now += 40 * 24 * HOUR
        for code, left in (("MEMORY_BELOW_FLOOR", 2), ("MEMORY_UNKNOWN", 2), ("DISK_BELOW_FLOOR", 2), ("DISK_UNKNOWN", 2), ("CATALOG_FULL", 1)):
            self.assertEqual((self.read(FakeKalshi([event("E1")]), room=lambda: code), known()), (code, left))

    def test_a_look_put_off_for_want_of_room_is_told_and_done_soon(self):
        for enough, looks in ((5, 0), (6, 1)):  # before the look, and before it is written
            with self.subTest(enough):
                self.setUp()
                self.read(FakeKalshi([event("E1")], [event("E2")]))
                self.now += HOUR
                left, rest = [None] * enough + ["MEMORY_BELOW_FLOOR"], FakeKalshi([event("E1")])
                rest.named["E2-1"] = market("E2-1", "E2", "finalized", result="yes")
                room = lambda: left.pop(0) if left else None
                self.assertEqual(self.keeper({"KALSHI": rest}, room=room).turn(), {"KALSHI": "MEMORY_BELOW_FLOOR"})
                count = lambda: [name for name, _ in rest.asked].count("GetMarkets")
                self.assertEqual((count(), self.last()["complete"], self.last()["code"], self.last()["again_ms"]), (looks, True, "MEMORY_BELOW_FLOOR", self.now + 15 * 60000))
                self.assertEqual(self.catalog.unexplained("KALSHI", 9), ["E2-1"])
                self.now += 15 * 60000 - 1
                keeper = self.keeper({"KALSHI": rest}, room=room)  # started again meanwhile
                self.assertEqual(keeper.turn(), {})
                self.now += 1
                self.assertEqual((keeper.turn(), count(), self.catalog.unexplained("KALSHI", 9)), ({"KALSHI": None}, looks + 1, []))
                self.assertEqual((self.last()["complete"], self.last()["code"]), (True, None))

    def test_room(self):
        floors = {"memory_mib": 0, "disk_mib": 0, "most_mib": 1024, "keep_days": 30}
        for change, memory, disk, code in (({}, None, None, None), ({"memory_mib": 100}, 100 << 20, None, None), ({"memory_mib": 100}, (100 << 20) - 1, None, "MEMORY_BELOW_FLOOR"),
                                           ({"memory_mib": 100}, None, None, "MEMORY_UNKNOWN"), ({"disk_mib": 100}, None, 100 << 20, None), ({"disk_mib": 100}, None, (100 << 20) - 1, "DISK_BELOW_FLOOR")):
            with self.subTest(change=change, memory=memory, disk=disk), patch.object(service, "host_memory_counters", lambda: (None, memory)), patch.object(
                    service.shutil, "disk_usage", lambda _: type("U", (), {"free": disk})):
                self.assertEqual(service.room(self.folder, self.catalog, **floors | change), code)
        with patch.object(service.shutil, "disk_usage", side_effect=OSError):
            self.assertEqual(service.room(self.folder, self.catalog, **floors | {"disk_mib": 1}), "DISK_UNKNOWN")
        with patch.object(Catalog, "size", lambda _: 1 << 20):
            self.assertEqual(service.room(self.folder, self.catalog, **floors | {"most_mib": 1}), "CATALOG_FULL")
        self.assertGreater(self.catalog.size(), 0)
        with patch.object(Catalog, "make_room", return_value=True) as asked, patch.object(service, "now_ms", lambda: 9):
            service.room(self.folder, self.catalog, **floors)
        asked.assert_called_once_with(1 << 30, now_ms=9, keep_days=30)


class ClientTests(Base, unittest.IsolatedAsyncioTestCase):
    async def ask(self, action, **values):
        from mcp import Client
        async with Client(catalog_server(self.folder), mode="legacy") as client:
            out = await client.session.call_tool("sm_catalog_" + action, values)
            return out.content[0].text if out.is_error else out.structured_content["result"]

    async def test_a_client_asks_and_cannot_change(self):
        self.read(FakeKalshi([event("E1")]))
        before = (self.folder / module._FILE).read_bytes()
        got = await self.ask("search", kind="LEAGUE", sport="soccer", limit=1)
        self.assertEqual(([row["name"] for row in got["items"]], bool(got["next"])), (["Serie A"], True))
        got = await self.ask("status")
        self.assertEqual((got["program_running"], [(row["provider"], row.get("code")) for row in got["providers"]]),
                         (False, [("KALSHI", None), ("POLYMARKET", "LIST_NOT_SUPPORTED"), ("SX_BET", "NEVER_READ")]))
        with single_writer(self.folder) as mine:
            self.assertTrue(mine)
            self.assertTrue((await self.ask("status"))["program_running"])
        got = await self.ask("readings", provider="KALSHI")
        self.assertEqual([(row["complete"], row["added"]) for row in got["readings"]], [(True, 7)])
        self.assertEqual(await self.ask("readings", provider="OTHER"), {"readings": []})
        for action, values in (("readings", {}), ("readings", {"provider": 5}), ("readings", {"provider": "KALSHI", "limit": 0}), ("search", {}), ("search", {"kind": "LEAGUE", "x": 1}), ("status", {"x": 1}), ("remove", {"kind": "LEAGUE"}), ("search", {"kind": 5})):
            self.assertEqual(await self.ask(action, **values), "INVALID_REQUEST")
        self.assertEqual((self.folder / module._FILE).read_bytes(), before)

    async def test_the_tools_say_that_they_only_read(self):
        from mcp import Client
        async with Client(catalog_server(self.folder), mode="legacy") as client:
            tools = (await client.session.list_tools()).tools
        self.assertEqual({(tool.name, tool.annotations.read_only_hint) for tool in tools}, {("sm_catalog_status", True), ("sm_catalog_readings", True), ("sm_catalog_search", True)})

    async def test_a_cursor_made_by_hand(self):
        """#300 R1 6"""
        self.read(FakeKalshi([event("E1")]))
        real = json.loads(module.urlsafe_b64decode((await self.ask("search", kind="LEAGUE", limit=1))["next"]))
        for at, value in ((1, 2**70), (1, -2**70), (1, 1.5), (2, "\ud800"), (3, "\ud800"), (3, 5)):
            wrong = [*real[:at], value, *real[at + 1:]]
            with self.subTest(at=at, value=value):
                self.assertEqual(await self.ask("search", kind="LEAGUE", limit=1, cursor=module.urlsafe_b64encode(json.dumps(wrong).encode()).decode()), "INVALID_CURSOR")

    def test_who_only_looks_does_not_keep_the_program_from_starting(self):
        """#300 R1 3"""
        self.assertIs(running(self.folder), False)
        self.assertFalse((self.folder / module._LOCK).exists())  # and writes nothing
        with single_writer(self.folder) as mine:
            self.assertEqual((mine, running(self.folder)), (True, True))
        stop, seen = Event(), []

        def look():
            while not stop.is_set():
                seen.append(running(self.folder))
        clients = [Thread(target=look) for _ in range(3)]
        for client in clients:
            client.start()
        try:
            self.assertEqual({entered for _ in range(30) for entered in [self.enter()]}, {True})
        finally:
            stop.set()
            for client in clients:
                client.join()
        self.assertNotIn(None, seen)
        for _ in range(50):  # nobody is running: no client takes another one for the program
            self.assertIs(running(self.folder), False)
        (self.folder / module._LOCK).write_bytes(b"x" * 5000)
        self.assertIsNone(running(self.folder))
        with self.assertRaisesRegex(CatalogError, "^LOCK_UNREADABLE$"), single_writer(self.folder):
            pass

    def enter(self):
        with single_writer(self.folder) as mine:
            return mine


class CommandTests(Base):
    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([args[0], "--folder", str(self.folder), *args[1:]])
        return code, out.getvalue(), err.getvalue().strip()

    def test_from_an_empty_folder_without_accounts_or_ledgers(self):
        (self.folder / module._FILE).unlink()
        self.assertEqual(self.run_main("status")[::2], (2, "NEVER_READ"))
        with patch.object(service, "direct_readers", lambda names: {name: FakeKalshi([event("E1")]) if name == "KALSHI" else FakeSX([sx_market("a")]) for name in names}), patch.object(
                service, "_SPACING_S", 0), patch.object(service.signal, "signal"):
            self.assertEqual(self.run_main("once", "--providers", "KALSHI")[0], 0)
            self.assertEqual(self.run_main("once", "--providers", "KALSHI")[:2], (3, json.dumps({"KALSHI": {"code": "NOT_DUE", "next_ms": self.catalog.status()[0]["lists"][0]["last"]["begun_ms"] + 30 * 60000}}) + "\n"))
            with patch.object(service, "read_all", return_value="CATALOG_FULL"):
                self.assertEqual(self.run_main("once", "--providers", "SX_BET")[0], 1)
            with single_writer(self.folder):
                self.assertEqual(self.run_main("once")[::2], (4, "ALREADY_RUNNING"))
        found = json.loads(self.run_main("search", "--filter", "kind=MARKET", "--filter", "limit=1")[1])
        self.assertEqual([row["id"] for row in found["items"]], ["E1-1"])
        self.assertEqual({name.split("-")[0] for name in os.listdir(self.folder)}, {"provider"})
        self.assertEqual(self.run_main("search")[::2], (2, "INVALID_REQUEST"))
        self.assertEqual(len(json.loads(self.run_main("readings", "--filter", "provider=KALSHI")[1])["readings"]), 1)

    def test_a_start_with_the_disk_full_can_be_tried_again(self):
        for code, expected in (("DISK_FULL", 1), ("DISK_ERROR", 1), ("FILE_BUSY", 1), ("FILE_NOT_OPENED", 1), ("CATALOG_UNREADABLE", 2)):
            with patch.object(service, "Catalog", side_effect=CatalogError(code)):
                self.assertEqual(self.run_main("run")[::2], (expected, code))

    def test_a_disk_floor_is_there_without_asking(self):
        seen = []
        with patch.object(service, "room", lambda *_, **kw: seen.append(kw) or "DISK_BELOW_FLOOR"), patch.object(
                service, "direct_readers", lambda names: {"KALSHI": FakeKalshi([event("E1")])}), patch.object(service.signal, "signal"):
            self.assertEqual(self.run_main("once")[0], 1)
        self.assertEqual(seen, [{"memory_mib": 0, "disk_mib": 1024, "most_mib": 1024, "keep_days": 30}])

    def test_a_start_waits_a_moment_for_who_is_looking(self):
        with sqlite3.connect(self.folder / module._LOCK, isolation_level=None, check_same_thread=False) as con:
            con.execute("CREATE TABLE x (y)")
            con.execute("BEGIN")
            con.execute("SELECT * FROM x").fetchall()  # a client in the middle of its look
            leave = Timer(0.3, con.execute, ("ROLLBACK",))
            leave.start()
            with single_writer(self.folder) as mine:
                self.assertTrue(mine)
            leave.join()
        con.close()

    def test_nothing_of_paper_is_loaded_and_nothing_that_only_linux_has(self):
        code = ("import sys; sys.modules['fcntl'] = None\n"
                "from simmer_master import provider_catalog_service as s\n"
                "s.direct_readers(['KALSHI', 'SX_BET'])\n"
                "print([m for m in sys.modules if 'strategy' in m or 'execution' in m])")
        done = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, env={**os.environ}, timeout=60)
        self.assertEqual((done.stdout.strip(), done.returncode), ("[]", 0), done.stderr[-500:])


if __name__ == "__main__":
    unittest.main()
