"""Local PAPER strategy engine: R1 rules decide, one shared PAPER ledger fills.

No network, provider, credential, listener or order dispatch. A trusted caller
supplies reconciled snapshots. Several strategies may hold the same token: each
owns its budget, quantity, basis and P&L, while the simulated depth is shared.
"""
from __future__ import annotations

from collections import Counter, deque
from datetime import datetime, timedelta, timezone
from fractions import Fraction
import json
import re
from zoneinfo import ZoneInfo

from .execution.paper import PaperLedger, Snapshot, _TOKEN, _decimal, _digest, _json, _ts
from .strategy_rules import Field, Observation, calculate, compile_term, node_fields, term_fields
from .replay.strategy_rules import OfflineRuleStream, compile_replay_strategy
from .replay.tapes import TapeError, ident
from .storage.journal import KEY, match
from .strategy_config import identifier
from . import strategy_paper_dutch as dutch
from . import strategy_paper_results as outcomes
from . import strategy_paper_transfer as transfer

_ZERO = Fraction(0)
# No price condition of its own: the visible book is the limit.
_HIGHEST, _LOWEST = Fraction(1), Fraction(1, 10**18)
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
# To be raised by every change that an older program would misread, such as a limit it does not know:
# it then refuses the account instead of trading without that limit. 2: the settings added after the first release.
# 3: daily target, losses in a row, longest holding and hours of entry. 4: the start of the game and the change of a price in a rule.
# 5: slippage, pause after a position, depth in a rule, rules switched off.
# 6: markets that a search must not add. 7: the most a purchase may pay in fees.
# 8: the least a market must have traded for a search to add it.
# 9: exits by amount, at cost, after a gain and in parts; gains in a row.
# 10: losses of the week and of the month, drawdown, entries by the minute and by the day, limits of the whole account.
# 11: budgets shared by chosen strategies, no purchase against what another strategy holds.
# 13: several outcomes bought together, a hedge after a gain.
# 12: expressions, presence and change in a rule; periods, phase, cycles and stakes that vary.
# 14: how a decision becomes an order: delay, attempts, all or nothing, whole shares.
# 15: the competitions of a market, and what a group can risk on each of them.
_VERSION = 15
_SCHEMA = (
    "CREATE TABLE ps_engine (id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL, halted INTEGER NOT NULL, halts INTEGER NOT NULL)",
    "CREATE TABLE ps_strategies (id TEXT PRIMARY KEY, token TEXT NOT NULL, spec TEXT NOT NULL, state TEXT NOT NULL,"
    " qty TEXT NOT NULL, basis TEXT NOT NULL, realized TEXT NOT NULL, fees TEXT NOT NULL,"
    " entries INTEGER NOT NULL,"
    " rules TEXT, seen INTEGER, pending TEXT)",
    "CREATE TABLE ps_events (seq INTEGER PRIMARY KEY, strategy TEXT, stamp INTEGER NOT NULL, kind TEXT NOT NULL,"
    " receipt INTEGER UNIQUE, detail TEXT NOT NULL)",
)
# Added after version 1: created on open, so an existing account keeps working.
_ADDED = (
    # A provider's token can be longer than an R1 market name: this links the two.
    "CREATE TABLE IF NOT EXISTS ps_markets (market TEXT PRIMARY KEY, token TEXT UNIQUE NOT NULL,"
    " provider TEXT NOT NULL, reference TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS ps_cashouts (request TEXT PRIMARY KEY, strategy TEXT NOT NULL, token TEXT NOT NULL,"
    " quantity TEXT, expires INTEGER NOT NULL, status TEXT NOT NULL)",
    "CREATE INDEX IF NOT EXISTS ps_events_kind ON ps_events(kind,strategy,seq)",
    # What each strategy saw last, and the best exit value per share since it was flat.
    "CREATE TABLE IF NOT EXISTS ps_last (strategy TEXT PRIMARY KEY, stamp INTEGER NOT NULL, bid TEXT, ask TEXT,"
    " change TEXT, peak TEXT, outcome TEXT NOT NULL)",
    # The most an open position has really gained, lowered when a purchase at a higher price raises its cost.
    "CREATE TABLE IF NOT EXISTS ps_gains (strategy TEXT PRIMARY KEY, gain TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS ps_hedges (strategy TEXT PRIMARY KEY, parent TEXT UNIQUE NOT NULL, loss TEXT NOT NULL,"
    " ratio TEXT NOT NULL, active INTEGER NOT NULL, closing INTEGER NOT NULL)",
    # active: book time of the parent's loss, or 0. closing: the parent's position it was bought for is gone
    "CREATE TABLE IF NOT EXISTS ps_incidents (id INTEGER PRIMARY KEY, token TEXT NOT NULL, class TEXT NOT NULL,"
    " code TEXT, opened INTEGER NOT NULL, closed INTEGER, clean INTEGER NOT NULL, last INTEGER NOT NULL)",
    "CREATE TABLE IF NOT EXISTS ps_delivered (id INTEGER PRIMARY KEY CHECK(id=1), seq INTEGER NOT NULL)",
    # One configuration for several markets. Every market has its own strategy; the budget is one.
    "CREATE TABLE IF NOT EXISTS ps_groups (id TEXT PRIMARY KEY, spec TEXT NOT NULL, state TEXT NOT NULL)",
    # Which future markets a group takes by itself. The provider's filters are checked by its source.
    "CREATE TABLE IF NOT EXISTS ps_selections (id TEXT PRIMARY KEY, spec TEXT NOT NULL)",
    # The competitions a market was found in, by the codes of its provider: from the search that added it, never guessed.
    "CREATE TABLE IF NOT EXISTS ps_leagues (market TEXT NOT NULL, league TEXT NOT NULL, PRIMARY KEY(market,league))",
    # The limits of the whole account, over those of every strategy.
    "CREATE TABLE IF NOT EXISTS ps_account (id INTEGER PRIMARY KEY CHECK(id=1), spec TEXT NOT NULL)",
    # One budget for strategies and groups that an operator chose, over their own.
    "CREATE TABLE IF NOT EXISTS ps_pools (id TEXT PRIMARY KEY, spec TEXT NOT NULL)",
    # Several outcomes bought together. WAITING for the price, OPENING until the deadline, OPEN, CLOSING.
    "CREATE TABLE IF NOT EXISTS ps_dutches (id TEXT PRIMARY KEY, stage TEXT NOT NULL, sets INTEGER NOT NULL, deadline INTEGER NOT NULL)",
    # Which notices an operator does not want, and what a strategy was already told it could not do in this position.
    "CREATE TABLE IF NOT EXISTS ps_choice (id INTEGER PRIMARY KEY CHECK(id=1), spec TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS ps_refused (strategy TEXT NOT NULL, reason TEXT NOT NULL, PRIMARY KEY(strategy,reason))",
    # Up to where each client has confirmed the summary of what happened while it was away.
    "CREATE TABLE IF NOT EXISTS ps_digests (client TEXT PRIMARY KEY, seq INTEGER NOT NULL)",
    # Which history the numbers of the events belong to: drawn by chance at the birth of a ledger and at every restore.
    "CREATE TABLE IF NOT EXISTS ps_history (id INTEGER PRIMARY KEY CHECK(id=1), born TEXT NOT NULL)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ps_incident_open ON ps_incidents(token) WHERE closed IS NULL",
)
_NOTES = {"SERVICE_STARTED", "SERVICE_STOPPED", "SERVICE_RESTORED", "FEED_UP", "FEED_DOWN", "FEED_DENIED", "RESULT_UNUSABLE", "CLIENT_REQUEST",
          "SELECTION_REFUSED", "GAME_UNAVAILABLE", "ROOM_LOW", "BACKUP_DONE", "BACKUP_FAILED"}
# SUSPENDED: no new entry and no rule, but stop loss, take profit, trailing stop and hedge keep working.
_STATES = {"start": ({"STOPPED", "SUSPENDED"}, "RUNNING"), "suspend": ({"RUNNING"}, "SUSPENDED"),
           "stop": ({"RUNNING", "SUSPENDED"}, "STOPPED"), "remove": ({"STOPPED"}, "REMOVED")}
_WORKING = "state IN ('RUNNING','SUSPENDED')"
# The protections, in the order in which they are looked at. PARTIAL_PROFIT sells a part, the others everything.
_ORDERED = ("STOP_LOSS", "TRAILING_STOP", "BREAK_EVEN", "TRAILING_PROFIT", "TAKE_PROFIT", "MAX_HOLD", "PARTIAL_PROFIT")
_EXITS = set(_ORDERED)
# What an operator wants to know without asking.
_NOTICES = ("SERVICE_STARTED", "SERVICE_STOPPED", "SERVICE_RECOVERED", "SERVICE_RESTORED", "BACKUP_DONE", "BACKUP_FAILED", "FEED_DENIED", "INCIDENT_OPENED", "INCIDENT_CHANGED", "INCIDENT_CLOSED",
            *_ORDERED, "HEDGE", "HEDGE_CLOSED", "DUTCH", "DUTCH_SOLD", "DUTCH_DECIDED", "DUTCH_COMPLETE", "DUTCH_INCOMPLETE", "DUTCH_CLOSING", "CASHOUT", "RULE", "SETTLED",
            "RESULT_UNUSABLE", "MARKET_SELECTED", "SELECTION_REFUSED", "HALTED", "RELEASED", "EVALUATION_DENIED",
            "NOT_EXECUTED", "ROOM_LOW", "SUMMARY", "RUNNING", "SUSPENDED", "STOPPED", "REMOVED")
# Those that ask for somebody now: they cannot be turned off. Some kinds are critical only with a certain detail.
_CRITICAL = ("BACKUP_FAILED", "DUTCH_INCOMPLETE", "FEED_DENIED", "INCIDENT_OPENED", "INCIDENT_CHANGED", "RESULT_UNUSABLE", "HALTED", "EVALUATION_DENIED", "ROOM_LOW")
_IS_CRITICAL = ("(kind IN (%s) OR kind='SERVICE_STARTED' AND json_extract(detail,'$.after_crash') OR kind='SERVICE_STOPPED' AND json_extract(detail,'$.code')"
                " IS NOT NULL OR kind='NOT_EXECUTED' AND (json_extract(detail,'$.reason')='EXIT_DEPTH_INSUFFICIENT' OR json_extract(detail,'$.hedge')))" % ",".join(f"'{kind}'" for kind in _CRITICAL))
# Told once for each position: a limit that stopped a purchase, or a book too thin to work out the protections.
_TOLD = {"DUTCH_ENTRIES_MINUTE", "BUDGET", "GROUP_BUDGET", "MARKET_BUDGET", "LEAGUE_BUDGET", "LEAGUE_UNKNOWN", "SHARED_BUDGET", "MAX_FEE", "OPPOSITE_HELD", "OPPOSITE_UNKNOWN", "DAILY_TARGET", "DRAWDOWN", "CYCLES", "MIN_STAKE",
         "LOSSES_IN_A_ROW", "WINS_IN_A_ROW", "ACCOUNT_OPEN_COST", "TOTAL_OPEN_COST", "ACCOUNT_MIN_CASH", "ACCOUNT_POSITIONS", "EXIT_DEPTH_INSUFFICIENT",
         *(prefix + name for prefix in ("", "ACCOUNT_") for name in ("DAILY_LOSS", "WEEKLY_LOSS", "MONTHLY_LOSS", "ENTRIES_DAY"))}
# Patience with a ledger another process holds: feeds and protections wait meanwhile, notices are tried again.
_NOTICE_READ_S, _NOTICE_CONFIRM_S = 0.05, 0.5
DENIALS = ("REFUSED", "REVOKED", "PERMANENT")  # only an operator's new start asks the provider again
INCIDENTS = ("TEMPORARY", "RATE_LIMITED", *DENIALS)
_CLEAN = 3  # good books in a row before entries are allowed again after an incident
_PROTECTIONS = ("stop_loss", "take_profit", "trailing_stop", "max_hold_minutes",
                "stop_loss_amount", "take_profit_amount", "break_even_from", "trailing_profit", "partial_exits")
# Optional settings. Exact decimals above zero, with the most each can be; then whole numbers from 1, likewise.
_AMOUNTS = {"stop_loss": 1, "take_profit": None, "trailing_stop": 1, "min_price": 1, "max_price": 1,
            "stake": None, "stake_share": 1, "max_daily_loss": None, "daily_target": None, "max_slippage": None, "max_fee": 1,
            "stop_loss_amount": None, "take_profit_amount": None, "break_even_from": None, "trailing_profit": 1, "trailing_profit_from": None,
            "max_weekly_loss": None, "max_monthly_loss": None, "max_drawdown": None,
            "min_stake": None, "reinvest": 1}
_COUNTS = {"max_cycles": 1000, "max_losses": 1000, "max_wins": 1000, "max_entries_minute": 1000, "max_entries_day": 100000, "max_hold_minutes": 525600, "cooldown_minutes": 525600,
           "delay_ms": 600_000, "attempts": 100, "retry_ms": 600_000}
_FLAGS = ("fill_all", "whole_shares")
_AGAIN = {"BUY_UNFILLED", "SELL_UNFILLED", "SLIPPAGE", "INCOMPLETE"}  # the book, not a limit, kept the order from being carried out
SETTINGS = (*_AMOUNTS, *_COUNTS, *_FLAGS, "entry_hours", "partial_exits", "entry_dates", "phase", "stake_formula", "stake_progression")
_PHASES = ("PRE_MATCH", "LIVE")
# Limits of the account: amounts, then counts.
_ACCOUNT_AMOUNTS = ("max_open_cost", "min_cash", "max_daily_loss", "max_weekly_loss", "max_monthly_loss")
_ACCOUNT_COUNTS = {"max_open_positions": 10000, "max_entries_minute": 1000, "max_entries_day": 100000}
ACCOUNT = (*_ACCOUNT_AMOUNTS, *_ACCOUNT_COUNTS, "refuse_opposite")
_PERIODS = (("max_daily_loss", "DAILY_LOSS"), ("max_weekly_loss", "WEEKLY_LOSS"), ("max_monthly_loss", "MONTHLY_LOSS"))
_CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]|24:00")
_DAY_MS = 86_400_000


class EngineError(ValueError):
    """Fixed diagnostics; never echoes a caller value."""


def _local_timestamp(value):
    value = _ts(value)
    try:
        _EPOCH + timedelta(milliseconds=value)
    except OverflowError:
        raise EngineError("ENGINE_TIMESTAMP_RANGE") from None


def _book_clock(snapshot, now_ms):
    if type(snapshot) is not Snapshot:
        raise EngineError("ENGINE_SNAPSHOT")
    for value in (now_ms, snapshot.event_ms, snapshot.rest_event_ms):
        _local_timestamp(value)


# What a provider tells of the game itself. Older than this, or absent, a rule on it is UNKNOWN and nothing happens.
GAME_MAX_AGE_S = 180
START_MAX_AGE_S = 600  # how long the published start of a game is believed without reading it again
# What a rule can read: name -> (unit, meaning, where it comes from). A new datum is a line here and a source that gives it.
_BOOK, _PRICES, _GAME, _START = "book", "prices seen before", "football game", "published start"
_WINDOWS = {f"{minutes}m": minutes * 60_000 for minutes in range(1, 61)}
DATA = {
    **{f"{side}_micros": ("millionths of a unit", f"best {name} price", _BOOK) for side, name in (("bid", "sale"), ("ask", "purchase"))},
    "spread_micros": ("millionths of a unit", "ask_micros less bid_micros", _BOOK),
    **{f"{side}_probability": ("0-1", f"probability implied by the best {name} price: the price itself, not the estimate of a model", _BOOK)
       for side, name in (("bid", "sale"), ("ask", "purchase"))},
    **{f"{side}_qty": ("shares", f"quantity at the best {name} price", _BOOK) for side, name in (("bid", "sale"), ("ask", "purchase"))},
    **{f"{side}_depth": ("shares", f"quantity at every {name} price received", _BOOK) for side, name in (("bid", "sale"), ("ask", "purchase"))},
    **{f"{side}_change_{window}": ("per cent", f"change of the best {name} price in {window[:-1]} minutes, of what it was then", _PRICES)
       for side, name in (("bid", "sale"), ("ask", "purchase")) for window in _WINDOWS},
    "game_minute": ("minutes", "minute of play, as published", _GAME),
    "goals_home": ("goals", "of the home side", _GAME),
    "goals_away": ("goals", "of the away side", _GAME),
    "goals_total": ("goals", "goals_home plus goals_away", _GAME),
    "goals_difference": ("goals", "goals_home less goals_away", _GAME),
    "minutes_to_start": ("minutes", "whole minutes to the published start, below zero after it", _START),
}
_LIVE_FIELDS = tuple(name for name, (_, _, source) in DATA.items() if source == _GAME)
GAME_FIELDS = {name: Field("decimal", timedelta(seconds=GAME_MAX_AGE_S)) for name, (_, _, source) in DATA.items() if source in (_GAME, _START)}
RULE_FIELDS = GAME_FIELDS | {name: Field("decimal", timedelta(seconds=GAME_MAX_AGE_S if source == _PRICES else 0))
                             for name, (_, _, source) in DATA.items() if name not in GAME_FIELDS}


def fields_known():
    return [{"name": name, "unit": unit, "meaning": meaning, "source": source, "max_age_s": int(RULE_FIELDS[name].max_age.total_seconds())}
            for name, (unit, meaning, source) in DATA.items()]


def uses_game(recipe, fields=GAME_FIELDS, off=()):
    """Whether any condition of a valid recipe reads the game, except in the rules switched off."""
    return any(branch.name not in off and _reads(branch.condition.root, fields=fields) for branch in compile_replay_strategy({"market": "m"} | recipe, RULE_FIELDS)[1])


def _reads(node, ops=None, fields=GAME_FIELDS):
    return not node_fields(node).isdisjoint(fields) and (ops is None or node.op in ops) or any(_reads(child, ops, fields) for child in node.children)


def _minutes(text):
    return int(text[:2]) * 60 + int(text[3:])


def _zone(name):
    """None when this machine does not know the time zone."""
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError):
        return None


