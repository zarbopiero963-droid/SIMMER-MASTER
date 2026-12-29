"""H24 PAPER program: public feeds in, simulated fills in local ledgers out.

It has no order, signature, transfer or listener. Every provider call is a
public GET, or the public Polymarket market socket; only with --sx-read-env the
order book of SX Bet is asked for with that read key, the one credential it can
hold. It needs no AI client: an operator edits strategies with the same command line.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from datetime import datetime, timezone
from decimal import Decimal
import fcntl
from fractions import Fraction
from itertools import product
import json
import os
from pathlib import Path
import re
import signal
import sqlite3
import sys
from threading import Event, Thread
import time

from .execution.paper import PaperLedger, PollEvidence, Snapshot
from .multiprovider import polymarket_public as poly
from .multiprovider.kalshi_game import KalshiGameRead, production_get as kalshi_game_get
from .multiprovider.kalshi_public import ReadError as KalshiReadError
from .multiprovider.polymarket_market_stream import (
    FeedDenied, FeedError, FeedRateLimited, MarketFeed, _checked, _refused, find_market, now_ms, open_market_socket, retire)
from .multiprovider.production_public import KalshiProductionPublicRead
from .multiprovider.production_public import ReadError as ProductionReadError
from .multiprovider.public_read_limits import RateLimitedGET
from .multiprovider.sx_paper_read import SXPaperRead, load_key
from .ops.host_memory import host_memory_counters
from .storage.journal import private_dir
from .strategy_paper import _NOTICE_CONFIRM_S, ACCOUNT, DENIALS, GAME_MAX_AGE_S, SETTINGS, START_MAX_AGE_S, EngineError, OpenCost, PaperStrategyEngine
from . import strategy_paper_leagues as leagues
from .strategy_paper_backup import BackupError, backup, backup_and_prune, due, made_lately, restore, unfinished

_READ_ERRORS = (poly.ReadError, KalshiReadError, ProductionReadError)
_GAME_EVERY_S, _GAME_PAUSE_S = 15, 0.5  # for one market; between two markets
_START_RETRY_S = 60  # Kalshi: after a read that failed; the channel is one for all the games
_START_EVERY_S = 300  # Kalshi: a route of its own for something that rarely changes
_GAME_AHEAD_MS = 5000  # how far ahead of this clock the time of the provider can be
_GAME_NOTE_EVERY_S = 600  # the same reason, for one market
_CLOCK_JUMP_S = 5  # more than this between the two clocks of this machine is a jump
_PRICE_GAP_S = 60  # a price not known for longer than this interrupts its history
_CONFIRM_EVERY_S = 60  # a book that does not move, while something is held
_RESULT_EVERY_S, _RATE_PAUSE_S, _MAX_PAUSE_S, _MAX_FILE = 60, 300, 300, 256 * 1024
_SELECT_EVERY_S = 600
_LIST_EVERY_S, _LIST_RETRY_S = 24 * 3600, 900  # the competitions of a provider: after a good read; after a failed one
_PAGE_PAUSE_S = 1  # between two pages: the feeds of the same provider use one channel
_ADD_AT_ONCE = 5  # markets added in one go: feeds and protections wait meanwhile
_PAGES = 10  # of 200 events for one series: beyond this the choice would be made on a part of them
_SX_PAGES = 50  # of 100 markets: one competition has every line of every game
_TAG, _TYPE = re.compile(r"[1-9][0-9]{0,18}"), re.compile(r"[a-z0-9_]{1,64}")
_SERIES, _LABEL = re.compile(r"[A-Za-z0-9_.-]{1,64}"), re.compile(r"[^\x00-\x1f\x7f]{1,200}")
_EVENT, _CONDITION = re.compile(r"[A-Za-z0-9_.-]{1,128}"), re.compile(r"0x[0-9a-f]{64}")
_HASH, _NUMBER = re.compile(r"0x[0-9a-f]{64}"), re.compile(r"0|[1-9][0-9]{0,8}")
_DOWN_AFTER = 10  # refused books in a row
_NOTICE_WAIT_S = 2
_CONFIG = {"version", "mode", "root", "poll_ms", "accounts"}
_COPIES = {"folder", "every_hours", "keep"}
_COPY_AGAIN_S = 900  # after a copy that failed
_ACCOUNT = {"account", "provider", "opening_cash", "fee_rate", "freshness_ms"}
EXIT_TEMPORARY, EXIT_CONFIG, EXIT_ACCOUNTING, EXIT_RUNNING = 1, 2, 3, 4


class ServiceError(ValueError):
    """Fixed diagnostics only."""


def _busy(exc):
    """Another process holds the ledger for a moment: nothing is wrong with it."""
    return isinstance(exc, sqlite3.OperationalError) and (getattr(exc, "sqlite_errorcode", 0) & 0xFF) in (
        sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)


class AccountingStopped(RuntimeError):
    """The ledger cannot be trusted or written: nothing may continue."""


def classify(exc):
    """(incident class, code) of a feed failure. What is unknown is never treated as harmless for entries."""
    if isinstance(exc, _READ_ERRORS):
        code, status = "REST_UNVERIFIED" if exc.detail == "TLS_UNVERIFIED" else exc.code, exc.http_status
    elif isinstance(exc, FeedError):
        code, status = str(exc), getattr(exc, "http_status", None)
    else:
        return "TEMPORARY", "UNEXPECTED_" + type(exc).__name__.upper()
    if status == 429 or isinstance(exc, FeedRateLimited):
        return "RATE_LIMITED", code
    if status == 401:
        return "REVOKED", code
    if status == 403 or code in ("HANDSHAKE_UNVERIFIED", "REST_UNVERIFIED"):
        return "REFUSED", code
    if status == 451 or isinstance(exc, FeedDenied) and code != "CLOCK_ROLLBACK":
        return "PERMANENT", code
    return "TEMPORARY", code


# Provider adapters -------------------------------------------------------

class _Source:
    """One market. run() returns when every watched outcome has its final result."""

    def __init__(self, service, engine, reference, freshness_ms):
        self.service, self.engine, self.reference, self.freshness = service, engine, reference, freshness_ms
        self.tokens, self.told, self.asked, self.noted = {}, False, 0, None
        self.streak = Counter()  # outcome -> refused books in a row
        self.good = set()  # outcomes that work while another one keeps the market down
        self.trouble, self.recorded = None, None  # incident to record, and the one already recorded
        self.game = None  # what the provider last told of the game, if a rule asks for it
        self.known = {}  # outcome -> last moment this feed knew its price, on the steady clock and on the local one
        self.start = None  # (when it was read, published start of the game), likewise
        self.gameless, self.game_notes = set(), {}  # why something is missing, already recorded; code -> when it was last recorded
        self.view = {"state": "STARTING", "code": None, "accepted": 0, "refused": 0, "restarts": 0, "last_ok_ms": None,
                     "incident": None, "next_try_ms": None}

    def _report(self):
        """The ledger must know of the trouble before any later book is offered to it."""
        if self.trouble != self.recorded:
            kind, code = self.trouble
            self.service.guard(self.engine.incident, sorted(self.tokens), kind, code=code, now_ms=self.service.clock())
            self.recorded = self.trouble

    def _state(self, state, code=None, *, incident="TEMPORARY", retry_ms=None):
        """Change state; a change between working and not working is also recorded."""
        self.view.update(state=state, code=code, next_try_ms=retry_ms)
        if self.good:  # their incident may be closed by now: this trouble is new for them, also when it has the same name
            self.good, self.recorded = set(), None
        if state in ("DOWN", "DENIED", "WAITING", "CLOSED"):
            self.trouble, self.view["incident"] = (incident, code), incident
            with suppress(FeedError):  # a busy ledger: recorded before the next book
                self._report()
        elif state in ("UP", "SETTLED"):
            self.trouble = self.recorded = self.view["incident"] = None
        kind = {"UP": "FEED_UP", "DOWN": "FEED_DOWN", "DENIED": "FEED_DENIED"}.get(state)
        if kind and kind != self.noted:
            self.noted = kind
            with suppress(FeedError):  # a busy ledger only loses this note
                self.service.guard(self.engine.note, kind, now_ms=self.service.clock(), market=self.name(), code=code)

    def _refuse(self, code, token=None):
        self.view["refused"] += 1
        self.view["code"] = code
        tokens = list(self.tokens) if token is None else [token]  # None: the whole market
        self.streak.update(tokens)
        if any(self.streak[token] == _DOWN_AFTER for token in tokens):
            self._state("DOWN", code)

    def _after_silence(self, token):
        """Now, on both clocks: a machine that slept, or whose clock jumped, may show it on one only."""
        now, limit = (time.monotonic(), self.service.clock() / 1000), max(_PRICE_GAP_S, 3 * self.service.poll)
        steady, local = (new - old for new, old in zip(now, self.known.get(token, (-limit, 0)), strict=True))
        if steady >= limit or abs(local - steady) > _CLOCK_JUMP_S:
            self.engine.forget_prices([token])  # the first book, or the first after a silence
        return now

    def _offer(self, snapshot):
        now = self.service.clock()
        self._report()
        moment = self._after_silence(snapshot.token)
        if self.service.guard(self.engine.behind, snapshot.token, snapshot.event_ms):
            self.view["refused"] += 1
            return self._state("DOWN", "BOOK_OLDER_THAN_LAST")  # typically the local clock went back
        self.service.guard(self.engine.serve_cashouts, snapshot, now_ms=now)
        status = self.service.guard(self.engine.step, snapshot, now_ms=now, game=self.game, start=self.start)["status"]
        if status == "NO_QUALIFIED_BOOK":
            return self._refuse(status, snapshot.token)
        self.streak[snapshot.token] = 0
        self.known[snapshot.token] = moment
        self.view["accepted"] += 1
        self.view["last_ok_ms"] = now
        if any(self.streak[token] >= _DOWN_AFTER for token in self.tokens):
            self.good.add(snapshot.token)
            return  # a good book of one outcome says nothing about the other
        self._state("UP", None if status == "EVALUATED" else status)

    def _unavailable_observation(self, token, reason):
        # Before the first observation, do not claim an incident for a
        # holding-free initialization. Existing holdings must be reported.
        if (self.view["state"] in ("UP", "WAITING") or self.view["state"] == "STARTING"
                and self.service.guard(self.engine.has_holdings, token)):
            self._state("WAITING", reason)
        elif token in self.good:
            self._state("DOWN", reason)
        else:
            self.view["code"] = reason

    def _settle(self, payouts, evidence):
        """payouts: token -> exact decimal text, or None when the stake is given back; only from an explicit final result."""
        # An outcome nobody follows any more goes first: once the others are settled this market is not asked again.
        left = [token for token in payouts if token not in self.tokens and self.service.guard(self.engine.has_incident, token)]
        for token in (*left, *self.tokens):
            self.service.guard(self.engine.settle, token, outcome="VOID" if payouts[token] is None else "RESOLVED", payout=payouts[token],
                               evidence_id=evidence, now_ms=self.service.clock())
        self._state("SETTLED")

    def _unusable(self):
        """A final market without a result we can apply: hold the position, tell the operator."""
        if not self.told:
            self.told = True
            self.service.guard(self.engine.note, "RESULT_UNUSABLE", now_ms=self.service.clock(), market=self.name())
        self._state("CLOSED", "RESULT_UNUSABLE", incident="TEMPORARY")

    async def _follow_game(self):
        """On its own: a slow answer about the game never keeps a book, or a protection, waiting."""
        while True:
            try:
                await self._ask_game()
            except FeedDenied:
                raise
            except FeedError:
                pass  # ledger busy: at the next round
            await asyncio.sleep(_GAME_EVERY_S)

    async def _ask_game(self):
        """The game is a further channel: when it fails the prices go on, and the rules that need it wait."""
        live, start = self.service.guard(self.engine.wants_game, list(self.tokens))
        self.game, self.start = self.game if live else None, self.start if start else None
        if not live and not start:
            return
        codes = set()  # why something asked for is missing
        async with self.service.game_turn:  # one at a time for the whole program
            told = await self._game_or_start(live, start, codes)
            await asyncio.sleep(_GAME_PAUSE_S)
        if type(told) is str:
            codes.add(told)
        self.game = None if type(told) is str else told
        if codes or told is not None or start:
            self.gameless &= codes
        for code in sorted(codes - self.gameless):
            if time.monotonic() - self.game_notes.get(code, -_GAME_NOTE_EVERY_S) >= _GAME_NOTE_EVERY_S:
                self.service.guard(self.engine.note, "GAME_UNAVAILABLE", now_ms=self.service.clock(), market=self.name(), code=code)
                self.gameless.add(code)
                self.game_notes[code] = time.monotonic()

    @staticmethod
    async def _asked(read, codes):
        """The answer, or None and its code: one read that fails does not take the others with it. A refusal still ends the feed."""
        try:
            return await read
        except _READ_ERRORS as exc:
            _refused(exc)
            codes.add(exc.code)

    @property
    def game_seen(self):
        """The newest time the provider told of this game. Of the program, not of one feed: a feed is opened again."""
        return self.service.game_seen.get((type(self), self.name()), 0)

    def _newer(self, updated):
        """Whether an answer of this time (0: not told) can be believed after those already seen; None when its time is to come."""
        if updated > self.service.clock() + _GAME_AHEAD_MS:
            return None  # and not remembered: it would hide the right ones that follow
        if 0 < updated < self.game_seen:
            return False  # what it says, the start too, is no longer true
        self.service.game_seen[type(self), self.name()] = max(self.game_seen, updated)
        return True

    def _tell_start(self, begun, starts, updated):
        # Without a time, after one that had it, it could be an old one.
        self.start = None if starts is None or self.game_seen and not updated else (begun, starts)

    def _no_start(self):
        return self.start is None or self.service.clock() - self.start[0] > START_MAX_AGE_S * 1000

    @staticmethod
    def _values(minute, score):
        values = {} if minute is None else {"game_minute": minute}
        if score is not None:
            home, away = score
            values |= {"goals_home": home, "goals_away": away, "goals_total": home + away, "goals_difference": home - away}
        return values

    def _finish(self, *tasks, denial=None):
        """What a channel said while it was being closed: a refusal is kept, an accounting error stops the program."""
        failures = [task.exception() for task in tasks if task.done() and not task.cancelled()]
        failure = denial or next((exc for exc in failures if isinstance(exc, FeedDenied)), None)
        if isinstance(failure, FeedDenied):
            incident, code = classify(failure)
            if incident in DENIALS and self.trouble != (incident, code):
                self._state("DENIED", code, incident=incident)
        for exc in failures:  # whatever else ended the feed
            if isinstance(exc, AccountingStopped):
                raise exc

    @staticmethod
    def _filters(value, needed, optional, lists):
        """The filters common to every provider, and lists of distinct texts: {name: (most, form)}."""
        def texts(name, top, form):
            rows = value[name]
            return type(rows) is list and 1 <= len(rows) <= top and len(set(rows)) == len(rows) and all(map(form.fullmatch, rows))
        needed = needed | {"side", "from_h", "within_h", "start"}
        try:
            good = (needed <= set(value) <= needed | optional and all(texts(name, *lists[name]) for name in lists if name in value)
                    and value["side"] in ("yes", "no") and type(value["start"]) is bool
                    and all(type(value[name]) is int for name in ("from_h", "within_h"))
                    and 0 <= value["from_h"] < value["within_h"] <= 24 * 60
                    and ("min_volume_24h" not in value or type(value["min_volume_24h"]) is int and 1 <= value["min_volume_24h"] <= 10**12))
        except TypeError:
            good = False
        if not good:
            raise ServiceError("INVALID_SELECTION")
        return value


def _excluded(selection, codes, names):
    """Whether the market is one not wanted, by code or by name; also when a name to compare is not published.

    Capitals and spaces do not count: a filter that fails here adds what was not wanted."""
    def plain(texts):
        return {" ".join((text or "").split()).casefold() for text in texts}
    names = plain(names)
    unwanted = selection.get("exclude_outcomes")
    return not plain(codes).isdisjoint(plain(selection.get("exclude", ()))) or unwanted is not None and (
        "" in names or not names.isdisjoint(plain(unwanted)))


class PolymarketSource(_Source):
    """Two channels: the socket book must equal an independent REST read (U39)."""

    confirmed = {}  # outcome -> when REST last gave the same book

    async def _read_game(self):
        rest = self.service.readers.get("POLYMARKET_GAME", self.service.readers["POLYMARKET"])
        return (await asyncio.to_thread(rest.read, "game", version=self.reference["protocol_version"],
                                        condition=self.reference["condition"])).data

    async def _game_or_start(self, live, start, codes):
        begun, told = self.service.clock(), None
        seen = await self._asked(self._read_game(), codes)
        if seen is not None:
            updated = seen["updated_ms"] or 0
            newer = self._newer(updated)
            if newer:
                if start:
                    self._tell_start(begun, seen["starts_ms"], updated)
                told = self._tell_game(seen) if live else None
            else:
                told = self.game if newer is False else "GAME_TIME_AHEAD"
        if start and self._no_start():
            codes.add("START_UNKNOWN")
        return told

    def _tell_game(self, seen):
        for refused, code in (("soccer" not in seen["tags"], "SPORT_UNSUPPORTED"),  # elsewhere order and clock are not proved
                              (not seen["live"], "GAME_NOT_LIVE"), (seen["period"] is None, "GAME_PERIOD_UNSUPPORTED"),
                              (seen["updated_ms"] is None, "GAME_TIME_UNKNOWN"),
                              (self.service.clock() - self.game_seen > GAME_MAX_AGE_S * 1000, "GAME_TOO_OLD")):
            if refused:
                return code
        return seen["updated_ms"], self._values(seen["elapsed"], seen["score"])

    def name(self):
        return self.reference["condition"]

    @staticmethod
    def check(token, reference):
        """The reference in its one canonical form, or an error."""
        if (type(reference) is not dict or set(reference) != {"condition", "protocol_version"}
                or reference["protocol_version"] not in ("v1", "v2")):
            raise ServiceError("INVALID_MARKET")
        poly._asset(token)
        return reference | {"condition": poly._bytes32(reference["condition"])}

    @staticmethod
    def check_selection(value):
        """Only what the provider publishes: league tag, type of sports market, start of the game and names of the outcomes."""
        _Source._filters(value, {"tags", "types"}, {"outcomes", "exclude", "exclude_outcomes"}, {
            "tags": (20, _TAG), "types": (20, _TYPE), "outcomes": (50, _LABEL),
            "exclude": (200, _CONDITION), "exclude_outcomes": (50, _LABEL)})
        if len(value["tags"]) * len(value["types"]) > 20:  # each pair is read by itself, on the channel of the feeds
            raise ServiceError("INVALID_SELECTION")
        return value

    @staticmethod
    def select(rest, selection, *, now, leave=lambda: False):
        """(markets in order of start, counts of those left out), as for Kalshi: nothing is guessed.

        The start is the one of the market, and its event must publish the same."""
        games, leagues, left, begun = {}, {}, Counter(), False
        for version, tag, kind in product(("v1", "v2"), selection["tags"], selection["types"]):
            cursor = None
            for _ in range(_PAGES):
                if begun and leave():
                    raise ServiceError("SELECTION_STOPPED")
                begun = True
                page = rest.read("games", version=version, tag=tag, type=kind, limit=100, **({} if cursor is None else {"cursor": cursor}))
                games.update(((version, row.get("conditionId"), row["id"]), row) for row in page.data["games"])
                for row in page.data["games"]:
                    leagues.setdefault(row.get("conditionId"), set()).add(tag)
                cursor = page.cursor
                if cursor is None:
                    break
            else:
                raise ServiceError("SELECTION_TOO_WIDE")
        found, named, unwanted = [], selection.get("outcomes"), set()
        for (_, condition, _), row in games.items():
            if "market" in row:
                labels, title = row["outcomeLabels"], (row.get("groupItemTitle") or "").strip()
                # Between Yes and No the only name is the title; between two names, each of them.
                if _excluded(selection, {condition}, {title} if set(labels) == {"Yes", "No"} else {*labels, title or labels[0]}):
                    unwanted.add(condition)  # on both protocols, whatever name the other one publishes
        for (version, condition, _), row in games.items():
            begins, labels = row["starts_ms"], row.get("outcomeLabels", ())
            if begins is None or row["event_starts_ms"] != (begins,):
                left["NO_SINGLE_START"] += 1
                continue
            if not now + selection["from_h"] * 3600000 < begins <= now + selection["within_h"] * 3600000:
                left["TIME"] += 1
                continue
            if "market" not in row or any(row.get(name) is not True for name in ("active", "enableOrderBook", "acceptingOrders")) or (
                    row.get("closed") is not False):
                left["NOT_ACTIVE"] += 1
                continue
            if condition in unwanted:
                left["EXCLUDED"] += 1
                continue
            if set(labels) == {"Yes", "No"}:
                first = labels.index("Yes") if named is None or row.get("groupItemTitle") in named else None
            else:  # two names, such as two players: only a filter can say which one is meant
                first = next((n for n in (0, 1) if labels[n] in (named or ()) and labels[1 - n] not in named), None)
            if first is None:
                left["OUTCOME"] += 1
                continue
            found.append((begins, condition, version, row["outcomeAssetIds"][first if selection["side"] == "yes" else 1 - first]))
        return [(token, {"condition": condition, "protocol_version": version}, begins, tuple(sorted(leagues[condition])))
                for begins, condition, version, token in sorted(found)], left

    async def _result(self, assets):
        rest, condition = self.service.readers["POLYMARKET"], self.reference["condition"]
        data = await asyncio.to_thread(_checked, rest, "resolution", condition=condition)
        if data.get("condition_id") != condition:
            raise FeedError("CONDITION_MISMATCH")
        if data.get("state") != "RESOLVED":
            return False
        payouts = (data.get("record") or {}).get("payouts")
        if not payouts or sum(payouts) != 10**6:
            self._unusable()
            return False
        self._settle({asset: format(Decimal(part).scaleb(-6), "f") for asset, part in zip(assets, payouts, strict=True)},
                     "poly-" + condition[2:])
        return True

    async def run(self):
        service, rest = self.service, self.service.readers["POLYMARKET"]
        row = await asyncio.to_thread(find_market, rest, self.reference["condition"], self.reference["protocol_version"])
        feed = MarketFeed(rest=rest, catalog_row=row, freshness_ms=self.freshness, clock=service.clock)
        if not set(self.tokens) <= set(feed.assets):
            raise FeedDenied("ASSET_MISMATCH")
        if await self._result(feed.assets):
            return
        checked, connection, self.confirmed = time.monotonic(), None, {}
        stream, game = asyncio.create_task(feed.run(service.open_socket)), asyncio.create_task(self._follow_game())
        try:
            while True:
                await asyncio.sleep(service.poll)
                if game.done():
                    game.result()
                if stream.done():
                    stream.result()
                    raise FeedError("STREAM_ENDED")
                if feed.rest_terminal_seen or feed.lifecycle or time.monotonic() - checked >= _RESULT_EVERY_S:
                    if await self._result(feed.assets):
                        return
                    checked = time.monotonic()
                if connection is not None and feed.generation is not connection:
                    self.view["restarts"] += 1
                    self._state("DOWN", "RECONNECTING")
                connection = feed.generation
                for asset in list(self.tokens):
                    state, book, _ = feed.snapshot_view(asset)
                    if book is None:
                        self._unavailable_observation(asset, state)
                    elif (service.guard(self.engine.wants, asset, book.stamp)
                          or time.monotonic() - self.confirmed.get(asset, 0) >= _CONFIRM_EVERY_S
                          and service.guard(self.engine.has_holdings, asset)):  # a silent socket must not blind a protection
                        try:
                            snapshot = await feed.paper_snapshot(asset)
                        except FeedDenied:
                            raise
                        except FeedError as exc:
                            self._refuse(str(exc), asset)
                        except poly.ReadError as exc:
                            _refused(exc)
                            self._refuse(exc.code, asset)
                        else:
                            self.confirmed[asset] = time.monotonic()
                            self._offer(snapshot)
                    else:
                        self.known[asset] = self._after_silence(asset)  # the stream still has the book already examined
        finally:
            try:
                try:
                    await retire(game)
                finally:
                    await retire(stream)
            finally:
                # The child can receive an explicit refusal just before the
                # outer task is cancelled, before the next polling iteration.
                # Preserve that diagnostic even when cancellation is re-raised.
                # A nested initialization task may have recorded its denial
                # while the stream itself propagated cancellation.
                self._finish(stream, game, denial=feed.retired_denial)


class _Polled(_Source):
    """Prices read again and again, and the game on its own."""

    async def run(self):
        game = asyncio.create_task(self._follow_game())
        try:
            await self._prices(game)
        finally:
            try:
                await retire(game)
            finally:
                self._finish(game)


class KalshiSource(_Polled):
    """One public channel without a book time: what two reads around a status read both offer."""

    event = milestone = None  # of this market; of its game
    game_clock, first_ms, clock_ms = None, 0, 0  # the furthest clock seen: since when it is watched, when it moved (0: not yet)
    read_ms = 0  # the read before
    told_ms, scores = 0, ()  # since when what is told is so; the scores seen at this clock, the last one is believed
    start_wait = 0  # when the start may be asked again, after a read that gave none to believe

    def name(self):
        return self.reference["ticker"]

    async def _read_game(self):
        """The provider gives no time of the data: what is known is when, between two reads, its clock moved."""
        begun, rest = self.service.clock(), self.service.readers["KALSHI_GAME"]
        if self.milestone is None:
            self.milestone, code = await asyncio.to_thread(rest.find, self.event)
            if code:
                return begun, {"code": code}
        return begun, await asyncio.to_thread(rest.read, self.milestone)

    async def _game_or_start(self, live, start, codes):
        """The start has a route of its own: an answer about one, or none, never hides the other."""
        if self.event is None:
            return None  # its market has not been read yet
        begun = self.service.clock()
        if start and (self.start is None or not 0 <= begun - self.start[0] < _START_EVERY_S * 1000) and not (
                0 < self.start_wait - begun <= _START_RETRY_S * 1000):
            found = await self._asked(asyncio.to_thread(self.service.readers["KALSHI_GAME"].starts, self.event), codes)
            newer = found and self._newer(found[1] or 0)
            if newer:
                self._tell_start(begun, *found)
            elif found and newer is None:
                codes.add("GAME_TIME_AHEAD")
            # The last one read, if any, is still believed for a while.
            self.start_wait = 0 if newer and self.start else begun + _START_RETRY_S * 1000
        if start and self._no_start():
            codes.add("START_UNKNOWN")
        seen = await self._asked(self._read_game(), codes) if live else None
        return None if seen is None else self._tell_game(seen, codes)

    def _tell_game(self, seen, codes):
        begun, facts = seen
        if facts["code"]:
            return facts["code"]
        before, self.read_ms = self.read_ms, begun  # of the usable ones: what was moving meanwhile is not known
        clock = facts["clock"]
        if self.game_clock is None or not 0 <= begun - before <= GAME_MAX_AGE_S * 1000:  # in between anything can have happened
            self.game_clock, self.clock_ms, self.first_ms = clock, 0, begun
            self.scores = (facts["score"],)
        elif clock > self.game_clock:
            self.game_clock, self.clock_ms = clock, before  # it moved after that read: never told as newer than it is
            self.told_ms, self.scores = before, (facts["score"],)
        elif clock == self.game_clock and facts["score"] is not None and facts["score"] not in self.scores:
            self.told_ms, self.scores = before, (*self.scores, facts["score"])  # a goal does not wait for the minute
        still = begun - (self.clock_ms or self.first_ms) > GAME_MAX_AGE_S * 1000
        if clock < self.game_clock:
            if still:
                self.game_clock = None  # the further one was wrong: start again
            return "GAME_TOO_OLD" if still else self.game
        if still:
            return "GAME_TOO_OLD"
        if not self.clock_ms:
            return None  # until it moves once
        score = facts["score"]
        if score is not None and score != self.scores[-1]:
            codes.add("GAME_SCORE_UNCERTAIN")  # one left within the same minute: an older page, or a goal taken back
            score = None
        return self.told_ms, self._values(facts["minute"], score)

    @staticmethod
    def check(token, reference):
        if type(reference) is not dict or set(reference) != {"ticker"} or type(reference["ticker"]) is not str:
            raise ServiceError("INVALID_MARKET")
        if token not in KalshiSource.pair(reference["ticker"]):
            raise ServiceError("INVALID_MARKET")
        return reference

    @staticmethod
    def pair(ticker):
        return "kalshi.yes." + ticker, "kalshi.no." + ticker

    @staticmethod
    def _sides(book):
        """The provider lists bids only: an ask is the opposite bid at one minus its price."""
        yes, no = ([(Decimal(p), format(Decimal(q), "f")) for p, q in book["orderbook_fp"][side]]
                   for side in ("yes_dollars", "no_dollars"))
        def bids(rows):
            return tuple((format(p, "f"), q) for p, q in rows)
        def asks(rows):
            return tuple((format(1 - p, "f"), q) for p, q in rows)
        return (bids(yes), asks(no)), (bids(no), asks(yes))

    def _result(self, market):
        payout = {"yes": Decimal(1), "no": Decimal(0)}.get(market.get("result"))
        stated = market.get("settlement_value_dollars")
        if payout is None or stated is not None and Decimal(stated) != payout:
            self._unusable()
            return False
        yes, no = self.pair(self.reference["ticker"])
        self._settle({yes: str(payout), no: str(1 - payout)}, "kalshi-result-" + ("yes" if payout else "no"))
        return True

    @staticmethod
    def check_selection(value):
        """Only what the provider publishes: series, milestone type and start, and the text of the YES outcome."""
        return _Source._filters(value, {"series"}, {"types", "outcomes", "exclude", "exclude_outcomes", "min_volume_24h"}, {
            "series": (20, _SERIES), "types": (50, _LABEL), "outcomes": (50, _LABEL),
            "exclude": (200, _EVENT), "exclude_outcomes": (50, _LABEL)})

    @staticmethod
    def select(rest, selection, *, now, leave=lambda: False):
        """(markets in order of start, counts of those left out). What is not published is left out, never guessed.

        The start is the one of the milestone the event is primary for; two different ones are no start, and
        neither is one next to a milestone without date or type. `leave` waits before a further page, or ends it.
        """
        starts, events, left, begun = {}, {}, Counter(), False
        for series in selection["series"]:
            cursor = None
            for _ in range(_PAGES):
                if begun and leave():
                    raise ServiceError("SELECTION_STOPPED")
                begun = True
                page = rest.read("GetEvents", series_ticker=series, status="open", limit=200, with_nested_markets=True,
                                 with_milestones=True, **({} if cursor is None else {"cursor": cursor}))
                events.update((row["event_ticker"], row) for row in page.data["events"])
                for row in page.data.get("milestones", ()):
                    whole = row.get("start_date") is not None and row.get("type") is not None
                    for ticker in row.get("primary_event_tickers", ()):
                        starts.setdefault(ticker, set()).add(
                            (datetime.fromisoformat(row["start_date"]), row["type"]) if whole else None)
                cursor = page.cursor
                if cursor is None:
                    break
            else:
                raise ServiceError("SELECTION_TOO_WIDE")
        found = []
        for ticker, event in events.items():
            known = starts.get(ticker, set())
            if len(known) != 1 or None in known:
                left["NO_SINGLE_START"] += 1
                continue
            (start, kind), = known
            begins = int(start.timestamp() * 1000)
            if "types" in selection and kind not in selection["types"]:
                left["TYPE"] += 1
            elif not now + selection["from_h"] * 3600000 < begins <= now + selection["within_h"] * 3600000:
                left["TIME"] += 1
            else:
                for market in event.get("markets", ()):
                    if market["market_type"] != "binary" or market["status"] != "active":
                        left["NOT_ACTIVE"] += 1
                    elif _excluded(selection, {ticker, market["ticker"]}, {market.get("yes_sub_title")}):
                        left["EXCLUDED"] += 1
                    elif "outcomes" in selection and market.get("yes_sub_title") not in selection["outcomes"]:
                        left["OUTCOME"] += 1
                    elif "min_volume_24h" in selection and (volume := market.get("volume_24h_fp")) is None:
                        left["VOLUME_UNKNOWN"] += 1
                    elif "min_volume_24h" in selection and Decimal(volume) < selection["min_volume_24h"]:
                        left["VOLUME"] += 1
                    else:
                        found.append((begins, market["ticker"], event["series_ticker"]))
        return [("kalshi." + selection["side"] + "." + ticker, {"ticker": ticker}, begins, (league,))
                for begins, ticker, league in sorted(found)], left

    async def _prices(self, game):
        service, ticker = self.service, self.reference["ticker"]
        rest = service.readers["KALSHI"]
        while True:
            pause = service.poll
            if game.done():
                game.result()
            try:
                begun = service.clock()
                first = (await asyncio.to_thread(rest.read, "GetMarketOrderbook", ticker=ticker)).data
                market = (await asyncio.to_thread(rest.read, "GetMarket", ticker=ticker)).data["market"]
                self.event = market["event_ticker"]
                if market["market_type"] != "binary":
                    raise FeedDenied("MARKET_TYPE_UNSUPPORTED")
                if market["status"] == "finalized":
                    if self._result(market):
                        return
                    pause = max(pause, _RESULT_EVERY_S)
                elif market["status"] != "active":
                    self._state("CLOSED", "MARKET_NOT_ACTIVE")
                    pause = max(pause, _RESULT_EVERY_S)
                else:
                    second = (await asyncio.to_thread(rest.read, "GetMarketOrderbook", ticker=ticker)).data
                    ended = service.clock()
                    if not any(first["orderbook_fp"][side] and second["orderbook_fp"][side] for side in ("yes_dollars", "no_dollars")):
                        self._refuse("BOOK_EMPTY" if first == second else "BOOK_CHANGED_BETWEEN_READS")
                    else:
                        proof = PollEvidence("KALSHI_PUBLIC_REST", ticker, first != second)
                        for token, early, late in zip(self.pair(ticker), self._sides(first), self._sides(second), strict=True):
                            if token in self.tokens:
                                self._offer(Snapshot(token, begun, None, None, ended, *early, *late,
                                                     "OPEN", None, proof))
            except KalshiReadError as exc:
                _refused(exc)
                raise FeedError(exc.code) from None
            await asyncio.sleep(pause)


class SXBetSource(_Polled):
    """Two reads of a book without a time around a read of the market, as for Kalshi. The book needs a read key."""

    provider, prefix = "SX_BET", "sx"
    row = None  # the market as last read, and when

    def name(self):
        return self.reference["market"]

    @property
    def version(self):
        """The newest book this account saw, also through a feed opened before. Another account reads by itself: neither is late for the other."""
        return self.service.versions.get((self.engine._ledger.account, self.name()), "")

    async def _game_or_start(self, live, start, codes):
        """The start is on the row that the prices need anyway. What the provider tells of a live game is not verified: not used."""
        if self.row is None:
            return None  # not read yet
        begun, row = self.row
        if start:
            when = row.get("gameTime")
            self.start = (begun, when * 1000) if type(when) is int and when > 0 else None
            if self._no_start():
                codes.add("START_UNKNOWN")
        return "GAME_NOT_SUPPORTED" if live else None

    @classmethod
    def check(cls, token, reference):
        if (type(reference) is not dict or set(reference) != {"market"} or type(reference["market"]) is not str
                or _HASH.fullmatch(reference["market"]) is None or token not in cls.pair(reference["market"])):
            raise ServiceError("INVALID_MARKET")
        return reference

    @classmethod
    def pair(cls, market):
        return f"{cls.prefix}.one.{market}", f"{cls.prefix}.two.{market}"

    @staticmethod
    def _whole(row):
        """Whether each outcome pays all, nothing or the stake: not a half (quarter lines), not a multiple bet."""
        line = row.get("line")
        return not row.get("legs") and row.get("isQuarterLineMarket") is not True and (line is None or line * 2 % 1 == 0)

    @staticmethod
    def _reported(row):
        return row.get("outcome") is not None or row.get("reportedDate") is not None

    def _result(self, row):
        """False when there is none that can be applied."""
        outcome, reported = row.get("outcome"), row.get("reportedDate")
        if not self._reported(row):
            self._state("CLOSED", "MARKET_NOT_ACTIVE")
            return False
        if outcome not in (0, 1, 2) or reported is None or reported <= 0:
            self._unusable()
            return False
        one, two = self.pair(self.reference["market"])
        self._settle(dict.fromkeys((one, two)) if outcome == 0 else {one: str(2 - outcome), two: str(outcome - 1)},
                     self.provider.lower().replace("_", "-") + "-result-" + ("void", "one", "two")[outcome])
        return True

    @staticmethod
    def check_selection(value):
        """Only what the provider publishes: league, type of market, start and the name of the outcome to buy."""
        return _Source._filters(value, {"series"}, {"types", "outcomes", "exclude", "exclude_outcomes"}, {
            "series": (20, _NUMBER), "types": (50, _NUMBER), "outcomes": (50, _LABEL),
            "exclude": (200, _EVENT), "exclude_outcomes": (50, _LABEL)})

    @classmethod
    def select(cls, rest, selection, *, now, leave=lambda: False):
        """(markets in order of start, counts of those left out). What is not published is left out, never guessed."""
        if rest is None or not rest.priced:
            raise ServiceError("SX_KEY_MISSING")  # markets without prices would only be refused
        rows, left, begun = {}, Counter(), False  # the whole list or an error: a part of it would look like all there is
        kinds = {"type": [int(kind) for kind in selection["types"]]} if "types" in selection else {}
        for league in selection["series"]:
            cursor, asked = None, set()
            for _ in range(_SX_PAGES):
                if begun and leave():
                    raise ServiceError("SELECTION_STOPPED")
                begun = True
                page = rest.read("getActiveMarkets", leagueId=int(league), pageSize=100, **kinds,
                                 **({} if cursor is None else {"paginationKey": cursor}))
                if page.cursor in asked:
                    raise ServiceError("SELECTION_PAGES_REPEATED")  # the end is told by its absence, not by a page that comes back
                for row in page.data["markets"]:
                    if row.get("leagueId") != int(league) or kinds and row.get("type") not in kinds["type"]:
                        raise ServiceError("SELECTION_FILTER_IGNORED")
                    if row["marketHash"].lower() in rows:
                        raise FeedError("SELECTION_PAGES_MOVED")  # the list changed between two pages: something may be missing. Another search can be right
                    rows[row["marketHash"].lower()] = row
                if page.cursor is None:
                    break
                cursor = page.cursor
                asked.add(cursor)
            else:
                raise ServiceError("SELECTION_TOO_WIDE")
        found, second = [], selection["side"] == "no"
        for market, row in rows.items():
            start, name = row.get("gameTime"), row.get("outcomeTwoName" if second else "outcomeOneName")
            event = {row[field] if type(row[field]) is str and _EVENT.fullmatch(row[field]) else None for field in ("sportXeventId", "sportXEventId") if field in row}
            if type(start) is not int or start <= 0:
                left["NO_SINGLE_START"] += 1
            elif not now + selection["from_h"] * 3600000 < start * 1000 <= now + selection["within_h"] * 3600000:
                left["TIME"] += 1
            elif row.get("status") != "ACTIVE" or cls._reported(row):
                left["NOT_ACTIVE"] += 1
            elif not cls._whole(row):
                left["TYPE"] += 1
            elif "exclude" in selection and (len(event) != 1 or None in event):
                left["EVENT_UNKNOWN"] += 1  # it could be one of those excluded
            elif _excluded(selection, {market, *event}, {name}):
                left["EXCLUDED"] += 1
            elif "outcomes" in selection and name not in selection["outcomes"]:
                left["OUTCOME"] += 1
            else:
                found.append((start * 1000, market, str(row["leagueId"])))
        return [(cls.pair(market)[second], {"market": market}, start, (league,)) for start, market, league in sorted(found)], left

    async def _prices(self, game):
        service, market = self.service, self.reference["market"]
        rest = service.readers.get(self.provider)
        if rest is None or not rest.priced:
            raise FeedDenied("SX_KEY_MISSING")
        while True:
            pause = service.poll
            if game.done():
                game.result()
            try:
                begun, first = service.clock(), None
                try:
                    first = await asyncio.to_thread(rest.book, market)
                except ProductionReadError as exc:
                    if exc.http_status != 404:  # a market that is over may have no book, but it has a result
                        raise
                row = await asyncio.to_thread(rest.market, market)
                if row is None:
                    raise FeedError("MARKET_NOT_RETURNED")
                self.row = begun, row
                if not self._whole(row):
                    raise FeedDenied("MARKET_TYPE_UNSUPPORTED")
                if row.get("status") not in ("ACTIVE", "INACTIVE") or row["status"] == "ACTIVE" and self._reported(row):
                    raise FeedError("MARKET_STATUS_UNKNOWN")  # neither open nor over: nothing is traded and nothing is settled
                if row["status"] == "INACTIVE":
                    if self._result(row):
                        return
                    pause = max(pause, _RESULT_EVERY_S)
                elif first is None:
                    self._refuse("BOOK_NOT_RETURNED")
                else:
                    self._offer_both(begun, first, await asyncio.to_thread(rest.book, market))
            except ProductionReadError as exc:
                _refused(exc)
                raise FeedError(exc.code) from None
            await asyncio.sleep(pause)

    def _offer_both(self, begun, first, second):
        ended, market = self.service.clock(), self.reference["market"]
        (older, *early), (newer, *late) = first, second
        if not self.version <= older <= newer:
            return self._refuse("BOOK_VERSION_BACK")  # an older copy: what it shows may be gone
        self.service.versions[self.engine._ledger.account, market] = newer
        if not any(here and there for here, there in zip(early[0], late[0], strict=True)):
            return self._refuse("BOOK_EMPTY" if early == late else "BOOK_CHANGED_BETWEEN_READS")
        proof = PollEvidence(self.provider + "_REST", market, early != late)
        for token, before, after in zip(self.pair(market), early, late, strict=True):
            if token in self.tokens:
                self._offer(Snapshot(token, begun, None, None, ended, *before, *after, "OPEN", None, proof))


class SXTorontoSource(SXBetSource):
    """The test network, with its own markets, key and accounts. Its prices are not those of the real market."""

    provider, prefix = "SX_BET_TORONTO", "sx-toronto"


SOURCES = {"POLYMARKET": PolymarketSource, "KALSHI": KalshiSource, "SX_BET": SXBetSource, "SX_BET_TORONTO": SXTorontoSource}


def direct_readers(sx_keys=()):
    """One shared public reader per provider, so a rate limit pauses all its markets. ``sx_keys``: {provider: read key}."""
    prices, kalshi = RateLimitedGET(poly._production_get), KalshiProductionPublicRead.direct()
    def polymarket(channel):
        return poly.PolymarketPublicRead(channel, lambda: datetime.now(timezone.utc))
    return {"POLYMARKET": polymarket(prices), "POLYMARKET_GAME": polymarket(RateLimitedGET(poly._production_get, beside=prices)),
            "SX_BET": SXPaperRead.direct("SX_BET"), "KALSHI": kalshi, "KALSHI_GAME": KalshiGameRead(RateLimitedGET(kalshi_game_get, beside=kalshi.transport)),
            **{provider: SXPaperRead.direct(provider, key) for provider, key in dict(sx_keys).items()}}


# Program -----------------------------------------------------------------

_SUMMARY_EVERY_S = 60  # how often it is looked at whether a day or a week has ended
_CHECK_EVERY_S, _SHORT_READS = 10, 3  # one low reading is not a shortage
_STOP_TRIES = 5  # for all the accounts together, 5 s each: a stop has little time
_START_MARGIN_MIB = 128  # more than the floor is asked to start, or it would go up and down


class Room:
    """What the machine has left, in MiB. A floor of 0 is no floor; a figure that cannot be read is never enough."""

    def __init__(self, root, *, memory=0, disk=0):
        self.root, self.floors = root, {"memory": memory, "disk": disk}

    def look(self):
        available = host_memory_counters()[1]
        found = {"memory": None if available is None else available >> 20, "disk": None}
        with suppress(OSError):
            disk = os.statvfs(self.root)
            if disk.f_frsize > 0 and 0 <= disk.f_bavail <= disk.f_bfree <= disk.f_blocks:  # otherwise the figures contradict each other
                found["disk"] = disk.f_bavail * disk.f_frsize >> 20
        return found

    def lacks(self, found, margin=0):
        return {name: name.upper() + ("_UNKNOWN" if found[name] is None else "_BELOW_FLOOR")
                for name, floor in self.floors.items() if floor and (found[name] is None or found[name] < floor + margin)}

    def short(self, found, margin=0):
        return next(iter(self.lacks(found, margin).values()), None)


class PaperService:
    """Keeps one feed per watched market alive; accounting errors stop everything."""

    def __init__(self, accounts, *, poll_ms, readers, publish=lambda _: None, notify=lambda _: None, clock=now_ms,
                 open_socket=open_market_socket, room=None, root=None, copies=None, total=None):
        # Where the lists of competitions are kept; providers that refused theirs; when each was last asked, written or not.
        self.root, self.denied, self.asked = root, set(), {}
        self.copies, self.copying, self.copy_at, self.copy_told, self.copy_news, self.copied = copies, None, 0, None, [], []  # the configuration, if it asks for automatic copies
        self.room, self.left, self.stopped_for = room, None, None
        self.accounts, self.poll, self.readers = accounts, poll_ms / 1000, readers
        self.total = OpenCost(total) if total else None  # one for all the accounts
        self.game_turn = asyncio.Lock()
        self.game_seen = {}  # (source, market) -> newest time its provider told of the game
        self.versions = {}  # (account, market) -> newest book, where the provider numbers them
        self.publish, self.notify, self.clock, self.open_socket = publish, notify, clock, open_socket
        self.started, self.sources, self.unbound, self.leaving = clock(), {}, {}, []
        self.searches, self.searching = {}, None  # (account, group) -> how the last search for markets went
        self.ending = Event()  # tells a search in its own thread not to ask for another page
        self.retired = {}  # retain diagnostic evidence until the task is fully retired
        self.telling, self.exposed, self._notices_end = None, {}, None
        # A newly started process has not inspected its local notification
        # queues. Keep per-account diagnostic health, not a financial state.
        self._notice_states = dict.fromkeys(accounts, "WAITING")
        self.notices = "WAITING" if accounts else "OK"
        self.warned = set()  # (account, memory or disk) already told that little is left

    async def _list(self):
        """Read the competitions of every provider from time to time, also of one without an account: the operator chooses from them.

        A trouble here is only told next to the list; a refusal is not asked again until the next start."""
        for provider in sorted(leagues.READERS.keys() & self.readers.keys()) if self.root else ():
            entry, now = leagues.load(self.root).get(provider), self.clock()
            asked = self.asked.get(provider, entry["tried_ms"] if entry else None)
            wait = _LIST_EVERY_S if entry and entry["code"] is None and entry["tried_ms"] == asked else _LIST_RETRY_S
            if provider in self.denied or asked is not None and 0 <= now - asked < wait * 1000:
                continue
            self.asked[provider] = now
            try:
                found = {"rows": await asyncio.to_thread(leagues.READERS[provider], self.readers[provider], self.ending.is_set)}
            except leagues.LeagueError as exc:
                found = {"code": str(exc)}
            except Exception as exc:
                kind, code = classify(exc)
                found = {"code": code}
                if kind in DENIALS:
                    self.denied.add(provider)
            with suppress(OSError):  # the feeds and the ledgers do not need it
                leagues.save(self.root, provider, now_ms=now, **found)

    async def _select(self):
        """Look for new markets from time to time. A trouble here never touches the markets already followed."""
        while True:
            for account, (provider, _, engine) in self.accounts.items():
                try:
                    chosen = self.guard(engine.selections)
                except FeedError:  # ledger busy: at the next round
                    continue
                self.searches = {key: view for key, view in self.searches.items() if key[0] != account or key[1] in chosen}
                for group, (selection, due) in chosen.items():
                    before = self.searches.get((account, group))
                    if before is not None and before["selection"] == selection:
                        if before["state"] in DENIALS:  # only new filters, or a new start of the program, ask again
                            if not before["told"]:
                                with suppress(FeedError):  # ledger busy: at the next round
                                    self.guard(engine.note, "SELECTION_REFUSED", now_ms=self.clock(), group=group, code=before["code"])
                                    before["told"] = True
                            continue
                        if time.monotonic() - before["began"] < _SELECT_EVERY_S:
                            continue
                    if not due:
                        continue
                    view = {"state": "OK", "code": None, "at_ms": self.clock(), "selection": selection,
                            "began": time.monotonic(), "told": False}
                    try:
                        found, left = await asyncio.to_thread(SOURCES[provider].select, self.readers.get(provider), selection,
                                                              now=self.clock(), leave=lambda: self.ending.wait(_PAGE_PAUSE_S))
                        view.update(found=len(found), added=0, left_out=left)
                        for first in range(0, len(found), _ADD_AT_ONCE):
                            answer = self.guard(engine.add_selected, group, selection, found[first:first + _ADD_AT_ONCE],
                                                provider=provider, now_ms=self.clock())
                            if answer is None:
                                left["INTERRUPTED"] += len(found) - first
                                break
                            view["added"] += len(answer[0])
                            left.update(answer[1])
                            await asyncio.sleep(0)
                    except AccountingStopped:
                        raise
                    except ServiceError as exc:
                        view.update(state="REFUSED", code=str(exc))
                    except Exception as exc:
                        kind, code = classify(exc)
                        view.update(state=kind, code=code)
                    self.searches[account, group] = view
            await self._list()  # last: a slow provider does not hold the first search
            await asyncio.sleep(self.poll)

    def _drop(self, key):
        source, task = self.sources.pop(key)
        source.engine.forget_prices(source.tokens)
        self.retired[task] = source
        task.cancel()
        self.leaving.append(task)

    def _verify(self):
        """An accounting error of any feed stops the program, also of one that is no longer needed."""
        for task in [*self.leaving, *([self.searching] if self.searching else ()), *(task for _, task in self.sources.values())]:
            if task.done() and not task.cancelled():
                task.result()
        for task in self.leaving:
            if task.done() and task in self.retired:
                # A denial can arrive during close. Do not lose pending
                # evidence when removing the completed task from bookkeeping.
                self.retired[task]._report()
                del self.retired[task]
        self.leaving = [task for task in self.leaving if not task.done()]

    @staticmethod
    def guard(call, *args, **kw):
        try:
            return call(*args, **kw)
        except sqlite3.OperationalError as exc:
            if _busy(exc):
                raise FeedError("LEDGER_BUSY") from None
            raise AccountingStopped("LEDGER_FAILED") from None
        except (sqlite3.Error, ValueError, OSError):
            raise AccountingStopped("LEDGER_FAILED") from None

    async def _keep(self, source):
        """Reconnect after a fault, wait after a rate limit. A provider's denial is never retried here:
        only an operator's new start asks again."""
        pause = 2
        while True:
            began = time.monotonic()
            try:
                return await source.run()
            except AccountingStopped:
                raise
            except Exception as exc:  # one broken market must not stop the others; the type is shown
                kind, code = classify(exc)
            # A refusal observed while retiring a child is authoritative
            # even if another exception initiated the outer cleanup.
            if source.trouble is not None and source.trouble[0] in DENIALS:
                return
            if time.monotonic() - began > 60:
                pause = 2  # it had been working: this is a new outage
            wait = _RATE_PAUSE_S if kind == "RATE_LIMITED" else pause
            pause = min(pause * 2, _MAX_PAUSE_S)
            if kind in DENIALS:
                return source._state("DENIED", code, incident=kind)
            source.view["restarts"] += 1
            source._state("DOWN", code, incident=kind, retry_ms=self.clock() + int(wait * 1000))
            await asyncio.sleep(wait)

    def _arrange(self):
        """Match running feeds to what the ledgers need now, including outside edits."""
        self._verify()
        wanted = {}
        for account, (provider, freshness, engine) in self.accounts.items():
            # Running is the consent to simulate, so a release from outside resumes. A halt still wins.
            self.guard(engine.arm)
            known, self.unbound[account] = self.guard(engine.markets), []
            self.exposed[account] = self.guard(engine.exposed)
            for token, asked in self.guard(engine.watched).items():
                bound = known.get(token)
                if bound is None or bound["provider"] != provider:
                    self.unbound[account].append(token)
                    continue
                key = (account, json.dumps(bound["reference"], sort_keys=True))
                wanted.setdefault(key, (engine, bound["reference"], freshness, SOURCES[provider], {}))[4][token] = asked
        for key in [key for key in self.sources if key not in wanted]:
            # Refusal/availability evidence must not disappear when an
            # observation is no longer requested. A busy ledger leaves the
            # source tracked until the evidence is durable.
            self.sources[key][0]._report()
            self._drop(key)
        for key, (engine, reference, freshness, kind, tokens) in wanted.items():
            asked = max(tokens.values())
            if key in self.sources:
                source, task = self.sources[key]
                source._report()  # a denied feed has no later book that would record it
                if set(source.tokens) == set(tokens) and not (source.view["state"] == "DENIED" and asked > source.asked):
                    source.asked = asked
                    continue
                self._drop(key)  # new outcomes, or a start given after the provider's refusal: do not wait
            source = kind(self, engine, reference, freshness)
            source.tokens, source.asked = tokens, asked
            denied = max((row for row in self.guard(engine.denied, sorted(tokens)) if row[0] > asked
                          and not (row[2] == "SX_KEY_MISSING" and getattr(self.readers.get(kind.provider), "priced", False))), default=None)
            if denied:  # also after a restart, or when another outcome of the market is no longer needed
                source.view.update(state="DENIED", incident=denied[1], code=denied[2])
            self.sources[key] = (source, asyncio.create_task(asyncio.sleep(0) if denied else self._keep(source)))

    def _tell(self):
        """Hand every new notice to the operator's channel, also those left by a crash, without waiting for it."""
        if self.telling is not None:
            if not self.telling.done():
                return
            task, self.telling = self.telling, None
            task.result()  # an accounting error stops the program; a busy ledger is tried again
        self.telling = asyncio.create_task(self._send())

    def _warn(self):
        """Memory and disk each once, until well above again, in every account, because each has its own readers.

        A busy one is told at the next look, and the others are not told again."""
        low, near = self.room.lacks(self.left, 2 * _START_MARGIN_MIB), self.room.lacks(self.left, _START_MARGIN_MIB)
        self.warned = {(account, name) for account, name in self.warned if name in low}
        for account, (_, _, engine) in self.accounts.items():
            for name, code in near.items():
                if (account, name) not in self.warned:
                    try:
                        self.guard(engine.note, "ROOM_LOW", now_ms=self.clock(), wait_s=_NOTICE_CONFIRM_S, code=code, left_mib=self.left)
                    except FeedError:
                        break  # one wait for each account
                    self.warned.add((account, name))

    def _notice_state(self, account, state):
        self._notice_states[account] = state
        values = self._notice_states.values()
        self.notices = "FAILED" if "FAILED" in values else "WAITING" if "WAITING" in values else "OK"

    async def _send(self):
        """Confirm only definitely completed local callbacks; never hold up the program."""
        loop = asyncio.get_running_loop()
        for account, (_, _, engine) in self.accounts.items():
            try:
                notices = self.guard(engine.undelivered, wait_s=self._patience())
            except FeedError as exc:
                if str(exc) != "LEDGER_BUSY":
                    raise
                self._notice_state(account, "FAILED")
                continue
            if not notices:
                self._notice_state(account, "OK")
                continue
            written = loop.create_future()

            def write(account=account, notices=notices, written=written):
                last = None
                try:
                    for notice in notices:
                        self.notify({"account": account, **notice})
                        # Record only a callback that returned normally.
                        last = notice["seq"]
                    complete = True
                except Exception:
                    complete = False
                result = (last, complete)
                with suppress(RuntimeError):  # the program has ended meanwhile
                    loop.call_soon_threadsafe(lambda: written.done() or written.set_result(result))
            # Retain a previous failure while its retry is in flight.
            if self._notice_states[account] != "FAILED":
                self._notice_state(account, "WAITING")
            Thread(target=write, daemon=True, name="notices").start()
            last, complete = await written
            # A confirmed prefix can be persisted even though a later callback
            # failed. It remains at-least-once if acknowledgement itself fails
            # or if the process stops in the delivery/confirmation window.
            if last is not None:
                try:
                    self.guard(engine.delivered, last, wait_s=self._patience())
                except FeedError as exc:
                    if str(exc) != "LEDGER_BUSY":
                        raise
                    self._notice_state(account, "FAILED")
                    continue
            self._notice_state(account, "OK" if complete else "FAILED")

    def _copy(self):
        """An automatic copy when it is time, beside the work of the feeds. Every account is told how it ended; a failure once until it works again."""
        if self.copying is not None:
            if not self.copying.done():
                return
            task, self.copying = self.copying, None
            try:
                name, spoiled = task.result()
                kind, detail = "BACKUP_DONE" if name else None, {"copy": name}  # None: it was not time yet
                if spoiled:  # it has been made again, but whoever did it can do it to this one too
                    self.copy_news += [(engine, "BACKUP_FAILED", {"code": "COPY_NOT_WHOLE"}) for _, _, engine in self.accounts.values()]
            except Exception as exc:
                kind, detail = "BACKUP_FAILED", {"code": str(exc) if isinstance(exc, BackupError) else "BACKUP_UNREADABLE" if isinstance(exc, ValueError)
                                                 else "BACKUP_NOT_WRITTEN"}
                self.copy_at = time.monotonic() + _COPY_AGAIN_S
            if kind == "BACKUP_DONE" or kind and self.copy_told != detail:
                self.copy_news += [(engine, kind, detail) for _, _, engine in self.accounts.values()]
            if kind:
                self.copy_told = None if kind == "BACKUP_DONE" else detail
        self._copy_told()
        if self.copies is None or time.monotonic() < self.copy_at:
            return
        self.copy_at = time.monotonic() + _CHECK_EVERY_S
        config, plan = self.copies, self.copies["copies"]

        def work():
            if not due(config, plan["folder"], plan["every_hours"], now_ms=now, known=self.copied):
                return None, False
            need = 0
            for _, _, engine in accounts:
                for file in engine._ledger.path.iterdir():
                    with suppress(FileNotFoundError):  # the journal of a write that has just ended
                        need += file.stat().st_size
            if self.room is not None:  # the copies can be on a disk of their own
                there = Room(plan["folder"], disk=self.room.floors["disk"])
                for room, left in ((self.room, self.left), (there, there.look())):
                    if room.lacks(left, _START_MARGIN_MIB + (need >> 20)).get("disk") == "DISK_BELOW_FLOOR":
                        raise BackupError("NO_ROOM_FOR_A_COPY")
            spoiled = bool(made_lately(config, plan["folder"], plan["every_hours"], now_ms=now, known=self.copied))
            del self.copied[:-2]
            return backup_and_prune(config, plan["folder"], plan["keep"], now_ms=now, made=self.copied), spoiled
        now, accounts = self.clock(), list(self.accounts.values())
        self.copying = asyncio.create_task(asyncio.to_thread(work))

    def _copy_told(self):
        """Each account is told once; one whose ledger is busy keeps nobody else waiting and is told later."""
        busy = []
        for engine, kind, detail in self.copy_news:
            try:
                self.guard(engine.note, kind, now_ms=self.clock(), wait_s=_NOTICE_CONFIRM_S, **detail)
            except FeedError:
                busy.append((engine, kind, detail))
        self.copy_news = busy

    def _patience(self):
        """No later round follows the stop, so a busy ledger is waited for: one limit for all accounts."""
        return 0 if self._notices_end is None else self._notices_end - time.monotonic()

    async def _last_notices(self):
        """A short wait for the notices of the stop itself; what remains is sent at the next start."""
        self._notices_end = time.monotonic() + 2 * _NOTICE_WAIT_S
        for _ in range(2):  # one may be on its way, and it does not hold the last ones
            with suppress(FeedError):
                self._tell()
            if self.telling is not None:
                await asyncio.wait([self.telling], timeout=_NOTICE_WAIT_S)
        if self.telling is not None:
            self.telling.cancel()
            await asyncio.wait([self.telling])
            if not self.telling.cancelled():
                with suppress(FeedError):
                    self.telling.result()

    def status(self):
        return {"mode": "PAPER", "pid": os.getpid(), "started_ms": self.started, "heartbeat_ms": self.clock(),
                "poll_ms": int(self.poll * 1000),
                "feeds": [{"account": key[0], "market": source.name(), **source.view}
                          for key, (source, _) in sorted(self.sources.items())],
                "selections": [{"account": account, "group": group, **{k: v for k, v in view.items() if k not in ("selection", "began", "told")}}
                               for (account, group), view in sorted(self.searches.items())],
                "notices": self.notices, "stopped_for": self.stopped_for,
                "room_mib": self.left and {"left": self.left, "floors": self.room.floors},
                "total_open_cost": self.total and {"limit": str(self.total.limit), "left": str(self.total.left())},
                "unprotected": {account: rows for account, rows in self.exposed.items() if rows},
                "without_feed": {account: tokens for account, tokens in self.unbound.items() if tokens}}

    async def run(self, stop):
        """Starting the program is the operator's consent to PAPER fills; a halt stays in force."""
        for _, _, engine in self.accounts.values():
            engine.disarm()
        engines = [engine for _, _, engine in self.accounts.values()]
        for engine in engines if self.total else ():
            self.guard(engine.share, self.total)
        held = [engine for engine in engines if self.guard(engine.must_recover)]
        begun = []
        try:
            for engine in held or engines:  # one refusal stops the program: the other accounts did not start
                if self.guard(engine.note, "SERVICE_STARTED", now_ms=self.started) is False and not held:
                    raise AccountingStopped("UNCLEAN_SERVICE_STATE")  # its first market was added since the check
                begun.append(engine)
        except (FeedError, AccountingStopped):
            for engine in () if held else begun:  # nothing ran: they must not look interrupted
                with suppress(FeedError, AccountingStopped):
                    self.guard(engine.note, "SERVICE_STOPPED", now_ms=self.clock())
            raise
        if held:
            # The previous run may have lost a refusal before shutdown.
            # Refuse all provider activity and simulated ledger changes;
            # the operator, or a consent given beforehand, must recover first.
            raise AccountingStopped("UNCLEAN_SERVICE_STATE")
        self.searching = asyncio.create_task(self._select())
        checked, low, summed = float("-inf"), 0, float("-inf")
        try:
            while not stop.is_set():
                if self.room is not None and time.monotonic() - checked >= _CHECK_EVERY_S:
                    checked, self.left = time.monotonic(), self.room.look()
                    code = self.room.short(self.left)
                    low = low + 1 if code else 0
                    self._warn()  # before the stop, while an operator can still do something
                    if low >= _SHORT_READS:
                        self.stopped_for = code  # in order, while there is still room to write how it ended
                        break
                with suppress(FeedError):  # ledger busy: try again next round
                    self._arrange()
                    if time.monotonic() - summed >= _SUMMARY_EVERY_S:
                        for _, _, engine in self.accounts.values():
                            self.guard(engine.summarize, now_ms=self.clock())
                        summed = time.monotonic()
                    self._copy()
                    self._tell()
                self.guard(self.publish, self.status())
                with suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), self.poll)
        finally:
            for _, _, engine in self.accounts.values():
                engine.disarm()  # first: nothing may fill while the feeds are closing
            self.ending.set()
            self.searching.cancel()
            self.leaving.append(self.searching)
            for key in list(self.sources):
                self._drop(key)
            await asyncio.gather(*self.leaving, return_exceptions=True)
            if self.copying is not None:  # whole, or not there: it is told at the end like any other
                await asyncio.wait([self.copying])
                self.copies = None
                with suppress(FeedError):
                    self._copy()
            for _ in range(_STOP_TRIES):  # those a busy ledger has not taken yet
                if self.copy_news:
                    self._copy_told()
        # Never write SERVICE_STOPPED if a refusal is still pending.
        # If this fails, the durable startup marker keeps the next run
        # closed until the operator diagnoses the uncertain state.
        self._verify()
        why = {"code": self.stopped_for} if self.stopped_for else {}
        left = _STOP_TRIES
        for _, _, engine in self.accounts.values():
            while True:  # without this line the next start asks for a recover
                try:
                    self.guard(engine.note, "SERVICE_STOPPED", now_ms=self.clock(), **why)
                    break
                except FeedError:  # another process holds the ledger: every try has already waited
                    left -= 1
                    if not left:
                        raise
        await self._last_notices()
        for account, (_, _, engine) in self.accounts.items():
            try:  # a delivery that ended well may have begun before the last ones, or be only a part
                if self.guard(engine.undelivered) and self._notice_states[account] == "OK":
                    self._notice_state(account, "WAITING")
            except FeedError:
                self._notice_state(account, "FAILED")
        self.guard(self.publish, self.status())  # also when the last notices could not be delivered


