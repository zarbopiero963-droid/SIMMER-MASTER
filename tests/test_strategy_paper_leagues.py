"""Competitions chosen by name, over the real reader, ledgers and program loop; the answers of the provider are made here."""
import asyncio
import json
import os
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from simmer_master import strategy_paper_leagues as leagues
from simmer_master import strategy_paper_service as service
from simmer_master.multiprovider.kalshi_public import PRODUCTION_PUBLIC, KalshiPublicRead, ReadError
from simmer_master.execution.paper import PaperLedger
from simmer_master.multiprovider.production_public import SX_ORIGIN, SXMainnetPublicRead
from simmer_master.multiprovider.production_public import ReadError as ProductionReadError
from simmer_master.strategy_paper import EngineError, PaperStrategyEngine
from simmer_master.strategy_paper_mcp import ACTIONS
from simmer_master.strategy_paper_service import PaperService, ServiceError, operate
from test_strategy_paper import branch, cond, recipe
from test_strategy_paper_groups import Base

WHEN = {"side": "yes", "from_h": 0, "within_h": 48, "start": True}
RULES = {name: value for name, value in recipe(branch(cond("LTE", 500000), quantity=2, name="in")).items() if name != "market"}


def series(ticker, title, *tags, **changes):
    return {"ticker": ticker, "title": title, "category": "Sports", "categories": ["Sports"], "tags": list(tags), "frequency": "custom"} | changes


ROWS = [series("SERIEA", "Serie A Game", "Soccer"), series("SERIEATOTAL", "Serie A Total Goals", "Soccer"), series("BUNDES", "Bundesliga Game", "Soccer"),
        series("LIGUE1", "Ligue 1  Game", "Soccer"), series("CUP-IT", "Super Cup", "Soccer"), series("CUP-ES", "super  cup", "Soccer"),
        series("SILENT", "", "Soccer"), series("NBA", "NBA Game", "Basketball"), series("CUP-BK", "Super Cup", "Basketball"),
        series("ODD", "Odd one", tags=None), series("RAIN", "Rain", "Soccer", categories=["Climate"])]


class Lists:
    """The real reader over answers made here."""
    def __init__(self, rows=ROWS):
        self.rows, self.asked, self.failure = rows, [], None
        self.reader = KalshiPublicRead(PRODUCTION_PUBLIC, self.answer, lambda: datetime.now(timezone.utc))

    def answer(self, method, url, query):
        self.asked.append((method, url.rpartition("/")[2], dict(query)))
        if self.failure:
            raise self.failure
        return 200, json.dumps({"series": self.rows}).encode()

    def read(self, *args, **kw):
        return self.reader.read(*args, **kw)


def sx_reader(failure=None, leagues_open=True, asked=None, **changes):
    """The real SX Bet reader over answers made here."""
    data = {"/sports": [{"sportId": 5, "label": "Soccer"}, {"sportId": 1, "label": "Basketball"}, {"sportId": 8}],
            "/leagues/active": [{"leagueId": 30, "sportId": 5}, {"leagueId": 9, "sportId": 5, "label": "Serie A"}, {"leagueId": 4, "sportId": 1, "label": "NBA"},
                                {"leagueId": 6, "sportId": 8, "label": "No sport"}] if leagues_open else []} | changes

    def answer(method, url, query):
        if failure:
            raise failure
        path = url.removeprefix(SX_ORIGIN)
        if asked is not None:
            asked.append(path)
        return 200, json.dumps({"status": "success", "data": data.get(path, {"chainId": 4162, "domain": {"chainId": 4162}})}).encode()
    return SXMainnetPublicRead(answer, lambda: datetime.now(timezone.utc))