def _hours(value):
    """{"from": "18:00", "to": "23:30", "zone": "Europe/Rome", "days": [6, 7]}; the days, 1 Monday to 7, may be left out."""
    if (type(value) is not dict or not {"from", "to", "zone"} <= set(value) <= {"from", "to", "zone", "days"}
            or any(type(value[name]) is not str for name in ("from", "to", "zone"))
            or not all(_CLOCK.fullmatch(value[name]) for name in ("from", "to"))
            or value["from"] in (value["to"], "24:00") or _zone(value["zone"]) is None):
        raise EngineError("ENGINE_HOURS")
    days = value.get("days", [1])
    if type(days) is not list or not days or any(type(day) is not int or not 1 <= day <= 7 for day in days) or len(set(days)) != len(days):
        raise EngineError("ENGINE_HOURS")


def _closed(hours, now_ms):
    """Why no entry is allowed now, or None. A window past midnight belongs to the day it opened."""
    if hours is None:
        return None
    zone = _zone(hours["zone"])
    try:
        local = zone and (_EPOCH + timedelta(milliseconds=now_ms)).astimezone(zone)
    except OverflowError:  # the last hours a date can express
        local = None
    if local is None:
        return "ENTRY_HOURS_UNKNOWN"
    first, last, now, day = _minutes(hours["from"]), _minutes(hours["to"]), local.hour * 60 + local.minute, local.isoweekday()
    if last < first and now < last:
        now, day = now + 1440, (day - 2) % 7 + 1
    inside = first <= now < last + 1440 * (last < first)
    return None if inside and day in hours.get("days", range(1, 8)) else "OUTSIDE_HOURS"