# Operator commands -------------------------------------------------------

_OPTIONAL = set(SETTINGS)
_GROUP = {"group", "recipe", "budget", "market_budget", "max_markets", "max_quantity", "max_positions"}
_REQUESTS = {
    "add_market": ({"market", "token", "reference"}, set()),
    "create": ({"strategy", "token", "recipe", "budget", "max_quantity", "max_positions"}, _OPTIONAL),
    "edit": ({"strategy", "recipe", "budget", "max_quantity", "max_positions"}, _OPTIONAL),
    "duplicate": ({"strategy", "source"}, {"market"}), "duplicate_group": ({"group", "source"}, set()),
    "apply_group": ({"group", "source", "sport", "leagues", "selection"}, set()), "leagues": (set(), {"sport"}),
    "create_hedge": ({"strategy", "parent", "token", "ratio", "budget"}, {"loss", "gain", "max_price"}),
    "create_dutch": ({"group", "shares", "stake", "max_total", "complete_within_s", "if_incomplete"}, set()),
    "rebalance_dutch": ({"group", "shares", "max_total"}, set()), "close_dutch": ({"group"}, set()), "scenarios": (set(), {"strategy", "group"}),
    "create_group": (_GROUP, _OPTIONAL | {"league_budget"}), "edit_group": (_GROUP, _OPTIONAL | {"league_budget"}),
    "add_group_market": ({"group", "market"}, set()), "select_markets": ({"group", "selection"}, set()),
    **{verb + "_group": ({"group"}, set()) for verb in ("start", "suspend", "stop", "remove")},
    "start": ({"strategy"}, set()), "suspend": ({"strategy"}, set()), "stop": ({"strategy"}, set()), "remove": ({"strategy"}, set()),
    "switch_rule": ({"strategy", "rule", "on"}, set()), "switch_group_rule": ({"group", "rule", "on"}, set()),
    "limit_account": (set(), set(ACCOUNT)), "share_budget": ({"pool", "budget"}, {"strategies", "groups"}), "unshare_budget": ({"pool"}, set()),
    "order_rules": ({"strategy", "rules"}, set()), "order_group_rules": ({"group", "rules"}, set()),
    "cashout": ({"strategy", "request", "expires_after_s"}, {"quantity"}),
    "halt": (set(), set()), "release": (set(), set()),
    "results": (set(), {"strategy", "group", "from_ms", "to_ms", "by"}),
    "positions": (set(), {"strategy", "group", "from_ms", "to_ms", "after", "limit", "csv"}),
    "report": (set(), set()), "events": (set(), {"after", "limit", "notices", "history"}), "incidents": (set(), {"limit"}),
    "notifications": (set(), {"after", "history", "limit", "level", "kinds", "strategy", "from_ms", "to_ms", "chosen"}), "choose_notices": (set(), {"mute", "summary"}),
    "export_settings": (set(), {"strategies", "groups"}), "import_settings": ({"document"}, {"names", "markets", "only_check"}),
    "settings_history": (set(), {"strategy", "group", "limit"}), "tapes": (set(), set()),
    "backtest": ({"tape"}, {"strategies", "groups", "markets", "group_markets", "stress", "from_ms", "to_ms", "by"}),
    "markets": (set(), set()), "digest": (set(), set()), "digest_seen": ({"through", "history"}, set()),
}


