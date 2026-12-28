"""Offline PAPER selection of future markets: provider filters, places, restarts, refusals. No provider."""
import asyncio
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from simmer_master.multiprovider.kalshi_public import PRODUCTION_PUBLIC, KalshiPublicRead, ReadError
from simmer_master.strategy_paper import EngineError
from simmer_master import strategy_paper_service as service
from simmer_master.strategy_paper_service import AccountingStopped, KalshiSource, PaperService, ServiceError, operate
from test_strategy_paper_groups import Base

NOW = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
NOW_MS = int(NOW.timestamp() * 1000)
FILTER = {"series": ["LEAGUE"], "side": "yes", "from_h": 0, "within_h": 48, "start": True}


def market(event, name, **changes):
    return {"ticker": f"{event}-{name}", "event_ticker": event, "market_type": "binary", "status": "active", "yes_sub_title": name} | changes


def game(number, hours, *, series="LEAGUE", kind="football_game", names=("HOME",), **changes):
    """(event, milestone) as the provider publishes them."""
    ticker = f"{series}-{number}"
    return ({"event_ticker": ticker, "series_ticker": series, "markets": [market(ticker, name, **changes) for name in names]},
            {"id": "m" + ticker, "type": kind, "start_date": (NOW + timedelta(hours=hours)).isoformat().replace("+00:00", "Z"),
             "primary_event_tickers": [ticker], "related_event_tickers": [ticker]})


class Catalog:
    """The real reader over answers made here."""
    def __init__(self, *games, pages=None):
        self.pages, self.asked, self.failure = pages or [list(games)], [], None
        self.reader = KalshiPublicRead(PRODUCTION_PUBLIC, self.answer, lambda: NOW)

    def answer(self, method, url, query):
        query = dict(query)
        self.asked.append((method, url.rpartition("/")[2], query))
        if self.failure:
            raise self.failure
        number = int(query.get("cursor", "p0")[1:])
        rows = [row for row in self.pages[number] if row[0]["series_ticker"] == query["series_ticker"]]
        return 200, json.dumps({"events": [event for event, _ in rows], "milestones": [m for _, m in rows if m],
                                "cursor": f"p{number + 1}" if number + 1 < len(self.pages) else ""}).encode()

    def read(self, *args, **kw):
        return self.reader.read(*args, **kw)


def select(catalog, **changes):
    found, left = KalshiSource.select(catalog, FILTER | changes, now=NOW_MS)
    return [reference["ticker"] for _, reference in found], dict(left)