def _instant(value):
    """Milliseconds of a time written with its own offset, such as 2027-01-15T18:00:00+01:00."""
    try:
        if type(value) is not str or len(value) > 32 or "T" not in value:
            raise ValueError
        moment = datetime.fromisoformat(value)
        if moment.utcoffset() is None:
            raise ValueError
        return _ts((moment - _EPOCH) // timedelta(milliseconds=1))
    except (ValueError, OverflowError):
        raise EngineError("ENGINE_DATES") from None


def _dates(value):
    """[{"from": ..., "until": ...}]: up to twenty periods in order; the last one may have no end."""
    if type(value) is not list or not 1 <= len(value) <= 20 or any(
            type(row) is not dict or not {"from"} <= set(row) <= {"from", "until"} for row in value) or any("until" not in row for row in value[:-1]):
        raise EngineError("ENGINE_DATES")
    ends = [_instant(row[name]) for row in value for name in ("from", "until") if name in row]
    # A period can begin the moment the one before ends, but none is empty.
    if any(low > high or low == high and not number % 2 for number, (low, high) in enumerate(zip(ends, ends[1:]))):
        raise EngineError("ENGINE_DATES")


def _outside(dates, now_ms):
    return dates is not None and not any(
        _instant(row["from"]) <= now_ms and ("until" not in row or now_ms < _instant(row["until"])) for row in dates)


def _progression(value, stake):
    """{"after": "LOSS", "factor": "2", "max_steps": 3, "max_stake": "20"}: a stake that grows always has a ceiling."""
    if (type(value) is not dict or not {"after", "factor", "max_steps"} <= set(value) <= {"after", "factor", "max_steps", "max_stake"}
            or value["after"] not in ("LOSS", "WIN") or type(value["max_steps"]) is not int or not 1 <= value["max_steps"] <= 20):
        raise EngineError("ENGINE_PROGRESSION")
    factor = _decimal(value["factor"])
    if stake is None or not 0 < factor <= 10 or factor == 1 or (factor > 1) != ("max_stake" in value) or (
            factor > 1 and _decimal(value["max_stake"]) < _decimal(stake)):
        raise EngineError("ENGINE_PROGRESSION")


def _since(limit, now_ms):
    """Midnight UTC of the day, of the Monday or of the first of the month in which now_ms is."""
    day = now_ms - now_ms % _DAY_MS
    if limit == "max_weekly_loss":
        return day - (day // _DAY_MS + 3) % 7 * _DAY_MS  # the first of January 1970 was a Thursday
    if limit == "max_monthly_loss":
        return day - ((_EPOCH + timedelta(milliseconds=day)).day - 1) * _DAY_MS
    return day


def _parts(value, whole):
    """[{"gain": "0.1", "share": "0.5"}]: up to five, by rising gain, and all below the gain that sells everything."""
    if type(value) is not list or not 1 <= len(value) <= 5 or any(type(part) is not dict or set(part) != {"gain", "share"} for part in value):
        raise EngineError("ENGINE_PARTS")
    gains = [_ZERO, *(_decimal(part["gain"]) for part in value), *([] if whole is None else [_decimal(whole)])]
    if any(low >= high for low, high in zip(gains, gains[1:])) or not all(0 < _decimal(part["share"]) < 1 for part in value):
        raise EngineError("ENGINE_PARTS")


def _specification(recipe, budget, max_quantity, max_positions, **settings):
    market, branches = compile_replay_strategy(recipe, RULE_FIELDS)
    if any(_reads(branch.condition.root, {"CROSS_ABOVE", "CROSS_BELOW"}) for branch in branches):
        raise EngineError("ENGINE_GAME_CROSS")  # several books see the same score: a crossing would be lost
    cash, cap = _decimal(budget), _decimal(max_quantity)
    if cash <= 0 or cap <= 0 or type(max_positions) is not int or not 1 <= max_positions <= 10000:
        raise EngineError("ENGINE_LIMITS")
    if not settings.keys() <= set(SETTINGS):
        raise EngineError("ENGINE_LIMITS")
    settings = {name: settings.get(name) for name in SETTINGS}
    for name, most in _AMOUNTS.items():
        value = settings[name]
        if value is not None and (_decimal(value) <= 0 or most is not None and _decimal(value) > most):
            raise EngineError("ENGINE_LIMITS")
    for name, most in _COUNTS.items():
        if settings[name] is not None and (type(settings[name]) is not int or not 1 <= settings[name] <= most):
            raise EngineError("ENGINE_LIMITS")
    if any(settings[name] not in (None, True) or settings[name] == 1 and settings[name] is not True for name in _FLAGS):
        raise EngineError("ENGINE_LIMITS")
    # An order that is always too late, or a pause between attempts that are not made, would be a mistake nobody sees.
    if (settings["delay_ms"] or 0) >= 1000 * min(action.expires_after_s for branch in branches for action in (branch.then, branch.otherwise) if action):
        raise EngineError("ENGINE_LIMITS")
    if settings["retry_ms"] is not None and (settings["attempts"] or 1) < 2:
        raise EngineError("ENGINE_LIMITS")
    if settings["entry_hours"] is not None:
        _hours(settings["entry_hours"])
    if settings["partial_exits"] is not None:
        _parts(settings["partial_exits"], settings["take_profit"])
    back, gained = settings["trailing_profit"], settings["trailing_profit_from"]
    # Without a first gain it is a trailing stop, and with one too small it would sell at a loss by design.
    if (back is None) != (gained is None) or back is not None and (1 + _decimal(gained)) * (1 - _decimal(back)) < 1:
        raise EngineError("ENGINE_LIMITS")
    if settings["stop_loss_amount"] is not None and _decimal(settings["stop_loss_amount"]) >= cash and settings["reinvest"] is None:
        raise EngineError("ENGINE_LIMITS")  # with this budget a position cannot cost more, so it could not be reached
    if settings["entry_dates"] is not None:
        _dates(settings["entry_dates"])
    if settings["phase"] not in (None, *_PHASES):
        raise EngineError("ENGINE_LIMITS")
    if settings["stake_progression"] is not None:
        _progression(settings["stake_progression"], settings["stake"])
    if settings["stake_formula"] is not None:
        # The stake is its ceiling, and two ways to change it would be too many.
        if settings["stake"] is None or settings["stake_progression"] is not None:
            raise EngineError("ENGINE_FORMULA")
        try:
            compile_term(settings["stake_formula"], RULE_FIELDS)
        except ValueError:
            raise EngineError("ENGINE_FORMULA") from None
    if settings["min_stake"] is not None and any(
            _decimal(settings["min_stake"]) > _decimal(most) for most in (budget, settings["stake"]) if most is not None):
        raise EngineError("ENGINE_LIMITS")
    if settings["min_stake"] is not None and settings["stake_progression"] is not None:
        rule = settings["stake_progression"]
        if _decimal(settings["stake"]) * _decimal(rule["factor"]) ** rule["max_steps"] < _decimal(settings["min_stake"]):
            raise EngineError("ENGINE_LIMITS")  # below the least it would not buy, and only a result can bring the stake back
    low, high = settings["min_price"], settings["max_price"]
    if None not in (low, high) and _decimal(low) > _decimal(high) or None not in (settings["stake"], settings["stake_share"]):
        raise EngineError("ENGINE_LIMITS")
    return market, branches, _json({"recipe": recipe, "budget": budget, "max_quantity": max_quantity, "max_positions": max_positions, **settings})


def _group_specification(recipe, budget, market_budget, max_markets, league_budget=None, **settings):
    """The recipe names no market: each market of the group fills it in."""
    if type(recipe) is not dict or "market" in recipe or type(max_markets) is not int or not 1 <= max_markets <= 100:
        raise EngineError("ENGINE_GROUP")
    if not _decimal(market_budget) <= _decimal(budget if league_budget is None else league_budget) <= _decimal(budget):
        raise EngineError("ENGINE_LIMITS")
    whole = json.loads(_specification(recipe | {"market": "m"}, market_budget, **settings)[2])
    return whole | {"recipe": recipe, "budget": budget, "market_budget": market_budget, "max_markets": max_markets,
                    **({} if league_budget is None else {"league_budget": league_budget})}


class OpenCost:
    """The most that the open positions of several accounts can cost together. One program buys for all of them: it holds it in memory.

    What another process sells is seen at the next book of that account: until then it counts, and nothing too much is bought."""

    def __init__(self, limit):
        self.limit, self.costs = _decimal(limit), {}
        if not self.limit:
            raise EngineError("ENGINE_LIMITS")

    def left(self):
        return max(_ZERO, self.limit - sum(self.costs.values(), _ZERO))


class PaperStrategyEngine:
    """One writer for a dedicated PAPER account; opening it never starts anything."""

    def __init__(self, ledger):
        if type(ledger) is not PaperLedger or ledger._read_only:
            raise EngineError("ENGINE_LEDGER")
        self._ledger = ledger
        # In memory on purpose: after a restart, or a halt from anywhere, an operator
        # must arm it again. Holds the number of halts seen when it was armed.
        self._armed = None
        self._prices = {}  # token -> best prices as they were seen, without a gap; in memory on purpose, like the arming
        self._together = None  # what its account shares with others, given by the program that holds them all
        self._before = {}  # the start of a day, a week or a month: the results realized before it
        with ledger._connect() as con:
            names = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "ps_engine" not in names:
                if "sr_switch" in names or con.execute("SELECT 1 FROM receipts LIMIT 1").fetchone() or (
                        "paper_orders" in names and con.execute("SELECT 1 FROM paper_orders LIMIT 1").fetchone()):
                    raise EngineError("ENGINE_ACCOUNT_IN_USE")
                for statement in _SCHEMA:
                    con.execute(statement)
                con.execute("INSERT INTO ps_engine VALUES (1,?,0,0)", (_VERSION,))
            elif con.execute("SELECT version FROM ps_engine").fetchall() not in ([(n,)] for n in range(1, _VERSION + 1)):
                raise EngineError("ENGINE_VERSION")
            for statement in _ADDED:
                con.execute(statement)
            # An account from before this table: its history is not news.
            con.execute("INSERT OR IGNORE INTO ps_delivered SELECT 1,coalesce(max(seq),0) FROM ps_events")
            con.execute("INSERT OR IGNORE INTO ps_history VALUES (1,lower(hex(randomblob(16))))")
            self._replay(con)
            con.execute("UPDATE ps_engine SET version=? WHERE version<>?", (_VERSION, _VERSION))

    # Operator actions ---------------------------------------------------

    def arm(self):
        with self._ledger._connect() as con:
            self._armed = con.execute("SELECT halts FROM ps_engine").fetchone()[0]

    def disarm(self):
        self._armed = None

    def halt(self, *, now_ms):
        """Persistent kill switch: no evaluation or fill, and nothing left waiting."""
        self._armed = None
        with self._ledger._connect() as con:
            con.execute("UPDATE ps_engine SET halted=1,halts=halts+1")
            con.execute("UPDATE ps_strategies SET pending=NULL")
            con.execute("UPDATE ps_cashouts SET status='CANCELLED' WHERE status='WAITING'")
            dutch.halted(con)
            self._event(con, None, _ts(now_ms), "HALTED")

    def release(self, *, now_ms):
        with self._ledger._connect() as con:
            con.execute("UPDATE ps_engine SET halted=0")
            self._event(con, None, _ts(now_ms), "RELEASED")

    def limit_account(self, *, now_ms, **limits):
        """Replace the limits of the whole account, also while it runs; without any there is none. They sell nothing."""
        if not limits.keys() <= set(ACCOUNT):
            raise EngineError("ENGINE_LIMITS")
        for name, value in limits.items():
            if name == "refuse_opposite":
                if value is not True:
                    raise EngineError("ENGINE_LIMITS")
            elif name in _ACCOUNT_COUNTS:
                if type(value) is not int or not 1 <= value <= _ACCOUNT_COUNTS[name]:
                    raise EngineError("ENGINE_LIMITS")
            elif _decimal(value) <= 0:
                raise EngineError("ENGINE_LIMITS")
        with self._ledger._connect() as con:
            con.execute("INSERT INTO ps_account VALUES (1,?) ON CONFLICT(id) DO UPDATE SET spec=excluded.spec", (_json(limits),))
            self._event(con, None, _ts(now_ms), "ACCOUNT_LIMITS", detail=limits)

    def share_budget(self, pool, *, budget, now_ms, strategies=(), groups=()):
        """One more budget, over their own, for these strategies and groups with their hedges; also while they run. The same name replaces it.

        What they have already lost counts, as in their own budgets, and what those removed meanwhile lost stays in it: only
        unshare_budget forgets it."""
        pool, amount = identifier(pool), _decimal(budget)
        if amount <= 0:
            raise EngineError("ENGINE_LIMITS")
        for names in (strategies, groups):
            if type(names) not in (list, tuple) or any(type(name) is not str for name in names) or len(set(names)) != len(names):
                raise EngineError("ENGINE_POOL")
        if len(strategies) + len(groups) > 100:
            raise EngineError("ENGINE_POOL")
        with self._ledger._connect() as con:
            old = con.execute("SELECT spec FROM ps_pools WHERE id=?", (pool,)).fetchone()
            old = json.loads(old[0]) if old else {"strategies": (), "groups": ()}
            left = ({name for name in old["strategies"] if self._row(con, name)["state"] == "REMOVED"},
                    {name for name in old["groups"] if self._group(con, name)[2] == "REMOVED"})
            strategies, groups = set(strategies) - left[0], set(groups) - left[1]
            if not strategies | groups or len(strategies) + len(groups) + sum(map(len, left)) < 2:
                raise EngineError("ENGINE_POOL")
            for name in strategies:
                row = self._row(con, name)
                spec = json.loads(row["spec"])
                if row["state"] == "REMOVED" or "hedge" in spec or spec.get("group"):
                    raise EngineError("ENGINE_POOL")  # a hedge follows its parent, a market its group
            for name in groups:
                if self._group(con, name)[2] == "REMOVED":
                    raise EngineError("ENGINE_POOL")
            spec = {"budget": budget, "strategies": sorted(strategies | left[0]), "groups": sorted(groups | left[1])}
            con.execute("INSERT INTO ps_pools VALUES (?,?) ON CONFLICT(id) DO UPDATE SET spec=excluded.spec", (pool, _json(spec)))
            self._event(con, None, _ts(now_ms), "BUDGET_SHARED", detail={"pool": pool, **spec})

    def unshare_budget(self, pool, *, now_ms):
        with self._ledger._connect() as con:
            if not con.execute("DELETE FROM ps_pools WHERE id=?", (identifier(pool),)).rowcount:
                raise EngineError("ENGINE_POOL")
            self._event(con, None, _ts(now_ms), "BUDGET_UNSHARED", detail={"pool": pool})

    @staticmethod
    def _pools(con):
        """[(name, specification, its strategies with their hedges, what they cost now, what they realized)]"""
        rows = [(name, json.loads(spec), Fraction(basis), Fraction(realized)) for name, spec, basis, realized in con.execute(
            "SELECT id,spec,basis,realized FROM ps_strategies")]
        answer = []
        for pool, text in con.execute("SELECT id,spec FROM ps_pools ORDER BY id").fetchall():
            spec = json.loads(text)
            mine = [(name, basis, realized) for name, own, basis, realized in rows if own.get("group") in spec["groups"]
                    or not own.get("group") and (own["hedge"]["parent"] if "hedge" in own else name) in spec["strategies"]]
            answer.append((pool, spec, {row[0] for row in mine}, sum((row[1] for row in mine), _ZERO), sum((row[2] for row in mine), _ZERO)))
        return answer

    def _opposite(self, con, row, together=None):
        """Why a rule cannot buy here: another strategy holds the other outcome of this market. A hedge holds it on purpose.

        ``together``: the dutch of this leg, whose others are held on purpose as well."""
        market = "SELECT provider,reference FROM ps_markets WHERE token=?"
        mine = con.execute(market, (row["token"],)).fetchone()
        for token, in con.execute("SELECT DISTINCT token FROM ps_strategies WHERE qty!='0' AND token!=? AND json_extract(spec,'$.hedge') IS NULL"
                                  " AND coalesce(json_extract(spec,'$.group')!=?,1)", (row["token"], together)).fetchall():
            other = con.execute(market, (token,)).fetchone()
            if None in (mine, other):
                return "OPPOSITE_UNKNOWN"
            if mine[0] == other[0] and self._same(json.loads(mine[1])) == self._same(json.loads(other[1])):
                return "OPPOSITE_HELD"
        return None

    @staticmethod
    def _limits(con):
        row = con.execute("SELECT spec FROM ps_account").fetchone()
        return json.loads(row[0]) if row else {}

    def register_market(self, market, *, token, provider, reference, now_ms):
        """Bind a local market name to one provider outcome. A binding never changes."""
        with self._ledger._connect() as con:
            self._bind(con, market, token, provider, reference, now_ms)

    def _bind(self, con, market, token, provider, reference, now_ms):
        market, token = identifier(market), match(_TOKEN, token)
        row = (market, token, identifier(provider), _json(reference))
        old = con.execute("SELECT * FROM ps_markets WHERE market=? OR token=?", (market, token)).fetchall()
        if old == [row]:
            return
        if old:
            raise EngineError("ENGINE_MARKET_BOUND")
        con.execute("INSERT INTO ps_markets VALUES (?,?,?,?)", row)
        self._event(con, None, _ts(now_ms), "MARKET_ADDED", detail={"market": market})

    def markets(self):
        with self._ledger._connect() as con:
            return {token: {"market": market, "provider": provider, "reference": json.loads(reference)}
                    for market, token, provider, reference in con.execute("SELECT * FROM ps_markets")}

    def create(self, strategy, *, token, recipe, budget, max_quantity, max_positions, now_ms, **settings):
        """Register a stopped strategy. Its budget is taken from the account's free cash.

        budget caps the cost still open plus losses (profits raise it only with reinvest), max_quantity the shares held,
        max_positions the entries opened since the strategy was last flat. max_price is the most a share may cost:
        a rule decides on one book and buys on a later one, whose price only this limit and min_price control.
        The other settings are those of SETTINGS; what each does is in docs/Q4_PAPER_ENGINE.md.
        """
        strategy, token = identifier(strategy), match(_TOKEN, token)
        market, _, spec = _specification(recipe, budget, max_quantity, max_positions, **settings)
        with self._ledger._connect() as con:
            self._insert(con, strategy, token, market, spec, now_ms)

    def duplicate(self, strategy, *, source, now_ms, market=None):
        """A new stopped strategy with the settings of another one, on its market or on another registered one.

        Holdings, results, hedge and group are not copied. The budget is taken from the free cash again."""
        strategy = identifier(strategy)
        with self._ledger._connect() as con:
            row = self._row(con, source)
            spec, token = json.loads(row["spec"]), row["token"]
            if "hedge" in spec:
                raise EngineError("ENGINE_HEDGE")
            if spec.get("dutch"):
                raise EngineError("ENGINE_DUTCH")
            spec.pop("group", None)
            if market is not None:
                bound = con.execute("SELECT token FROM ps_markets WHERE market=?", (identifier(market),)).fetchone()
                if bound is None:
                    raise EngineError("ENGINE_MARKET")
                if not self._ruled(market):
                    raise EngineError("ENGINE_MARKET_NAME")
                token = bound[0]
                spec["recipe"]["market"] = market
            self._insert(con, strategy, token, spec["recipe"]["market"], _json(spec), now_ms, {"source": row["id"]})

    def _insert(self, con, strategy, token, market, spec, now_ms, detail=None):
        strategy = identifier(strategy)  # whoever writes it: one that cannot be named again could never be stopped or removed
        bound = con.execute("SELECT token FROM ps_markets WHERE market=?", (market,)).fetchone()
        if token != (bound[0] if bound else market):
            raise EngineError("ENGINE_MARKET")
        if self._ledger._untradeable(con, token):
            raise EngineError("ENGINE_MARKET_SETTLED")
        if con.execute("SELECT 1 FROM ps_strategies WHERE id=?", (strategy,)).fetchone():
            raise EngineError("ENGINE_STRATEGY_EXISTS")
        self._replay(con)
        con.execute("INSERT INTO ps_strategies VALUES (?,?,?,'STOPPED','0','0','0','0',0,NULL,NULL,NULL)",
                    (strategy, token, spec))
        self._funded(con)
        self._event(con, strategy, _ts(now_ms), "CREATED", detail=detail)

    def _funded(self, con):
        # Profits stay reserved too: lost again, they must not eat another strategy's budget.
        # A budget lowered below the cost still open frees nothing for the others.
        promised = sum((max(_ZERO, _decimal(json.loads(spec)["budget"]) + Fraction(realized) - Fraction(basis))
                        for spec, realized, basis in con.execute(
                            "SELECT spec,realized,basis FROM ps_strategies WHERE state!='REMOVED'"
                            " AND json_extract(spec,'$.group') IS NULL")), _ZERO)
        for group, spec in con.execute("SELECT id,spec FROM ps_groups WHERE state!='REMOVED'").fetchall():
            basis, realized, _ = self._group_account(con, group)
            promised += max(_ZERO, _decimal(json.loads(spec)["budget"]) + realized - basis)
        if promised > self._ledger._wallet(con)[0]:
            raise EngineError("ENGINE_BUDGET_UNFUNDED")

    def edit(self, strategy, *, recipe, budget, max_quantity, max_positions, now_ms, **settings):
        """Replace every setting of a stopped strategy. Its outcome, holdings and accounts do not change."""
        market, _, spec = _specification(recipe, budget, max_quantity, max_positions, **settings)
        with self._ledger._connect() as con:
            row = self._row(con, strategy)
            old = json.loads(row["spec"])
            if row["state"] != "STOPPED" or "hedge" in old:
                raise EngineError("ENGINE_TRANSITION")
            if "group" in old:
                raise EngineError("ENGINE_GROUP")  # its settings are those of the group
            if market != old["recipe"]["market"]:
                raise EngineError("ENGINE_MARKET")
            self._replay(con)
            # Rules start again from nothing; the time already seen stays, so no book is used twice.
            con.execute("UPDATE ps_strategies SET spec=?,rules=NULL,pending=NULL WHERE id=?", (spec, row["id"]))
            self._funded(con)
            self._event(con, row["id"], _ts(now_ms), "EDITED", detail={"before": old, "after": json.loads(spec)})

    def switch_rule(self, strategy, *, rule, on, now_ms):
        """Switch one rule off or on again, also while running. The others keep their order, their memory and their decisions."""
        with self._ledger._connect() as con:
            row = self._row(con, strategy)
            spec = json.loads(row["spec"])
            if "hedge" in spec:
                raise EngineError("ENGINE_HEDGE")
            if "group" in spec:
                raise EngineError("ENGINE_GROUP")  # its settings are those of the group
            if row["state"] == "REMOVED":
                raise EngineError("ENGINE_TRANSITION")
            self._switch(con, [row], spec, rule, on)
            self._event(con, row["id"], _ts(now_ms), "RULE_ON" if on else "RULE_OFF", detail={"rule": rule})

    def switch_group_rule(self, group, *, rule, on, now_ms):
        """The same for every market of a group, and for those added later."""
        with self._ledger._connect() as con:
            group, spec, state = self._ruled_group(con, group)
            if state == "REMOVED":
                raise EngineError("ENGINE_TRANSITION")
            off = self._switch(con, [row for row in self._members(con, group) if row["state"] != "REMOVED"
                                     and "hedge" not in json.loads(row["spec"])], spec, rule, on)
            con.execute("UPDATE ps_groups SET spec=? WHERE id=?", (_json(spec | {"off": off}), group))
            self._event(con, None, _ts(now_ms), "GROUP_RULE_ON" if on else "GROUP_RULE_OFF", detail={"group": group, "rule": rule})

    @staticmethod
    def _switch(con, rows, spec, rule, on):
        if type(on) is not bool or rule not in [branch["id"] for branch in spec["recipe"]["branches"]]:
            raise EngineError("ENGINE_RULE")
        off = sorted({*spec.get("off", ()), rule} - ({rule} if on else set()))
        for row in rows:
            # What this rule had decided is withdrawn with it. A decision from before version 5 does not say whose it is.
            pending = json.loads(row["pending"] or "null")
            stays = pending and (on or pending.get("rule", rule) != rule)
            con.execute("UPDATE ps_strategies SET spec=?,pending=? WHERE id=?",
                        (_json(json.loads(row["spec"]) | {"off": off}), row["pending"] if stays else None, row["id"]))
        return off

    def order_rules(self, strategy, *, rules, now_ms):
        """Give the rules another order, also while running: the first one that can act wins. Each keeps its memory,
        and what was already decided stays decided."""
        with self._ledger._connect() as con:
            row = self._row(con, strategy)
            spec = json.loads(row["spec"])
            if "hedge" in spec:
                raise EngineError("ENGINE_HEDGE")
            if "group" in spec:
                raise EngineError("ENGINE_GROUP")  # its settings are those of the group
            if row["state"] == "REMOVED":
                raise EngineError("ENGINE_TRANSITION")
            before, _ = self._order(con, [row], spec, rules)
            self._event(con, row["id"], _ts(now_ms), "RULES_ORDERED", detail={"before": before, "after": rules})

    def order_group_rules(self, group, *, rules, now_ms):
        """The same for every market of a group, and for those added later."""
        with self._ledger._connect() as con:
            group, spec, state = self._ruled_group(con, group)
            if state == "REMOVED":
                raise EngineError("ENGINE_TRANSITION")
            before, recipe = self._order(con, [row for row in self._members(con, group) if row["state"] != "REMOVED"
                                               and "hedge" not in json.loads(row["spec"])], spec, rules)
            con.execute("UPDATE ps_groups SET spec=? WHERE id=?", (_json(spec | {"recipe": recipe}), group))
            self._event(con, None, _ts(now_ms), "GROUP_RULES_ORDERED", detail={"group": group, "before": before, "after": rules})

    @staticmethod
    def _order(con, rows, spec, rules):
        """(the order before, the recipe after)"""
        before = [branch["id"] for branch in spec["recipe"]["branches"]]
        if type(rules) is not list or any(type(rule) is not str for rule in rules) or sorted(rules) != sorted(before):
            raise EngineError("ENGINE_RULE")
        places = [before.index(rule) for rule in rules]

        def moved(values):
            return [values[place] for place in places]
        for row in rows:
            own = json.loads(row["spec"])
            own["recipe"]["branches"] = moved(own["recipe"]["branches"])
            con.execute("UPDATE ps_strategies SET spec=?,rules=? WHERE id=?", (
                _json(own), row["rules"] and _json(moved(json.loads(row["rules"]))), row["id"]))
        return before, spec["recipe"] | {"branches": moved(spec["recipe"]["branches"])}

    # Groups: one configuration, several markets, one budget ---------------

    def create_group(self, group, *, recipe, budget, market_budget, max_markets, now_ms, **settings):
        """Register a stopped group without markets. `budget` caps cost still open plus losses of all its markets
        together, `market_budget` those of one, `league_budget` those of one competition; the other limits apply to each market."""
        group = identifier(group)
        spec = _group_specification(recipe, budget, market_budget, max_markets, **settings)
        with self._ledger._connect() as con:
            self._insert_group(con, group, spec, now_ms)

    def duplicate_group(self, group, *, source, now_ms, selection=None):
        """A new stopped group with the settings of another one. Its markets and their search are not copied.

        `selection`: the filters of the new group, which searches only once an operator starts it.
        The answer is the settings copied: the source is the group of that name in this account, whatever another one has."""
        group = identifier(group)
        with self._ledger._connect() as con:
            name, spec, state = self._ruled_group(con, source)
            if selection is not None and state == "REMOVED":
                raise EngineError("ENGINE_TRANSITION")
            self._insert_group(con, group, spec, now_ms, {"source": name})
            if selection is not None:
                con.execute("INSERT INTO ps_selections VALUES (?,?)", (group, _json(selection)))
                self._event(con, None, _ts(now_ms), "SELECTION_CHANGED", detail={"group": group, "selection": selection})
        return spec if selection is not None else None

    def _insert_group(self, con, group, spec, now_ms, detail=None):
        group = identifier(group)
        if con.execute("SELECT 1 FROM ps_groups WHERE id=?", (group,)).fetchone():
            raise EngineError("ENGINE_GROUP_EXISTS")
        self._replay(con)
        con.execute("INSERT INTO ps_groups VALUES (?,?,'STOPPED')", (group, _json(spec)))
        self._funded(con)
        self._event(con, None, _ts(now_ms), "GROUP_CREATED", detail={"group": group, **(detail or {})})

    def edit_group(self, group, *, recipe, budget, market_budget, max_markets, now_ms, **settings):
        """Replace the settings of a stopped group and of all its markets; holdings and accounts do not change."""
        spec = _group_specification(recipe, budget, market_budget, max_markets, **settings)
        with self._ledger._connect() as con:
            group, before, state = self._ruled_group(con, group)
            rows = [row for row in self._members(con, group) if row["state"] != "REMOVED"]
            if state != "STOPPED" or any(row["state"] != "STOPPED" for row in rows):
                raise EngineError("ENGINE_TRANSITION")
            self._replay(con)
            con.execute("UPDATE ps_groups SET spec=? WHERE id=?", (_json(spec), group))
            for row in rows:
                old = json.loads(row["spec"])
                if "hedge" not in old:
                    con.execute("UPDATE ps_strategies SET spec=?,rules=NULL,pending=NULL WHERE id=?",
                                (self._member(group, spec, old["recipe"]["market"])[1], row["id"]))
            if self._trading(con, group) > max_markets:
                raise EngineError("ENGINE_GROUP_FULL")
            self._funded(con)
            self._event(con, None, _ts(now_ms), "GROUP_EDITED", detail={"group": group, "before": before, "after": spec})

    def add_group_market(self, group, *, market, now_ms):
        """Give the group one more registered market. It is stopped until an explicit start."""
        with self._ledger._connect() as con:
            self._ruled_group(con, group)
            return self._add_market(con, group, market, now_ms)

    def _add_market(self, con, group, market, now_ms):
        group, spec, state = self._group(con, group)
        if state == "REMOVED":
            raise EngineError("ENGINE_TRANSITION")
        bound = con.execute("SELECT token FROM ps_markets WHERE market=?", (identifier(market),)).fetchone()
        if bound is None:
            raise EngineError("ENGINE_MARKET")
        if not self._ruled(market):
            raise EngineError("ENGINE_MARKET_NAME")
        strategy, member = self._member(group, spec, market)
        self._insert(con, strategy, bound[0], market, member, now_ms)
        if self._trading(con, group) > spec["max_markets"]:
            raise EngineError("ENGINE_GROUP_FULL")
        return strategy

    def select_markets(self, group, *, selection, now_ms):
        """Filters for the markets a running group adds by itself; None ends the search. Those already added stay."""
        with self._ledger._connect() as con:
            group, _, state = self._ruled_group(con, group)
            if state == "REMOVED":
                raise EngineError("ENGINE_TRANSITION")
            con.execute("DELETE FROM ps_selections WHERE id=?", (group,))
            if selection is not None:
                con.execute("INSERT INTO ps_selections VALUES (?,?)", (group, _json(selection)))
            self._event(con, None, _ts(now_ms), "SELECTION_CHANGED", detail={"group": group, "selection": selection})

    def selections(self):
        """{group: (filters, whether to search now)}. Now: a running group with a free place, and nothing halted."""
        with self._ledger._connect() as con:
            free = con.execute("SELECT halted FROM ps_engine").fetchone() == (0,)
            return {group: (json.loads(spec), free and state == "RUNNING"
                            and self._trading(con, group) < self._group(con, group)[1]["max_markets"])
                    for group, spec, state in con.execute(
                        "SELECT s.id,s.spec,g.state FROM ps_selections s JOIN ps_groups g ON g.id=s.id").fetchall()}

    @staticmethod
    def _same(reference):
        """The same Polymarket condition is one market, whichever protocol publishes it."""
        return _json({name: value for name, value in reference.items() if name != "protocol_version"})

    def add_selected(self, group, selection, found, *, provider, now_ms):
        """(added, counts of those left out) of `found`, [(token, reference, start, competitions)], all in one transaction.

        None if meanwhile the filters changed, the group stopped or everything was halted: nothing is added.
        A market the group ever had, on either outcome, is not added again, also when an operator removed it.
        One that cannot be added is left out and counted: an error here means that the ledger is not sound.
        """
        added, left = [], Counter()
        with self._ledger._connect() as con:
            group, spec, state = self._ruled_group(con, group)
            now = con.execute("SELECT spec FROM ps_selections WHERE id=?", (group,)).fetchone()
            if (state != "RUNNING" or now != (_json(selection),)
                    or con.execute("SELECT halted FROM ps_engine").fetchone() != (0,)):
                return None
            had = {(name, self._same(json.loads(reference))) for name, reference in con.execute(
                "SELECT m.provider,m.reference FROM ps_markets m JOIN ps_strategies s ON s.token=m.token"
                " WHERE json_extract(s.spec,'$.group')=?", (group,))}
            places = spec["max_markets"] - self._trading(con, group)
            for token, reference, start, leagues in found:
                key = provider, _json(reference)
                row = con.execute("SELECT market,provider,reference FROM ps_markets WHERE token=?", (token,)).fetchone()
                market = row[0] if row else "auto-" + _digest(["ps-selected-v1", provider, token])[:40]
                strategy, member = self._member(group, spec, market)
                why = ("STARTED" if start <= now_ms else "ALREADY_HAD" if (provider, self._same(reference)) in had
                       else "TOKEN_UNSUPPORTED" if not _TOKEN.fullmatch(token)
                       else "FINISHED" if self._ledger._untradeable(con, token)
                       else "MARKET_BOUND" if row and row[1:] != key
                       else "NAME_UNSUPPORTED" if not self._ruled(market)
                       else "NAME_TAKEN" if con.execute("SELECT 1 FROM ps_strategies WHERE id=?", (strategy,)).fetchone()
                       or row is None and con.execute("SELECT 1 FROM ps_markets WHERE market=?", (market,)).fetchone()
                       else "NO_PLACE" if len(added) >= places else None)
                if why:
                    left[why] += 1
                    continue
                if row is None:
                    con.execute("INSERT INTO ps_markets VALUES (?,?,?,?)", (market, token, identifier(provider), key[1]))
                    self._event(con, None, _ts(now_ms), "MARKET_ADDED", detail={"market": market})
                con.executemany("INSERT OR IGNORE INTO ps_leagues VALUES (?,?)", [(market, league) for league in leagues])
                self._insert(con, strategy, token, market, member, now_ms)
                if selection["start"]:
                    self._change(con, self._row(con, strategy), "start", now_ms)
                self._event(con, strategy, _ts(now_ms), "MARKET_SELECTED", detail={
                    "group": group, "reference": reference, "leagues": sorted(leagues), "started": selection["start"]})
                had.add((provider, self._same(reference)))
                added.append(strategy)
        return added, left

    def change_group(self, group, verb, *, now_ms):
        """start, suspend, stop or remove a group with all its markets, or none. Nothing here sells.

        Suspending leaves the hedges at work, and does not wake up what was stopped alone: the
        answer names the markets that hold shares without their protections."""
        if verb not in _STATES:
            raise EngineError("ENGINE_TRANSITION")
        allowed, target = _STATES[verb]
        with self._ledger._connect() as con:
            group, spec, state = self._group(con, group)
            # Its markets can be started, suspended or stopped one by one: the group brings them together again.
            if state == "REMOVED" or verb == "remove" and state != "STOPPED" or verb == "suspend" and state == "STOPPED":
                raise EngineError("ENGINE_TRANSITION")
            rows = [row for row in self._members(con, group) if row["state"] != "REMOVED"]
            for row in sorted(rows, key=lambda row: "hedge" not in json.loads(row["spec"])):  # a hedge is removed first
                if verb == "start" and self._ledger._untradeable(con, row["token"]):
                    continue  # finished: the others can still start
                if verb == "suspend" and "hedge" in json.loads(row["spec"]):
                    continue  # it protects its parent: a suspended one would not buy
                if row["state"] in allowed:
                    self._change(con, row, verb, now_ms)
                elif verb == "remove":
                    raise EngineError("ENGINE_TRANSITION")
            if verb == "start" and "dutch" in spec:
                dutch.started(self, con, group)
            con.execute("UPDATE ps_groups SET state=? WHERE id=?", (target, group))
            if verb == "remove":
                con.execute("DELETE FROM ps_selections WHERE id=?", (group,))
            self._event(con, None, _ts(now_ms), "GROUP_" + target, detail={"group": group})
            return {"unprotected": self._unprotected(con, group)}

    def _unprotected(self, con, group):
        """With shares, and stopped or with a hedge that is not running: what should protect them does not work."""
        idle = self._idle_hedges(con)
        return [row["id"] for row in self._members(con, group)
                if Fraction(row["qty"]) and (row["state"] == "STOPPED" or row["id"] in idle)]

    @staticmethod
    def _ruled(market):
        """Whether the rules accept this name of a market: with another one they would never decide."""
        try:
            return bool(ident(market))
        except TapeError:
            return False

    @staticmethod
    def _member(group, spec, market):
        """(name, settings) of the strategy of one market. The name depends only on the two: never two of them."""
        settings = {name: value for name, value in spec.items() if name not in ("recipe", "budget", "market_budget", "league_budget", "max_markets", "dutch")}
        name = f"{group}.{market}"
        return (name if len(name) <= 64 and "." not in group else "g-" + _digest(["ps-group-v1", group, market])[:40]), _json(
            settings | {"recipe": spec["recipe"] | {"market": market}, "budget": spec["market_budget"], "group": group, **({"dutch": True} if "dutch" in spec else {})})

    @staticmethod
    def _group(con, group):
        found = con.execute("SELECT id,spec,state FROM ps_groups WHERE id=?", (identifier(group),)).fetchone()
        if found is None:
            raise EngineError("ENGINE_GROUP_UNKNOWN")
        return found[0], json.loads(found[1]), found[2]

    def _ruled_group(self, con, group):
        """A group with rules: a dutch has none, and its markets are fixed."""
        found = self._group(con, group)
        if "dutch" in found[1]:
            raise EngineError("ENGINE_DUTCH")
        return found

    def _members(self, con, group):
        """Every strategy of the group, hedges and removed ones too: what they lost stays lost."""
        return [self._row(con, name) for name, in con.execute(
            "SELECT id FROM ps_strategies WHERE json_extract(spec,'$.group')=? ORDER BY id", (group,)).fetchall()]

    def _group_account(self, con, group):
        """(basis, realized, fees) of all its strategies together."""
        rows = con.execute("SELECT basis,realized,fees FROM ps_strategies WHERE json_extract(spec,'$.group')=?", (group,)).fetchall()
        return [sum((Fraction(value) for value in column), _ZERO) for column in zip(*rows)] or [_ZERO] * 3

    def _market_accounts(self, con, group):
        """{market of the provider: [basis, realized, strategies]}. Both outcomes and the hedge are the same market."""
        accounts = {}
        for name, basis, realized, *market in con.execute(
                "SELECT s.id,s.basis,s.realized,m.provider,m.reference FROM ps_strategies s JOIN ps_markets m ON m.token=s.token"
                " WHERE json_extract(s.spec,'$.group')=? ORDER BY s.id", (group,)):
            account = accounts.setdefault(tuple(market), [_ZERO, _ZERO, []])
            account[0], account[1] = account[0] + Fraction(basis), account[1] + Fraction(realized)
            account[2].append(name)
        return accounts

    def _leagues(self, con):
        """{market of the provider: its competitions}, those with none left out. Both outcomes are the same market."""
        found = {}
        for provider, reference, league in con.execute("SELECT m.provider,m.reference,l.league FROM ps_leagues l JOIN ps_markets m ON m.market=l.market"):
            found.setdefault((provider, self._same(json.loads(reference))), set()).add(league)
        return found

    def _league_accounts(self, con, group):
        """{competition: [basis, realized]}. A market of two competitions counts in both; one of none is under None."""
        leagues, accounts = self._leagues(con), {}
        for (provider, reference), (basis, realized, names) in self._market_accounts(con, group).items():
            for league in leagues.get((provider, self._same(json.loads(reference))), (None,)):
                account = accounts.setdefault(league, [_ZERO, _ZERO, []])
                account[0], account[1] = account[0] + basis, account[1] + realized
                account[2].extend(names)
        return accounts

    def _trading(self, con, group):
        """Markets that count against max_markets: not removed, not finished; a hedge is not another market."""
        return sum(row["state"] != "REMOVED" and "hedge" not in json.loads(row["spec"])
                   and not self._ledger._untradeable(con, row["token"]) for row in self._members(con, group))

    @staticmethod
    def _open_cost(con):
        return sum((Fraction(basis) for basis, in con.execute("SELECT basis FROM ps_strategies")), _ZERO)

    def share(self, together):
        """Count this account in, before any of them buys."""
        with self._ledger._connect() as con:
            together.costs[self._ledger.account] = self._open_cost(con)
        self._together = together

    def _over_budget(self, con, strategy, spec):
        """After a purchase, inside its savepoint: its own budget, those it shares, the capital of the account."""
        row = self._row(con, strategy)
        if Fraction(row["basis"]) > self._allowance(spec, row["realized"]):
            return "BUDGET"
        if "group" in spec:
            basis, realized, _ = self._group_account(con, spec["group"])
            shared = self._group(con, spec["group"])[1]
            if basis > self._allowance(shared, realized):
                return "GROUP_BUDGET"
            basis, realized = next(row[:2] for row in self._market_accounts(con, spec["group"]).values() if strategy in row[2])
            if basis > self._allowance(shared | {"budget": shared["market_budget"]}, realized):
                return "MARKET_BUDGET"
            if "league_budget" in shared:
                for league, (basis, realized, names) in self._league_accounts(con, spec["group"]).items():
                    if strategy not in names:
                        continue
                    if league is not None and basis > self._allowance(shared | {"budget": shared["league_budget"]}, realized):
                        return "LEAGUE_BUDGET"
                    if league is None and "hedge" not in spec:  # a hedge only covers what is held already
                        return "LEAGUE_UNKNOWN"
        for _, shared, names, basis, realized in self._pools(con):
            if strategy in names and basis > self._allowance(shared, realized):
                return "SHARED_BUDGET"
        limits, spent = self._limits(con), self._open_cost(con)
        most = limits.get("max_open_cost")
        if most and spent > _decimal(most):
            return "ACCOUNT_OPEN_COST"
        if self._together and spent + sum((cost for account, cost in self._together.costs.items() if account != self._ledger.account), _ZERO) > self._together.limit:
            return "TOTAL_OPEN_COST"
        if limits.get("min_cash") and self._ledger._wallet(con)[0] < _decimal(limits["min_cash"]):
            return "ACCOUNT_MIN_CASH"
        return None

    def create_dutch(self, group, *, now_ms, **terms):
        """A stopped group that buys, once, the given shares of several outcomes together: see strategy_paper_dutch.

        Returns the strategy of each market."""
        with self._ledger._connect() as con:
            return dutch.create(self, con, identifier(group), terms, _ts(now_ms))

    def rebalance_dutch(self, group, *, shares, max_total, now_ms):
        with self._ledger._connect() as con:
            dutch.rebalance(self, con, group, shares, max_total, _ts(now_ms))

    def close_dutch(self, group, *, now_ms):
        with self._ledger._connect() as con:
            return dutch.close(self, con, group, _ts(now_ms))

    def scenarios(self, *, strategy=None, group=None):
        with self._ledger._connect() as con:
            self._replay(con)
            return dutch.scenarios(self, con, strategy, group)

    def create_hedge(self, strategy, *, parent, token, ratio, budget, now_ms, loss=None, gain=None, max_price=None):
        """A stopped strategy that buys the opposite outcome when its parent has lost `loss`, or has gained `gain`.

        It has its own budget and accounts. It aims at `ratio` times the parent's shares,
        and sells everything when the parent is flat. The hedge of a market of a group spends the budgets of the group and of that
        market too, and takes no setting from the group.
        With max_price a dearer hedge is not bought: the parent then stays uncovered.
        """
        with self._ledger._connect() as con:
            self._insert_hedge(con, strategy, parent, token, loss, ratio, budget, max_price, now_ms, gain)

    def _insert_hedge(self, con, strategy, parent, token, loss, ratio, budget, max_price, now_ms, gain=None):
        strategy, token = identifier(strategy), match(_TOKEN, token)
        if ((loss is None) == (gain is None) or loss is not None and not 0 < _decimal(loss) <= 1 or gain is not None and _decimal(gain) <= 0 or not 0 < _decimal(ratio) <= 1 or _decimal(budget) <= 0
                or max_price is not None and not 0 < _decimal(max_price) <= 1):
            raise EngineError("ENGINE_LIMITS")
        owner = self._row(con, parent)
        if owner["state"] == "REMOVED" or {"hedge", "dutch"} & json.loads(owner["spec"]).keys():
            raise EngineError("ENGINE_HEDGE")
        bound = {name: row for name, *row in con.execute(
            "SELECT token,market,provider,reference FROM ps_markets WHERE token IN (?,?)", (token, owner["token"]))}
        # Same provider market, other outcome: the only two outcomes a source accepts.
        if token == owner["token"] or len(bound) != 2 or bound[token][1:] != bound[owner["token"]][1:]:
            raise EngineError("ENGINE_HEDGE")
        if con.execute("SELECT 1 FROM ps_hedges WHERE parent=?", (owner["id"],)).fetchone():
            raise EngineError("ENGINE_HEDGE")
        market, group = bound[token][0], json.loads(owner["spec"]).get("group")
        self._insert(con, strategy, token, market, _json({
            "recipe": {"market": market}, "budget": budget, "stop_loss": None, "take_profit": None,
            "trailing_stop": None, "max_price": max_price, "hedge": {"parent": owner["id"], "loss": loss, "ratio": ratio, **({"gain": gain} if gain else {})},
            **({"group": group} if group else {})}), now_ms)
        con.execute("INSERT INTO ps_hedges VALUES (?,?,?,?,0,0)", (strategy, owner["id"], loss or "0", ratio))

    # Settings in a file ---------------------------------------------------

    def export_settings(self, *, provider, now_ms, strategies=None, groups=None):
        """The settings of these strategies and groups, or of all not removed, with their hedges: see strategy_paper_transfer."""
        with self._ledger._connect() as con:
            return transfer.write(self, con, provider, strategies, groups, _ts(now_ms))

    def import_settings(self, document, *, provider, now_ms, check, names=None, markets=None, only_check=False, check_selection=None):
        """Create what such a file describes, everything stopped, or nothing at all."""
        if type(only_check) is not bool:
            raise EngineError("ENGINE_TRANSFER")
        plan = transfer.read(document, provider, names, markets, check, check_selection)
        with self._ledger._connect() as con:
            con.execute("SAVEPOINT ps_import")
            answer = transfer.create(self, con, plan, provider, _ts(now_ms))
            if only_check or not answer["imported"]:
                con.execute("ROLLBACK TO ps_import")
            con.execute("RELEASE ps_import")
        return answer | ({"imported": False, "could_be": answer["imported"]} if only_check else {})

    def settings_history(self, *, strategy=None, group=None, limit=100):
        """The settings now and every change made to them, the last first. Those of before can be given to edit again.

        The rules that were off are told apart: edit does not take them, and turns every rule on."""
        if (strategy is None) == (group is None) or type(limit) is not int or not 1 <= limit <= 100:
            raise EngineError("ENGINE_PAGE")
        with self._ledger._connect() as con:
            if group is None:
                name, spec = (row := self._row(con, strategy))["id"], json.loads(row["spec"])
                where, kinds = "strategy=?", ("CREATED", "EDITED", "RULE_ON", "RULE_OFF", "RULES_ORDERED")
            else:
                name, spec, _ = self._group(con, group)
                where = "strategy IS NULL AND json_extract(detail,'$.group')=?"
                kinds = ("GROUP_CREATED", "GROUP_EDITED", "GROUP_RULE_ON", "GROUP_RULE_OFF", "GROUP_RULES_ORDERED", "SELECTION_CHANGED")
            rows = con.execute(f"SELECT seq,stamp,kind,detail FROM ps_events WHERE {where} AND kind IN (SELECT value FROM json_each(?))"
                               " ORDER BY seq DESC LIMIT ?", (name, _json(kinds), limit)).fetchall()
            changes = [{"seq": seq, "at_ms": stamp, "kind": kind, **json.loads(detail)} for seq, stamp, kind, detail in rows]
            for change in changes:
                if type(change.get("before")) is dict:
                    change["rules_off_before"] = change["before"].pop("off", [])
            return {"settings": spec, "changes": changes}

    def change(self, strategy, verb, *, now_ms):
        """start, suspend, stop or remove. Nothing here sells; a strategy with holdings cannot be removed."""
        if verb not in _STATES:
            raise EngineError("ENGINE_TRANSITION")
        with self._ledger._connect() as con:
            row = self._row(con, strategy)
            if verb == "remove" and json.loads(row["spec"]).get("dutch"):
                raise EngineError("ENGINE_DUTCH")  # without one leg the others would be something else: remove the group
            self._change(con, row, verb, now_ms)

    def _change(self, con, row, verb, now_ms):
        allowed, target = _STATES[verb]
        if row["state"] not in allowed or verb == "remove" and Fraction(row["qty"]):
            raise EngineError("ENGINE_TRANSITION")
        if verb == "start" and self._ledger._untradeable(con, row["token"]):
            raise EngineError("ENGINE_MARKET_SETTLED")
        if verb == "remove":
            if con.execute("SELECT 1 FROM ps_hedges h JOIN ps_strategies s ON s.id=h.strategy WHERE h.parent=?",
                           (row["id"],)).fetchone():
                raise EngineError("ENGINE_HEDGE")  # remove its hedge first
            con.execute("DELETE FROM ps_hedges WHERE strategy=?", (row["id"],))
        con.execute("UPDATE ps_strategies SET state=?,pending=NULL WHERE id=?", (target, row["id"]))
        if verb == "start":
            con.execute("DELETE FROM ps_refused WHERE strategy=?", (row["id"],))
        self._event(con, row["id"], _ts(now_ms), target)

    def cashout(self, strategy, *, quantity, snapshot, now_ms, request):
        """Explicit partial or total simulated exit, only from this strategy's own quantity."""
        now_ms, request, quantity = _ts(now_ms), identifier(request), _decimal(quantity)
        with self._ledger._connect() as con:
            row = self._row(con, strategy)
            key = _digest(["ps-cashout-v1", row["id"], request])
            # The first answer is final: a repeated request never sells twice.
            old = con.execute("SELECT intent,payload FROM receipts WHERE request_key=?", (key,)).fetchone()
            if old:
                if old[0] != self._intent(row["token"], "SELL", quantity):
                    raise EngineError("ENGINE_REQUEST_REUSED")
                return json.loads(old[1])
            if con.execute("SELECT halted FROM ps_engine").fetchone() != (0,):
                raise EngineError("ENGINE_HALTED")
            if not 0 < quantity <= Fraction(row["qty"]):
                raise EngineError("ENGINE_QUANTITY")
            if dutch.busy(self, con, row):
                raise EngineError("ENGINE_DUTCH")
            self._replay(con)
            self._book(snapshot, row["token"], now_ms)
            return self._fill(con, row, "SELL", quantity, snapshot, now_ms, key, "CASHOUT")

    def ask_cashout(self, strategy, *, request, now_ms, expires_after_s, quantity=None):
        """Queue an exit for the next qualified book; without a quantity, everything held then."""
        now_ms, request = _ts(now_ms), identifier(request)
        if quantity is not None and _decimal(quantity) <= 0 or type(expires_after_s) is not int or not 1 <= expires_after_s <= 86400:
            raise EngineError("ENGINE_LIMITS")
        with self._ledger._connect() as con:
            row = self._row(con, strategy)
            old = con.execute("SELECT strategy,quantity,status FROM ps_cashouts WHERE request=?", (request,)).fetchone()
            if old:
                if old[:2] != (row["id"], quantity):
                    raise EngineError("ENGINE_REQUEST_REUSED")
                return old[2]
            if con.execute("SELECT halted FROM ps_engine").fetchone() != (0,):
                raise EngineError("ENGINE_HALTED")
            if not Fraction(row["qty"]) or quantity is not None and _decimal(quantity) > Fraction(row["qty"]):
                raise EngineError("ENGINE_QUANTITY")
            if dutch.busy(self, con, row):
                raise EngineError("ENGINE_DUTCH")
            con.execute("INSERT INTO ps_cashouts VALUES (?,?,?,?,?,'WAITING')",
                        (request, row["id"], row["token"], quantity, now_ms + expires_after_s * 1000))
            self._event(con, row["id"], now_ms, "CASHOUT_ASKED", detail={"request": request})
            return "WAITING"

    def serve_cashouts(self, snapshot, *, now_ms):
        """Fill queued exits on this book, each at most once.

        A partial sale is final. With no bid at all the request waits until it expires.
        """
        now_ms, served = _ts(now_ms), []
        with self._ledger._connect() as con:
            if not self._ready(con):
                return served
            # Refuse local ledger modifications if individual receipt-derived
            # balances are inconsistent, including when aggregate sums agree.
            self._replay(con)
            try:
                _local_timestamp(now_ms)
            except EngineError:
                return served
            for request, strategy, quantity, expires in con.execute(
                    "SELECT request,strategy,quantity,expires FROM ps_cashouts WHERE token=? AND status='WAITING'"
                    " ORDER BY rowid", (snapshot.token,)).fetchall():
                row = self._row(con, strategy)
                held = Fraction(row["qty"])
                if now_ms >= expires:
                    status = "EXPIRED"
                elif not held:
                    status = "NOTHING_TO_SELL"
                else:
                    wanted = held if quantity is None else min(held, _decimal(quantity))
                    con.execute("SAVEPOINT ps_asked")
                    try:
                        # Only this branch depends on the book; expiry uses the valid clock.
                        _book_clock(snapshot, now_ms)
                        status = self._fill(con, row, "SELL", wanted, snapshot, now_ms,
                                            _digest(["ps-asked-cashout-v1", request]), "CASHOUT")["status"]
                    except ValueError:
                        con.execute("ROLLBACK TO ps_asked")
                        break  # this book is not usable: wait for another one
                    else:
                        if status == "UNFILLED":
                            con.execute("ROLLBACK TO ps_asked")
                            continue
                    finally:
                        con.execute("RELEASE ps_asked")
                con.execute("UPDATE ps_cashouts SET status=? WHERE request=?", (status, request))
                served.append((request, status))
            self._reconcile(con)
        return served

    def settle(self, token, *, outcome, evidence_id, now_ms, payout=None):
        """Close a finished market for every strategy, from an explicit provider result.

        Allowed while halted: it is accounting, not trading. Its strategies stop.
        """
        token, evidence_id, now_ms = match(_TOKEN, token), match(KEY, evidence_id), _ts(now_ms)
        if outcome not in ("RESOLVED", "VOID") or (outcome == "VOID") != (payout is None):
            raise EngineError("ENGINE_RESULT")
        ratio = _decimal(payout) if payout is not None else None
        if ratio is not None and ratio > 1:
            raise EngineError("ENGINE_RESULT")
        with self._ledger._connect() as con:
            if self._ledger._resolution(con, token) is not None:
                return None  # the first result is final
            self._replay(con)
            receipt = self._ledger._settle(con, token, outcome, None if ratio is None else str(ratio), evidence_id)
            results = {name: [Fraction(value) for value in values] for name, *values in con.execute(
                "SELECT id,qty,basis,realized,fees FROM ps_strategies WHERE token=?", (token,))}
            self._post_result(results.values(), receipt)
            self._event(con, None, now_ms, "MARKET_SETTLED", receipt["sequence"], {"status": outcome, "payout": receipt["payout"]})
            dutch.settled(self, con, token, now_ms)
            for (strategy,) in con.execute("SELECT id FROM ps_strategies WHERE token=? AND state!='REMOVED' ORDER BY id",
                                           (token,)).fetchall():
                row = self._row(con, strategy)
                account = results[strategy]
                con.execute("UPDATE ps_strategies SET state='STOPPED',qty='0',basis='0',realized=?,entries=0,pending=NULL"
                            " WHERE id=?", (str(account[2]), strategy))
                self._event(con, strategy, now_ms, "SETTLED",
                            detail={"quantity": row["qty"], "net": str(account[2] - Fraction(row["realized"]))})
                self._flat(con, strategy)
            for incident, in con.execute("SELECT id FROM ps_incidents WHERE token=? AND closed IS NULL", (token,)).fetchall():
                self._close(con, incident, now_ms, "SETTLED")
            con.execute("UPDATE ps_cashouts SET status='SETTLED' WHERE token=? AND status='WAITING'", (token,))
            self._reconcile(con)
            return receipt

    def watched(self):
        """Tokens that still need a feed (a running strategy, or something held), with their last start.

        A later start is a new explicit request, also for a feed that a provider refused.
        """
        with self._ledger._connect() as con:
            return {token: started or 0 for token, started in con.execute(
                "SELECT token,max((SELECT max(seq) FROM ps_events e WHERE e.kind='RUNNING' AND e.strategy=s.id))"
                " FROM ps_strategies s WHERE token IN"
                f" (SELECT token FROM ps_strategies WHERE {_WORKING} OR qty!='0') GROUP BY token")}

    def has_incident(self, token):
        with self._ledger._connect() as con:
            return con.execute("SELECT 1 FROM ps_incidents WHERE token=? AND closed IS NULL", (token,)).fetchone() is not None

    def has_holdings(self, token):
        """Read-only diagnostic: is an unavailable initial observation relevant to a holding?"""
        with self._ledger._connect() as con:
            return con.execute("SELECT 1 FROM ps_strategies WHERE token=? AND qty!='0' LIMIT 1",
                               (token,)).fetchone() is not None

    def denied(self, tokens):
        """(event, class, code) of the outcomes whose last incident is a provider's denial, still open."""
        with self._ledger._connect() as con:
            return [row for token in tokens for row in con.execute(
                "SELECT (SELECT max(seq) FROM ps_events WHERE kind IN ('INCIDENT_OPENED','INCIDENT_CHANGED')"
                " AND json_extract(detail,'$.token')=i.token),class,code FROM ps_incidents i WHERE token=? AND closed IS NULL"
                " AND class IN (?,?,?)", (token, *DENIALS))]

    def behind(self, token, stamp):
        """Whether a later book was already used, so this one cannot be evaluated."""
        with self._ledger._connect() as con:
            return con.execute("SELECT 1 FROM ps_strategies WHERE token=? AND seen>? UNION ALL"
                               " SELECT 1 FROM books WHERE token=? AND stamp>? LIMIT 1", (token, stamp, token, stamp)).fetchone() is not None

    def wants(self, token, stamp):
        """Whether a book of this time could still change anything."""
        with self._ledger._connect() as con:
            return con.execute(
                f"SELECT 1 FROM ps_strategies WHERE token=? AND {_WORKING} AND (seen IS NULL OR seen<?)"
                " UNION ALL SELECT 1 FROM ps_cashouts WHERE token=? AND status='WAITING'"
                " UNION ALL SELECT 1 FROM ps_incidents WHERE token=? AND closed IS NULL AND last<? LIMIT 1",
                (token, stamp, token, token, stamp)).fetchone() is not None

    # Incidents ----------------------------------------------------------

    def incident(self, tokens, kind, *, code, now_ms):
        """The books of these outcomes cannot be trusted: no entry until they are good again.

        One incident per outcome stays open however often it is reported. Returns the outcomes for which it is new.
        """
        if kind not in INCIDENTS:
            raise EngineError("ENGINE_NOTE")
        now_ms = _ts(now_ms)
        self.forget_prices(tokens)
        with self._ledger._connect() as con:
            # A finished market has no more books: nothing could ever close its incident.
            return [token for token in tokens if self._ledger._resolution(con, token) is None
                    and self._incident(con, token, kind, code, now_ms)]

    def _incident(self, con, token, kind, code, now_ms):
        con.execute("UPDATE ps_strategies SET pending=NULL WHERE token=? AND json_extract(pending,'$.side')='BUY'", (token,))
        old = con.execute("SELECT id,class,code FROM ps_incidents WHERE token=? AND closed IS NULL", (token,)).fetchone()
        if old is None:
            con.execute("INSERT INTO ps_incidents(token,class,code,opened,clean,last) SELECT ?,?,?,?,0,coalesce(max(seen),0)"
                        " FROM ps_strategies WHERE token=?", (token, kind, code, now_ms, token))
        else:
            con.execute("UPDATE ps_incidents SET class=?,code=?,clean=0 WHERE id=?", (kind, code, old[0]))
        if old is None or old[1:] != (kind, code) or kind in DENIALS:  # each denial is dated against the starts
            held = [name for name, in con.execute(
                "SELECT id FROM ps_strategies WHERE token=? AND qty!='0' ORDER BY id", (token,))]
            self._event(con, None, now_ms, "INCIDENT_OPENED" if old is None else "INCIDENT_CHANGED",
                        detail={"token": token, "class": kind, "code": code, "unprotected": held})
        return old is None

    def _close(self, con, incident, now_ms, how):
        token, opened = con.execute("SELECT token,opened FROM ps_incidents WHERE id=?", (incident,)).fetchone()
        con.execute("UPDATE ps_incidents SET closed=? WHERE id=?", (now_ms, incident))
        self._event(con, None, now_ms, "INCIDENT_CLOSED", detail={"token": token, "how": how, "duration_ms": max(0, now_ms - opened)})

    def _recovering(self, con, token, stamp, now_ms):
        """Whether entries are still blocked. The first good book also rebuilds and checks every account."""
        found = con.execute("SELECT id,clean,last FROM ps_incidents WHERE token=? AND closed IS NULL", (token,)).fetchone()
        if found is None:
            return False
        incident, clean, last = found
        if stamp <= last:
            return True  # the same book again proves nothing
        if not clean:
            self._replay(con)
            self._event(con, None, now_ms, "INCIDENT_RECONCILED", detail={"token": token})
        if clean + 1 >= _CLEAN:
            self._close(con, incident, now_ms, "RECOVERED")
            return False
        con.execute("UPDATE ps_incidents SET clean=clean+1,last=? WHERE id=?", (stamp, incident))
        return True

    def incidents(self, *, limit=100):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise EngineError("ENGINE_PAGE")
        with self._ledger._connect() as con:
            return [dict(zip(("id", "token", "class", "code", "opened_ms", "closed_ms", "good_books"), row)) for row in con.execute(
                "SELECT * FROM ps_incidents ORDER BY closed IS NOT NULL,id DESC LIMIT ?", (limit,))]

    def exposed(self):
        """Holdings whose protections cannot work now, for as long as the incident of their outcome is open."""
        with self._ledger._connect() as con:
            return self._exposed(con)

    @staticmethod
    def _exposed(con):
        return [dict(zip(("strategy", "token", "quantity", "class", "code", "since_ms"), row)) for row in con.execute(
            "SELECT s.id,s.token,s.qty,i.class,i.code,i.opened FROM ps_strategies s JOIN ps_incidents i"
            " ON i.token=s.token AND i.closed IS NULL WHERE s.qty!='0' ORDER BY s.id")]

    def note(self, kind, *, now_ms, wait_s=5.0, **detail):
        """Persist an operating fact (service or feed) next to the trades it explains."""
        if kind not in _NOTES:
            raise EngineError("ENGINE_NOTE")
        with self._ledger._connect(wait_s=wait_s) as con:
            if kind == "SERVICE_RESTORED":  # the numbers after the copy are given again, to other events
                con.execute("UPDATE ps_history SET born=lower(hex(randomblob(16)))")
            if kind == "SERVICE_STARTED":
                detail["after_crash"] = self._unfinished(con)
                # With a bound source, a missing clean-stop marker cannot prove
                # that a provider refusal was recorded before the crash.
                # Preserve the uncertainty until recover().
                if self._must_recover(con):
                    detail["recovery_required"] = True
            self._event(con, None, _ts(now_ms), kind, detail=detail)
            return not detail.get("recovery_required", False) if kind == "SERVICE_STARTED" else None

    def must_recover(self):
        """Whether the next start would be refused; nothing is recorded."""
        with self._ledger._connect() as con:
            return self._must_recover(con)

    def _must_recover(self, con):
        return self._unfinished(con) and con.execute("SELECT 1 FROM ps_markets LIMIT 1").fetchone() is not None

    @staticmethod
    def _unfinished(con):
        """Whether the last run never recorded its end, or the ledger is a copy put back."""
        return con.execute("SELECT kind FROM ps_events WHERE kind LIKE 'SERVICE_%' ORDER BY seq DESC LIMIT 1").fetchone() in (
            ("SERVICE_STARTED",), ("SERVICE_RESTORED",))

    def recover(self, *, confirm, now_ms, automatic=False):
        """What an unfinished run left, and with confirm the operator's consent to start again after it.

        The caller must hold the lock of the program. Accounts are rebuilt from the receipts first: if they do not
        match, nothing is recorded. Every outcome still in use gets an incident, so no entry until good books are
        back; an open denial stays as it is. Waiting sales and cashouts keep their own expiry.
        """
        now_ms = _ts(now_ms)
        with self._ledger._connect() as con:
            self._replay(con)
            needed = self._must_recover(con)
            if needed and automatic and con.execute(
                    "SELECT 1 FROM ps_events WHERE kind='SERVICE_RESTORED' AND seq>(SELECT coalesce(max(seq),0) FROM ps_events"
                    " WHERE kind IN ('SERVICE_RECOVERED','SERVICE_STOPPED'))").fetchone():
                raise EngineError("RESTORED_NEEDS_RECOVER")  # that consent is for crashes, not for an older copy
            found = {
                "needed": needed, "confirmed": bool(needed and confirm),
                "last_event_ms": con.execute("SELECT max(stamp) FROM ps_events WHERE kind!='SERVICE_STARTED'").fetchone()[0],
                "halted": bool(con.execute("SELECT halted FROM ps_engine").fetchone()[0]),
                "holdings": [dict(zip(("strategy", "token", "quantity"), row)) for row in con.execute(
                    "SELECT id,token,qty FROM ps_strategies WHERE qty!='0' ORDER BY id")],
                "waiting_sales": [name for name, in con.execute(
                    "SELECT id FROM ps_strategies WHERE json_extract(pending,'$.side')='SELL' ORDER BY id")],
                "waiting_cashouts": [name for name, in con.execute(
                    "SELECT request FROM ps_cashouts WHERE status='WAITING' ORDER BY request")],
                "denied": [dict(zip(("token", "class", "code"), row)) for row in con.execute(
                    "SELECT token,class,code FROM ps_incidents WHERE closed IS NULL AND class IN (?,?,?) ORDER BY token", DENIALS)]}
            if found["confirmed"]:
                for token, in con.execute(
                        f"SELECT DISTINCT token FROM ps_strategies WHERE ({_WORKING} OR qty!='0') AND token NOT IN"
                        " (SELECT token FROM ps_incidents WHERE closed IS NULL AND class IN (?,?,?)) ORDER BY token", DENIALS).fetchall():
                    self._incident(con, token, "TEMPORARY", "UNCLEAN_STOP", now_ms)
                self._event(con, None, now_ms, "SERVICE_RECOVERED", detail={
                    "automatic": automatic, "holdings": [row["strategy"] for row in found["holdings"]]})
            return found

    # Evaluation ---------------------------------------------------------

    def step(self, snapshot, *, now_ms, game=None, start=None):
        """Offer one reconciled book to every running strategy of its token.

        A rule sees this book; its action can only fill on a strictly later one,
        as in the R1 replay. A stop loss, take profit, trailing stop or hedge fills on this book.
        ``game``: (time published by the provider, {field: whole number}), from the caller's own trusted read.
        ``start``: (time of the read, published start of the game), both in milliseconds.
        """
        now_ms = _ts(now_ms)
        with self._ledger._connect() as con:
            if not self._ready(con):
                self.forget_prices([getattr(snapshot, "token", None)])  # nothing is looked at meanwhile
                return {"status": "NOT_ARMED", "results": []}
            try:
                bids, asks = self._book(snapshot, getattr(snapshot, "token", None), now_ms)
            except ValueError:
                return {"status": "NO_QUALIFIED_BOOK", "results": []}
            game, results = self._game_fields(game) | self._start_field(start, snapshot.event_ms, now_ms) | self._changes(snapshot, bids, asks, now_ms), []
            ids = [row[0] for row in con.execute(
                f"SELECT id FROM ps_strategies WHERE token=? AND {_WORKING} ORDER BY id", (snapshot.token,))]
            blocked = self._recovering(con, snapshot.token, snapshot.event_ms, now_ms)
            # Shared depth is served in turn. The digest matters: round-second
            # timestamps alone would always put the same strategy first.
            turn = int(_digest(snapshot.event_ms), 16) % len(ids) if ids else 0
            for strategy in ids[turn:] + ids[:turn]:
                con.execute("SAVEPOINT ps_strategy")
                try:
                    outcome = self._evaluate(con, self._row(con, strategy), snapshot, bids, asks, now_ms, blocked, game)
                except ValueError:
                    con.execute("ROLLBACK TO ps_strategy")
                    outcome = ["DENIED"]
                con.execute("RELEASE ps_strategy")
                if outcome == ["DENIED"]:
                    # Fixed diagnostic after rollback. Never record the exception text.
                    detail = {"book_ms": snapshot.event_ms}
                    if con.execute("SELECT 1 FROM ps_events WHERE kind=? AND strategy=? AND detail=? LIMIT 1",
                                   ("EVALUATION_DENIED", strategy, _json(detail))).fetchone() is None:
                        self._event(con, strategy, now_ms, "EVALUATION_DENIED", detail=detail)
                results.append({"strategy": strategy, "outcome": outcome})
            self._reconcile(con)
            return {"status": "EVALUATED", "results": results}

    def _evaluate(self, con, row, snapshot, bids, asks, now_ms, blocked, game):
        if row["seen"] is not None and snapshot.event_ms <= row["seen"]:
            return ["NOT_NEW"]
        spec = json.loads(row["spec"])
        outcome = dutch.step(self, con, row, spec, snapshot, asks, now_ms, blocked) if spec.get("dutch") else (
            self._hedge if "hedge" in spec else self._decide)(con, row, spec, snapshot, bids, asks, now_ms, blocked, game)
        con.execute("INSERT INTO ps_last VALUES (?,?,?,?,NULL,NULL,?) ON CONFLICT(strategy) DO UPDATE SET"
                    " stamp=excluded.stamp,bid=excluded.bid,ask=excluded.ask,outcome=excluded.outcome",
                    (row["id"], snapshot.event_ms, str(bids[0][0]) if bids else None, str(asks[0][0]) if asks else None, _json(outcome)))
        for reason in outcome:
            if reason in _TOLD and con.execute("INSERT OR IGNORE INTO ps_refused VALUES (?,?)", (row["id"], reason)).rowcount:
                self._event(con, row["id"], now_ms, "NOT_EXECUTED", detail={"reason": reason, "book_ms": snapshot.event_ms}
                            | ({"hedge": True} if "hedge" in spec else {}))  # a protection that does not act
        return outcome

    def _hedge(self, con, row, spec, snapshot, bids, asks, now_ms, blocked, _):
        """Follow the parent: hold the opposite outcome while the protection is active, nothing of a position that is gone."""
        stamp, held = snapshot.event_ms, Fraction(row["qty"])
        con.execute("UPDATE ps_strategies SET seen=? WHERE id=?", (stamp, row["id"]))
        parent = self._row(con, spec["hedge"]["parent"])
        active, closing = con.execute("SELECT active,closing FROM ps_hedges WHERE strategy=?", (row["id"],)).fetchone()
        key = _digest(["ps-hedge-v1", row["id"], stamp])
        if closing and held:  # also when the parent has bought again meanwhile
            con.execute("SAVEPOINT ps_close")
            sold = self._fill(con, row, "SELL", held, snapshot, now_ms, key, "HEDGE_CLOSED")["status"]
            if sold == "UNFILLED":  # no bid: one receipt per book would say nothing
                con.execute("ROLLBACK TO ps_close")
            con.execute("RELEASE ps_close")
            return ["HEDGE_CLOSED_" + sold]
        con.execute("UPDATE ps_hedges SET closing=0 WHERE strategy=?", (row["id"],))
        missing = Fraction(parent["qty"]) * _decimal(spec["hedge"]["ratio"]) - held
        if not active or stamp < active or missing <= 0:  # never on a book older than the loss
            return ["NO_ACTION"]
        if blocked or row["state"] != "RUNNING":
            return ["ENTRY_BLOCKED"]
        con.execute("SAVEPOINT ps_buy")
        bought = self._fill(con, row, "BUY", missing, snapshot, now_ms, key, "HEDGE")
        over = self._over_budget(con, row["id"], spec)
        if over or bought["status"] == "UNFILLED":
            con.execute("ROLLBACK TO ps_buy")
        con.execute("RELEASE ps_buy")
        return [over or "HEDGE_" + bought["status"]]

    def _decide(self, con, row, spec, snapshot, bids, asks, now_ms, blocked, game):
        stamp, outcome, pending = snapshot.event_ms, [], json.loads(row["pending"] or "null")
        # Outside its hours a strategy buys nothing, as during an incident: the rule is not spent, and the sales below it go on.
        refused = ("ENTRY_BLOCKED" if blocked else "OUTSIDE_DATES" if _outside(spec.get("entry_dates"), now_ms)
                   else _closed(spec.get("entry_hours"), now_ms) or self._other_phase(spec.get("phase"), game))
        fields = self._fields(bids, asks, _EPOCH + timedelta(milliseconds=stamp)) | game
        if row["state"] != "RUNNING":
            pending = None
        waits = None  # an order that is not late yet, or that is tried again
        if pending:
            if max(stamp, now_ms) >= pending["expires_ms"]:
                outcome.append("EXPIRED")
            elif refused and pending["side"] == "BUY":
                outcome.append(refused)
            elif stamp < pending.get("from_ms", 0):
                outcome.append("DELAYED")
                waits = pending
            else:
                key = _digest(["ps-rule-v1", row["id"], pending["decided_ms"]])
                outcome.append(self._attempt(con, row, spec, pending, snapshot, asks, now_ms, key, fields))
                tries = pending.get("tries", 1)
                if outcome[-1] in _AGAIN and tries < (spec.get("attempts") or 1):
                    waits = pending | {"tries": tries + 1, "from_ms": stamp + (spec.get("retry_ms") or 0)}
            row = self._row(con, row["id"])
        covered = con.execute("SELECT 1 FROM ps_hedges WHERE parent=?", (row["id"],)).fetchone()
        if Fraction(row["qty"]) and (covered or any(spec.get(name) for name in _PROTECTIONS)):
            reason, part = self._protect(con, row, spec, snapshot, now_ms)
            if reason in _EXITS:
                quantity, gain = part or (Fraction(row["qty"]), None)
                self._fill(con, row, "SELL", quantity, snapshot, now_ms,
                           _digest(["ps-exit-v1", row["id"], stamp]), reason, extra={"gain": gain} if part else {})
            if reason:
                outcome.append(reason)
        if row["state"] != "RUNNING":
            con.execute("UPDATE ps_strategies SET seen=?,pending=NULL WHERE id=?", (stamp, row["id"]))
            return outcome or ["SUSPENDED"]
        _, branches = compile_replay_strategy(spec["recipe"], RULE_FIELDS)
        stream = (OfflineRuleStream.from_checkpoint(branches, json.loads(row["rules"])) if row["rules"]
                  else OfflineRuleStream(branches))
        at = _EPOCH + timedelta(milliseconds=stamp)
        if not refused and self._cooling(con, row, spec, now_ms):  # as outside the hours: the rule is not spent
            refused = "COOLDOWN"
        # A sale is never decided without shares: it would be spent for nothing, and be missing from the next position.
        flat = not Fraction(self._row(con, row["id"])["qty"])
        # A purchase is not decided on the book on which a protection sold.
        if _EXITS & set(outcome):
            waits = None  # it was meant for a position that is gone, or no longer the same
        # One order at a time: only a sale takes the place of a purchase that waits.
        refuse = ("buy", "sell") if waits and waits["side"] == "SELL" else ("buy",) if waits or refused or _EXITS & set(outcome) else ()
        # The rule of a sale still comes before those below it: letting them buy would buy and sell over and over.
        action, _, examined, _ = stream.advance(fields, at=at, refuse=refuse, off=spec.get("off", ()),
                                               hold=("sell",) if flat else ())
        decided = _json(waits) if waits else None
        if refused and "buy" in stream.refused:
            outcome.append(refused)
        if stream.held and not outcome:
            outcome.append("NOTHING_TO_SELL")  # otherwise a purchase that waits below would have no explanation
        if action is not None:
            decided = _json({"side": action.action.upper(), "quantity": str(action.quantity), "decided_ms": stamp, "rule": examined[-1]["rule_id"],
                             "ask": str(asks[0][0]) if asks else None,
                             **({"from_ms": stamp + spec["delay_ms"]} if spec.get("delay_ms") else {}),
                             "expires_ms": stamp + action.expires_after_s * 1000})
            outcome.append("DECIDED")
        con.execute("UPDATE ps_strategies SET rules=?,seen=?,pending=? WHERE id=?",
                    (_json(stream.checkpoint()), stamp, decided, row["id"]))
        return outcome or ["NO_ACTION"]

    def _protect(self, con, row, spec, snapshot, now_ms):
        """(what to do, None or the part to sell and its gain).

        Every threshold is on what a full exit would really return: this book less the depth already used."""
        qty, basis = Fraction(row["qty"]), Fraction(row["basis"])
        con.execute("SAVEPOINT ps_exit")
        try:
            trial = self._ledger._match(con, _digest(["ps-exit-trial-v1", row["id"], snapshot.event_ms]), row["token"], "SELL",
                                        qty, _LOWEST, self._intent(row["token"], "SELL", qty), snapshot, now_ms)
        finally:
            con.execute("ROLLBACK TO ps_exit")
            con.execute("RELEASE ps_exit")
        if trial["status"] != "FILLED":
            return "EXIT_DEPTH_INSUFFICIENT", None  # nothing is sold: see the documentation
        value = Fraction(trial["gross"]) - Fraction(trial["fee"])
        change = (value - basis) / basis
        # The peak is per share, so buying more shares does not look like a gain.
        share, old = value / qty, con.execute("SELECT peak FROM ps_last WHERE strategy=?", (row["id"],)).fetchone()
        peak = max(share, Fraction(old[0])) if old and old[0] else share
        con.execute("INSERT INTO ps_last VALUES (?,?,NULL,NULL,?,?,'[]') ON CONFLICT(strategy) DO UPDATE SET"
                    " change=excluded.change,peak=excluded.peak", (row["id"], snapshot.event_ms, str(change), str(peak)))
        old = con.execute("SELECT gain FROM ps_gains WHERE strategy=?", (row["id"],)).fetchone()
        gained = max(change, Fraction(old[0])) if old else change  # a purchase can only lower it: see _fill
        con.execute("INSERT OR REPLACE INTO ps_gains VALUES (?,?)", (row["id"], str(gained)))
        con.execute("UPDATE ps_hedges SET active=? WHERE parent=? AND active=0 AND ?", (
            snapshot.event_ms, row["id"], any(change >= _decimal(gain) if gain else change <= -_decimal(loss) for loss, gain in con.execute(
                "SELECT h.loss,json_extract(s.spec,'$.hedge.gain') FROM ps_hedges h JOIN ps_strategies s ON s.id=h.strategy WHERE h.parent=?", (row["id"],)).fetchall())))
        def reached(gain):
            return gained >= _decimal(gain)

        def loses(share_of_peak):
            return share <= peak * (1 - _decimal(share_of_peak))
        longest = spec.get("max_hold_minutes")
        opened, _, taken = self._turns(con, row["id"]) if longest or spec.get("partial_exits") else (None, None, None)
        true = {
            "STOP_LOSS": spec["stop_loss"] and change <= -_decimal(spec["stop_loss"])
            or spec.get("stop_loss_amount") and basis - value >= _decimal(spec["stop_loss_amount"]),
            "TRAILING_STOP": spec.get("trailing_stop") and loses(spec["trailing_stop"]),
            "BREAK_EVEN": spec.get("break_even_from") and value <= basis and reached(spec["break_even_from"]),
            "TRAILING_PROFIT": spec.get("trailing_profit") and loses(spec["trailing_profit"]) and reached(spec["trailing_profit_from"]),
            "TAKE_PROFIT": spec["take_profit"] and change >= _decimal(spec["take_profit"])
            or spec.get("take_profit_amount") and value - basis >= _decimal(spec["take_profit_amount"]),
            "MAX_HOLD": longest and now_ms - opened >= longest * 60000}
        for reason in _ORDERED:
            if true.get(reason):
                return reason, None
        small = None
        for part in spec.get("partial_exits") or ():
            if change >= _decimal(part["gain"]) > taken:
                whole = Fraction(int(qty * _decimal(part["share"])))
                if whole:
                    return "PARTIAL_PROFIT", (whole, part["gain"])
                small = "PARTIAL_TOO_SMALL"
        return small, None

    def _turns(self, con, strategy):
        """When the last position was opened, by its first purchase; when it was last closed by a sale;
        and the highest gain at which a part of it was already sold."""
        held, opened, closed, taken = _ZERO, None, None, _ZERO
        for stamp, gain, side, filled in con.execute(
                "SELECT e.stamp,json_extract(e.detail,'$.gain'),json_extract(r.payload,'$.side'),json_extract(r.payload,'$.quantity') FROM ps_events e"
                " JOIN receipts r ON r.seq=e.receipt WHERE e.strategy=? ORDER BY e.seq", (strategy,)):
            if not held:
                opened, taken = stamp, _ZERO
            if gain:
                taken = _decimal(gain)  # always above the ones before
            held += Fraction(filled) if side == "BUY" else -Fraction(filled)
            if not held and side == "SELL":  # accounts of old programs have purchases of nothing
                closed = stamp
        return opened, closed, taken

    def _cooling(self, con, row, spec, now_ms):
        if not spec.get("cooldown_minutes"):
            return False
        closed = self._turns(con, row["id"])[1]
        return closed is not None and now_ms - closed < spec["cooldown_minutes"] * 60000

    def _own(self, con, row, spec, hedges=True):
        """The strategies whose results count for the limits of this one: its group or itself, with their hedges or without."""
        if spec.get("group"):
            return {member["id"] for member in self._members(con, spec["group"]) if hedges or "hedge" not in json.loads(member["spec"])}
        return {row["id"], *(name for name, in con.execute("SELECT id FROM ps_strategies WHERE json_extract(spec,'$.hedge.parent')=?", (row["id"],)) if hedges)}

    def _history(self, con, row, spec, members):
        """(result, closed) of every sale and result of a market, in order, since the last start of the strategy or of its whole group.

        closed: what the whole position gave, on what closed it. From the receipts and the results of the markets, so it is the same after a restart."""
        group, found, accounts = spec.get("group"), [], {}  # only the receipts of its own strategies are read
        for strategy, kind, detail, payload in con.execute(
                "SELECT e.strategy,e.kind,e.detail,r.payload FROM ps_events e LEFT JOIN receipts r ON r.seq=e.receipt"
                " WHERE e.kind='GROUP_RUNNING' OR e.strategy IN (SELECT value FROM json_each(?))"
                " AND (r.seq IS NOT NULL OR e.kind IN ('RUNNING','SETTLED')) ORDER BY e.seq", (json.dumps(sorted(members)),)):
            detail = json.loads(detail)
            if kind == "GROUP_RUNNING" and detail["group"] == group or kind == "RUNNING" and group is None and strategy == row["id"]:
                found = []
            if strategy not in members:
                continue
            account = accounts.setdefault(strategy, [_ZERO] * 4)
            before = account[2]
            if kind == "SETTLED":
                closed, account[2] = bool(account[0]), account[2] + Fraction(detail["net"])
            elif payload is None:
                continue
            else:
                receipt = json.loads(payload)
                self._post(account, receipt["side"], *(Fraction(receipt[name]) for name in ("quantity", "gross", "fee")))
                closed = receipt["side"] == "SELL" and not account[0]
            found.append((account[2] - before, account[2] if closed else None))
            if closed:
                accounts[strategy] = [_ZERO] * 4
        return found

    def _streak(self, con, row, spec, limit, sign):
        """Positions closed at a loss (sign -1) or at a gain (1) one after the other.

        Once the limit is reached the count stays there: a position that was already open cannot lower it by closing otherwise.
        A hedge is not counted."""
        streak = 0
        for _, closed in self._history(con, row, spec, self._own(con, row, spec, hedges=False)):
            if closed is not None:
                streak = streak + 1 if closed * sign > 0 else streak if streak >= limit else 0
        return streak

    def _drawdown(self, con, row, spec):
        """The most the realized result has fallen from its best; it cannot lower again before the next start. Hedges count."""
        total = best = worst = _ZERO
        for result, _ in self._history(con, row, spec, self._own(con, row, spec)):
            total += result
            best = max(best, total)
            worst = max(worst, best - total)
        return worst

    def _entries(self, con, names, since_ms):
        """Purchases of the rules of these strategies, or of all, and the first one of each leg of a dutch; those of a hedge are not entries."""
        some = "" if names is None else " AND e.strategy IN (SELECT value FROM json_each(?))"
        return con.execute("SELECT count(*) FROM ps_events e WHERE (e.kind='RULE' AND json_extract(e.detail,'$.side')='BUY'"
                           " OR e.kind='DUTCH' AND json_extract(e.detail,'$.entry') IS NOT NULL) AND e.stamp>=?" + some,
                           (since_ms, *([] if names is None else [json.dumps(sorted(names))]))).fetchone()[0]

    def _too_much(self, con, names, limits, now_ms, more=1):
        """The first limit of time that these strategies, or the whole account, have reached, or would pass with ``more`` purchases."""
        for name, reason in _PERIODS:
            if limits.get(name) and -self._realized(con, names, _since(name, now_ms)) >= _decimal(limits[name]):
                return reason
        for name, reason, since in (("max_entries_minute", "ENTRIES_MINUTE", now_ms - 59_999), ("max_entries_day", "ENTRIES_DAY", _since(None, now_ms))):
            if limits.get(name) and self._entries(con, names, since) + more > limits[name]:
                return reason
        return None

    @staticmethod
    def _other_phase(phase, game):
        """Why no entry is allowed: the published start is the only thing that divides the two phases."""
        if phase is None:
            return None
        if "minutes_to_start" not in game:
            return "PHASE_UNKNOWN"
        return None if (game["minutes_to_start"].value >= 0) == (phase == "PRE_MATCH") else "OTHER_PHASE"

    def _stake(self, con, row, spec, fields, stamp):
        """(most this entry may cost, or None without a limit; why there is none)."""
        if spec.get("stake_share"):
            return _decimal(spec["stake_share"]) * self._allowance(spec, row["realized"]), None
        stake = _decimal(spec["stake"]) if spec.get("stake") else None
        if formula := spec.get("stake_formula"):
            wanted = calculate(compile_term(formula, RULE_FIELDS), fields, at=_EPOCH + timedelta(milliseconds=stamp))
            return (None, "STAKE_UNKNOWN") if wanted is None else (min(stake, wanted), None)
        if rule := spec.get("stake_progression"):
            steps, sign = 0, -1 if rule["after"] == "LOSS" else 1
            for _, closed in self._history(con, row, spec, self._own(con, row, spec, hedges=False)):
                if closed:  # neither a gain nor a loss: the step stays
                    steps = min(steps + 1, rule["max_steps"]) if closed * sign > 0 else 0
            stake *= _decimal(rule["factor"]) ** steps
            if "max_stake" in rule:
                stake = min(stake, _decimal(rule["max_stake"]))
        return stake, None

    def _attempt(self, con, row, spec, pending, snapshot, asks, now_ms, key, fields):
        side, wanted, held = pending["side"], Fraction(pending["quantity"]), Fraction(row["qty"])
        if side == "SELL":
            if not held:
                return "NOTHING_TO_SELL"
            return "SELL_" + self._trade(con, row, side, min(wanted, held), snapshot, now_ms, key)[0]
        own, account = self._own(con, row, spec), self._limits(con)
        reached = self._too_much(con, own, spec, now_ms)
        if reached:
            return reached
        reached = self._too_much(con, None, account, now_ms)
        if reached:
            return "ACCOUNT_" + reached
        if not held and account.get("max_open_positions") and con.execute(
                "SELECT count(*) FROM ps_strategies WHERE qty!='0' AND json_extract(spec,'$.hedge') IS NULL").fetchone()[0] >= account["max_open_positions"]:
            return "ACCOUNT_POSITIONS"
        opposite = self._opposite(con, row) if account.get("refuse_opposite") else None
        if opposite:
            return opposite
        if spec.get("daily_target") and self._realized(con, own, _since(None, now_ms)) >= _decimal(spec["daily_target"]):
            return "DAILY_TARGET"
        if spec.get("max_drawdown") and self._drawdown(con, row, spec) >= _decimal(spec["max_drawdown"]):
            return "DRAWDOWN"
        for name, sign, reason in (("max_losses", -1, "LOSSES_IN_A_ROW"), ("max_wins", 1, "WINS_IN_A_ROW")):
            if spec.get(name) and self._streak(con, row, spec, spec[name], sign) >= spec[name]:
                return reason
        if spec.get("max_cycles") and sum(
                closed is not None for _, closed in self._history(con, row, spec, {row["id"]})) >= spec["max_cycles"]:
            return "CYCLES"
        if self._cooling(con, row, spec, now_ms):  # closed after the decision
            return "COOLDOWN"
        cap = None
        if spec.get("max_slippage"):
            if not pending.get("ask"):
                return "SLIPPAGE_UNKNOWN"
            cap = Fraction(pending["ask"]) * (1 + _decimal(spec["max_slippage"]))
            if asks and asks[0][0] > cap:
                return "SLIPPAGE"
        if spec.get("min_price") and asks and asks[0][0] < _decimal(spec["min_price"]):
            return "MIN_PRICE"
        stake, unknown = self._stake(con, row, spec, fields, snapshot.event_ms)
        if unknown:
            return unknown
        got = wanted
        if stake is not None:
            wanted, got = self._affordable(con, row, int(wanted), stake, snapshot, now_ms, cap)
            if not wanted:
                return "STAKE_TOO_SMALL"
        if held + got > _decimal(spec["max_quantity"]):
            return "MAX_QUANTITY"
        if row["entries"] >= spec["max_positions"]:
            return "MAX_POSITIONS"
        status, over = self._trade(con, row, side, wanted, snapshot, now_ms, key, spec, cap, pending.get("ask"))  # a decision left by an old program has none
        return over or "BUY_" + status

    def _trade(self, con, row, side, quantity, snapshot, now_ms, key, budget=None, cap=None, ask=None):
        """What a rule decided. Nothing exchanged leaves no receipt: a rule always true would add one per book."""
        con.execute("SAVEPOINT ps_rule")
        extra = {"decided_ask": ask} if ask else {}
        receipt = self._fill(con, row, side, quantity, snapshot, now_ms, key, "RULE", cap, extra)
        status, over = receipt["status"], None
        filled = Fraction(receipt["quantity"])
        # What an older program bought in parts of a share can still be sold.
        if filled.denominator != 1 and json.loads(row["spec"]).get("whole_shares") and (side == "BUY" or Fraction(row["qty"]).denominator == 1):
            con.execute("ROLLBACK TO ps_rule")
            whole = Fraction(int(filled))
            status = "PARTIAL" if whole else "UNFILLED"
            if whole:
                receipt = self._fill(con, row, side, whole, snapshot, now_ms, key, "RULE", cap, extra)
        if budget and budget.get("fill_all") and status == "PARTIAL":
            over = "INCOMPLETE"
        if budget and not over and status != "UNFILLED":
            over = self._over_budget(con, row["id"], budget)
            most = budget.get("max_fee")
            if not over and most and Fraction(receipt["fee"]) > _decimal(most) * Fraction(receipt["gross"]):
                over = "MAX_FEE"
            if not over and budget.get("min_stake") and (
                    Fraction(receipt["gross"]) + Fraction(receipt["fee"]) < _decimal(budget["min_stake"])):
                over = "MIN_STAKE"  # the book, a limit of price or whole shares left too little of it
        if over or status == "UNFILLED":
            con.execute("ROLLBACK TO ps_rule")
        con.execute("RELEASE ps_rule")
        return status, over

    def _affordable(self, con, row, wanted, stake, snapshot, now_ms, cap):
        """The most whole shares, up to `wanted`, that cost no more than `stake` on this very book, fees included,
        and how many of them the book really gives."""
        limit, low, got = self._buy_limit(row, cap), 0, _ZERO
        while low < wanted:
            middle = (low + wanted + 1) // 2
            con.execute("SAVEPOINT ps_stake")
            try:
                trial = self._ledger._match(con, _digest(["ps-stake-trial-v1", row["id"], snapshot.event_ms, middle]), row["token"], "BUY",
                                            Fraction(middle), limit, self._intent(row["token"], "BUY", middle, limit), snapshot, now_ms)
            finally:
                con.execute("ROLLBACK TO ps_stake")
                con.execute("RELEASE ps_stake")
            if Fraction(trial["gross"]) + Fraction(trial["fee"]) <= stake:
                low, got = middle, Fraction(trial["quantity"])
            else:
                wanted = middle - 1
        return low, got

    def _realized(self, con, names, since_ms):
        """Net result realized since then by these strategies, or by all."""
        if since_ms not in self._before:  # what happened before does not change: one replay for each start is enough
            first = con.execute("SELECT min(seq) FROM ps_events WHERE stamp>=?", (since_ms,)).fetchone()[0]
            if first is None:
                return _ZERO
            for old in list(self._before)[:-5]:  # the least recently used: the start of the month is old and still needed
                del self._before[old]
            self._before[since_ms] = {name: account[2] for name, account in self._accounts(con, first - 1).items()}
        before = self._before[since_ms] = self._before.pop(since_ms)
        return sum((Fraction(realized) - before.get(name, _ZERO) for name, realized in con.execute("SELECT id,realized FROM ps_strategies")
                    if names is None or name in names), _ZERO)

    @staticmethod
    def _buy_limit(row, cap=None):
        limit = json.loads(row["spec"]).get("max_price")
        return min(_HIGHEST if limit is None else _decimal(limit), _HIGHEST if cap is None else cap)

    def _fill(self, con, row, side, quantity, snapshot, now_ms, key, reason, cap=None, extra={}):
        # Every exit takes what the book gives; only an entry has a price that is too high.
        limit = self._buy_limit(row, cap) if side == "BUY" else _LOWEST
        receipt = self._ledger._match(con, key, row["token"], side, quantity, limit,
                                      self._intent(row["token"], side, quantity, limit), snapshot, now_ms)
        filled, gross, fee = (Fraction(receipt[name]) for name in ("quantity", "gross", "fee"))
        account = [Fraction(row[name]) for name in ("qty", "basis", "realized", "fees")]
        self._post(account, side, filled, gross, fee)
        # Entries share one average cost, so a partial exit cannot close one of them.
        entries = 0 if not account[0] else row["entries"] + (side == "BUY" and filled > 0)
        con.execute("UPDATE ps_strategies SET qty=?,basis=?,realized=?,fees=?,entries=? WHERE id=?",
                    (*map(str, account), entries, row["id"]))
        if filled:
            con.execute("DELETE FROM ps_refused WHERE strategy=?", (row["id"],))
        if side == "SELL" and not account[0]:
            self._flat(con, row["id"])  # here, because the same book can open the next position
        old = con.execute("SELECT gain,peak FROM ps_gains JOIN ps_last USING(strategy) WHERE strategy=?", (row["id"],)).fetchone()
        if side == "BUY" and old:
            # At a lower price it is not a gain; at a higher one it takes away what the best exit no longer covers.
            # Now, because the next books may not show what a full exit returns.
            con.execute("UPDATE ps_gains SET gain=? WHERE strategy=?", (
                str(min(Fraction(old[0]), Fraction(old[1]) * account[0] / account[1] - 1)), row["id"]))
        self._event(con, row["id"], now_ms, reason, receipt["sequence"], {
            "side": side, "book_ms": snapshot.event_ms, **{name: receipt[name] for name in ("status", "quantity", "gross", "fee")}, **extra})
        return receipt

    @staticmethod
    def _flat(con, strategy):
        """The position is gone: the next one starts a new peak, and its hedge has nothing left to cover."""
        con.execute("UPDATE ps_last SET peak=NULL,change=NULL WHERE strategy=?", (strategy,))
        con.execute("DELETE FROM ps_gains WHERE strategy=?", (strategy,))
        con.execute("UPDATE ps_hedges SET active=0,closing=1 WHERE parent=?", (strategy,))
        # A hedge that a limit keeps from trading is told again for each position it does not cover.
        con.execute("DELETE FROM ps_refused WHERE strategy IN (SELECT strategy FROM ps_hedges WHERE parent=?)", (strategy,))

    # Reports ------------------------------------------------------------

    def report(self):
        """Every strategy with its own accounts, reconciled with the shared ledger."""
        with self._ledger._connect() as con:
            self._replay(con)
            cash, _ = self._ledger._wallet(con)
            halted, armed = con.execute("SELECT halted FROM ps_engine").fetchone()[0], self._ready(con)
            rows = [self._row(con, row[0]) for row in con.execute("SELECT id FROM ps_strategies ORDER BY id")]
            last = {name: values for name, *values in con.execute("SELECT * FROM ps_last")}
            unsafe = {token for token, in con.execute("SELECT token FROM ps_incidents WHERE closed IS NULL")}
            return {"mode": "PAPER", "unit": "PAPER", "armed": armed, "halted": bool(halted), "cash": str(cash), "limits": self._limits(con),
                    "strategies": [{
                        "strategy": row["id"], "market": json.loads(row["spec"])["recipe"]["market"], "token": row["token"], "state": row["state"],
                        "budget": json.loads(row["spec"])["budget"], "quantity": row["qty"], "basis": row["basis"],
                        "realized_net": row["realized"], "fees": row["fees"], "open_entries": row["entries"], "waiting": row["pending"] is not None,
                        "last_book_ms": row["seen"], "last": dict(zip(
                            ("book_ms", "bid", "ask", "exit_change", "peak_per_share", "outcome"), last[row["id"]]))
                        if row["id"] in last else None,
                        "settings": {name: json.loads(row["spec"]).get(name) for name in (
                            "recipe", "max_quantity", "max_positions", "hedge", "off", *SETTINGS)},
                        "group": json.loads(row["spec"]).get("group"), "incident": row["token"] in unsafe} for row in rows],
                    "shared_budgets": [{"pool": pool, **spec, "basis": str(basis), "realized_net": str(realized),
                                        "budget_left": str(max(_ZERO, self._allowance(spec, realized) - basis))}
                                       for pool, spec, _, basis, realized in self._pools(con)],
                    "groups": [self._group_report(con, name) for name, in con.execute("SELECT id FROM ps_groups ORDER BY id").fetchall()]}

    def _group_report(self, con, name):
        """One line for all its markets; each of them is also reported alone."""
        group, spec, state = self._group(con, name)
        basis, realized, fees = self._group_account(con, group)
        chosen = con.execute("SELECT spec FROM ps_selections WHERE id=?", (group,)).fetchone()
        return {"group": group, "state": state, "selection": json.loads(chosen[0]) if chosen else None, "basis": str(basis), "realized_net": str(realized), "fees": str(fees),
                "budget": spec["budget"], "budget_left": str(max(_ZERO, self._allowance(spec, realized) - basis)),
                "markets_open": self._trading(con, group), "settings": spec, "dutch": dutch.report(con, group) if "dutch" in spec else None,
                "strategies": [row["id"] for row in self._members(con, group)], "unprotected": self._unprotected(con, group),
                "markets": [{"strategies": names, "basis": str(spent), "realized_net": str(result), "budget_left": str(max(
                    _ZERO, self._allowance(spec | {"budget": spec["market_budget"]}, result) - spent))}
                    for spent, result, names in self._market_accounts(con, group).values()],
                "leagues": [{"league": league, "strategies": sorted(names), "basis": str(spent), "realized_net": str(result), "budget_left": str(max(
                    _ZERO, self._allowance(spec | {"budget": spec["league_budget"]}, result) - spent)) if league is not None and "league_budget" in spec else None}
                    for league, (spent, result, names) in sorted(self._league_accounts(con, group).items(), key=lambda row: (row[0] is None, row[0] or ""))]}

    def results(self, *, strategy=None, group=None, from_ms=None, to_ms=None, by=None):
        """What was realized in a period, by the whole account, a group or a strategy: see strategy_paper_results."""
        if by is not None and (type(by) is not str or by not in outcomes.GROUPINGS):
            raise EngineError("ENGINE_RESULTS")
        moves, closed, capital = self._outcomes(strategy, group, from_ms, to_ms)
        return outcomes.results(moves, closed, since=from_ms, until=to_ms, by=by, capital=capital)

    def positions(self, *, strategy=None, group=None, from_ms=None, to_ms=None, after=0, limit=100, csv=False):
        """The closed positions of the same choice, oldest first."""
        if type(after) is not int or after < 0 or type(limit) is not int or not 1 <= limit <= 100 or type(csv) is not bool:
            raise EngineError("ENGINE_PAGE")
        _, closed, _ = self._outcomes(strategy, group, from_ms, to_ms)
        return outcomes.positions(closed, since=from_ms, until=to_ms, after=after, limit=limit, as_csv=csv)

    def _outcomes(self, strategy, group, since, until):
        """(money, closed positions, capital) of one strategy, of a group with its hedges, or of the account."""
        if None not in (strategy, group):
            raise EngineError("ENGINE_RESULTS")
        for stamp in (since, until):
            if stamp is not None:
                _ts(stamp)
        if None not in (since, until) and since >= until:
            raise EngineError("ENGINE_RESULTS")
        with self._ledger._connect() as con:
            self._replay(con)
            if strategy is not None:
                row = self._row(con, strategy)
                names, capital = {row["id"]}, _decimal(json.loads(row["spec"])["budget"])
            elif group is not None:
                name, spec, _ = self._group(con, group)
                names, capital = {row["id"] for row in self._members(con, name)}, _decimal(spec["budget"])
            else:
                names, capital = {name for name, in con.execute("SELECT id FROM ps_strategies")}, self._ledger.initial
            leagues = self._leagues(con)
            leagues = {market: "+".join(sorted(leagues.get((provider, self._same(json.loads(reference))), ()))) or None for market, provider, reference in
                       con.execute("SELECT market,provider,reference FROM ps_markets")}
            moves, closed = outcomes.read(con, names)
            for row in (*moves, *closed):
                row["league"] = leagues.get(row["market"])  # one row for a market of two competitions
            return moves, closed, capital

    def digest(self, client, *, now_ms):
        """What happened since the summary this client last confirmed with digest_seen(). Reading confirms nothing."""
        now_ms = _ts(now_ms)
        with self._ledger._connect() as con:
            new = self._replay(con)
            seen = con.execute("SELECT seq FROM ps_digests WHERE client=?", (client,)).fetchone()
            after = seen[0] if seen else 0
            through = con.execute("SELECT coalesce(max(seq),0) FROM ps_events").fetchone()[0]
            counts, kinds = Counter(), {}
            for name, kind, number in con.execute("SELECT strategy,kind,count(*) FROM ps_events WHERE seq>? AND seq<=?"
                                                  " GROUP BY strategy,kind ORDER BY strategy,kind", (after, through)):
                counts[kind] += number
                kinds.setdefault(name, {})[kind] = number
            old, changed = self._accounts(con, after), []
            for name, token, state in con.execute("SELECT id,token,state FROM ps_strategies ORDER BY id").fetchall():
                if name in kinds or old[name] != new[name]:
                    changed.append({"strategy": name, "token": token, "state": state, "events": kinds.get(name, {}),
                                    "quantity": str(new[name][0]), "quantity_before": str(old[name][0]),
                                    "realized_net_change": str(new[name][2] - old[name][2]), "fees_change": str(new[name][3] - old[name][3])})
            return {"first": seen is None, "after": after, "through": through, "history": self._history_id(con), "to_ms": now_ms,
                    "from_ms": con.execute("SELECT max(stamp) FROM ps_events WHERE seq=?", (after,)).fetchone()[0],
                    "events": dict(sorted(counts.items())), "strategies": changed,
                    "realized_net_change": str(sum((new[name][2] - old[name][2] for name in new), _ZERO)),
                    "fees_change": str(sum((new[name][3] - old[name][3] for name in new), _ZERO)),
                    "unclean_stops": self._unclean_stops(con, after), "halted": bool(con.execute("SELECT halted FROM ps_engine").fetchone()[0]),
                    "open_incidents": [dict(zip(("token", "class", "code", "opened_ms"), row)) for row in con.execute(
                        "SELECT token,class,code,opened FROM ps_incidents WHERE closed IS NULL ORDER BY id")],
                    "unprotected": self._uncovered(con)}

    @staticmethod
    def _unclean_stops(con, after):
        """Runs that never recorded their end, each counted once where it was found out: at the next start,
        refused or not, or at the recovery before it."""
        found, running = 0, False
        for seq, kind, refused in con.execute("SELECT seq,kind,json_extract(detail,'$.recovery_required') FROM ps_events"
                                              " WHERE kind LIKE 'SERVICE_%' ORDER BY seq"):
            found += running and kind in ("SERVICE_STARTED", "SERVICE_RECOVERED") and seq > after
            running = kind == "SERVICE_STARTED" and not refused  # a refused start does nothing, so it cannot crash
        return found

    def _uncovered(self, con):
        """Shares whose stop loss, take profit, trailing stop or hedge cannot act now, and why."""
        rows = [{"why": "INCIDENT", **row} for row in self._exposed(con)]
        # A hedge has its own outcome: an incident there stops its purchases, whatever the state of the parent's.
        hedges = {parent: "HEDGE_INCIDENT" for parent, in con.execute(
            "SELECT h.parent FROM ps_hedges h JOIN ps_strategies s ON s.id=h.strategy"
            " JOIN ps_incidents i ON i.token=s.token AND i.closed IS NULL")}
        hedges |= dict.fromkeys(self._idle_hedges(con), "HEDGE_NOT_RUNNING")
        for name, token, quantity, state in con.execute("SELECT id,token,qty,state FROM ps_strategies WHERE qty!='0' ORDER BY id"):
            if state == "STOPPED" or name in hedges:
                rows.append({"why": "STOPPED" if state == "STOPPED" else hedges[name],
                             "strategy": name, "token": token, "quantity": quantity})
        return rows

    @staticmethod
    def _idle_hedges(con):
        return {parent for parent, in con.execute(
            "SELECT h.parent FROM ps_hedges h JOIN ps_strategies s ON s.id=h.strategy WHERE s.state!='RUNNING'")}

    def digest_seen(self, client, through, history):
        """The client has the summary up to this event of this history: the next one starts after it. It never goes back.

        A confirmation that arrives after a restore is refused: the same numbers are now of events that nobody has seen."""
        if type(through) is not int or through < 0:
            raise EngineError("ENGINE_PAGE")
        with self._ledger._connect() as con:
            if history != self._history_id(con):
                raise EngineError("ENGINE_HISTORY")
            if through > con.execute("SELECT coalesce(max(seq),0) FROM ps_events").fetchone()[0]:
                raise EngineError("ENGINE_PAGE")
            con.execute("INSERT INTO ps_digests VALUES (?,?) ON CONFLICT(client) DO UPDATE SET seq=max(seq,excluded.seq)", (client, through))
            return {"after": con.execute("SELECT seq FROM ps_digests WHERE client=?", (client,)).fetchone()[0]}

    def undelivered(self, *, wait_s=_NOTICE_READ_S):
        """Notices not yet confirmed with delivered(); a crash in between repeats them, never loses them."""
        with self._ledger._connect(wait_s=max(wait_s, _NOTICE_READ_S)) as con:
            last = con.execute("SELECT seq FROM ps_delivered").fetchone() or (0,)
            history = self._history_id(con)
            return [row | {"history": history} for row in self._events(con, last[0], 100, True, *self._chosen(con))]

    def delivered(self, seq, *, wait_s=_NOTICE_CONFIRM_S):
        with self._ledger._connect(wait_s=max(wait_s, _NOTICE_CONFIRM_S)) as con:
            con.execute("INSERT INTO ps_delivered VALUES (1,?) ON CONFLICT(id) DO UPDATE SET seq=max(seq,excluded.seq)", (seq,))

    def events(self, *, after=0, limit=100, notices=False, history=None):
        """Recorded facts after a number. With the history it was read in, a ledger put back meanwhile is refused, not skipped over."""
        if type(after) is not int or after < 0 or type(limit) is not int or not 1 <= limit <= 100 or type(notices) is not bool:
            raise EngineError("ENGINE_PAGE")
        with self._ledger._connect() as con:
            if history not in (None, self._history_id(con)):
                raise EngineError("ENGINE_HISTORY")
            return self._events(con, after, limit, notices)

    # Notices ------------------------------------------------------------

    def choose_notices(self, *, now_ms, mute=(), summary=None):
        """Which ordinary notices are not delivered, and how often a summary is written: DAILY, WEEKLY or never. It replaces the choice before.

        Everything stays in the history. What was written while a kind was off is not delivered when it is on again."""
        if (type(mute) not in (list, tuple) or any(type(kind) is not str for kind in mute) or len(set(mute)) != len(mute)
                or not set(mute) <= set(_NOTICES) - set(_CRITICAL) or summary not in (None, "DAILY", "WEEKLY")):
            raise EngineError("ENGINE_NOTICES")
        now_ms = _ts(now_ms)
        with self._ledger._connect() as con:
            old, last = self._choice(con), con.execute("SELECT coalesce(max(seq),0) FROM ps_events").fetchone()[0]
            spec = {"mute": sorted(mute), "from": old["from"] | dict.fromkeys(set(old["mute"]) - set(mute), last), "summary": summary,
                    # The first summary starts from the choice, and a change of the rest does not move the next one.
                    "since_ms": old["since_ms"] if summary == old["summary"] else now_ms}
            con.execute("INSERT INTO ps_choice VALUES (1,?) ON CONFLICT(id) DO UPDATE SET spec=excluded.spec", (_json(spec),))
            self._event(con, None, now_ms, "NOTICES_CHOSEN", detail={"mute": spec["mute"], "summary": summary})

    @staticmethod
    def _choice(con):
        found = con.execute("SELECT spec FROM ps_choice").fetchone()
        return json.loads(found[0]) if found else {"mute": [], "from": {}, "summary": None, "since_ms": None}

    def _chosen(self, con):
        choice = self._choice(con)
        return (f" AND ({_IS_CRITICAL} OR kind NOT IN (SELECT value FROM json_each(?)) AND seq>coalesce((SELECT value FROM json_each(?) WHERE key=kind),0))",
                (_json(choice["mute"]), _json(choice["from"])))

    @staticmethod
    def _history_id(con):
        """Which history the numbers belong to: a ledger put back from a copy starts another one, even when it has grown past the old numbers."""
        return con.execute("SELECT born FROM ps_history").fetchone()[0]

    def notifications(self, *, after=0, history=None, limit=100, level=None, kinds=None, strategy=None, from_ms=None, to_ms=None, chosen=False):
        """The history of the notices, oldest first. A reader that asks again with after=cursor and the same history loses and
        repeats nothing, also after it was away or the program was restarted. After a restore the answer says `reset` and starts again."""
        if (type(after) is not int or after < 0 or type(limit) is not int or not 1 <= limit <= 100 or type(chosen) is not bool
                or type(history) not in (str, type(None)) or level not in (None, "CRITICAL", "ORDINARY")):
            raise EngineError("ENGINE_PAGE")
        if after and history is None:
            raise EngineError("ENGINE_HISTORY")  # a number alone may be of a ledger that was replaced
        if kinds is not None and (type(kinds) not in (list, tuple) or not kinds or any(type(kind) is not str or kind not in _NOTICES for kind in kinds)):
            raise EngineError("ENGINE_NOTICES")
        where, values = "", []
        if kinds is not None:
            where, values = " AND kind IN (SELECT value FROM json_each(?))", [_json(list(kinds))]
        if level is not None:
            where += " AND " + ("" if level == "CRITICAL" else "NOT ") + f"coalesce({_IS_CRITICAL},0)"
        for text, value in (("strategy=?", strategy), ("stamp>=?", from_ms), ("stamp<?", to_ms)):
            if value is not None:
                where, values = where + " AND " + text, [*values, identifier(value) if text == "strategy=?" else _ts(value)]
        with self._ledger._connect() as con:
            if chosen:
                more, others = self._chosen(con)
                where, values = where + more, [*values, *others]
            last, now = con.execute("SELECT coalesce(max(seq),0) FROM ps_events").fetchone()[0], self._history_id(con)
            reset = history not in (None, now)
            after = 0 if reset else after
            if after > last:
                raise EngineError("ENGINE_PAGE")
            rows = self._events(con, after, limit + 1, True, where, values)
            critical = {seq for seq, in con.execute(f"SELECT seq FROM ps_events WHERE seq IN (SELECT value FROM json_each(?)) AND {_IS_CRITICAL}",
                                                    (_json([row["seq"] for row in rows]),))}
            page = [row | {"level": "CRITICAL" if row["seq"] in critical else "ORDINARY"} for row in rows[:limit]]
            return {"notifications": page, "cursor": page[-1]["seq"] if len(rows) > limit else last, "more": len(rows) > limit, "history": now, "reset": reset,
                    "choice": {name: value for name, value in self._choice(con).items() if name in ("mute", "summary")}}

    def summarize(self, *, now_ms):
        """Write the summary of the days (UTC) or weeks that have ended since the last one, if the operator asked for it; one also after a long absence."""
        now_ms = _ts(now_ms)
        with self._ledger._connect() as con:
            choice = self._choice(con)
            if choice["summary"] is None:
                return False
            until = _since(None if choice["summary"] == "DAILY" else "max_weekly_loss", now_ms)
            last = con.execute("SELECT max(json_extract(detail,'$.to_ms')) FROM ps_events WHERE kind='SUMMARY'").fetchone()[0]
            since = max(choice["since_ms"], last or 0)
            if since >= until:
                return False
            counts = dict(con.execute("SELECT kind,count(*) FROM ps_events WHERE stamp>=? AND stamp<? GROUP BY kind ORDER BY kind", (since, until)))
        total = self.results(from_ms=since, to_ms=until)["total"]
        with self._ledger._connect() as con:
            self._event(con, None, now_ms, "SUMMARY", detail={
                "from_ms": since, "to_ms": until, **{name: total[name] for name in ("realized_net", "fees", "positions", "won", "lost", "even", "void")},
                "not_executed": counts.get("NOT_EXECUTED", 0), "incidents": counts.get("INCIDENT_OPENED", 0), "denied": counts.get("FEED_DENIED", 0)})
        return True

    @staticmethod
    def _events(con, after, limit, notices, where="", values=()):
        kinds = (" AND kind IN (%s)" % ",".join("?" * len(_NOTICES)) if notices else "") + where
        return [{"seq": seq, "strategy": strategy, "at_ms": stamp, "kind": kind, "receipt": receipt,
                     **json.loads(detail)} for seq, strategy, stamp, kind, receipt, detail in con.execute(
                         f"SELECT * FROM ps_events WHERE seq>?{kinds} ORDER BY seq LIMIT ?",
                         (after, *(_NOTICES if notices else ()), *values, limit))]

    # Internals ----------------------------------------------------------

    def _ready(self, con):
        halted, halts = con.execute("SELECT halted,halts FROM ps_engine").fetchone()
        return not halted and self._armed == halts

    @staticmethod
    def _allowance(spec, realized):
        """Losses use the budget up; profits stay in the account as free cash, but for the share to reinvest."""
        realized = Fraction(realized)
        return _decimal(spec["budget"]) + (realized if realized < 0 else realized * _decimal(spec.get("reinvest") or "0"))

    @staticmethod
    def _intent(token, side, quantity, limit=_LOWEST):
        return _digest([token, side, str(quantity), str(limit)])

    def _replay(self, con):
        """Rebuild every strategy's account from its own receipts; run when opened, changed or reported."""
        accounts = self._accounts(con)
        for strategy, *stored in con.execute("SELECT id,qty,basis,realized,fees FROM ps_strategies"):
            if [Fraction(value) for value in stored] != accounts[strategy]:
                raise EngineError("ENGINE_RECONCILIATION")
        self._reconcile(con)
        return accounts

    @staticmethod
    def _accounts(con, through=2**63 - 1):
        """{strategy: [quantity, basis, realized, fees]} as they were after one event."""
        accounts, tokens = {}, {}
        for strategy, token in con.execute("SELECT id,token FROM ps_strategies"):
            accounts[strategy], tokens[strategy] = [_ZERO] * 4, token
        for strategy, payload in con.execute("SELECT e.strategy,r.payload FROM ps_events e JOIN receipts r"
                                             " ON r.seq=e.receipt WHERE e.seq<=? ORDER BY e.seq", (through,)):
            receipt = json.loads(payload)
            if receipt["side"] == "SETTLE":  # one receipt closes the market for every strategy
                PaperStrategyEngine._post_result(
                    [accounts[name] for name, token in tokens.items() if token == receipt["token"]], receipt)
                continue
            filled, gross, fee = (Fraction(receipt[name]) for name in ("quantity", "gross", "fee"))
            account = accounts.get(strategy)
            if account is None or receipt["side"] == "SELL" and filled > account[0]:
                raise EngineError("ENGINE_RECONCILIATION")
            PaperStrategyEngine._post(account, receipt["side"], filled, gross, fee)
        return accounts

    @staticmethod
    def _post_result(accounts, receipt):
        """A void market gives the cost back: the ledger's average one, shared out by what each strategy paid."""
        cost = sum((account[1] for account in accounts), _ZERO)
        back = Fraction(receipt["gross"]) / cost if cost else _ZERO
        for account in accounts:
            account[2] += (account[1] * back if receipt["payout"] is None else account[0] * Fraction(receipt["payout"])) - account[1]
            account[0] = account[1] = _ZERO

    @staticmethod
    def _post(account, side, filled, gross, fee):
        """account: quantity, basis, realized, fees."""
        if side == "BUY":
            account[0] += filled
            account[1] += gross + fee
        elif filled:
            released = account[1] * filled / account[0]
            account[0] -= filled
            account[1] -= released
            account[2] += gross - fee - released
        account[3] += fee

    def _reconcile(self, con):
        """Strategy accounts must add up to the ledger, or nothing continues."""
        held, spent = {}, _ZERO
        for token, qty, basis, realized in con.execute("SELECT token,qty,basis,realized FROM ps_strategies"):
            held[token] = held.get(token, _ZERO) + Fraction(qty)
            spent += Fraction(basis) - Fraction(realized)
        stored = {token: Fraction(qty) for token, qty in con.execute("SELECT token,qty FROM positions")}
        orphan = con.execute("SELECT 1 FROM receipts r LEFT JOIN ps_events e ON e.receipt=r.seq"
                             " WHERE e.receipt IS NULL LIMIT 1").fetchone()
        if (orphan or {k: v for k, v in held.items() if v} != stored
                or self._ledger.initial - spent != self._ledger._wallet(con)[0]):
            raise EngineError("ENGINE_RECONCILIATION")
        if self._together:
            self._together.costs[self._ledger.account] = self._open_cost(con)

    def _book(self, snapshot, token, now_ms):
        # The local clock domain is smaller than the shared _ts domain.
        _book_clock(snapshot, now_ms)
        return snapshot.normalized(token, now_ms=now_ms, freshness_ms=self._ledger.freshness)

    @staticmethod
    def _fields(bids, asks, at):
        """A missing side stays missing, so its rules are UNKNOWN; never a zero."""
        values = {}
        if bids:
            values |= {"bid_micros": bids[0][0] * 10**6, "bid_probability": bids[0][0], "bid_qty": bids[0][1],
                       "bid_depth": sum(quantity for _, quantity in bids)}
        if asks:
            values |= {"ask_micros": asks[0][0] * 10**6, "ask_probability": asks[0][0], "ask_qty": asks[0][1],
                       "ask_depth": sum(quantity for _, quantity in asks)}
        if bids and asks:
            values["spread_micros"] = values["ask_micros"] - values["bid_micros"]
        exact = {}
        for name, value in values.items():
            scaled = value * 10**12
            if scaled.denominator == 1:  # otherwise not representable: left out, not rounded
                whole, part = divmod(scaled.numerator, 10**12)
                exact[name] = Observation(f"{whole}.{part:012d}", at)
        return exact

    @staticmethod
    def _game_fields(game):
        if game is None:
            return {}
        stamp, values = game
        at = _EPOCH + timedelta(milliseconds=stamp)
        return {name: Observation(value, at) for name, value in values.items() if name in GAME_FIELDS}

    def forget_prices(self, tokens):
        """The feed of these outcomes starts, or was interrupted: what the price was meanwhile is not known."""
        for token in tokens:
            self._prices.pop(token, None)

    def _changes(self, snapshot, bids, asks, now_ms):
        seen = self._prices.setdefault(snapshot.token, deque())
        if seen and now_ms < seen[-1][0]:
            seen.clear()  # the local clock went back
        now = {"bid": bids[0][0] if bids else None, "ask": asks[0][0] if asks else None}
        if not seen or seen[-1][1] != now:  # until the next one, the price is this
            seen.append((now_ms, now))
        while len(seen) > 1 and seen[1][0] <= now_ms - max(_WINDOWS.values()):
            seen.popleft()
        values, at = {}, _EPOCH + timedelta(milliseconds=snapshot.event_ms)
        past = reversed(seen)
        stamp, then = next(past)
        for window, length in _WINDOWS.items():  # from the shortest, so that the past is walked once
            while then and stamp > now_ms - length:
                stamp, then = next(past, (0, {}))
            if not then:
                break
            for side, price in now.items():
                if price and then.get(side):
                    millionths = round((price / then[side] - 1) * 10**8)
                    values[f"{side}_change_{window}"] = Observation(
                        f"{'-' * (millionths < 0)}{abs(millionths) // 10**6}.{abs(millionths) % 10**6:06d}", at)
        return values

    @staticmethod
    def _start_field(start, book_ms, now_ms):
        """Whole minutes, rounded down, so below zero once the published start has passed. A schedule has no age of its own
        next to a book: only the read of it can be too old."""
        if start is None or not 0 <= now_ms - start[0] <= START_MAX_AGE_S * 1000:
            return {}
        return {"minutes_to_start": Observation((start[1] - now_ms) // 60000, _EPOCH + timedelta(milliseconds=book_ms))}

    def wants_game(self, tokens):
        """Whether a running strategy on these outcomes has a condition on (the game being played, its start)."""
        with self._ledger._connect() as con:
            specs = [json.loads(spec) for token in tokens for spec, in con.execute(
                "SELECT spec FROM ps_strategies WHERE token=? AND state='RUNNING'", (token,))]
        return tuple(any(not {"hedge", "dutch"} & spec.keys() and (uses_game(spec["recipe"], fields, spec.get("off", ()))  # these have no rules
                                                  or spec.get("phase") and "minutes_to_start" in fields
                                                  or spec.get("stake_formula") and not term_fields(compile_term(spec["stake_formula"], RULE_FIELDS)).isdisjoint(fields))
                         for spec in specs)
                     for fields in (_LIVE_FIELDS, ("minutes_to_start",)))

    @staticmethod
    def _row(con, strategy):
        cursor = con.execute("SELECT * FROM ps_strategies WHERE id=?", (identifier(strategy),))
        found = cursor.fetchone()
        if found is None:
            raise EngineError("ENGINE_STRATEGY_UNKNOWN")
        return dict(zip((column[0] for column in cursor.description), found, strict=True))

    @staticmethod
    def _event(con, strategy, stamp, kind, receipt=None, detail=None):
        con.execute("INSERT INTO ps_events(strategy,stamp,kind,receipt,detail) VALUES (?,?,?,?,?)",
                    (strategy, stamp, kind, receipt, _json(detail or {})))