def operate(engine, provider, request, *, now, client=""):
    """One explicit PAPER request, safe while the program is running. client "" is the local operator."""
    if type(request) is not dict or type(request.get("action")) is not str or request["action"] not in _REQUESTS:
        raise ServiceError("INVALID_REQUEST")
    values = dict(request)
    action = values.pop("action")
    needed, optional = _REQUESTS[action]
    if not needed <= set(values) <= needed | optional:
        raise ServiceError("INVALID_REQUEST")
    if action == "add_market":
        values["reference"] = SOURCES[provider].check(values["token"], values["reference"])
        return engine.register_market(**values, provider=provider, now_ms=now)
    if action in ("create", "edit", "duplicate", "create_hedge", "switch_rule", "order_rules"):
        return getattr(engine, action)(values.pop("strategy"), **values, now_ms=now)
    if action == "export_settings":
        return engine.export_settings(**values, provider=provider, now_ms=now)
    if action == "import_settings":
        source = SOURCES[provider]
        answer = engine.import_settings(**values, provider=provider, now_ms=now, check=source.check, check_selection=source.check_selection)
        return answer | {"account": engine._ledger.account, "provider": provider}
    if action in ("tapes", "backtest"):
        from . import strategy_paper_replay as past
        try:
            return past.tapes(engine._ledger.root) if action == "tapes" else past.ask(engine, provider, SOURCES[provider].check, now=now, **values)
        except past.ReplayError as exc:
            raise ServiceError(str(exc)) from None
    if action in ("leagues", "apply_group"):
        return _leagues(engine, provider, action, values, now)
    if action == "select_markets" and values["selection"] is not None:
        SOURCES[provider].check_selection(values["selection"])
    if action in ("create_group", "edit_group", "duplicate_group", "add_group_market", "select_markets", "switch_group_rule", "order_group_rules",
                  "create_dutch", "rebalance_dutch", "close_dutch"):
        return getattr(engine, action)(values.pop("group"), **values, now_ms=now)
    if action.endswith("_group"):
        return engine.change_group(values["group"], action.removesuffix("_group"), now_ms=now)
    if action in ("start", "suspend", "stop", "remove"):
        return engine.change(values["strategy"], action, now_ms=now)
    if action == "cashout":
        return engine.ask_cashout(values.pop("strategy"), **values, now_ms=now)
    if action in ("halt", "release", "limit_account", "share_budget", "unshare_budget", "choose_notices"):
        return getattr(engine, action)(**values, now_ms=now)
    if action == "digest":
        state = read_status(engine._ledger.root, now=now)  # an old summary can look fine while nothing is running
        return engine.digest(client, now_ms=now) | {
            "program": {"alive": state["alive"], "code": state["code"], "heartbeat_ms": state.get("heartbeat_ms")}}
    if action == "digest_seen":
        return engine.digest_seen(client, **values)
    return getattr(engine, action)(**values)


