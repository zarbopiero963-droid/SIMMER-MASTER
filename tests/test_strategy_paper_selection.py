"""Offline PAPER selection of future markets: provider filters, places, restarts, refusals. No provider."""
import asyncio
from datetime import datetime, timedelta, timezone
from fractions import Fraction
import json
import time
import unittest
from unittest.mock import patch

from simmer_master.execution.paper import _digest
from simmer_master.multiprovider.kalshi_public import PRODUCTION_PUBLIC, KalshiPublicRead, ReadError
from simmer_master.multiprovider.polymarket_public import PolymarketPublicRead
from simmer_master.strategy_paper import EngineError
from simmer_master import strategy_paper_service as service
from simmer_master.strategy_paper_mcp import ACTIONS
from simmer_master.strategy_paper_service import AccountingStopped, KalshiSource, PaperService, PolymarketSource, ServiceError, operate
from test_strategy_paper import book, branch, cond, recipe
from test_strategy_paper_groups import Base

NOW = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
NOW_MS = int(NOW.timestamp() * 1000)
PAGE_PAUSE_S = service._PAGE_PAUSE_S  # the real one: the searches below use none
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
    return [reference["ticker"] for _, reference, *_ in found], dict(left)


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
        for missing in ("type", "start_date"):  # #258 R1-6: a second milestone that says less
            with self.subTest(missing):
                vague = {name: value for name, value in second.items() if name != missing}
                self.assertEqual(select(Catalog((doubled, first), ({**game(9, 5)[0]}, vague))), ([], {"NO_SINGLE_START": 2}))

    def test_series_type_outcome_side_and_state(self):
        catalog = Catalog(game(1, 5, names=("HOME", "Tie")), game(2, 5, kind="hockey_match"), game(3, 5, series="CUP"),
                          game(4, 5, status="closed"), game(5, 5, market_type="scalar"))
        self.assertEqual(select(catalog, types=["football_game"], outcomes=["Tie"]), (["LEAGUE-1-Tie"], {"TYPE": 1, "NOT_ACTIVE": 2, "OUTCOME": 1}))
        self.assertEqual(select(catalog, series=["CUP", "LEAGUE"])[0], ["CUP-3-HOME", "LEAGUE-1-HOME", "LEAGUE-1-Tie", "LEAGUE-2-HOME"])
        for side in ("yes", "no"):
            token, reference, _, _ = KalshiSource.select(catalog, FILTER | {"series": ["CUP"], "side": side}, now=NOW_MS)[0][0]
            self.assertEqual(token, f"kalshi.{side}.CUP-3-HOME")
            self.assertEqual(KalshiSource.check(token, reference), reference)

    def test_what_is_excluded_is_never_added(self):
        """RB03."""
        catalog = Catalog(game(1, 5, names=("HOME", "Tie")), game(2, 6, names=("HOME", "Tie")), game(3, 7, names=("AWAY",)), game(4, 8, yes_sub_title=""))
        self.assertEqual(select(catalog, exclude=["LEAGUE-1", "LEAGUE-2-Tie", "LEAGUE"]),
                         (["LEAGUE-2-HOME", "LEAGUE-3-AWAY", "LEAGUE-4-HOME"], {"EXCLUDED": 3}))
        self.assertEqual(select(catalog, exclude_outcomes=["HOME"]), (["LEAGUE-1-Tie", "LEAGUE-2-Tie", "LEAGUE-3-AWAY"], {"EXCLUDED": 3}))
        self.assertEqual(select(catalog, exclude=["league-1"], exclude_outcomes=["  aWay"]), (["LEAGUE-2-HOME", "LEAGUE-2-Tie"], {"EXCLUDED": 4}))
        self.assertEqual(select(Catalog(game(1, 5, yes_sub_title="   ")), exclude_outcomes=["HOME"]), ([], {"EXCLUDED": 1}))  # as if not published
        spaced = Catalog(game(1, 5, yes_sub_title="Real  Madrid "))
        self.assertEqual(select(spaced, exclude_outcomes=["real madrid"]), ([], {"EXCLUDED": 1}))
        self.assertEqual(select(catalog, outcomes=["HOME", "Tie"], exclude_outcomes=["Tie", "tie"]),
                         (["LEAGUE-1-HOME", "LEAGUE-2-HOME"], {"EXCLUDED": 3, "OUTCOME": 1}))  # it wins over the names wanted

    def test_every_page_is_read_or_nothing_is_chosen(self):
        catalog = Catalog(pages=[[game(1, 9)], [game(2, 5)]])
        self.assertEqual(select(catalog)[0], ["LEAGUE-2-HOME", "LEAGUE-1-HOME"])
        with self.assertRaisesRegex(ServiceError, "SELECTION_TOO_WIDE"):
            select(Catalog(pages=[[game(n, 5)] for n in range(11)]))
        self.assertEqual(len(select(Catalog(pages=[[game(n, 5)] for n in range(10)]))[0]), 10)

    def test_a_market_traded_too_little_is_left_out(self):
        """RB07: a volume not published is not a zero, and neither is it enough."""
        catalog = Catalog(game(1, 5, volume_24h_fp="99.99"), game(2, 6, volume_24h_fp="100.00"), game(3, 7, volume_fp="500.00"), game(4, 8, volume_24h_fp=None, volume_fp="500.00"),
                          game(5, 9, volume_24h_fp="0.00", yes_sub_title="Tie"))
        self.assertEqual(select(catalog, min_volume_24h=100, outcomes=["HOME"]), (["LEAGUE-2-HOME"], {"VOLUME": 1, "VOLUME_UNKNOWN": 2, "OUTCOME": 1}))
        self.assertEqual(len(select(catalog)[0]), 5)

    def test_filters_that_cannot_be_applied_are_refused(self):
        for wrong in ({"min_volume_24h": 0}, {"min_volume_24h": True}, {"min_volume_24h": "5"}, {"min_volume_24h": 1.5}, {"min_volume_24h": 10**12 + 1},
                      {"min_volume_24h": None}, {"series": []}, {"series": ["A", "A"]}, {"series": "LEAGUE"}, {"series": ["a b"]}, {"series": [1]}, {"series": [["A"]]},
                      {"series": [str(n) for n in range(21)]}, {"side": "both"}, {"start": 1}, {"from_h": -1}, {"from_h": 48}, {"from_h": True},
                      {"within_h": 1441}, {"within_h": "5"}, {"types": []}, {"outcomes": ["a\n"]}, {"sport": "football"},
                      {"exclude": []}, {"exclude": ["a b"]}, {"exclude": [str(n) for n in range(201)]}, {"exclude_outcomes": []},
                      {"exclude_outcomes": "HOME"}, {"exclude_outcomes": ["A", "A"]}):
            with self.subTest(wrong), self.assertRaisesRegex(ServiceError, "INVALID_SELECTION"):
                KalshiSource.check_selection(FILTER | wrong)
        for wrong in (None, [], "x", {k: v for k, v in FILTER.items() if k != "start"}):
            with self.subTest(wrong), self.assertRaises(ServiceError):
                KalshiSource.check_selection(wrong)
        self.assertEqual(len(KalshiSource.check_selection(FILTER | {"exclude": [str(n) for n in range(200)]})["exclude"]), 200)
        self.assertEqual(KalshiSource.check_selection(FILTER | {"within_h": 1440, "outcomes": ["Più di 2,5"]})["within_h"], 1440)


