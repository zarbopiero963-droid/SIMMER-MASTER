"""Exact-score dutching on Kalshi snapshots: arithmetic only, no order, signature, credential or call.

Every YES contract pays 1 USD, so an equal number of contracts on each chosen score gives the same
net result whichever of them occurs. The plan is the largest such number within budget and book.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
import re

from ..execution.fee_review import kalshi_fill_before_rebate, venue_fee_component
from .kalshi_public import ROOTS, Snapshot, _complement

MAX_LEGS = 40
MAX_BUDGET = Decimal(500)
MAX_CONTRACTS = 10**8  # bound of the fee model
MAX_AGE = timedelta(seconds=30)
OTHER = "OTHER"
PERIODS = ("REGULAR_TIME", "INCLUDING_EXTRA_TIME")
_SCORE = re.compile(r"(?:0|[1-9][0-9]?)-(?:0|[1-9][0-9]?)", re.ASCII)
_BUDGET = re.compile(r"(?:0|[1-9][0-9]{0,2})(?:\.[0-9]{1,2})?", re.ASCII)
_RATE = re.compile(r"[01](?:\.[0-9]{1,8})?", re.ASCII)


class DutchError(ValueError):
    pass


def _need(condition, code):
    if not condition:
        raise DutchError(code)


@dataclass(frozen=True)
class ReviewedScore:
    """What a person concluded from one market's rules, tied to the exact text that was read."""
    ticker: str
    outcome: str  # "2-1", or OTHER when the rules make it the complement of every listed score
    rules_sha256: str


@dataclass(frozen=True)
class ScoreReview:
    event_ticker: str
    period: str
    scores: tuple


def _snapshot(value, operation, now):
    _need(type(value) is Snapshot and value.operation == operation and value.profile in ROOTS, "SNAPSHOT_REQUIRED")
    _need(type(now) is datetime and now.utcoffset() is not None, "CLOCK_REQUIRED")
    _need(timedelta(0) <= now - value.received_at <= MAX_AGE, "SNAPSHOT_STALE")
    return value.data


def _rules(market):
    text = [market.get(name) for name in ("ticker", "yes_sub_title", "rules_primary", "rules_secondary")]
    _need(text[2], "RULES_NOT_PUBLISHED")
    return sha256(json.dumps(text).encode()).hexdigest()


def review_sheet(event, *, now):
    """The published texts to read before writing a ScoreReview. No outcome is inferred from them."""
    data = _snapshot(event, "GetEvent", now)
    return {"event_ticker": data["event"]["event_ticker"], "environment": event.profile.environment.value,
            "mutually_exclusive": data["event"].get("mutually_exclusive"),
            "markets": [{**{name: m.get(name) for name in ("ticker", "status", "title", "yes_sub_title",
                                                           "rules_primary", "rules_secondary", "close_time")},
                         "rules_sha256": _rules(m) if m.get("rules_primary") else None}
                        for m in data["markets"]]}


def _reviewed(event, review, now):
    """Outcome by ticker, and whether the reviewed scores are every possible result."""
    data = _snapshot(event, "GetEvent", now)
    _need(type(review) is ScoreReview and review.period in PERIODS and type(review.scores) is tuple
          and all(type(s) is ReviewedScore for s in review.scores), "REVIEW_REQUIRED")
    _need(review.event_ticker == data["event"]["event_ticker"], "REVIEW_OF_ANOTHER_EVENT")
    _need(data["event"].get("mutually_exclusive") is True, "EXCLUSIVITY_NOT_PUBLISHED")
    markets = {m["ticker"]: m for m in data["markets"]}
    outcomes = {s.ticker: s.outcome for s in review.scores}
    _need(len(outcomes) == len(set(outcomes.values())) == len(review.scores), "REVIEW_AMBIGUOUS")
    for score in review.scores:
        _need(type(score.outcome) is str and (score.outcome == OTHER or _SCORE.fullmatch(score.outcome)),
              "REVIEW_AMBIGUOUS")
        _need(score.ticker in markets, "MARKET_NOT_IN_EVENT")
        _need(_rules(markets[score.ticker]) == score.rules_sha256, "RULES_CHANGED")
    # A listed market nobody reviewed, or no residual outcome, leaves results outside the plan.
    return outcomes, markets, OTHER in outcomes.values() and set(outcomes) == set(markets)


def _asks(book, ticker, now):
    """YES asks, best first, from the NO bids; a fraction of a contract at a level is left out."""
    data = _snapshot(book, "GetMarketOrderbook", now)
    _need(data["ticker"] == ticker, "BOOK_OF_ANOTHER_MARKET")
    levels = [(Decimal(_complement(price)), int(Decimal(size))) for price, size in reversed(data["orderbook_fp"]["no_dollars"])]
    return [(price, size) for price, size in levels if price > 0 and size]


def _cost(asks, quantity, rate, precision):
    """Fills, gross and rounded fees of a purchase within the depth, one fill per level."""
    fills, gross, fees = [], Fraction(0), Fraction(0)
    for price, size in asks:
        take = min(size, quantity)
        if not take:
            break
        paid = take * Fraction(price)
        component = venue_fee_component(venue="kalshi", market_ref="leg", maker_taker="taker",
                                        shares=str(take), price=format(price, "f"), market_rate=rate)
        charged = -kalshi_fill_before_rebate(component=component, signed_gross=-paid,
                                             member_precision=precision).before_rebate_balance_change
        fills.append({"contracts": take, "price": format(price, "f")})
        gross, fees, quantity = gross + paid, fees + charged - paid, quantity - take
    return fills, gross, fees