def halt_all(config, *, now, only=None, client=""):
    """The kill switch of every account, or of those in `only`: one that fails never stops the others.

    Each is then released alone, on purpose."""
    halted, failed = [], []
    for row in config["accounts"]:
        account = row["account"]
        if only is None or account in only:
            try:
                if not unfinished(config["root"]) and not PaperLedger.exists(config["root"], account):
                    # Opening it would create an empty one, and hide the loss.
                    raise ServiceError("LEDGER_MISSING")
                engine = open_accounts(config, account)[account][2]
                engine.halt(now_ms=now)
                halted.append(account)
                if client:  # after it, so that nothing can keep the switch from working
                    engine.note("CLIENT_REQUEST", now_ms=now, client=client, action="halt_all")
            except (ServiceError, EngineError) as exc:
                failed.append({"account": account, "code": str(exc)})
            except sqlite3.Error as exc:
                failed.append({"account": account, "code": "LEDGER_BUSY" if _busy(exc) else "LEDGER_UNAVAILABLE"})
            except Exception:  # whatever is wrong with one, the others are halted
                failed.append({"account": account, "code": "LEDGER_UNAVAILABLE"})
    failed = [row for row in failed if row["account"] not in halted]
    return {"halted": halted, "failed": failed, "all": len(halted) == len(config["accounts"])}