class FilterTests(unittest.TestCase):
    def test_only_future_events_in_the_window_in_order_of_start(self):
        catalog = Catalog(game(1, 30), game(2, 5), game(3, 0), game(4, -1), game(5, 48), game(6, 48.01))
        self.assertEqual(select(catalog), (["LEAGUE-2-HOME", "LEAGUE-1-HOME", "LEAGUE-5-HOME"], {"TIME": 3}))
        self.assertEqual(select(catalog, from_h=5)[0], ["LEAGUE-1-HOME", "LEAGUE-5-HOME"])
        method, path, query = catalog.asked[0]
        self.assertEqual((method, path, query), ("GET", "events", {"series_ticker": "LEAGUE", "status": "open", "limit": "200",
                                                                 "with_nested_markets": "true", "with_milestones": "true"}))

    def test_what_is_not_published_is_left_out(self):
        silent, (doubled, first) = game(1, 5), game(2, 5)
        second = first | {"id": "other", "start_date": (NOW + timedelta(hours=6)).isoformat()}
        related = game(3, 5)
        related[1]["primary_event_tickers"] = []
        undated = game(4, 5)
        undated[1]["start_date"] = None
        nameless = game(5, 5)
        del nameless[0]["markets"][0]["yes_sub_title"]
        catalog = Catalog((silent[0], None), (doubled, first), ({**game(9, 5)[0]}, second), related, undated, nameless)
        self.assertEqual(select(catalog, outcomes=["HOME"]), ([], {"NO_SINGLE_START": 5, "OUTCOME": 1}))

    def test_series_type_outcome_side_and_state(self):
        catalog = Catalog(game(1, 5, names=("HOME", "Tie")), game(2, 5, kind="hockey_match"), game(3, 5, series="CUP"),
                          game(4, 5, status="closed"), game(5, 5, market_type="scalar"))
        self.assertEqual(select(catalog, types=["football_game"], outcomes=["Tie"]), (["LEAGUE-1-Tie"], {"TYPE": 1, "NOT_ACTIVE": 2, "OUTCOME": 1}))
        self.assertEqual(select(catalog, series=["CUP", "LEAGUE"])[0], ["CUP-3-HOME", "LEAGUE-1-HOME", "LEAGUE-1-Tie", "LEAGUE-2-HOME"])
        for side in ("yes", "no"):
            token, reference = KalshiSource.select(catalog, FILTER | {"series": ["CUP"], "side": side}, now=NOW_MS)[0][0]
            self.assertEqual(token, f"kalshi.{side}.CUP-3-HOME")
            self.assertEqual(KalshiSource.check(token, reference), reference)

    def test_every_page_is_read_or_nothing_is_chosen(self):
        catalog = Catalog(pages=[[game(1, 9)], [game(2, 5)]])
        self.assertEqual(select(catalog)[0], ["LEAGUE-2-HOME", "LEAGUE-1-HOME"])
        with self.assertRaisesRegex(ServiceError, "SELECTION_TOO_WIDE"):
            select(Catalog(pages=[[game(n, 5)] for n in range(11)]))
        self.assertEqual(len(select(Catalog(pages=[[game(n, 5)] for n in range(10)]))[0]), 10)

    def test_filters_that_cannot_be_applied_are_refused(self):
        for wrong in ({"series": []}, {"series": ["A", "A"]}, {"series": "LEAGUE"}, {"series": ["a b"]}, {"series": [1]}, {"series": [["A"]]},
                      {"series": [str(n) for n in range(21)]}, {"side": "both"}, {"start": 1}, {"from_h": -1}, {"from_h": 48}, {"from_h": True},
                      {"within_h": 1441}, {"within_h": "5"}, {"types": []}, {"outcomes": ["a\n"]}, {"sport": "football"}):
            with self.subTest(wrong), self.assertRaisesRegex(ServiceError, "INVALID_SELECTION"):
                KalshiSource.check_selection(FILTER | wrong)
        for wrong in (None, [], "x", {k: v for k, v in FILTER.items() if k != "start"}):
            with self.subTest(wrong), self.assertRaises(ServiceError):
                KalshiSource.check_selection(wrong)
        self.assertEqual(KalshiSource.check_selection(FILTER | {"within_h": 1440, "outcomes": ["Più di 2,5"]})["within_h"], 1440)
        with self.assertRaisesRegex(ServiceError, "SELECTION_UNSUPPORTED"):
            service.SOURCES["POLYMARKET"].check_selection(FILTER)


def found(*names):
    return [("kalshi.yes." + name, {"ticker": name}) for name in names]


