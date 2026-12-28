"""The game of a Kalshi event. Offline; shapes as published on 28/12/2026 (evidence/kalshi-soccer-20261228)."""
import json
import unittest
from unittest.mock import patch

from simmer_master.multiprovider import kalshi_game as module
from simmer_master.multiprovider.kalshi_game import SOCCER, KalshiGameRead, facts, production_get
from simmer_master.multiprovider.kalshi_public import ReadError

ID = "2438003a-0000-4000-8000-00000000abcd"
ROOT = "https://external-api.kalshi.com/trade-api/v2"


def live(**changes):
    return {"status": "live", "widget_status": "live", "half": "2nd", "time": "82'", "status_text": "2nd - 82'", "match_status": "Playing",
            "home_same_game_score": 2, "away_same_game_score": 0, "home_aggregate_score": 5, "away_aggregate_score": 4,
            "penalties_text": "0-0", "show_penalties": False, "winner": "", "provider": "opta"} | changes


class FactsTests(unittest.TestCase):
    def test_what_is_published(self):
        for change, expected in (
                ({}, ((3, 82, 0), 82, (2, 0))), ({"half": "1st", "time": "1'"}, ((1, 1, 0), 1, (2, 0))),
                ({"time": "90'"}, ((3, 90, 0), 90, (2, 0))), ({"time": "90+1'"}, ((3, 90, 1), None, (2, 0))),
                ({"half": "1st", "time": "45+2'"}, ((1, 45, 2), None, (2, 0))),
                ({"half": "Halftime", "time": "46'"}, ((2, 0, 0), None, (2, 0))),
                ({"half": "Halftime", "time": "45'"}, ((2, 0, 0), None, (2, 0))),
                ({"runningball_sides_swapped": False, "live_data_delayed": False}, ((3, 82, 0), 82, (2, 0)))):
            with self.subTest(change):
                self.assertEqual(facts(live(**change)), dict(zip(("clock", "minute", "score"), expected)) | {"code": None})

    def test_what_is_not_plain_is_not_known(self):
        for code, changes in {
                "GAME_NOT_LIVE": ({"status": "not_started"}, {"status": "closed", "half": "FT", "time": "93'", "widget_status": "finished"}, {"status": "finished"}, {"status": None}, {"widget_status": "none"},
                                  {"widget_status": None}, {"winner": "home"}, {"winner": None}),
                "GAME_PERIOD_UNSUPPORTED": ({"half": "ET"}, {"half": "FT"}, {"half": None}, {"half": ["2nd"]}, {"half": ""}, {"time": ""}, {"time": None},
                                            {"time": 82}, {"time": "82"}, {"time": "120'"}, {"time": "-1'"}, {"time": "\u0661'"},
                                            {"show_penalties": True}, {"show_penalties": None}),
                "GAME_TOO_OLD": ({"live_data_delayed": True}, {"live_data_delayed": "yes"}),
                "GAME_SIDES_UNCLEAR": ({"runningball_sides_swapped": True}, {"runningball_sides_swapped": 0.5})}.items():
            for change in changes:
                with self.subTest(change):
                    self.assertEqual(facts(live(**change)), {"code": code, "clock": None, "minute": None, "score": None})
        for name in ("status", "half", "time", "widget_status", "winner", "show_penalties"):
            row = live()
            del row[name]
            with self.subTest(missing=name):
                self.assertIsNotNone(facts(row)["code"])
        for goals in (None, "2", True, -1, 100, 2.0):
            for name in ("home_same_game_score", "away_same_game_score"):
                with self.subTest(goals=goals):
                    self.assertEqual((facts(live(**{name: goals}))["score"], facts(live(**{name: goals}))["minute"]), (None, 82))
        for half, time in (("1st", "46'"), ("2nd", "44'"), ("2nd", "91'")):
            with self.subTest(time):
                self.assertEqual((facts(live(half=half, time=time))["code"], facts(live(half=half, time=time))["minute"]), (None, None))