def overview(config, *, only=None):
    """Every account beside the others. Budgets are of one account each: what has the same name in two is counted twice, and is told."""
    accounts, named = [], {}
    for row in config["accounts"]:
        if only is not None and row["account"] not in only:
            continue
        report = open_accounts(config, row["account"])[row["account"]][2].report()
        held = [("strategy", item["strategy"], item["state"], item["budget"]) for item in report["strategies"]
                if item["group"] is None and item["state"] != "REMOVED"]
        held += [("group", item["group"], item["state"], item["budget"]) for item in report["groups"] if item["state"] != "REMOVED"]
        for kind, name, state, budget in held:
            named.setdefault((kind, name), []).append({"account": row["account"], "provider": row["provider"], "state": state, "budget": budget})
        accounts.append({"account": row["account"], "provider": row["provider"], "halted": report["halted"], "cash": report["cash"],
                         "open_cost": str(sum((Fraction(item["basis"]) for item in report["strategies"]), Fraction(0))),
                         "budgets": str(sum((Fraction(budget) for *_, budget in held), Fraction(0))),
                         "strategies": sum(kind == "strategy" for kind, *_ in held), "groups": sum(kind == "group" for kind, *_ in held)})
    return {"accounts": accounts, "open_cost": str(sum((Fraction(row["open_cost"]) for row in accounts), Fraction(0))),
            "same_name": [{kind: name, "in": places, "budgets_together": str(sum((Fraction(row["budget"]) for row in places), Fraction(0)))}
                          for (kind, name), places in sorted(named.items()) if len(places) > 1]}