class LeagueTests(Base):
    def setUp(self):
        super().setUp()
        self.engine.create_group("mine", recipe=RULES, budget="20", market_budget="10", max_markets=3, max_quantity="100", max_positions=5,
                                 stop_loss="0.2", now_ms=1)

    def listed(self, rows=ROWS, now_ms=5):
        leagues.save(self.root, "KALSHI", now_ms=now_ms, rows=leagues.kalshi(Lists(rows)))

    def ask(self, action, provider="KALSHI", **values):
        return operate(self.engine, provider, {"action": action, **values}, now=1000)

    def apply(self, *names, sport="Soccer", group="new", **changes):
        return self.ask("apply_group", group=group, source="mine", sport=sport, leagues=list(names), selection=WHEN | changes)

    def groups(self):
        return {row["group"]: row for row in self.engine.report()["groups"]}

    def test_the_sports_and_the_competitions_of_one(self):
        self.listed()
        leagues.save(self.root, "SX_BET", now_ms=7, rows=leagues.sx_bet(sx_reader()))
        kalshi, polymarket, sx = self.ask("leagues")
        self.assertEqual((kalshi["sports"], kalshi["without_sport"]), ([{"sport": "Basketball", "leagues": 2}, {"sport": "Soccer", "leagues": 7}], 1))
        self.assertEqual((kalshi["available"], kalshi["code"], kalshi["at_ms"]), (True, None, 5))
        self.assertEqual(polymarket, {"provider": "POLYMARKET", "available": False, "usable_in_paper": True, "code": "LIST_NOT_SUPPORTED"})
        self.assertEqual((kalshi["usable_in_paper"], sx["usable_in_paper"], sx["available"], sx["at_ms"]), (True, False, True, 7))
        self.assertEqual((sx["sports"], sx["without_sport"]), ([{"sport": "Basketball", "leagues": 1}, {"sport": "Soccer", "leagues": 2}], 1))
        self.assertEqual(self.ask("leagues", sport="soccer")[2]["leagues"], [{"code": "9", "name": "Serie A"}, {"code": "30", "name": None}])
        with self.assertRaisesRegex(leagues.LeagueError, "^LEAGUES_UNAVAILABLE$"):  # seen, not used
            leagues.choose(self.root, "SX_BET", "Soccer", ["Serie A"])
        found = self.ask("leagues", sport=" soccer ")[0]["leagues"]
        self.assertEqual([row["code"] for row in found], ["BUNDES", "CUP-ES", "CUP-IT", "LIGUE1", "SERIEA", "SERIEATOTAL", "SILENT"])
        self.assertIn({"code": "SILENT", "name": None}, found)  # said, not invented
        self.assertEqual(self.ask("leagues", sport="Chess")[0]["leagues"], [])
        for wrong in ("", "  ", 5):
            with self.assertRaisesRegex(ServiceError, "^INVALID_REQUEST$"):
                self.ask("leagues", sport=wrong)

    def test_the_users_strategy_goes_to_the_chosen_ones_only_and_stays_stopped(self):
        self.listed()
        answer = self.apply("Serie A Game", "bundesliga game", "LIGUE1", "ligue 1 game", "Serie A Game", outcomes=["Tie"])
        self.assertEqual((answer["applied"], answer["state"], answer["selection"]),
                         (True, "STOPPED", WHEN | {"outcomes": ["Tie"], "series": ["SERIEA", "BUNDES", "LIGUE1"]}))
        for engine in (self.engine, self.reopen()):  # also after a restart
            self.assertEqual(engine.selections(), {"new": (answer["selection"], False)})  # not searched until it is started
            rows = {row["group"]: row for row in engine.report()["groups"]}
            self.assertEqual((rows["new"]["state"], rows["new"]["settings"]), ("STOPPED", rows["mine"]["settings"]))
        self.ask("start_group", group="new")
        self.assertEqual(self.engine.selections()["new"], (answer["selection"], True))
        self.assertEqual(self.groups()["mine"]["state"], "STOPPED")

    def test_a_name_means_the_group_of_this_account(self):
        """Codex 8177634681: the same name elsewhere can be another strategy, or none."""
        self.listed()
        other, bare = (PaperStrategyEngine(PaperLedger(self.root, name, mode="PAPER", opening_cash="100", fee_rate="0", freshness_ms=5000)) for name in ("other", "bare"))
        other.create_group("mine", recipe=RULES, budget="7", market_budget="3", max_markets=1, max_quantity="9", max_positions=2, now_ms=1)
        ask = {"action": "apply_group", "group": "new", "source": "mine", "sport": "Soccer", "leagues": ["BUNDES"], "selection": WHEN}
        first, second = operate(self.engine, "KALSHI", ask, now=1000), operate(other, "KALSHI", ask, now=1000)
        self.assertEqual([(row["account"], row["provider"], row["source"], row["settings"]["budget"], row["settings"]["stop_loss"]) for row in (first, second)],
                         [("fixture", "KALSHI", "mine", "20", "0.2"), ("other", "KALSHI", "mine", "7", None)])
        with self.assertRaisesRegex(EngineError, "^ENGINE_GROUP_UNKNOWN$"):
            operate(bare, "KALSHI", ask, now=1000)
        self.assertEqual((bare.report()["groups"], bare.selections()), ([], {}))
        for engine in (self.engine, other):
            self.assertEqual({row["group"]: row["state"] for row in engine.report()["groups"]}, {"mine": "STOPPED", "new": "STOPPED"})

    def test_an_interrupted_request_leaves_nothing_and_a_repeated_one_adds_nothing(self):
        self.listed()
        event = self.engine._event

        def dies(con, strategy, now_ms, kind, **kw):
            if kind == "SELECTION_CHANGED":  # the group is written, its filters are not finished
                raise KeyboardInterrupt
            return event(con, strategy, now_ms, kind, **kw)
        with patch.object(self.engine, "_event", dies), self.assertRaises(KeyboardInterrupt):
            self.apply("BUNDES")
        self.engine = self.reopen()
        self.assertEqual((set(self.groups()), self.engine.selections()), ({"mine"}, {}))
        chosen = self.apply("BUNDES")["selection"]
        with self.assertRaisesRegex(EngineError, "^ENGINE_GROUP_EXISTS$"):
            self.apply("LIGUE1")
        self.assertEqual((set(self.groups()), self.engine.selections()), ({"mine", "new"}, {"new": (chosen, False)}))

    def test_nothing_is_created_if_one_name_is_not_clear(self):
        self.listed()
        for name, code, codes in (("Super Cup", "LEAGUE_AMBIGUOUS", ["CUP-ES", "CUP-IT"]), ("Serie A", "LEAGUE_UNKNOWN", ["SERIEA", "SERIEATOTAL"]),
                                  ("NBA Game", "LEAGUE_UNKNOWN", []), ("NBA", "LEAGUE_UNKNOWN", []), ("RAIN", "LEAGUE_UNKNOWN", []), ("seriea", "LEAGUE_UNKNOWN", [])):
            with self.subTest(name):
                answer = self.apply("BUNDES", name)
                self.assertEqual((answer["applied"], [(row["asked"], row["code"], [x["code"] for x in row["candidates"]]) for row in answer["problems"]]),
                                 (False, [(name, code, codes)]))
        self.assertEqual((set(self.groups()), self.engine.selections()), ({"mine"}, {}))
        self.assertEqual(self.apply("Super Cup", sport="Basketball")["selection"]["series"], ["CUP-BK"])  # the same name in another sport
        self.listed([series("CUP", "Women Cup", "Soccer"), series("XX", "CUP", "Soccer")])  # the code of one is the name of another
        problem, = self.apply("CUP", group="other")["problems"]
        self.assertEqual((problem["code"], [row["code"] for row in problem["candidates"]]), ("LEAGUE_AMBIGUOUS", ["CUP", "XX"]))
        self.assertEqual(self.apply("women cup", "XX", group="both")["leagues"], [{"code": "CUP", "name": "Women Cup"}, {"code": "XX", "name": "CUP"}])
        many = [series(f"N{n}", f"Cup number {n}", "Soccer") for n in range(30)]
        self.listed(many)
        problem, = self.apply("cup", group="other")["problems"]
        self.assertEqual((problem["found"], len(problem["candidates"])), (30, 20))

    def test_what_cannot_be_applied_is_refused(self):
        def refused(code, call, kind=ServiceError):
            with self.assertRaisesRegex(kind, f"^{code}$"):
                call()
        refused("LEAGUES_UNAVAILABLE", lambda: self.apply("BUNDES"))
        leagues.save(self.root, "KALSHI", now_ms=5, code="TRANSPORT_FAILED")
        refused("LEAGUES_UNAVAILABLE", lambda: self.apply("BUNDES"))
        self.listed()
        refused("SPORT_UNKNOWN", lambda: self.apply("BUNDES", sport="Chess"))
        for names in ([], ["BUNDES"] * 101, [""], [5]):
            refused("INVALID_REQUEST", lambda: self.apply(*names))
        refused("INVALID_SELECTION", lambda: self.apply("BUNDES", series=["NBA"]))  # only what was chosen
        refused("INVALID_SELECTION", lambda: self.apply("BUNDES", side="both"))
        refused("ENGINE_GROUP_EXISTS", lambda: self.apply("BUNDES", group="mine"), EngineError)
        refused("LEAGUES_UNAVAILABLE", lambda: self.ask("apply_group", "POLYMARKET", group="new", source="mine", sport="Soccer", leagues=["BUNDES"], selection=WHEN))
        self.listed([series(f"N{n}", f"Cup {n}", "Soccer") for n in range(21)])
        refused("INVALID_SELECTION", lambda: self.apply(*(f"N{n}" for n in range(21))))  # as many as a search can read
        self.assertEqual((set(self.groups()), self.engine.selections()), ({"mine"}, {}))

    def test_a_file_that_cannot_be_used_is_no_list(self):
        self.listed()
        path = self.root / leagues._FILE
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        good = json.loads(path.read_text())
        for text in ("", "[]", "{", '{"KALSHI": 1}', json.dumps({"KALSHI": good["KALSHI"] | {"rows": [{"code": 1, "name": None, "sports": []}]}}),
                     json.dumps({"KALSHI": good["KALSHI"] | {"at_ms": "5"}}), json.dumps({"KALSHI": {"at_ms": 5, "tried_ms": 5, "rows": []}}),
                     *(json.dumps({"KALSHI": good["KALSHI"] | {"code": code}}) for code in (0, 5)), json.dumps({"KALSHI": good["KALSHI"] | {"rows": {}}}),
                     json.dumps({"KALSHI": good["KALSHI"] | {"rows": [{"code": "A", "name": None, "sports": "Soccer"}]}}), "[" * 200000):
            with self.subTest(text[:20]):
                path.write_text(text)
                self.assertEqual((self.ask("leagues")[0]["code"], self.ask("leagues")[0]["available"]), ("NOT_READ_YET", False))

    def test_the_answer_tells_how_old_the_list_is_and_a_removed_group_is_no_source(self):
        self.listed()
        leagues.save(self.root, "KALSHI", now_ms=9, code="ACCESS_DENIED")
        answer = self.apply("BUNDES")
        self.assertEqual((answer["listed_at_ms"], answer["list_code"]), (5, "ACCESS_DENIED"))
        self.ask("remove_group", group="mine")
        with self.assertRaisesRegex(EngineError, "^ENGINE_TRANSITION$"):
            self.apply("BUNDES", group="late")
        self.assertNotIn("late", self.engine.selections())

    def test_half_a_character_never_reaches_a_client(self):
        """#286 R2 N1: the answer could not be encoded and the server ended."""
        self.listed([series("A", "Cup \ud800", "Soccer", " ", "So\udc00"), series("B", "Città ⚽", "Soccer")])
        answer = self.ask("leagues", sport="Soccer")
        self.assertEqual(answer[0]["leagues"], [{"code": "A", "name": None}, {"code": "B", "name": "Città ⚽"}])
        self.assertEqual(self.ask("leagues")[0]["sports"], [{"sport": "Soccer", "leagues": 2}])
        with self.assertRaisesRegex(ServiceError, "^INVALID_REQUEST$"):
            self.apply("\ud800")
        rows = leagues.sx_bet(sx_reader(**{"/sports": [{"sportId": 5, "label": "So\udc00"}, {"sportId": 1, "label": "\t"}, {"sportId": 2, "label": "Golf"}],
            "/leagues/active": [{"leagueId": 1, "sportId": 5, "label": "A"}, {"leagueId": 2, "sportId": 1, "label": "B"}, {"leagueId": 3, "sportId": 2, "label": "C\ud800"}]}))
        self.assertEqual([(row["name"], row["sports"]) for row in rows], [("A", []), ("B", []), (None, ["Golf"])])
        path = self.root / leagues._FILE
        good = path.read_text()
        for old, new in (('"code": null', '"code": "\\ud800"'), ('"code": "B"', '"code": "B\\ud800"'), ('"Soccer"', '"Soccer\\ud800"'), ('"Citt', '"Citt\\ud800')):
            path.write_text(good.replace(old, new))
            self.assertNotEqual(path.read_text(), good)
            self.assertEqual(self.ask("leagues")[0]["code"], "NOT_READ_YET")

    def test_a_client_sees_the_lists_and_cannot_send_codes_beside_them(self):
        self.assertEqual((ACTIONS["leagues"][0], ACTIONS["apply_group"][0]), ("read", "strategies"))
        filters = ACTIONS["select_markets"][2]["selection"]["properties"]
        self.assertEqual(set(filters) - set(ACTIONS["apply_group"][2]["selection"]["properties"]), {"series", "tags"})


