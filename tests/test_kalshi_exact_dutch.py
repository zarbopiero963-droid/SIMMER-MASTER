"""Exact-score dutching on synthetic Kalshi answers: no provider, no order."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal, localcontext
from fractions import Fraction
from itertools import product
import json
import random
import unittest

from simmer_master.multiprovider.kalshi_exact_dutch import (
    DutchError, ReviewedScore, ScoreReview, after_fills, plan, review_sheet,
)
from simmer_master.multiprovider.kalshi_public import DEMO_PUBLIC, PRODUCTION_PUBLIC, KalshiPublicRead

NOW = datetime(2026, 12, 27, 20, 0, tzinfo=timezone.utc)
EVENT = "KXSCORE-A"
SCORES = {"KXSCORE-A-00": "0-0", "KXSCORE-A-10": "1-0", "KXSCORE-A-1.1": "1-1", "KXSCORE-A-X": "OTHER"}
A, B, C, X = SCORES


def read(operation, answer, *, profile=DEMO_PUBLIC, at=NOW, **params):
    reader = KalshiPublicRead(profile, lambda *_: (200, json.dumps(answer).encode()), lambda: at)
    return reader.read(operation, **params)


def market(ticker, **changes):
    return {"ticker": ticker, "event_ticker": EVENT, "market_type": "binary", "status": "active",
            "title": "Synthetic", "yes_sub_title": SCORES.get(ticker, "9-9"), "close_time": "2026-12-27T21:00:00Z",
            "rules_primary": "Rule of " + ticker, "rules_secondary": "", **changes}


def event(markets=None, *, exclusive=True, **kw):
    row = {"event_ticker": EVENT, "series_ticker": "KXSCORE"}
    if exclusive is not None:
        row["mutually_exclusive"] = exclusive
    return read("GetEvent", {"event": row, "markets": markets or [market(t) for t in SCORES]},
                event_ticker=EVENT, **kw)


def book(ticker, asks, **kw):
    """Asks given as YES prices, best first; the provider publishes them as NO bids."""
    bids = sorted([[format(1 - Decimal(p), "f"), n] for p, n in asks], key=lambda row: Decimal(row[0]))
    return read("GetMarketOrderbook", {"orderbook_fp": {"yes_dollars": [], "no_dollars": bids}}, ticker=ticker, **kw)


def review(snapshot=None, tickers=SCORES, **changes):
    digests = {m["ticker"]: m["rules_sha256"] for m in review_sheet(snapshot or event(), now=NOW)["markets"]}
    return replace(ScoreReview(EVENT, "REGULAR_TIME", tuple(ReviewedScore(t, SCORES[t], digests[t]) for t in tickers)),
                   **changes)


PRICES = {A: [("0.20", "100.00")], B: [("0.25", "100.00")], C: [("0.25", "100.00")], X: [("0.27", "100.00")]}


class ExactDutch(unittest.TestCase):
    def setUp(self):
        self.event, self.review = event(), review()
        self.books = {t: book(t, asks) for t, asks in PRICES.items()}

    def plan(self, tickers=tuple(SCORES), **changes):
        given = dict(event=self.event, review=self.review, books=self.books, tickers=tickers, budget="50",
                     fee_rates=dict.fromkeys(SCORES, "0"), member_precision="non_direct_cent", now=NOW)
        given.update(changes)
        return plan(given.pop("event"), given.pop("review"), given.pop("books"), **given)

    def denied(self, code, **changes):
        with self.assertRaises(DutchError) as caught:
            self.plan(**changes)
        self.assertEqual(str(caught.exception), code)

    def test_equal_contracts_give_the_same_result_on_every_score(self):
        out = self.plan()
        self.assertEqual((out["contracts_per_leg"], out["total_cost"], out["unspent"]), (51, "49.47", "0.53"))
        self.assertEqual(out["scenarios"], dict.fromkeys(("0-0", "1-0", "1-1", "OTHER"), "1.53"))
        self.assertEqual((out["limited_by"], out["executable"], out["atomic"], out["void"]),
                         ("BUDGET", False, False, "NOT_MODELLED"))
        self.assertEqual((out["environment"], out["loses_on_every_score"]), ("DEMO", False))

    def test_uncovered_scores_lose_the_whole_cost(self):
        out = self.plan((A, B), budget="9")
        self.assertEqual(out["scenarios"], {"0-0": "11", "1-0": "11", "UNCOVERED": "-9"})

    def test_exhaustive_only_with_a_residual_and_every_listed_market_reviewed(self):
        extra = event([market(t) for t in (*SCORES, "KXSCORE-A-99")])
        self.assertIn("UNCOVERED", self.plan(event=extra, review=review(extra))["scenarios"])
        three = (A, B, C)
        no_residual = event([market(t) for t in three])
        self.assertIn("UNCOVERED", self.plan(three, event=no_residual, review=review(no_residual, three))["scenarios"])
        self.assertNotIn("UNCOVERED", self.plan()["scenarios"])

    def test_book_is_walked_and_depth_stops_the_plan(self):
        self.books[A] = book(A, [("0.20", "3.90"), ("0.30", "4.00")])
        out = self.plan((A, B))
        self.assertEqual((out["contracts_per_leg"], out["limited_by"]), (7, "DEPTH"))
        leg = out["legs"][0]
        self.assertEqual(leg["fills"], [{"contracts": 3, "price": "0.20"}, {"contracts": 4, "price": "0.30"}])
        self.assertEqual(leg["cost"], "1.8")

    def test_fees_are_rounded_up_for_each_fill(self):
        rates = dict.fromkeys(SCORES, "0.07")
        self.books[A] = book(A, [("0.20", "1.00"), ("0.21", "1.00")])
        # 0.07*0.2*0.8 = 0.0112 and 0.07*0.21*0.79 = 0.011613: each becomes two cents, or 0.0112 and 0.0117
        for precision, fees in (("non_direct_cent", "0.04"), ("direct_1e4_usd", "0.0229")):
            leg = self.plan((A, B), fee_rates=rates, member_precision=precision)["legs"][0]
            self.assertEqual((leg["gross"], leg["fees"]), ("0.41", fees))

    def test_a_certain_loss_is_said(self):
        self.books[X] = book(X, [("0.35", "100.00")])
        out = self.plan()
        self.assertTrue(out["loses_on_every_score"])
        self.assertTrue(all(Decimal(v) < 0 for v in out["scenarios"].values()))
        self.books[X] = book(X, [("0.30", "100.00")])  # break even is not a gain either
        self.assertTrue(self.plan()["loses_on_every_score"])

    def test_matches_an_exhaustive_search(self):
        """Independent oracle: every combination of quantities, costs written from scratch."""
        rng = random.Random(14)

        def cost(asks, n, rate):
            total = Fraction(0)
            for p, size in asks:
                k = min(n, int(Decimal(size)))
                n -= k
                p = Fraction(p)
                exact = k * p + Fraction(-(-(Fraction(rate) * k * p * (1 - p) * 10**6) // 1), 10**6)
                total += Fraction(-(-exact * 100 // 1), 100)
            return None if n else total

        for _ in range(60):
            asks = {}
            for t in (A, B, C):
                prices = sorted(rng.sample(range(5, 60), 2))
                asks[t] = [(f"0.{p:02d}", f"{rng.randint(1, 4)}.{rng.randint(0, 99):02d}") for p in prices]
            rate, budget = rng.choice(("0", "0.07", "0.035")), f"{rng.randint(2, 9)}.{rng.randint(0, 99):02d}"
            out = self.plan((A, B, C), books={t: book(t, a) for t, a in asks.items()}, budget=budget,
                            fee_rates=dict.fromkeys(SCORES, rate))
            table = {t: [cost(a, n, rate) for n in range(10)] for t, a in asks.items()}
            affordable = {}
            for combo in product(range(10), repeat=3):
                costs = [table[t][n] for t, n in zip(asks, combo)]
                if None not in costs and sum(costs) <= Fraction(budget):
                    affordable[combo] = sum(costs)
            n = out["contracts_per_leg"]
            self.assertEqual(n, max(k for k in range(10) if (k, k, k) in affordable))
            self.assertEqual(Fraction(out["total_cost"]), affordable[n, n, n])
            # With at least n contracts everywhere, nothing does better in its worst score.
            best = max(min(c) - paid for c, paid in affordable.items() if min(c) >= n)
            self.assertEqual({Fraction(v) for k, v in out["scenarios"].items() if k != "UNCOVERED"}, {best})

    def test_caller_decimal_context_changes_nothing(self):
        self.books[A] = book(A, [("0.200001", "100.00")])
        expected = self.plan(fee_rates=dict.fromkeys(SCORES, "0.07"))
        with localcontext() as context:
            context.prec = 3
            self.assertEqual(self.plan(fee_rates=dict.fromkeys(SCORES, "0.07")), expected)

    def test_rules_must_be_the_text_that_was_reviewed(self):
        for name in ("rules_primary", "rules_secondary", "yes_sub_title"):
            changed = event([market(t, **({name: "Extra time now counts"} if t == B else {})) for t in SCORES])
            self.denied("RULES_CHANGED", event=changed)
        silent = event([market(t, rules_primary="") for t in SCORES])
        self.assertIsNone(review_sheet(silent, now=NOW)["markets"][0]["rules_sha256"])
        self.denied("RULES_NOT_PUBLISHED", event=silent)

    def test_review_is_never_guessed(self):
        first, *rest = self.review.scores
        self.denied("REVIEW_REQUIRED", review=None)
        self.denied("REVIEW_REQUIRED", review=replace(self.review, period="90"))
        self.denied("REVIEW_OF_ANOTHER_EVENT", review=replace(self.review, event_ticker="KXSCORE-B"))
        for wrong in (replace(first, outcome="1-0"), replace(first, outcome="HOME"), replace(first, outcome="01-0"), rest[0]):
            self.denied("REVIEW_AMBIGUOUS", review=replace(self.review, scores=(wrong, *rest)))
        self.denied("MARKET_NOT_IN_EVENT", event=event([market(t) for t in (A, B, C)]))
        self.denied("SCORE_NOT_REVIEWED", review=review(tickers=(A, B, C)))
        for value in (False, None):
            self.denied("EXCLUSIVITY_NOT_PUBLISHED", event=event(exclusive=value))

    def test_stale_mixed_or_foreign_snapshots_are_refused(self):
        late = NOW + timedelta(seconds=31)
        self.denied("SNAPSHOT_STALE", now=late)
        self.denied("SNAPSHOT_STALE", now=NOW - timedelta(seconds=1))
        self.denied("SNAPSHOT_STALE", event=event(at=late), now=late)  # fresh event, old books
        self.plan(now=NOW + timedelta(seconds=30))
        self.denied("CLOCK_REQUIRED", now=NOW.replace(tzinfo=None))
        self.denied("MIXED_ENVIRONMENTS", books={**self.books, A: book(A, PRICES[A], profile=PRODUCTION_PUBLIC)})
        self.denied("BOOK_OF_ANOTHER_MARKET", books={**self.books, A: self.books[B]})
        self.denied("SNAPSHOT_REQUIRED", books={**self.books, A: self.event})
        self.denied("SNAPSHOT_REQUIRED", books={A: self.books[A]})

    def test_closed_or_scalar_markets_are_refused(self):
        for changes in ({"status": "closed"}, {"status": "inactive"}, {"market_type": "scalar"},
                        {"close_time": "2026-12-27T20:00:00Z"}, {"close_time": None}):
            with self.subTest(changes):
                self.denied("MARKET_NOT_OPEN", event=event([market(t, **(changes if t == B else {})) for t in SCORES]))

    def test_missing_or_malformed_input_is_refused(self):
        for tickers in ((A,), (A, A), "AB", (A, 1)):
            self.denied("SELECTION", tickers=tickers)
        for budget in ("0", "500.01", "1.001", "-1", 5, "1e2", "٣"):
            self.denied("BUDGET", budget=budget)
        for rate in (None, "", "1.1", 0.07, "-0"):
            self.denied("FEE_RATE_REQUIRED", fee_rates={**dict.fromkeys(SCORES, "0"), C: rate})
        self.denied("ACCOUNT_PRECISION_REQUIRED", member_precision=None)
        self.denied("BUDGET_TOO_SMALL", budget="0.5")
        self.denied("NO_LIQUIDITY", books={**self.books, A: book(A, [("0.20", "0.99")])})
        self.denied("NO_LIQUIDITY", books={**self.books, A: book(A, [])})

    def test_enormous_books(self):
        cheap = {t: book(t, [("0.000001", "9" * 12 + ".00")]) for t in SCORES}
        self.denied("OUT_OF_RANGE", books=cheap, budget="500")
        self.assertEqual(self.plan(books=cheap, budget="0.04")["contracts_per_leg"], 10000)
        self.assertEqual(self.plan(books={t: book(t, [(p[0][0], "9" * 12 + ".00")]) for t, p in PRICES.items()})
                         ["contracts_per_leg"], 51)

    def test_partial_and_unknown_fills(self):
        made = self.plan((A, B), budget="9")
        full = {A: (20, "4"), B: (20, "5")}
        self.assertEqual(after_fills(made, full)["scenarios"], made["scenarios"])
        out = after_fills(made, {A: (20, "4"), B: (5, "1.25")})
        self.assertEqual(out["scenarios"], {"0-0": "14.75", "1-0": "-0.25", "UNCOVERED": "-5.25"})
        self.assertEqual(out["missing_contracts"], {A: 0, B: 15})
        refused = after_fills(made, {A: (20, "4"), B: (0, "0")})
        self.assertEqual(refused["scenarios"], {"0-0": "16", "1-0": "-4", "UNCOVERED": "-4"})
        unknown = after_fills(made, {A: (20, "4")})
        self.assertEqual((unknown["unknown_legs"], unknown["scenarios"]), ([B], None))
        whole = self.plan()
        self.assertNotIn("UNCOVERED", after_fills(whole, {t: (51, "12") for t in SCORES})["scenarios"])

    def test_impossible_fills_are_refused(self):
        made = self.plan((A, B), budget="9")
        for fills, code in (({C: (1, "1")}, "FILL_NOT_IN_PLAN"), ({A: (21, "4")}, "FILL_INVALID"),
                            ({A: (-1, "0")}, "FILL_INVALID"), ({A: (0, "1")}, "FILL_INVALID"),
                            ({A: (True, "1")}, "FILL_INVALID"), ({A: (1, "NaN")}, "FILL_INVALID"), ({A: 1}, "FILL_INVALID")):
            with self.assertRaises(DutchError) as caught:
                after_fills(made, fills)
            self.assertEqual(str(caught.exception), code)


if __name__ == "__main__":
    unittest.main()