def _leagues(engine, provider, action, values, now):
    """The lists of competitions, or a new stopped group for those chosen by name; nothing at all if one is not clear."""
    root = engine._ledger.root
    try:
        if action == "leagues":
            sport = values.get("sport")
            if sport is not None and (type(sport) is not str or not leagues.plain(sport)):
                raise ServiceError("INVALID_REQUEST")
            return leagues.show(root, sport)
        chosen, problems, listed = leagues.choose(root, provider, values["sport"], values["leagues"])
    except leagues.LeagueError as exc:
        raise ServiceError(str(exc)) from None
    if problems:
        return {"applied": False, "problems": problems}
    if type(values["selection"]) is not dict or "series" in values["selection"]:
        raise ServiceError("INVALID_SELECTION")
    selection = SOURCES[provider].check_selection(values["selection"] | {"series": [row["code"] for row in chosen]})
    settings = engine.duplicate_group(values["group"], source=values["source"], selection=selection, now_ms=now)
    return {"applied": True, "group": values["group"], "state": "STOPPED", "selection": selection,
            "leagues": chosen, "listed_at_ms": listed["at_ms"], "list_code": listed["code"],
            "account": engine._ledger.account, "provider": provider, "source": values["source"], "settings": settings}


# Files -------------------------------------------------------------------