class ReadTests(unittest.TestCase):
    def reader(self, answer, status=200):
        self.asked = []
        return KalshiGameRead(lambda *args: (self.asked.append(args), (status, answer if type(answer) is bytes else json.dumps(answer).encode()))[1])

    @staticmethod
    def row(**changes):
        return {"id": ID, "type": SOCCER, "primary_event_tickers": ["KXAGAME-1", "KXATOTAL-1"], "title": "x"} | changes

    def test_the_one_game_of_an_event(self):
        one = self.reader({"milestones": [self.row(), self.row(primary_event_tickers=["KXOTHER"], type="x")], "cursor": ""})
        self.assertEqual(one.find("KXATOTAL-1"), (ID, None))
        self.assertEqual(self.asked, [("GET", ROOT + "/milestones", (("limit", "5"), ("related_event_ticker", "KXATOTAL-1")))])
        for rows, cursor, code in (([], "", "GAME_UNKNOWN"), ([self.row(primary_event_tickers=[])], "", "GAME_UNKNOWN"),
                                   ([self.row(), self.row()], "", "GAME_UNKNOWN"), ([self.row()], "more", "GAME_UNKNOWN"),
                                   ([self.row(type="tennis_match")], "", "SPORT_UNSUPPORTED")):
            with self.subTest(code, rows=len(rows)):
                self.assertEqual(self.reader({"milestones": rows, "cursor": cursor}).find("KXATOTAL-1"), (None, code))

    def test_the_published_start_of_a_game_of_any_sport(self):
        for rows, found in (([self.row(start_date="2026-12-28T20:00:00Z", type="tennis_match")], 1798488000000),
                            ([self.row(start_date="2026-12-28T21:00:00+01:00")], 1798488000000), ([self.row()], None), ([], None),
                            ([self.row(start_date=None)], None), ([self.row(start_date="2026-12-28T20:00:00Z")] * 2, None)):
            with self.subTest(rows=rows):
                self.assertEqual(self.reader({"milestones": rows, "cursor": ""}).starts("KXATOTAL-1"), (found, None))
        updated = self.row(start_date="2026-12-28T20:00:00Z", last_updated_ts="2026-12-28T19:00:00Z")
        self.assertEqual(self.reader({"milestones": [updated], "cursor": ""}).starts("KXATOTAL-1"), (1798488000000, 1798484400000))
        for wrong in ("2026-12-28T20:00:00", "tonight", 1798488000, ""):
            with self.subTest(wrong), self.assertRaisesRegex(ReadError, "^INVALID_RESPONSE$"):
                self.reader({"milestones": [self.row(start_date=wrong)], "cursor": ""}).starts("KXATOTAL-1")
            with self.subTest(updated=wrong), self.assertRaisesRegex(ReadError, "^INVALID_RESPONSE$"):
                self.reader({"milestones": [self.row(last_updated_ts=wrong)], "cursor": ""}).starts("KXATOTAL-1")

    def test_the_game_asked_for_and_no_other(self):
        good = {"type": SOCCER, "milestone_id": ID, "details": live()}
        self.assertEqual(self.reader({"live_data": good}).read(ID)["score"], (2, 0))
        self.assertEqual(self.asked, [("GET", ROOT + "/live_data/milestone/" + ID, ())])
        for change in ({"milestone_id": "other"}, {"type": "tennis_match"}, {"details": None}, {"details": []}):
            with self.subTest(change), self.assertRaisesRegex(ReadError, "^INVALID_RESPONSE$"):
                self.reader({"live_data": good | change}).read(ID)

    def test_malformed_answers_and_arguments(self):
        for answer in (b"", b"[]", b"{}", b"\xff", b'{"milestones": 1}', b'{"milestones": [1]}', b'{"milestones": [], "milestones": []}',
                       json.dumps({"milestones": [self.row(id="../x")]}).encode(), json.dumps({"milestones": [self.row(type=1)]}).encode(),
                       b"[" * 100000, json.dumps({"milestones": [], "live_data": {"type": SOCCER, "milestone_id": ID, "details": live()}, "x": " " * 1024 * 1024}).encode()):
            reader = self.reader(answer)
            with self.subTest(answer[:30]):
                for call in (lambda: reader.find("KXATOTAL-1"), lambda: reader.read(ID)):
                    with self.assertRaisesRegex(ReadError, "^INVALID_RESPONSE$"):
                        call()
        reader = self.reader({})
        for call, value in ((reader.find, "a/b"), (reader.find, ""), (reader.find, None), (reader.read, "x"), (reader.read, None), (reader.read, ID + "\n")):
            with self.subTest(value), self.assertRaises(ReadError):
                call(value)
        self.assertEqual(self.asked, [])

    def test_a_refusal_keeps_its_status(self):
        for status, code in ((401, "PROVIDER_UNAUTHENTICATED"), (403, "PROVIDER_DENIED"), (404, "PROVIDER_NOT_FOUND"),
                             (429, "PROVIDER_RATE_LIMIT"), (451, "PROVIDER_HTTP_ERROR")):
            with self.subTest(status), self.assertRaisesRegex(ReadError, f"^{code}$") as caught:
                self.reader({}, status).read(ID)
            self.assertEqual(caught.exception.http_status, status)

    def test_the_transport_reaches_two_routes_only(self):
        query = (("limit", "5"), ("related_event_ticker", "KXA"))
        with patch.object(module, "_bounded_get", return_value=(200, b"{}")) as sent:
            production_get("GET", ROOT + "/milestones", query)
            production_get("GET", ROOT + "/live_data/milestone/" + ID, ())
            self.assertEqual(sent.call_count, 2)
            for method, url, pairs in (("POST", ROOT + "/milestones", query), ("GET", ROOT + "/milestones", ()),
                                       ("GET", ROOT + "/milestones", query + (("x", "1"),)), ("GET", ROOT + "/portfolio/orders", ()),
                                       ("GET", ROOT + "/live_data/milestone/" + ID + "/game_stats", ()), ("GET", ROOT + "/live_data/milestone/../x", ()),
                                       ("GET", ROOT + "/live_data/milestone/" + ID, query), ("GET", "https://example.com/milestones", query)):
                with self.subTest(url), self.assertRaisesRegex(ReadError, "^TRANSPORT_DENIED$"):
                    production_get(method, url, pairs)
            self.assertEqual(sent.call_count, 2)
        with patch.object(module, "_bounded_get", side_effect=module.TransportError("PROVIDER_RATE_LIMIT", 429, 120.0)):
            with self.assertRaises(ReadError) as caught:
                production_get("GET", ROOT + "/milestones", query)
        self.assertEqual((caught.exception.http_status, caught.exception.retry_after), (429, 120.0))


if __name__ == "__main__":
    unittest.main()