POLY = {"tags": ["306"], "types": ["moneyline"], "side": "yes", "from_h": 0, "within_h": 48, "start": True}


def sport(number, hours, *, version="v2", tag="306", kind="moneyline", labels=("Yes", "No"), title="HOME", **changes):
    """A row with the fields and forms that the provider really publishes (read on 28 December 2026)."""
    start = NOW + timedelta(hours=hours)
    assets = [str(number * 10 + 1), str(number * 10 + 2)]
    return {"id": str(number), "question": f"Will {title} win?", "slug": f"s-{number}", "conditionId": f"0x{number:064x}", "version": version,
            "outcomes": json.dumps(labels), "groupItemTitle": title, "sportsMarketType": kind, "active": True, "closed": False,
            "acceptingOrders": True, "enableOrderBook": True, "gameStartTime": start.strftime("%Y-%m-%d %H:%M:%S+00"),
            "events": [{"id": "9", "startTime": start.strftime("%Y-%m-%dT%H:%M:%SZ")}], "tags": [{"id": "1"}, {"id": tag}],
            **({"clobTokenIds": json.dumps(assets)} if version == "v1" else {"positionIds": assets})} | changes


class PolyCatalog:
    def __init__(self, *rows, size=100, blind=False):
        self.rows, self.size, self.blind, self.asked = rows, size, blind, []
        self.reader = PolymarketPublicRead(self.answer, lambda: NOW)

    def answer(self, method, url, query):
        query = dict(query)
        self.asked.append((method, url, query))
        rows = [row for row in self.rows if row["version"] == query["version"] and (self.blind or (
            row["sportsMarketType"] == query["sports_market_types"] and {"id": query["tag_id"]} in row["tags"]))]
        first = int(query.get("after_cursor", "0"))
        more = {"next_cursor": str(first + self.size)} if first + self.size < len(rows) else {}
        return 200, json.dumps({"markets": rows[first:first + self.size]} | more).encode()

    def read(self, *args, **kw):
        return self.reader.read(*args, **kw)