class ReadingTests(unittest.IsolatedAsyncioTestCase, Base):
    def setUp(self):
        Base.setUp(self)
        self.now, self.lists = 10**12, Lists()

    def program(self, provider="KALSHI"):
        return PaperService({"a": (provider, 10**15, self.engine)}, poll_ms=1000, readers={provider: self.lists}, clock=lambda: self.now, root=self.root)

    async def seen(self, program, later_s=0):
        self.now += later_s * 1000
        await program._list()
        entry = leagues.load(self.root).get("KALSHI", {})
        return len(self.lists.asked), entry.get("code"), entry.get("at_ms"), len(entry.get("rows", ()))

    async def test_a_list_is_read_once_a_day_also_across_restarts(self):
        first = self.program()
        self.assertEqual(await self.seen(first), (1, None, 10**12, 10))
        self.assertEqual(self.lists.asked, [("GET", "series", {"category": "Sports"})])
        self.assertEqual((await self.seen(first, 86399))[0], 1)
        self.assertEqual((await self.seen(self.program()))[0], 1)
        self.assertEqual(await self.seen(self.program(), 1), (2, None, 10**12 + 86400000, 10))
        self.assertEqual((await self.seen(first, -90000))[0], 3)  # a clock put back does not keep an old list

    async def test_a_failure_keeps_the_last_good_list_and_is_tried_again_later(self):
        program = self.program()
        await self.seen(program)
        self.lists.failure = ReadError("TRANSPORT_FAILED")
        self.assertEqual(await self.seen(program, 86400), (2, "TRANSPORT_FAILED", 10**12, 10))
        self.assertEqual((await self.seen(program, 899))[0], 2)
        self.lists.failure = None
        self.assertEqual(await self.seen(program, 1), (3, None, 10**12 + 87300000, 10))
        self.lists.rows = []
        self.assertEqual(await self.seen(program, 86400), (4, "LIST_EMPTY", 10**12 + 87300000, 10))

    async def test_a_refusal_is_not_asked_again_until_the_next_start(self):
        program = self.program()
        with patch.object(self.lists, "read", side_effect=service.FeedDenied("ACCESS_DENIED")) as read:
            self.assertEqual((await self.seen(program))[1], "ACCESS_DENIED")
            await self.seen(program, 10**6)
            self.assertEqual(read.call_count, 1)
            await self.seen(self.program(), 0)
            self.assertEqual(read.call_count, 2)

    async def test_a_list_that_cannot_be_kept_is_not_asked_at_every_turn(self):
        program = self.program()
        real = os.replace

        def full(source, target):
            if str(target).endswith(leagues._FILE):
                raise OSError(28, "full")
            return real(source, target)
        with patch.object(leagues.os, "replace", full):
            self.assertEqual((await self.seen(program))[0], 1)
            self.assertEqual((await self.seen(program, 899))[0], 1)
            self.assertEqual((await self.seen(program, 1))[0], 2)
            leagues_file = self.root / leagues._FILE
            leagues_file.write_text(json.dumps({"KALSHI": {"at_ms": 5, "tried_ms": 5, "code": None, "rows": []}}))  # nor beside an older good list
            self.assertEqual((await self.seen(program, 900))[0], 3)
            self.assertEqual((await self.seen(program, 900))[0], 4)
            leagues_file.unlink()
        self.assertEqual([path.name for path in self.root.glob(leagues._FILE + "*")], [])  # no part left on a full disk
        with patch.object(leagues, "_MOST", 500):
            self.assertEqual(await self.seen(program, 900), (5, "LIST_TOO_LARGE", None, 0))
            self.assertEqual((await self.seen(program, 899))[0], 5)
        self.assertEqual((await self.seen(program, 1))[1:], (None, self.now, 10))

    def test_a_file_that_cannot_be_read_now_is_not_replaced(self):
        good = [{"code": "S", "name": "Serie A", "sports": ["Soccer"]}]
        leagues.save(self.root, "KALSHI", now_ms=5, rows=good)
        with patch.object(leagues, "open", side_effect=OSError(24, "too many"), create=True):
            self.assertEqual(leagues.load(self.root), {})
            with self.assertRaises(OSError):
                leagues.save(self.root, "SX_BET", now_ms=6, rows=good)
        self.assertEqual(leagues.load(self.root), {"KALSHI": {"tried_ms": 5, "code": None, "at_ms": 5, "rows": good}})

    def test_an_entry_of_another_program_stays_as_it_is(self):
        """#290 R1: a newer one writes KALSHI otherwise; this one cannot use it, and must not lose it."""
        good = [{"code": "S", "name": "Serie A", "sports": ["Soccer"]}]
        newer = {"tried_ms": 5, "code": None, "at_ms": 5, "pages": [good]}
        (self.root / leagues._FILE).write_text(json.dumps({"KALSHI": newer}))
        leagues.save(self.root, "SX_BET", now_ms=6, rows=good)
        self.assertEqual(json.loads((self.root / leagues._FILE).read_text())["KALSHI"], newer)
        self.assertEqual(set(leagues.load(self.root)), {"SX_BET"})
        with patch.object(leagues, "_MOST", 150):  # it takes room too
            leagues.save(self.root, "SX_BET", now_ms=7, rows=good)
            self.assertEqual((leagues.load(self.root)["SX_BET"]["code"], leagues.load(self.root)["SX_BET"]["rows"]), ("LIST_TOO_LARGE", good))
        leagues.save(self.root, "KALSHI", now_ms=8, code="ACCESS_DENIED")  # its own provider replaces it
        self.assertEqual(leagues.load(self.root)["KALSHI"], {"tried_ms": 8, "code": "ACCESS_DENIED", "at_ms": None, "rows": []})
        self.assertEqual(set(leagues.load(self.root)), {"KALSHI", "SX_BET"})

    def test_the_notes_have_room_for_every_code(self):
        self.assertGreaterEqual(leagues._NOTES, 64 * 1024)

    def test_a_list_without_room_never_costs_the_one_of_another_provider(self):
        """A good list as large as the limit, then others: it stays, with its own time, also after they are refused."""
        row = {"code": "S", "name": "", "sports": ["Soccer"]}
        with patch.object(leagues, "_MOST", 5000):
            leagues.save(self.root, "KALSHI", now_ms=5, rows=[row])
            large = [row | {"name": "x" * (5000 - len(json.dumps([row])))}]
            self.assertEqual(len(json.dumps(large)), 5000)
            leagues.save(self.root, "KALSHI", now_ms=5, rows=large)
            for now in (6, 7):
                leagues.save(self.root, "SX_BET", now_ms=now, rows=[{"code": "1", "name": "Serie A", "sports": ["Soccer"]}])
                self.assertEqual(leagues.load(self.root), {"KALSHI": {"tried_ms": 5, "code": None, "at_ms": 5, "rows": large},
                                                           "SX_BET": {"tried_ms": now, "code": "LIST_TOO_LARGE", "at_ms": None, "rows": []}})
            for code in ("TRANSPORT_FAILED" * 100, "LIST_TOO_LARGE"):  # nor do the notes take the room of the lists: the same one is good again
                leagues.save(self.root, "SX_BET", now_ms=7, code=code)
                leagues.save(self.root, "KALSHI", now_ms=5, rows=large)
                self.assertEqual({name: entry["code"] for name, entry in leagues.load(self.root).items()}, {"KALSHI": None, "SX_BET": code})
            leagues.save(self.root, "KALSHI", now_ms=8, rows=[large[0] | {"name": "x" * 6000}])  # nor its own, when the next is too large
            kalshi = leagues.load(self.root)["KALSHI"]
            self.assertEqual((kalshi["at_ms"], kalshi["tried_ms"], kalshi["code"], kalshi["rows"]), (5, 8, "LIST_TOO_LARGE", large))
            self.assertEqual(leagues.choose(self.root, "KALSHI", "soccer", ["S"])[0], [{"code": "S", "name": large[0]["name"]}])
            shown = {view["provider"]: (view["available"], view["code"], view.get("at_ms")) for view in leagues.show(self.root, "Soccer")}
            self.assertEqual((shown["KALSHI"], shown["SX_BET"]), ((True, "LIST_TOO_LARGE", 5), (False, "LIST_TOO_LARGE", None)))
            leagues.save(self.root, "KALSHI", now_ms=9, rows=[row])  # with room again both are there
            leagues.save(self.root, "SX_BET", now_ms=9, rows=[row])
            self.assertEqual([entry["code"] for entry in leagues.load(self.root).values()], [None, None])
            listed = self.root / leagues._FILE
            listed.write_text(listed.read_text() + " " * (5000 + leagues._NOTES))
            self.assertEqual(leagues.load(self.root), {})

    async def test_a_damaged_file_does_not_stop_the_search(self):
        (self.root / leagues._FILE).write_text(json.dumps({"KALSHI": {"at_ms": 5, "tried_ms": self.now, "rows": []}}))
        self.assertEqual((await self.seen(self.program()))[1:], (None, self.now, 10))

    async def test_the_command_gives_its_folder_to_the_program(self):
        with patch.object(service, "PaperService") as made:
            made.return_value.run = AsyncMock()
            await service._serve({"root": self.root, "poll_ms": 1000}, {}, None)
        self.assertEqual(made.call_args.kwargs["root"], self.root)

    async def test_every_list_is_read_whatever_accounts_there_are_and_one_failure_is_of_one_provider(self):
        program = PaperService({"a": ("POLYMARKET", 10**15, self.engine)}, poll_ms=1000, clock=lambda: self.now, root=self.root,
                               readers={"KALSHI": self.lists, "SX_BET": sx_reader()})
        await program._list()
        self.assertEqual({name: len(entry["rows"]) for name, entry in leagues.load(self.root).items()}, {"KALSHI": 10, "SX_BET": 4})
        self.now += 86400000
        program.readers["SX_BET"] = sx_reader(ProductionReadError("PROVIDER_DENIED", 403))
        await program._list()
        found = leagues.load(self.root)
        self.assertEqual([(found[name]["code"], found[name]["at_ms"]) for name in ("KALSHI", "SX_BET")], [(None, self.now), ("PROVIDER_DENIED", 10**12)])
        self.assertEqual(program.denied, {"SX_BET"})
        with self.assertRaisesRegex(leagues.LeagueError, "^LIST_EMPTY$"):
            leagues.sx_bet(sx_reader(leagues_open=False))
        self.assertLessEqual(set(leagues.READERS), set(service.direct_readers()))

    async def test_without_a_place_or_a_list_nothing_is_read(self):
        await self.program("POLYMARKET")._list()
        program = self.program()
        program.root = None
        await program._list()
        self.assertEqual(self.lists.asked, [])
        program.root = str(self.root) + "/gone"
        await program._list()  # a file that cannot be written does not stop the program

    async def test_a_stop_ends_it_between_two_reads(self):
        asked = []
        program = PaperService({}, poll_ms=1000, clock=lambda: self.now, root=self.root, readers={"SX_BET": sx_reader(asked=asked)})
        program.ending.set()
        await program._list()
        self.assertEqual((asked, leagues.load(self.root)["SX_BET"]["code"]), (["/metadata/obv3", "/sports"], "STOPPED"))
        program = PaperService({}, poll_ms=1000, clock=lambda: self.now + 900000, root=self.root, readers={"SX_BET": sx_reader(asked=asked)})
        await program._list()  # a stop is not a refusal, nor a list
        self.assertEqual((len(asked), len(leagues.load(self.root)["SX_BET"]["rows"])), (6, 4))

    async def test_the_markets_are_looked_for_before_the_lists(self):
        order, program = [], self.program()

        async def listed():
            order.append("lists")
            raise asyncio.CancelledError
        with patch.object(program, "_list", listed), patch.object(self.engine, "selections", lambda: order.append("search") or {}), \
                self.assertRaises(asyncio.CancelledError):
            await program._select()
        self.assertEqual(order, ["search", "lists"])

    async def test_the_loop_of_the_program_reads_it(self):
        task = asyncio.create_task(self.program()._select())
        for _ in range(200):
            await asyncio.sleep(0.01)
            if leagues.load(self.root):
                break
        task.cancel()
        self.assertEqual(len(leagues.load(self.root)["KALSHI"]["rows"]), 10)


if __name__ == "__main__":
    unittest.main()