class PlaceTests(Base):
    def chosen(self, *markets, **changes):
        self.group(*markets, **changes)
        self.engine.select_markets("g", selection=FILTER, now_ms=1)

    def add(self, *names, selection=FILTER):
        return self.engine.add_selected("g", selection, found(*names), provider="KALSHI", now_ms=2)

    def test_the_places_are_filled_in_order_and_never_twice(self):
        self.chosen("a")
        self.assertEqual(len(self.add("X", "Y", "Z")), 2)
        self.assertEqual(self.engine.selections(), {})  # no free place, no search
        self.assertEqual(sorted(self.states().values()), ["RUNNING"] * 3)
        self.assertEqual({row["reference"]["ticker"] for row in self.engine.markets().values() if row["market"].startswith("auto-")}, {"X", "Y"})
        self.engine = self.reopen()
        self.assertEqual(self.add("X", "Y"), [])
        self.assertEqual(self.total()["markets_open"], 3)
        self.assertEqual(self.total()["selection"], FILTER)

    def test_a_removed_market_stays_out_and_a_finished_one_leaves_its_place(self):
        self.chosen(max_markets=1)
        first, = self.add("X")
        self.engine.settle("kalshi.yes.X", outcome="RESOLVED", payout="1", evidence_id="kalshi-result-yes", now_ms=3)
        self.assertEqual(self.engine.selections(), {"g": FILTER})
        second, = self.add("X", "Y")
        self.engine.change(second, "stop", now_ms=4)
        self.engine.change(second, "remove", now_ms=4)
        self.assertEqual(self.add("X", "Y"), [])
        self.assertEqual(len({first, second}), 2)

    def test_without_start_they_wait_for_the_operator(self):
        self.group()
        quiet = FILTER | {"start": False}
        self.engine.select_markets("g", selection=quiet, now_ms=1)
        name, = self.add("X", selection=quiet)
        self.assertEqual(self.states(), {name: "STOPPED"})
        note = self.engine.events(notices=True)[-1]
        self.assertEqual((note["kind"], note["started"], note["reference"]), ("MARKET_SELECTED", False, {"ticker": "X"}))

    def test_nothing_is_added_once_the_operator_changed_his_mind(self):
        self.chosen()
        for change, undo in (
                (lambda: self.engine.select_markets("g", selection=FILTER | {"side": "no"}, now_ms=2), lambda: self.engine.select_markets("g", selection=FILTER, now_ms=2)),
                (lambda: self.engine.select_markets("g", selection=None, now_ms=2), lambda: self.engine.select_markets("g", selection=FILTER, now_ms=2)),
                (lambda: self.engine.change_group("g", "suspend", now_ms=2), lambda: self.engine.change_group("g", "start", now_ms=2)),
                (lambda: self.engine.change_group("g", "stop", now_ms=2), lambda: self.engine.change_group("g", "start", now_ms=2)),
                (lambda: self.engine.halt(now_ms=2), lambda: self.engine.release(now_ms=2))):
            change()
            self.assertNotEqual(self.engine.selections(), {"g": FILTER})
            self.assertEqual(self.add("X"), [])
            undo()
        self.assertEqual(len(self.add("X")), 1)

    def test_a_name_already_given_is_used_and_a_different_market_is_refused(self):
        self.chosen()
        self.engine.register_market("mine", token="kalshi.yes.X", provider="KALSHI", reference={"ticker": "X"}, now_ms=1)
        self.assertEqual(self.add("X"), ["g.mine"])
        self.engine.register_market("odd", token="kalshi.yes.Y", provider="KALSHI", reference={"ticker": "OTHER"}, now_ms=1)
        with self.assertRaisesRegex(EngineError, "ENGINE_MARKET_BOUND"):
            self.add("W", "Y")
        self.assertEqual(self.states(), {"g.mine": "RUNNING"})  # all or nothing

    def test_ending_the_search_or_the_group(self):
        self.chosen()
        self.add("X")
        self.engine.select_markets("g", selection=None, now_ms=3)
        self.assertEqual((self.engine.selections(), self.total()["selection"], self.total()["markets_open"]), ({}, None, 1))
        self.engine.select_markets("g", selection=FILTER, now_ms=3)
        self.engine.change_group("g", "stop", now_ms=3)
        self.engine.change_group("g", "remove", now_ms=3)
        self.assertIsNone(self.total()["selection"])
        with self.assertRaisesRegex(EngineError, "ENGINE_TRANSITION"):
            self.engine.select_markets("g", selection=FILTER, now_ms=3)

    def test_operator_request(self):
        self.group()
        ask = {"action": "select_markets", "group": "g", "selection": FILTER}
        operate(self.engine, "KALSHI", ask, now=1)
        self.assertEqual(self.engine.selections(), {"g": FILTER})
        for provider, wrong in (("KALSHI", ask | {"selection": {}}), ("POLYMARKET", ask), ("KALSHI", {"action": "select_markets", "group": "g"})):
            with self.assertRaises(ServiceError):
                operate(self.engine, provider, wrong, now=1)
        operate(self.engine, "POLYMARKET", ask | {"selection": None}, now=1)
        self.assertEqual(self.engine.selections(), {})