def _load(path):
    with open(path, "rb") as stream:
        return _parse(stream)


def _parse(stream):
    raw = stream.read(_MAX_FILE + 1)
    if len(raw) > _MAX_FILE:
        raise ServiceError("FILE_TOO_LARGE")
    return json.loads(raw, object_pairs_hook=poly._unique, parse_constant=poly._constant)


def load_config(path):
    config = _load(path)
    if (type(config) is not dict or not _CONFIG <= set(config) <= _CONFIG | {"copies", "total_open_cost"} or type(config["version"]) is not int or config["version"] != 1
            or config["mode"] != "PAPER" or type(config["root"]) is not str or not config["root"].startswith("/")
            or type(config["poll_ms"]) is not int or not 1000 <= config["poll_ms"] <= 60000
            or type(config["accounts"]) is not list or not 1 <= len(config["accounts"]) <= 16):
        raise ServiceError("INVALID_CONFIGURATION")
    for row in config["accounts"]:
        if type(row) is not dict or set(row) != _ACCOUNT or type(row["provider"]) is not str or row["provider"] not in SOURCES:
            raise ServiceError("INVALID_CONFIGURATION")
    if "total_open_cost" in config:
        try:
            OpenCost(config["total_open_cost"])
        except ValueError:
            raise ServiceError("INVALID_CONFIGURATION") from None
    if "copies" in config:
        copy = config["copies"]
        if (type(copy) is not dict or set(copy) != _COPIES or type(copy["folder"]) is not str or not copy["folder"].startswith("/")
                or type(copy["every_hours"]) is not int or not 1 <= copy["every_hours"] <= 744 or type(copy["keep"]) is not int or not 1 <= copy["keep"] <= 100
                or Path(copy["folder"]).resolve().is_relative_to(Path(config["root"]).resolve())):  # lost with what it should save
            raise ServiceError("INVALID_CONFIGURATION")
    names = [row["account"] for row in config["accounts"]]
    if any(type(name) is not str for name in names) or len(set(names)) != len(names):
        raise ServiceError("INVALID_CONFIGURATION")
    return config