def pick(catalog, **changes):
    found, left = PolymarketSource.select(catalog, PolymarketSource.check_selection(POLY | changes), now=NOW_MS)
    return [token for token, *_ in found], dict(left)


class PolymarketFilterTests(unittest.TestCase):
    def test_both_protocols_in_the_window_in_order_of_start(self):
        catalog = PolyCatalog(sport(1, 30), sport(2, 5, version="v1"), sport(3, 0), sport(4, 48), sport(5, 49), sport(6, -5))
        self.assertEqual(pick(catalog), (["21", "11", "41"], {"TIME": 3}))
        self.assertEqual(pick(catalog, side="no", from_h=5)[0], ["12", "42"])
        method, url, query = catalog.asked[0]
        self.assertEqual((method, url, query), ("GET", "https://gamma-api.polymarket.com/markets/keyset", {
            "version": "v1", "closed": "false", "limit": "100", "tag_id": "306", "sports_market_types": "moneyline", "include_tag": "true"}))
        for token, reference, begins, _ in PolymarketSource.select(catalog, POLY, now=NOW_MS)[0]:
            self.assertEqual(PolymarketSource.check(token, reference), reference)
            self.assertGreater(begins, NOW_MS)

    def test_what_is_not_published_or_not_open_is_left_out(self):
        day = (NOW + timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows = [sport(1, 5, gameStartTime=None), sport(2, 5, gameStartTime="tomorrow"), sport(3, 5, events=[]), sport(4, 5, events=[{"startTime": day}]),
                sport(5, 5, events=[{"startTime": None}])]
        self.assertEqual(pick(PolyCatalog(*rows)), ([], {"NO_SINGLE_START": 5}))
        rows = [sport(1, 5, active=False), sport(2, 5, acceptingOrders=False), sport(3, 5, enableOrderBook=None), sport(4, 5, closed=True),
                sport(5, 5, positionIds=None), sport(6, 5, outcomes=None), sport(7, 5, closed=None)]
        self.assertEqual(pick(PolyCatalog(*rows)), ([], {"NOT_ACTIVE": 7}))

    def test_the_outcome_is_the_named_one(self):
        catalog = PolyCatalog(sport(1, 5), sport(2, 5, title="AWAY"), sport(3, 5, labels=("Ann", "Bea"), title=None),
                              sport(4, 5, labels=("Cat", "Dee"), title="HOME"), sport(5, 5, labels=("No", "Yes")))
        self.assertEqual(pick(catalog), (["11", "21", "52"], {"OUTCOME": 2}))  # without a name, two players are no choice
        self.assertEqual(pick(catalog, outcomes=["HOME", "Bea"]), (["11", "32", "52"], {"OUTCOME": 2}))
        self.assertEqual(pick(catalog, outcomes=["Bea"], side="no"), (["31"], {"OUTCOME": 4}))
        self.assertEqual(pick(catalog, outcomes=["Ann", "Bea"])[0], [])  # both: not a choice either

    def test_what_is_excluded_is_never_added(self):
        """RB03."""
        catalog = PolyCatalog(sport(1, 5), sport(2, 5, title="AWAY"), sport(3, 5, labels=("Ann", "Bea"), title=None),
                              sport(4, 5, labels=("Cat", "Dee"), title="Match"), sport(5, 5, title=None))
        named = {"outcomes": ["HOME", "AWAY", "Bea", "Cat"]}
        self.assertEqual(pick(catalog, **named), (["11", "21", "32", "41"], {"OUTCOME": 1}))
        self.assertEqual(pick(catalog, **named, exclude=[f"0x{2:064x}"]), (["11", "32", "41"], {"EXCLUDED": 1, "OUTCOME": 1}))
        for names, tokens in ((["HOME"], ["21", "32", "41"]), (["Ann"], ["11", "21", "41"]), (["Bea"], ["11", "21", "41"]),
                              (["Match"], ["11", "21", "32"]), (["Yes"], ["11", "21", "32", "41"])):
            with self.subTest(names):  # the fifth has no name to compare
                self.assertEqual(pick(catalog, **named, exclude_outcomes=names), (tokens, {"EXCLUDED": 5 - len(tokens)}))
        for title in (None, "", "   "):  # not published: between two names the first one counts
            two = PolyCatalog(sport(1, 5, labels=("Alpha", "Beta"), title=title))
            self.assertEqual(pick(two, outcomes=["Alpha"], exclude_outcomes=["Gamma"]), (["11"], {}))
            self.assertEqual(pick(PolyCatalog(sport(1, 5, title=title)), exclude_outcomes=["Gamma"]), ([], {"EXCLUDED": 1}))
        twice = PolyCatalog(sport(1, 5, version="v1"), sport(1, 5, title="Home Team"), sport(2, 5, positionIds=None, title=None), sport(2, 5, version="v1", title="B"))
        self.assertEqual(pick(twice, exclude_outcomes=["home"]), (["21"], {"EXCLUDED": 2, "NOT_ACTIVE": 1}))

    def test_leagues_types_and_pages_are_all_read(self):
        catalog = PolyCatalog(*[sport(n, 5) for n in range(1, 6)], sport(7, 4, kind="totals"), sport(8, 3, tag="450"), size=2)
        self.assertEqual(pick(catalog)[0], ["11", "21", "31", "41", "51"])
        self.assertEqual(pick(catalog, types=["moneyline", "totals"], tags=["450", "306"])[0], ["81", "71", "11", "21", "31", "41", "51"])
        with self.assertRaisesRegex(ServiceError, "SELECTION_TOO_WIDE"):
            pick(PolyCatalog(*[sport(n, 5) for n in range(1, 12)], size=1))
        with self.assertRaisesRegex(ServiceError, "SELECTION_STOPPED"):
            PolymarketSource.select(catalog, POLY, now=NOW_MS, leave=lambda: True)

    def test_a_provider_that_ignores_a_filter_is_not_trusted(self):
        for row in (sport(1, 5, kind="totals"), sport(1, 5, tag="450")):
            with self.assertRaisesRegex(ValueError, "FILTER_MISMATCH"):
                pick(PolyCatalog(row, blind=True))

    def test_filters_that_cannot_be_applied_are_refused(self):
        many = [str(n) for n in range(1, 22)]
        for wrong in ({"tags": []}, {"tags": [306]}, {"tags": ["0"]}, {"tags": ["306&x=1"]}, {"tags": many}, {"types": ["Money line"]}, {"types": []},
                      {"tags": many[:7], "types": ["a", "b", "c"]}, {"series": ["X"]}, {"side": "both"}, {"from_h": 48}, {"outcomes": []},
                      {"exclude": ["0x" + "A" * 64]}, {"exclude": ["LEAGUE-1"]}, {"exclude_outcomes": []},
                      {"min_volume_24h": 100}):  # its unit is not declared
            with self.subTest(wrong), self.assertRaisesRegex(ServiceError, "INVALID_SELECTION"):
                PolymarketSource.check_selection(POLY | wrong)
        for source, other in ((PolymarketSource, FILTER), (KalshiSource, POLY), (PolymarketSource, {k: v for k, v in POLY.items() if k != "types"})):
            with self.assertRaisesRegex(ServiceError, "INVALID_SELECTION"):
                source.check_selection(other)


class SchemaTests(unittest.TestCase):
    def test_a_client_can_send_every_filter(self):
        """#281 R1 N5: the schema refuses a name that it does not list."""
        common = {"outcomes": ["A"], "exclude_outcomes": ["B"]}
        kalshi = KalshiSource.check_selection(FILTER | common | {"types": ["T"], "exclude": ["E"], "min_volume_24h": 100})
        poly = PolymarketSource.check_selection(POLY | common | {"exclude": [f"0x{1:064x}"]})
        schema = ACTIONS["select_markets"][2]["selection"]["properties"]
        self.assertEqual(set(schema), {*kalshi, *poly})
        for name, most in (("exclude", 200), ("exclude_outcomes", 50), ("outcomes", 50)):
            self.assertEqual(schema[name]["maxItems"], most)
            KalshiSource.check_selection(FILTER | {name: [f"N{n}" for n in range(most)]})
            with self.assertRaises(ServiceError):
                KalshiSource.check_selection(FILTER | {name: [f"N{n}" for n in range(most + 1)]})
        for name, low, high in (("min_volume_24h", 1, 10**12),):  # #285 R1 N2: the schema and the check have the same bounds
            self.assertEqual((schema[name]["minimum"], schema[name]["maximum"]), (low, high))
            for value in (low, high):
                self.assertEqual(KalshiSource.check_selection(FILTER | {name: value})[name], value)
            for value in (low - 1, high + 1):
                with self.assertRaises(ServiceError):
                    KalshiSource.check_selection(FILTER | {name: value})


def found(*names, side="yes", start=1000, leagues=("L",)):
    return [(f"kalshi.{side}.{name}", {"ticker": name}, start, leagues) for name in names]


class LeagueBudgetTests(Base):
    """U11-05: what a group can risk on one competition."""

    def test_the_search_tells_the_competition(self):
        catalog = Catalog(game(1, 5), game(3, 5, series="CUP"))
        self.assertEqual({(reference["ticker"][:3], leagues) for _, reference, _, leagues in KalshiSource.select(catalog, FILTER | {"series": ["LEAGUE", "CUP"]}, now=NOW_MS)[0]},
                         {("LEA", ("LEAGUE",)), ("CUP", ("CUP",))})
        poly = PolyCatalog(sport(1, 5))
        for tags in (["306"], ["306", "307"]):  # a game of two leagues is in both
            with self.subTest(tags), patch.object(poly, "read", lambda *args, poly=poly, read=poly.read, **kw: read(*args, **kw | {"tag": "306"})):
                self.assertEqual([leagues for *_, leagues in PolymarketSource.select(poly, PolymarketSource.check_selection(POLY | {"tags": tags}), now=NOW_MS)[0]], [tuple(tags)])

    def chosen(self, selected, **changes):
        self.group(**{"max_markets": 9, "budget": "6", "market_budget": "1"} | changes)
        self.engine.select_markets("g", selection=FILTER, now_ms=1)
        added = []
        for name, leagues in selected.items():
            added += self.engine.add_selected("g", FILTER, found(name, leagues=leagues), provider="KALSHI", now_ms=1)[0]
        return added

    def report(self, group="g"):
        return next(row for row in self.engine.report()["groups"] if row["group"] == group)

    def buy(self, name, second):
        for at in (second, second + 1):
            row, = self.engine.step(book(at, token=f"kalshi.yes.{name}"), now_ms=at * 1000)["results"]
        return row["outcome"][0]

    def leagues(self):
        return {row["league"]: (row["basis"], row["budget_left"]) for row in self.report()["leagues"]}

    def test_markets_of_a_competition_share_its_ceiling_also_after_a_restart(self):
        self.chosen({"A": ("ONE",), "B": ("ONE",), "C": ("TWO",)}, league_budget="1.5")
        self.assertEqual(self.buy("A", 2), "BUY_FILLED")
        self.assertEqual(tuple(map(Fraction, self.leagues()["ONE"])), (1, Fraction(1, 2)))
        self.engine = self.reopen()
        self.engine.arm()
        self.engine.change_group("g", "start", now_ms=4000)
        self.assertEqual((self.buy("B", 5), self.buy("C", 5)), ("LEAGUE_BUDGET", "BUY_FILLED"))
        self.assertEqual({name: Fraction(row[0]) for name, row in self.leagues().items()}, {"ONE": 1, "TWO": 1})
        self.assertEqual([row["reason"] for row in self.engine.events(notices=True) if row["kind"] == "NOT_EXECUTED"], ["LEAGUE_BUDGET"])

    def test_without_the_limit_nothing_changes(self):
        self.chosen({"A": ("ONE",), "B": ("ONE",), "C": ()})
        self.assertEqual([self.buy(name, 2) for name in "ABC"], ["BUY_FILLED"] * 3)
        self.assertEqual([(name, left) for name, (_, left) in self.leagues().items()], [("ONE", None), (None, None)])

    def test_a_market_of_two_competitions_counts_in_both(self):
        self.chosen({"A": ("ONE", "TWO"), "B": ("ONE",), "C": ("TWO",)}, league_budget="1.5")
        self.assertEqual([self.buy(name, 2) for name in "ABC"], ["BUY_FILLED", "LEAGUE_BUDGET", "LEAGUE_BUDGET"])

    def test_a_market_of_an_unknown_competition_is_not_bought(self):
        added = self.chosen({"A": (), "B": ("ONE",)}, league_budget="1.5")
        self.assertEqual((self.buy("A", 2), self.buy("B", 2)), ("LEAGUE_UNKNOWN", "BUY_FILLED"))
        self.assertEqual(len(added), 2)
        self.assertEqual([(row["league"], row["budget_left"]) for row in self.report()["leagues"]], [("ONE", "1/2"), (None, None)])
        self.assertNotIn("league_budget", self.engine.settings_history(strategy=added[0])["settings"])  # it is of the group
        # Another search of the same market tells it: for the group that already has it too.
        self.engine.create_group("h", now_ms=1, **self.settings)
        self.engine.change_group("h", "start", now_ms=1)
        self.engine.select_markets("h", selection=FILTER, now_ms=1)
        self.engine.add_selected("h", FILTER, found("A", leagues=("TWO",)), provider="KALSHI", now_ms=1)
        self.assertEqual(self.report()["leagues"][1]["league"], "TWO")

    def test_losses_use_it_up(self):
        first, second = self.chosen({"A": ("ONE",), "B": ("ONE",)}, league_budget="1.5")
        self.assertEqual(self.buy("A", 2), "BUY_FILLED")
        self.engine.settle("kalshi.yes.A", outcome="RESOLVED", payout="0", evidence_id="kalshi-result-no-xx", now_ms=4000)
        self.assertEqual(self.buy("B", 5), "LEAGUE_BUDGET")
        self.assertEqual(self.of(second)["quantity"], "0")

    def test_the_hedge_and_the_other_outcome_are_of_the_same_competition(self):
        first, _ = self.chosen({"A": ("ONE",), "B": ("ONE",)}, league_budget="1.5")
        self.engine.register_market("other", token="kalshi.no.A", provider="KALSHI", reference={"ticker": "A"}, now_ms=1)
        self.engine.add_group_market("g", market="other", now_ms=1)
        self.assertEqual([len(row["strategies"]) for row in self.report()["leagues"]], [3])
        for token, version, leagues in (("t8", "v1", ("POLY",)), ("t9", "v2", ())):  # the same condition on the two protocols
            self.engine.register_market(token, token=token, provider="POLYMARKET", reference={"condition": "0xa", "protocol_version": version}, now_ms=1)
            self.engine.create_group(token, now_ms=1, **self.settings)
            self.engine.change_group(token, "start", now_ms=1)
            self.engine.select_markets(token, selection=FILTER, now_ms=1)
            added, _ = self.engine.add_selected(token, FILTER, [(token, {"condition": "0xa", "protocol_version": version}, 1000, leagues)], provider="POLYMARKET", now_ms=1)
            self.assertEqual([row["league"] for row in self.report(token)["leagues"]], ["POLY"])

    def test_the_limits_are_in_order_and_refused_otherwise(self):
        for wrong in ("1.9", "6.1", "0", "x", 2):
            with self.subTest(wrong), self.assertRaises(ValueError):
                self.engine.create_group("w", now_ms=1, **self.settings | {"budget": "6", "market_budget": "2", "league_budget": wrong})
        self.group(start=False, budget="6", market_budget="2", league_budget="2")
        self.engine.duplicate_group("h", source="g", now_ms=1)
        self.assertEqual(self.report("h")["settings"]["league_budget"], "2")
        self.engine.edit_group("g", now_ms=1, **self.settings | {"budget": "6"})
        self.assertNotIn("league_budget", self.report()["settings"])

    def test_the_results_of_each_competition(self):
        self.chosen({"A": ("ONE",), "B": ("TWO", "ONE"), "C": ()})
        for name in "ABC":
            self.buy(name, 2)
            self.engine.settle(f"kalshi.yes.{name}", outcome="RESOLVED", payout="1", evidence_id="kalshi-result-yes-" + name, now_ms=4000)
        rows = self.engine.results(by="league")["rows"]
        self.assertEqual([(row["league"], row["won"]) for row in rows], [("ONE", 1), ("ONE+TWO", 1), (None, 1)])


class PlaceTests(Base):
    def chosen(self, *markets, **changes):
        self.group(*markets, **changes)
        self.engine.select_markets("g", selection=FILTER, now_ms=1)

    def offer(self, *names, selection=FILTER, now_ms=2, **kw):
        return self.engine.add_selected("g", selection, found(*names, **kw), provider="KALSHI", now_ms=now_ms)

    def add(self, *names, **kw):
        return self.offer(*names, **kw)[0]

    def due(self):
        return {group for group, (_, now) in self.engine.selections().items() if now}

    def test_the_places_are_filled_in_order_and_never_twice(self):
        self.chosen("a")
        added, left = self.offer("X", "Y", "Z")
        self.assertEqual((len(added), left), (2, {"NO_PLACE": 1}))
        self.assertEqual(self.engine.selections(), {"g": (FILTER, False)})  # no free place, no search
        self.assertEqual(sorted(self.states().values()), ["RUNNING"] * 3)
        self.assertEqual({row["reference"]["ticker"] for row in self.engine.markets().values() if row["market"].startswith("auto-")}, {"X", "Y"})
        self.engine = self.reopen()
        self.assertEqual(self.add("X", "Y"), [])
        self.assertEqual(self.total()["markets_open"], 3)
        self.assertEqual(self.total()["selection"], FILTER)

    def test_one_condition_in_both_protocols_is_one_market(self):
        """#270 R1-2"""
        self.chosen(max_markets=5)
        rows = [(f"t{n}", {"condition": condition, "protocol_version": version}, 1000, ()) for n, (condition, version) in enumerate(
            (("0xa", "v1"), ("0xa", "v2"), ("0xb", "v2")))]
        added, left = self.engine.add_selected("g", FILTER, rows, provider="POLYMARKET", now_ms=2)
        self.assertEqual((len(added), left), (2, {"ALREADY_HAD": 1}))
        self.engine = self.reopen()
        again = [("t9", {"condition": "0xb", "protocol_version": "v1"}, 1000, ())]
        self.assertEqual(self.engine.add_selected("g", FILTER, again, provider="POLYMARKET", now_ms=3), ([], {"ALREADY_HAD": 1}))

    def test_a_removed_market_stays_out_and_a_finished_one_leaves_its_place(self):
        self.chosen(max_markets=1)
        first, = self.add("X")
        self.engine.settle("kalshi.yes.X", outcome="RESOLVED", payout="1", evidence_id="kalshi-result-yes", now_ms=3)
        self.assertEqual(self.due(), {"g"})
        second, = self.add("X", "Y")
        self.engine.change(second, "stop", now_ms=4)
        self.engine.change(second, "remove", now_ms=4)
        self.assertEqual(self.offer("X", "Y"), ([], {"ALREADY_HAD": 2}))
        self.assertEqual(self.offer("X", "Y", side="no"), ([], {"ALREADY_HAD": 2}))  # nor on the other outcome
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
            self.assertNotEqual(self.engine.selections(), {"g": (FILTER, True)})
            self.assertIsNone(self.offer("X"))
            undo()
        self.assertEqual(len(self.add("X")), 1)

    def test_a_name_already_given_is_used_and_a_different_market_is_refused(self):
        self.chosen()
        self.engine.register_market("mine", token="kalshi.yes.X", provider="KALSHI", reference={"ticker": "X"}, now_ms=1)
        self.assertEqual(self.add("X"), ["g.mine"])
        self.engine.register_market("odd", token="kalshi.yes.Y", provider="KALSHI", reference={"ticker": "OTHER"}, now_ms=1)
        self.assertEqual(self.offer("Y"), ([], {"MARKET_BOUND": 1}))
        self.assertEqual(self.states(), {"g.mine": "RUNNING"})

    def test_one_that_cannot_be_added_never_stops_the_others(self):
        """#258 R1-2, R1-7: an error here would stop the program, and with it every protection."""
        self.chosen(max_markets=9)
        self.engine.register_market("mine", token="kalshi.yes.X", provider="KALSHI", reference={"ticker": "X"}, now_ms=1)
        self.engine.create("g.mine", token="kalshi.yes.X", recipe=recipe(branch(cond("GT", 0)), market="mine"),
                           budget="1", max_quantity="1", max_positions=1, now_ms=1)
        self.engine.register_market("over", token="kalshi.yes.Z", provider="KALSHI", reference={"ticker": "Z"}, now_ms=1)
        self.engine.settle("kalshi.yes.Z", outcome="RESOLVED", payout="1", evidence_id="kalshi-result-yes", now_ms=1)
        self.assertEqual(self.offer("X", "L" * 182, "Z", "A" * 181), (
            [name for name in self.states() if name.startswith("g") and name != "g.mine"],
            {"NAME_TAKEN": 1, "TOKEN_UNSUPPORTED": 1, "FINISHED": 1}))
        self.assertEqual(self.offer("B", start=2), ([], {"STARTED": 1}))
        self.assertEqual(len(self.offer("B", start=3)[0]), 1)

    def test_an_automatic_name_already_given_never_stops_the_program(self):
        """#258 R2-1."""
        self.chosen(max_markets=9)
        self.add("X")
        automatic = lambda ticker: "auto-" + _digest(["ps-selected-v1", "KALSHI", "kalshi.yes." + ticker])[:40]
        self.assertIn(automatic("X"), {row["market"] for row in self.engine.markets().values()})
        self.engine.register_market(automatic("Y"), token="kalshi.yes.OTHER", provider="KALSHI", reference={"ticker": "OTHER"}, now_ms=1)
        added, left = self.offer("Y", "Z")
        self.assertEqual((len(added), left), (1, {"NAME_TAKEN": 1}))

    def test_a_name_the_rules_refuse_is_never_added(self):
        """#258 R2-2: it would take a place and never decide anything."""
        self.chosen(max_markets=9)
        for name, ticker in (("Mine", "X"), ("m.x", "Y")):
            self.engine.register_market(name, token="kalshi.yes." + ticker, provider="KALSHI", reference={"ticker": ticker}, now_ms=1)
            with self.assertRaisesRegex(EngineError, "ENGINE_MARKET_NAME"):
                self.engine.add_group_market("g", market=name, now_ms=1)
        added, left = self.offer("X", "Y", "Z")
        self.assertEqual((len(added), left), (1, {"NAME_UNSUPPORTED": 2}))
        self.assertEqual(list(self.states()), added)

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
        self.assertEqual(self.engine.selections(), {"g": (FILTER, True)})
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
        pause = patch.object(service, "_PAGE_PAUSE_S", 0)
        pause.start(), self.addCleanup(pause.stop)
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
        self.assertEqual([(row["group"], row["code"]) for row in self.engine.events(notices=True) if row["kind"] == "SELECTION_REFUSED"],
                         [("g", "PROVIDER_DENIED")])  # told once

    def test_a_refusal_survives_a_pause_and_a_result_stays_visible(self):
        """#258 R1-8."""
        with patch.object(service, "_SELECT_EVERY_S", 0):
            self.catalog.failure = ReadError("PROVIDER_DENIED", 403)
            self.search(lambda: self.engine.halt(now_ms=1), lambda: self.engine.release(now_ms=1),
                        lambda: self.engine.change_group("g", "suspend", now_ms=1), lambda: self.engine.change_group("g", "start", now_ms=1))
            self.assertEqual((len(self.catalog.asked), self.view()[0]["state"]), (1, "REFUSED"))
        self.setUp()
        self.catalog.pages = [[game(1, 5, names=("A", "B", "C", "D", "E", "F", "G"))]]
        self.search()
        view, = self.view()
        self.assertEqual((view["found"], view["added"], view["left_out"]), (7, 3, {"NO_PLACE": 4}))
        self.assertEqual(self.engine.selections()["g"][1], False)
        asked = len(self.catalog.asked)
        with patch.object(service, "_SELECT_EVERY_S", 0):
            self.search()  # no free place: the provider is not asked, and the last result stays
        self.assertEqual((len(self.catalog.asked), self.view()), (asked, [view]))

    def test_a_change_of_mind_ends_the_additions_and_is_explained(self):
        """#258 R2-3, R2-4: markets are added a few at a time, and the program works in between."""
        self.setUp()
        self.engine.change_group("g", "stop", now_ms=1)
        self.engine.edit_group("g", now_ms=1, **self.settings | {"max_markets": 50, "budget": "10", "market_budget": "0.1"})
        self.engine.change_group("g", "start", now_ms=1)
        self.catalog.pages = [[game(1, 5, names=tuple(f"N{n:02}" for n in range(12)))]]
        real, sizes, between = self.engine.add_selected, [], []

        def add(group, selection, found, **kw):
            sizes.append(len(found))
            answer = real(group, selection, found, **kw)
            asyncio.get_running_loop().call_soon(lambda: (between.append(len(sizes)), self.engine.halt(now_ms=2)))
            return answer
        with patch.object(self.engine, "add_selected", side_effect=add):
            self.search()
        self.assertEqual((sizes, between), ([5, 5], [1, 2]))  # stopped between the first and the second, and not asked again
        view, = self.view()
        self.assertEqual((view["found"], view["added"], view["left_out"]), (12, 5, {"INTERRUPTED": 7}))

    def test_the_start_is_checked_when_adding_not_when_searching(self):
        """#258 R2-4."""
        times = iter([NOW_MS] * 2)
        self.program.clock = lambda: next(times, NOW_MS + 5 * 3600000)
        self.search()
        self.assertEqual((self.view()[0]["found"], self.view()[0]["left_out"], self.states()), (1, {"STARTED": 1}, {}))

    def test_pages_leave_room_to_the_feeds(self):
        """#258 R2-4."""
        self.catalog.pages = [[game(n, 5)] for n in range(2)]
        waits = []
        with patch.object(service, "_PAGE_PAUSE_S", PAGE_PAUSE_S), patch.object(self.program.ending, "wait", side_effect=lambda s: waits.append(s)):
            self.search()
        self.assertEqual((len(self.catalog.asked), len(waits)), (2, 1))
        self.assertGreaterEqual(waits[0], 1)

    def test_leaving_asks_for_no_further_page(self):
        """#258 R1-3."""
        self.catalog.pages = [[game(n, 5)] for n in range(9)]
        async def go():
            stop = asyncio.Event()
            with patch.object(service, "_PAGE_PAUSE_S", 30):
                task = asyncio.create_task(self.program.run(stop))
                while not self.catalog.asked:
                    await asyncio.sleep(0.01)
                stop.set()
                await asyncio.wait_for(task, 5)
        began = time.monotonic()
        asyncio.run(go())  # also waits for the thread of the search
        self.assertLess(time.monotonic() - began, 10)
        self.assertEqual((len(self.catalog.asked), self.states()), (1, {}))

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