def _usd(value):
    """Exact text of a whole number of dollar millionths, whatever the caller's decimal context."""
    micros = Fraction(value) * 10**6
    _need(micros.denominator == 1, "PRECISION")
    whole, rest = divmod(abs(micros.numerator), 10**6)
    return ("-" if micros < 0 else "") + str(whole) + (f".{rest:06d}".rstrip("0") if rest else "")


def scenarios(outcomes, exhaustive, positions):
    """Net result of each possible score. ``positions`` maps a ticker to (contracts held, total paid)."""
    spent = sum(Fraction(paid) for _, paid in positions.values())
    rows = {outcomes[t]: _usd(count - spent) for t, (count, _) in positions.items()}
    if not exhaustive or set(positions) != set(outcomes):
        rows["UNCOVERED"] = _usd(-spent)
    return rows


def plan(event, review, books, *, tickers, budget, fee_rates, member_precision, now):
    """Equal contracts on the chosen scores. ``fee_rates`` is the taker coefficient of each market."""
    outcomes, markets, exhaustive = _reviewed(event, review, now)
    _need(type(tickers) in (list, tuple) and 2 <= len(tickers) <= MAX_LEGS and all(type(t) is str for t in tickers)
          and len(set(tickers)) == len(tickers), "SELECTION")
    _need(set(tickers) <= set(outcomes), "SCORE_NOT_REVIEWED")
    _need(type(budget) is str and _BUDGET.fullmatch(budget) and 0 < Decimal(budget) <= MAX_BUDGET, "BUDGET")
    _need(member_precision in ("direct_1e4_usd", "non_direct_cent"), "ACCOUNT_PRECISION_REQUIRED")
    _need(type(fee_rates) is dict and type(books) is dict, "INPUT")
    asks = {}
    for ticker in tickers:
        market = markets[ticker]
        _need(market["status"] == "active" and market["market_type"] == "binary", "MARKET_NOT_OPEN")
        _need(market.get("close_time") and datetime.fromisoformat(market["close_time"]) > now, "MARKET_NOT_OPEN")
        rate = fee_rates.get(ticker)
        _need(type(rate) is str and _RATE.fullmatch(rate) and Decimal(rate) <= 1, "FEE_RATE_REQUIRED")
        book = books.get(ticker)
        asks[ticker] = _asks(book, ticker, now)
        _need(book.profile == event.profile, "MIXED_ENVIRONMENTS")

    def priced(quantity):
        return {t: _cost(asks[t], quantity, fee_rates[t], member_precision) for t in tickers}

    limit = Fraction(budget)
    depth = min(sum(size for _, size in levels) for levels in asks.values())
    _need(depth, "NO_LIQUIDITY")
    low, high = 0, min(depth, MAX_CONTRACTS)  # the cost grows with the quantity
    while low < high:
        middle = (low + high + 1) // 2
        if sum(gross + fees for _, gross, fees in priced(middle).values()) <= limit:
            low = middle
        else:
            high = middle - 1
    _need(low, "BUDGET_TOO_SMALL")
    _need(low < MAX_CONTRACTS, "OUT_OF_RANGE")
    legs = priced(low)
    spent = sum(gross + fees for _, gross, fees in legs.values())
    return {"provider": "kalshi", "environment": event.profile.environment.value, "currency": "USD",
            "event_ticker": review.event_ticker, "period": review.period, "executable": False, "atomic": False,
            "contracts_per_leg": low, "limited_by": "DEPTH" if low == depth else "BUDGET",
            "budget": budget, "total_cost": _usd(spent), "unspent": _usd(limit - spent),
            "legs": [{"ticker": t, "outcome": outcomes[t], "fills": fills, "gross": _usd(gross), "fees": _usd(fees),
                      "cost": _usd(gross + fees), "fee_rate": fee_rates[t]} for t, (fills, gross, fees) in legs.items()],
            "scenarios": scenarios(outcomes, exhaustive, {t: (low, g + f) for t, (_, g, f) in legs.items()}),
            "loses_on_every_score": low <= spent, "void": "NOT_MODELLED"}


def after_fills(plan, fills):
    """Results given what was really bought. A leg without a report is unknown, never empty."""
    _need(type(plan) is dict and plan.get("provider") == "kalshi" and type(fills) is dict, "PLAN_REQUIRED")
    legs = {leg["ticker"]: leg["outcome"] for leg in plan["legs"]}
    _need(set(fills) <= set(legs), "FILL_NOT_IN_PLAN")
    for fill in fills.values():
        _need(type(fill) is tuple and len(fill) == 2 and type(fill[0]) is int
              and 0 <= fill[0] <= plan["contracts_per_leg"], "FILL_INVALID")
        _need(type(fill[1]) is str and re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6})?", fill[1], re.ASCII)
              and (fill[0] > 0 or not Decimal(fill[1])), "FILL_INVALID")
    unknown = sorted(set(legs) - set(fills))
    return {"unknown_legs": unknown, "missing_contracts": {t: plan["contracts_per_leg"] - n for t, (n, _) in fills.items()},
            "scenarios": None if unknown else scenarios(legs, "UNCOVERED" not in plan["scenarios"], fills)}