class SearchTests(Base):
    def setUp(self):
        super().setUp()
        self.group()
        self.engine.select_markets("g", selection=FILTER, now_ms=1)
        self.catalog = Catalog(game(1, 5))
        self.program = PaperService({"acc": ("KALSHI", 5000, self.engine)}, poll_ms=1, readers={"KALSHI": self.catalog}, clock=lambda: NOW_MS)

    def search(self, *steps):
        """Run the search, doing each step after it has settled."""
        async def go():
            task = asyncio.create_task(self.program._select())
            try:
                for step in (*steps, lambda: None):
                    await asyncio.sleep(0.15)
                    if task.done():
                        task.result()
                    step()
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        asyncio.run(go())

    def view(self):
        return self.program.status()["selections"]

    def test_it_adds_starts_and_asks_again_only_when_it_is_time(self):
        self.search()
        self.assertEqual(list(self.states().values()), ["RUNNING"])
        self.assertEqual(len(self.catalog.asked), 1)
        self.assertEqual(self.view(), [{"account": "acc", "group": "g", "state": "OK", "code": None, "at_ms": NOW_MS, "found": 1, "added": 1, "left_out": {}}])
        with patch.object(service, "_SELECT_EVERY_S", 0):
            self.search()
        self.assertGreater(len(self.catalog.asked), 3)
        self.assertEqual(len(self.states()), 1)

    def test_a_refusal_is_not_asked_again_until_the_filters_change(self):
        self.catalog.failure = ReadError("PROVIDER_DENIED", 403)
        with patch.object(service, "_SELECT_EVERY_S", 0):
            self.search(lambda: (self.assertEqual((len(self.catalog.asked), self.view()[0]["state"]), (1, "REFUSED")),
                                 setattr(self.catalog, "failure", None),
                                 self.engine.select_markets("g", selection=FILTER | {"within_h": 24}, now_ms=1)))
        self.assertEqual(self.view()[0]["state"], "OK")

    def test_other_troubles_wait_for_the_next_time(self):
        for failure, state in ((ReadError("PROVIDER_RATE_LIMIT", 429), "RATE_LIMITED"), (OSError(), "TEMPORARY")):
            with self.subTest(state):
                self.setUp()
                self.catalog.failure = failure
                self.search()
                self.assertEqual((len(self.catalog.asked), self.view()[0]["state"], self.states()), (1, state, {}))
        self.setUp()
        self.catalog.pages = [[game(n, 5)] for n in range(11)]
        self.search()
        self.assertEqual((self.view()[0]["state"], self.view()[0]["code"]), ("REFUSED", "SELECTION_TOO_WIDE"))

    def test_an_ended_search_leaves_the_status(self):
        self.search(lambda: self.engine.select_markets("g", selection=None, now_ms=1))
        self.assertEqual(self.view(), [])

    def test_a_ledger_error_stops_the_program(self):
        async def go():
            with patch.object(self.engine, "add_selected", side_effect=ValueError):
                with self.assertRaises(AccountingStopped):
                    await asyncio.wait_for(self.program.run(asyncio.Event()), 5)
        asyncio.run(go())

    def test_the_program_follows_what_it_has_chosen_and_stops_clean(self):
        async def go():
            stop = asyncio.Event()
            task = asyncio.create_task(self.program.run(stop))
            for _ in range(100):
                await asyncio.sleep(0.02)
                if self.program.sources:
                    break
            names = [source.name() for source, _ in self.program.sources.values()]
            stop.set()
            await asyncio.wait_for(task, 10)
            return names
        self.assertEqual(asyncio.run(go()), ["LEAGUE-1-HOME"])
        self.assertTrue(self.program.searching.done())


if __name__ == "__main__":
    unittest.main()