def open_accounts(config, only=None):
    if unfinished(config["root"]):  # opening creates what is missing: an account not yet put back would be born empty
        raise ServiceError("RESTORE_INCOMPLETE")
    return {row["account"]: (row["provider"], row["freshness_ms"], PaperStrategyEngine(PaperLedger(
        config["root"], row["account"], mode="PAPER", opening_cash=row["opening_cash"], fee_rate=row["fee_rate"],
        freshness_ms=row["freshness_ms"]))) for row in config["accounts"] if only in (None, row["account"])}


@contextmanager
def single_instance(root, *, tries=1, shared=False):
    """The kernel drops this lock with the process, so a crash never leaves it behind."""
    if private_dir(root).stat().st_uid != os.geteuid():  # root could write here, and then the program could not open it
        raise ServiceError("NOT_THE_OWNER_OF_THE_LEDGERS")
    fd = os.open(private_dir(root) / "paper-service.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        mine = False
        while not mine and tries:
            tries -= 1
            try:
                fcntl.flock(fd, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
                mine = True
            except BlockingIOError:
                if tries:
                    time.sleep(0.2)
        yield mine
    finally:
        os.close(fd)


def write_status(root, value):
    target = Path(root) / "paper-service.json"
    scratch = target.with_suffix(".tmp")
    fd = os.open(scratch, os.O_CREAT | os.O_WRONLY | os.O_TRUNC | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(value, stream)
    os.replace(scratch, target)


def read_status(root, *, now):
    if unfinished(root):
        return {"alive": False, "code": "RESTORE_INCOMPLETE"}
    try:
        value = _load(Path(root) / "paper-service.json")
    except FileNotFoundError:
        return {"alive": False, "code": "NEVER_STARTED"}
    with single_instance(root, shared=True) as free:  # shared: two status commands are not a program
        running = not free
    late = now - value["heartbeat_ms"] > max(30000, 3 * value["poll_ms"])
    return {"alive": running and not late, "code": "NOT_RUNNING" if not running else "HEARTBEAT_LATE" if late else None, **value}


def print_notice(notice):
    """One JSON line on standard error: systemd keeps it in the journal. No AI client is involved."""
    line = ("NOTICE " + json.dumps(notice, sort_keys=True) + "\n").encode()
    while line:  # not through sys.stderr: a thread stuck there would hold its lock when Python exits
        line = line[os.write(2, line):]


async def _serve(config, accounts, room, sx_keys=()):
    stop, loop = asyncio.Event(), asyncio.get_running_loop()
    for number in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(number, stop.set)
    # Reads of one provider are serial: slow ones must not take every thread from another.
    loop.set_default_executor(ThreadPoolExecutor(64, thread_name_prefix="public-read"))
    program = PaperService(accounts, poll_ms=config["poll_ms"], readers=direct_readers(sx_keys), room=room, root=config["root"],
                           publish=lambda value: write_status(config["root"], value), notify=print_notice, copies=config if "copies" in config else None,
                           total=config.get("total_open_cost"))
    await program.run(stop)
    return program.stopped_for


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("command", choices=("run", "status", "request", "halt-all", "recover", "backup", "restore", "overview"))
    cli.add_argument("--config", required=True)
    cli.add_argument("--account", help="for request; for restore: only this account, the others stay as they are")
    cli.add_argument("--file", help="for request: a JSON object with an action")
    cli.add_argument("--confirm", action="store_true", help="for recover: allow the next start after an unfinished run")
    cli.add_argument("--recover-after-crash", action="store_true",
                     help="for run: the owner's standing consent to recover by itself; without it an unfinished run stays closed")
    for name in ("memory", "disk"):
        cli.add_argument(f"--min-{name}-mib", type=int, default=0,
                         help=f"for run: with less free {name} than this the program stops in order, or does not start")
    cli.add_argument("--sx-read-env", action="append", default=[], metavar="FILE",
                     help="for run: private file of an SX Bet read key, mainnet-read.env or read.env (Toronto); without it SX Bet has no prices")
    cli.add_argument("--destination", help="for backup: a new folder inside a private one")
    cli.add_argument("--source", help="for restore: a folder made by backup")
    args = cli.parse_args(argv)
    if (args.command == "backup") != (args.destination is not None) or (args.command == "restore") != (args.source is not None):
        cli.error("backup needs --destination, restore needs --source")
    if (args.command == "request") != (args.file is not None) or args.command == "request" and args.account is None or (
            args.account is not None and args.command not in ("request", "restore")):
        cli.error("request needs --account and --file")
    if args.confirm and args.command != "recover" or args.recover_after_crash and args.command != "run":
        cli.error("--confirm is for recover, --recover-after-crash for run")
    if min(args.min_memory_mib, args.min_disk_mib) < 0 or args.command != "run" and (args.min_memory_mib or args.min_disk_mib):
        cli.error("--min-memory-mib and --min-disk-mib are for run, from 0")
    if args.sx_read_env and args.command != "run":
        cli.error("--sx-read-env is for run")
    try:
        config = load_config(args.config)
        sx_keys = dict(map(load_key, args.sx_read_env))
        if len(sx_keys) != len(args.sx_read_env):
            raise ServiceError("INVALID_CONFIGURATION")  # two keys for one network
        if args.command == "status":
            value = read_status(config["root"], now=now_ms())
            print(json.dumps(value, indent=2))
            return 0 if value["alive"] else 1
        if args.command == "request":
            accounts = open_accounts(config, args.account)
            if not accounts:
                raise ServiceError("UNKNOWN_ACCOUNT")
            provider, _, engine = accounts[args.account]
            print(json.dumps({"result": operate(engine, provider, _load(args.file), now=now_ms())}, indent=2))
            return 0
        if args.command == "overview":
            print(json.dumps(overview(config), indent=2))
            return 0
        if args.command == "halt-all":
            value = halt_all(config, now=now_ms())
            print(json.dumps(value, indent=2))
            return 0 if value["all"] else 1
        if args.command == "backup":
            print(json.dumps(backup(config, args.destination, now_ms=now_ms()), indent=2))
            return 0
        # A status command holds the lock for an instant: do not mistake it for a second program.
        with single_instance(config["root"], tries=10) as mine:
            if not mine:
                print("ALREADY_RUNNING", file=sys.stderr)
                return EXIT_RUNNING
            if args.command == "restore":
                print(json.dumps(restore(config, args.source, now_ms=now_ms(), account=args.account), indent=2))
                return 0
            room = Room(config["root"], memory=args.min_memory_mib, disk=args.min_disk_mib)
            if code := room.short(room.look(), _START_MARGIN_MIB):
                print(code, file=sys.stderr)  # nothing was opened: the next try may find room
                return EXIT_TEMPORARY
            accounts = open_accounts(config)
            if args.command == "recover" or args.recover_after_crash:
                found = {account: engine.recover(confirm=args.confirm or args.recover_after_crash, now_ms=now_ms(),
                                                 automatic=args.recover_after_crash)
                         for account, (_, _, engine) in accounts.items()}
            if args.command == "recover":
                print(json.dumps(found, indent=2))
                return 1 if any(row["needed"] and not row["confirmed"] for row in found.values()) else 0
            if code := asyncio.run(_serve(config, accounts, room, sx_keys)):
                print(code, file=sys.stderr)
                return EXIT_TEMPORARY
        return 0
    except AccountingStopped as exc:
        code, result = str(exc), EXIT_ACCOUNTING
    except (ServiceError, EngineError, BackupError) as exc:
        code, result = str(exc), EXIT_ACCOUNTING if str(exc) == "ENGINE_RECONCILIATION" else EXIT_CONFIG
    except FeedError as exc:  # only a busy ledger reaches this point
        code, result = str(exc), EXIT_TEMPORARY
    except sqlite3.Error as exc:
        code, result = ("LEDGER_BUSY", EXIT_TEMPORARY) if _busy(exc) else ("LEDGER_UNAVAILABLE", EXIT_ACCOUNTING)
    except (ValueError, KeyError, TypeError, OSError):
        code, result = "INVALID_CONFIGURATION_OR_REQUEST", EXIT_CONFIG
    print(code, file=sys.stderr)
    return result


if __name__ == "__main__":
    sys.exit(main())
