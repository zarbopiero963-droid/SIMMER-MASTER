"""Public Polymarket Market channel. Trusted, private PAPER observation only."""
import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass
import json
import logging
import re
import ssl
import sys
import time
from threading import get_ident

from ..execution.paper import SequenceEvidence, Snapshot as PaperSnapshot
from .polymarket_public import (
    MAX_LEVELS, PAPER_PUBLIC, ROUTES, PolymarketPublicRead, ReadError,
    _array, _asset, _book, _bytes32, _constant, _decimal, _object, _side, _text, _unique,
)

ENDPOINT = "wss://ws-subscriptions-clob.polymarket.com/ws/market"
MAX_FRAME = 2 ** 20
_BOOK_READS = 3  # for one confirmation
_MS = re.compile(r"[1-9][0-9]{12}", re.ASCII)


class FeedError(ValueError):
    """Fixed diagnostic only; never includes untrusted frame content."""


class FeedDenied(FeedError):
    """The feed never reconnects by itself after a policy or TLS denial; its owner decides from the status."""

    def __init__(self, code, http_status=None):
        super().__init__(code)
        self.http_status = http_status


class FeedRateLimited(FeedDenied):
    """A provider limit, not a refusal: the caller may start again after a long pause."""


def now_ms():
    return time.time_ns() // 1_000_000


def _ms(value):
    if type(value) is not str or not _MS.fullmatch(value):
        raise ValueError
    return int(value)


def _position(raw):
    if "epoch" not in raw and "seq" not in raw:
        return None
    seq = raw.get("seq")
    if type(seq) is not int or not 0 <= seq < 2**63:
        raise FeedError("INVALID_SEQUENCE")
    return _text(raw.get("epoch"), 128), seq


def _digest(raw):
    h = raw.get("hash")
    return _text(h, 128) if h is not None and h != "" else None


def _clock(clock):
    now = clock()
    if type(now) is not int or not 1 <= now <= 2**53-1:
        raise FeedError("INVALID_LOCAL_CLOCK")
    return now


def _pairs(book, side):
    return tuple(sorted(((x["price"], x["size"]) for x in book[side]),
                        reverse=side == "bids"))


@dataclass(frozen=True, slots=True)
class Book:
    stamp: int
    digest: str | None
    bids: tuple
    asks: tuple
    source: str
    received_ms: int


@dataclass(frozen=True, slots=True)
class Trade:
    stamp: int
    price: object
    quantity: object
    side: str
    transaction_hash: str | None
    received_ms: int


def _trade_fields(trade):
    return trade.stamp, trade.price, trade.quantity, trade.side, trade.transaction_hash


def _checked(rest, op, **args):
    response = rest.read(op, **args)
    if response.profile != PAPER_PUBLIC or response.operation != op or response.endpoint != ROUTES[op]:
        raise FeedDenied("REST_PROVENANCE_MISMATCH")
    return response.data


def _refused(exc):
    if exc.http_status == 429:
        raise FeedRateLimited("REST_DENIED") from None
    if exc.http_status in (401, 403, 451):
        raise FeedDenied("REST_DENIED", exc.http_status) from None
    if exc.detail == "TLS_UNVERIFIED":
        raise FeedDenied("REST_UNVERIFIED") from None


def find_market(rest, condition, version):
    """Never infer asset namespace or condition from a stream subscription."""
    c = _bytes32(condition)
    data = _checked(rest, "markets", version=version, closed="any", condition=c, limit=2)
    if len(data["markets"]) != 1:
        raise FeedError("CATALOG_IDENTITY_UNAVAILABLE")
    row = data["markets"][0]
    if row.get("market") is None or row.get("conditionId") != c or row.get("version") != version:
        raise FeedError("CATALOG_IDENTITY_UNAVAILABLE")
    return row


async def retire(task):
    """Cancel a child, wait for it and return its failure, if any.

    Used while leaving: nothing here may replace the caller's own error or cancellation.
    A cancellation of the caller is raised again once the child is gone, so none is left behind.
    """
    task.cancel()
    cancelled = None
    while not task.done():
        try:
            await asyncio.wait([task])
        except asyncio.CancelledError as exc:
            cancelled = exc
    if cancelled is not None:
        raise cancelled
    return None if task.cancelled() else task.exception()


class MarketFeed:
    """One condition, both catalog-bound assets, no provider replay guarantee.

    All mutable state belongs to one event loop. REST IO is delegated to a
    worker but fenced against generation changes and intervening WS events.
    """
    def __init__(self, *, rest, catalog_row, freshness_ms, include_resolution=False, clock=now_ms):
        if (type(rest) is not PolymarketPublicRead or type(freshness_ms) is not int
                or not 1 <= freshness_ms <= 2**31-1 or type(include_resolution) is not bool
                or not callable(clock)):
            raise FeedError("EXPLICIT_PUBLIC_PAPER_CONFIGURATION_REQUIRED")
        self.rest, self.clock, self.max_age = rest, clock, freshness_ms
        self.market = catalog_row["market"]
        self.condition = _bytes32(catalog_row["conditionId"])
        self.version = catalog_row["version"]
        self.assets = tuple(_asset(a.native_id) for a in self.market.outcomes)
        if (self.version not in ("v1", "v2") or self.market.key.profile != PAPER_PUBLIC
                or self.market.key.native_id != self.condition or len(set(self.assets)) != 2
                or len(self.assets) != 2):
            raise FeedError("CATALOG_IDENTITY_UNAVAILABLE")
        self.include_resolution = include_resolution
        # Diagnostic latch: an explicit nested refusal must survive task
        # cancellation without replacing the caller's cancellation.
        self.retired_denial = None
        self.generation = None
        self.books, self.rest_books, self.trades, self.sequence = {}, {}, {}, {}
        self.book_floor, self.dedup = {}, {}
        self.numbered_snapshot = set()
        self.last_numbered = {}
        self.lifecycle = None
        self.rest_terminal_seen = False
        self.rest_resolution = None
        self.revision = 0
        self.high_local = 0
        self.last_reason = "DISCONNECTED"

    def subscription(self):
        value = {"type": "market", "assets_ids": list(self.assets)}
        if self.include_resolution:
            value["custom_feature_enabled"] = True
        return value

    def begin(self):
        self.end()
        self.generation = object()
        self.last_reason = "AWAITING_SNAPSHOT"
        return self.generation

    def end(self, reason="DISCONNECTED"):
        self.generation = None
        self.books.clear()
        self.rest_books.clear()
        self.trades.clear()
        self.sequence.clear()
        self.numbered_snapshot.clear()
        self.last_numbered.clear()
        self.dedup.clear()
        self.rest_resolution = None
        self.revision += 1
        self.last_reason = reason

    def _time(self):
        t = _clock(self.clock)
        if t < self.high_local:
            self.end("CLOCK_ROLLBACK")
            raise FeedDenied("CLOCK_ROLLBACK")
        self.high_local = t
        return t

    def _fresh(self, stamp):
        return 0 <= self._time() - stamp <= self.max_age

    def _admit(self, asset, book, *, same_time_advance=False):
        floor = self.book_floor.get(asset)
        if (floor is not None and book.stamp < floor.stamp) or not self._fresh(book.stamp):
            return False
        old = self.books.get(asset)
        if floor is not None and floor.stamp == book.stamp and not same_time_advance:
            consistent = floor.digest == book.digest
            if floor.bids != book.bids or floor.asks != book.asks or not consistent:
                raise FeedError("BOOK_SAME_TIME_CONFLICT")
            if old is not None:
                return False
        self.books[asset] = book
        self.book_floor[asset] = book
        return True

    def _asset_for(self, raw):
        a = _asset(raw)
        if a not in self.assets:
            raise FeedError("ASSET_MISMATCH")
        return a

    def _book(self, data, asset, source):
        if data.get("market") != self.condition or data.get("asset_id") != asset:
            raise FeedError("BOOK_IDENTITY_MISMATCH")
        return Book(_ms(data["timestamp"]), data.get("hash"), _pairs(data, "bids"),
                    _pairs(data, "asks"), source, self._time())

    def _delta(self, row, stamp):
        # Official changes are aggregate replacement sizes, not arithmetic
        # increments. A separate REST observation cannot establish this
        # publisher's baseline or sequence. Discard valid interim deltas.
        asset = self._asset_for(row["asset_id"])
        price = _decimal(row["price"], encoded=True, probability=True)
        size = _decimal(row["size"], encoded=True)
        side = _side(row["side"])
        position = _position(row)
        digest = _digest(row)
        old = self.books.get(asset)
        if old is None:
            return
        fingerprint = (stamp, price, size, side, digest)
        de_stamp, seen = self.dedup.get(asset, (0, set()))
        if position is None and de_stamp == stamp and fingerprint in seen:
            return
        previous = self.sequence.get(asset)
        if previous is not None:
            if position is None or position[0] != previous[0]:
                raise FeedError("SEQUENCE_GAP")
            if position[1] <= previous[1]:
                last = self.last_numbered.get(asset)
                if position == previous and last is not None and last != ("DELTA", fingerprint):
                    raise FeedError("SEQUENCE_CONFLICT")
                return
            if position[1] != previous[1] + 1 or stamp < old.stamp:
                raise FeedError("SEQUENCE_GAP")
        elif stamp < old.stamp:
            return
        bids, asks = dict(old.bids), dict(old.asks)
        side_map = bids if side == "BUY" else asks
        if size:
            side_map[price] = size
        else:
            side_map.pop(price, None)
        if len(side_map) > MAX_LEVELS:
            raise FeedError("BOOK_LEVEL_LIMIT")
        # In a single stream multiple changes can legitimately share one
        # millisecond, unlike two independent whole snapshots at that stamp.
        self.books[asset] = Book(stamp, digest, tuple(sorted(bids.items(), reverse=True)),
                                 tuple(sorted(asks.items())), "WS",
                                 self._time())
        self.book_floor[asset] = self.books[asset]
        if position is not None:
            self.sequence[asset] = position
            self.last_numbered[asset] = ("DELTA", fingerprint)
        else:
            if de_stamp != stamp:
                seen = set()
            if len(seen) >= MAX_LEVELS:
                raise FeedError("BOOK_DEDUP_LIMIT")
            seen.add(fingerprint)
            self.dedup[asset] = (stamp, seen)

    def _event(self, e):
        kind = e.get("event_type")
        if kind in ("tick_size_change", "best_bid_ask", "new_market"):
            return  # known advisory messages have no authority over the book
        if kind not in ("book", "price_change", "last_trade_price", "market_resolved"):
            raise FeedError("UNSUPPORTED_FRAME")
        if _bytes32(e["market"]) != self.condition:
            raise FeedError("CONDITION_MISMATCH")
        stamp = _ms(e["timestamp"])
        if not self._fresh(stamp):
            return
        if kind == "book":
            asset = self._asset_for(e["asset_id"])
            position = _position(e)
            previous = self.sequence.get(asset)
            if position is not None and previous is not None:
                if position[0] != previous[0]:
                    raise FeedError("SEQUENCE_EPOCH_CHANGED")
                if position[1] < previous[1]:
                    return
            # Empty hash is the documented absence of the deprecated field.
            # Do not let REST's nonempty hash silently fill a missing WS hash.
            wire = {k: v for k, v in e.items() if k != "hash" or v != ""}
            book = self._book(_book(wire, self.condition, asset), asset, "WS")
            if position is not None and position == previous:
                current = self.books.get(asset)
                if current is None or (current.stamp, current.digest, current.bids, current.asks) != (
                    book.stamp, book.digest, book.bids, book.asks
                ):
                    raise FeedError("SEQUENCE_CONFLICT")
                # A duplicate full image arriving after unanchored deltas
                # does not attest continuity back to the original image.
                return
            if position is None and asset in self.numbered_snapshot:
                raise FeedError("SEQUENCE_SNAPSHOT_UNNUMBERED")
            advanced = position is not None and previous is not None
            if self._admit(asset, book, same_time_advance=advanced):
                if position is None:
                    self.sequence.pop(asset, None)
                    self.last_numbered.pop(asset, None)
                else:
                    self.sequence[asset] = position
                    self.numbered_snapshot.add(asset)
                    self.last_numbered.pop(asset, None)
                self.dedup.pop(asset, None)
        elif kind == "price_change":
            for row in _array(e["price_changes"], MAX_LEVELS):
                self._delta(_object(row), stamp)
        elif kind == "last_trade_price":
            a = self._asset_for(e["asset_id"])
            h = e.get("transaction_hash")
            # Seen on 2026-12-28: a trade not yet on chain is published with an empty hash.
            h = None if h is None or h == "" else _bytes32(h)
            trade = Trade(stamp, _decimal(e["price"], encoded=True, probability=True),
                          _decimal(e["size"], encoded=True, positive=True), _side(e["side"]), h, self._time())
            previous = self.trades.get(a)
            if previous is None or stamp > previous.stamp or (stamp == previous.stamp
                    and _trade_fields(previous) != _trade_fields(trade)):
                self.trades[a] = trade
        else:
            if not self.include_resolution:
                raise FeedError("UNEXPECTED_RESOLUTION_EVENT")
            assets = tuple(self._asset_for(a) for a in _array(e["assets_ids"], 2))
            winner = self._asset_for(e["winning_asset_id"])
            label = _text(e["winning_outcome"], 256)
            expected = next(o.label for o in self.market.outcomes if o.native_id == winner)
            if len(set(assets)) != 2 or label != expected:
                raise FeedError("RESOLUTION_IDENTITY_MISMATCH")
            state = (stamp, winner, label)
            if self.lifecycle is not None and self.lifecycle[1:] != state[1:]:
                # Latch terminal notice, but discard conflicting outcome.
                self.lifecycle = (max(stamp, self.lifecycle[0]), None, None)
                raise FeedError("CONFLICTING_RESOLUTION")
            if self.lifecycle is None or stamp >= self.lifecycle[0]:
                self.lifecycle = state

    def ingest(self, payload, generation):
        if generation is not self.generation or generation is None:
            return False
        if payload == "PONG":
            return True  # liveness is never data freshness
        try:
            if type(payload) is not str or len(payload.encode("utf-8")) > MAX_FRAME:
                raise FeedError("FRAME_LIMIT")
            data = json.loads(payload, object_pairs_hook=_unique, parse_constant=_constant)
            for e in (_array(data, 128) if type(data) is list else [data]):
                self._event(_object(e))
            self.revision += 1
        except FeedDenied:
            raise
        except (ValueError, KeyError, TypeError, RecursionError, ArithmeticError) as exc:
            # A FeedError only carries a fixed code: it says which check refused the frame, never its content.
            self.end(str(exc) if isinstance(exc, FeedError) else "INVALID_FRAME")
            raise FeedError(self.last_reason) from None
        return True

    async def reseed(self, generation):
        for asset in self.assets:
            if generation is not self.generation or generation is None:
                return
            try:
                raw = await asyncio.to_thread(_checked, self.rest, "book", market=self.market, asset_id=asset)
                book = self._book(raw, asset, "REST")
            except ReadError as exc:
                _refused(exc)
                continue
            except FeedDenied:
                raise
            except (ValueError, KeyError, TypeError):
                continue  # no timestamp/identity: REST cannot make a current book
            if generation is self.generation:
                floor = self.book_floor.get(asset)
                if (floor is None or book.stamp >= floor.stamp) and self._fresh(book.stamp):
                    self.rest_books[asset] = book
        try:
            r = await asyncio.to_thread(_checked, self.rest, "resolution", condition=self.condition)
        except ReadError as exc:
            _refused(exc)
        else:
            if generation is self.generation and r.get("condition_id") == self.condition:
                self.rest_resolution = r.get("state")
                self.rest_terminal_seen |= self.rest_resolution == "RESOLVED"

    def snapshot_view(self, asset):
        self._asset_for(asset)
        book = self.books.get(asset)
        # Keep independent sources: a WS book wins while fresh; otherwise
        # REST data can be observed but never mutate WS sequence or levels.
        if self.generation is not None and (book is None or not self._fresh(book.stamp)):
            rest_book = self.rest_books.get(asset)
            if rest_book is not None:
                book = rest_book
        trade = self.trades.get(asset)
        if self.generation is None:
            state, book, trade = self.last_reason, None, None
        else:
            state = "CURRENT" if book is not None and self._fresh(book.stamp) else (
                "STALE" if book is not None else "AWAITING_SNAPSHOT")
            if state != "CURRENT":
                book = None
            if trade is not None and not self._fresh(trade.stamp):
                trade = None
        return state, book, trade

    def _numbered(self, asset, ws, generation):
        """(whether the sequence vouches for this book of the stream, its position). A book nothing vouches for is refused."""
        position = self.sequence.get(asset)
        sequenced = asset in self.numbered_snapshot and position is not None
        if (ws is None or ws.source != "WS" or generation is None or generation is not self.generation
                or self.lifecycle is not None or self.rest_terminal_seen
                or (not ws.digest and not sequenced)):
            raise FeedError("PAPER_RECONCILIATION_REQUIRED")
        return sequenced, position

    async def paper_snapshot(self, asset):
        """Trusted caller only; never grant matching from an MCP input or a lone feed."""
        self._asset_for(asset)
        generation = self.generation
        self._numbered(asset, self.snapshot_view(asset)[1], generation)  # without a book of the stream nothing is asked
        # The book is read last and compared with the one of the stream at that moment: in a game being
        # played it changes several times a second, and what counts is that the two agree when it is used.
        # The state of the market is asked again before every read of the book, never carried over.
        for left in reversed(range(_BOOK_READS)):
            rows = await asyncio.to_thread(find_market, self.rest, self.condition, self.version)
            resolution = await asyncio.to_thread(_checked, self.rest, "resolution", condition=self.condition)
            if (generation is self.generation and resolution.get("condition_id") == self.condition
                    and resolution.get("state") == "RESOLVED"):
                self.rest_terminal_seen = True
            if (resolution.get("condition_id") != self.condition or resolution.get("state") != "UNRESOLVED"
                    or rows.get("closed") is not False or rows.get("active") is not True
                    or rows.get("acceptingOrders") is not True or rows.get("enableOrderBook") is not True
                    or rows.get("outcomeAssetIds") != self.assets):
                raise FeedError("PAPER_RECONCILIATION_REQUIRED")
            revision = self.revision
            raw = await asyncio.to_thread(_checked, self.rest, "book", market=self.market, asset_id=asset)
            rb = self._book(raw, asset, "REST")
            ws = self.snapshot_view(asset)[1]
            sequenced, position = self._numbered(asset, ws, generation)
            if ((sequenced or revision == self.revision) and (rb.bids, rb.asks, rb.stamp) == (ws.bids, ws.asks, ws.stamp)
                    and (ws.digest is None or rb.digest is None and sequenced or rb.digest == ws.digest)):
                break
            if not left:
                raise FeedError("PAPER_RECONCILIATION_REQUIRED")
        def wire(pairs):
            return tuple((format(p, "f"), format(q, "f")) for p, q in pairs)
        lease = None
        if sequenced:
            owner = get_ident()
            def current(candidate):
                return (get_ident() == owner and candidate is admitted and
                        generation is self.generation and self.books.get(asset) is ws and self.sequence.get(asset) == position and
                        asset in self.numbered_snapshot and self._fresh(ws.stamp) and
                        self.lifecycle is None and not self.rest_terminal_seen)
            lease = SequenceEvidence(self.condition, *position, current)
        admitted = PaperSnapshot(asset, ws.stamp, ws.digest, rb.digest, rb.stamp,
                                 wire(ws.bids), wire(ws.asks), wire(rb.bids), wire(rb.asks), "OPEN", lease)
        return admitted

    async def correlate_resolution(self):
        """Compare a notice with same-condition Data API, never settle locally."""
        notice, generation = self.lifecycle, self.generation
        if notice is None or notice[1] is None or generation is None or not self._fresh(notice[0]):
            return "INSUFFICIENT_IDENTITY"
        data = await asyncio.to_thread(_checked, self.rest, "resolution", condition=self.condition)
        if generation is not self.generation or notice != self.lifecycle:
            return "OBSERVATION_CHANGED"
        if data.get("condition_id") != self.condition or data.get("state") != "RESOLVED":
            return "TERMINAL_NOT_CONFIRMED"
        self.rest_terminal_seen = True
        payouts = (data.get("record") or {}).get("payouts")
        if payouts in ((0, 10**6), (10**6, 0)):
            return ("CONSISTENT_NOTICE" if self.assets[payouts.index(10**6)] == notice[1]
                    else "INCONSISTENT_NOTICE")
        return "PAYOUT_NOT_CORRELATABLE"

    async def correlate_trade(self, asset, *, limit):
        """Compare a bounded Data API sample, not a proof of execution or replay."""
        self._asset_for(asset)
        generation = self.generation
        _, _, observed = self.snapshot_view(asset)
        if observed is None or observed.transaction_hash is None:
            return "INSUFFICIENT_IDENTITY"
        data = await asyncio.to_thread(_checked, self.rest, "trades",
                                       condition=self.condition, limit=limit)
        _, _, current = self.snapshot_view(asset)
        if generation is not self.generation or current != observed:
            return "OBSERVATION_CHANGED"
        hits = sum(x.get("transaction_hash") == observed.transaction_hash and x.get("token_id") == asset
                   and x.get("side") == observed.side and x.get("price") == observed.price
                   and x.get("size") == observed.quantity and x.get("timestamp") == observed.stamp // 1000
                   for x in data["trades"])
        return "SAMPLE_MATCH" if hits == 1 else "AMBIGUOUS_SAMPLE" if hits else "NOT_OBSERVED"

    async def _cycle(self, ws, generation):
        # asyncio.timeout, not wait_for: on Python 3.11 wait_for can lose a cancellation
        # that arrives together with a message, and this loop would then never end.
        async with asyncio.timeout(5):
            await ws.send(json.dumps(self.subscription(), separators=(",", ":")))
        seed = asyncio.create_task(self.reseed(generation))
        next_ping = time.monotonic() + 10
        pong_due = None
        try:
            while generation is self.generation:
                if seed.done():
                    seed.result()
                t = time.monotonic()
                if pong_due is not None and t >= pong_due:
                    raise FeedError("HEARTBEAT_TIMEOUT")
                if pong_due is None and t >= next_ping:
                    async with asyncio.timeout(5):
                        await ws.send("PING")
                    pong_due = time.monotonic() + 10
                    next_ping = pong_due
                deadline = pong_due if pong_due is not None else next_ping
                try:
                    async with asyncio.timeout(max(0.001, deadline - t)):
                        msg = await ws.recv()
                except TimeoutError:
                    continue
                if msg == "PONG":
                    pong_due = None
                self.ingest(msg, generation)
        finally:
            # Always retire authorization before cancelling the worker
            # await. The HTTP worker itself can finish, but not publish.
            if self.generation is generation:
                self.end("RECOVERING")
            try:
                failure = await retire(seed)
            finally:
                # The retired child can already hold a refusal even if an
                # outer cancellation prevents retire() from returning it.
                observed = seed.exception() if seed.done() and not seed.cancelled() else None
                if isinstance(observed, FeedDenied) and not isinstance(observed, FeedRateLimited):
                    self.retired_denial = observed
            # A provider's refusal outranks the loss of the socket, never a cancellation.
            if isinstance(failure, FeedDenied) and not isinstance(sys.exc_info()[1], asyncio.CancelledError):
                raise failure

    async def run(self, open_socket, *, backoff=2):
        """Explicit private activation; no replay, fallback or retries after denial."""
        if not callable(open_socket) or type(backoff) is not int or not 1 <= backoff <= 300:
            raise FeedError("INVALID_SOCKET_CONFIGURATION")
        delay = backoff
        try:
            while True:
                generation, began = self.begin(), time.monotonic()
                try:
                    async with open_socket() as ws:
                        await self._cycle(ws, generation)
                except FeedDenied:
                    self.end("FEED_DENIED")
                    raise
                except (FeedError, OSError, TimeoutError):
                    self.end("RECOVERING")
                if time.monotonic() - began > 60:
                    delay = backoff  # it had been working: this is a new outage
                await asyncio.sleep(delay)
                delay = min(max(delay, backoff) * 2, max(backoff, 60))
        finally:
            if self.last_reason != "FEED_DENIED":
                self.end()


@asynccontextmanager
async def open_market_socket():
    """Only the fixed public market endpoint, standard TLS, no ambient proxy."""
    try:
        import websockets
        from websockets.asyncio.client import connect
        from websockets.exceptions import ConnectionClosed, InvalidHandshake, InvalidMessage, InvalidStatus
    except ImportError:
        raise FeedDenied("OPTIONAL_WEBSOCKET_DEPENDENCY_REQUIRED") from None
    if websockets.__version__ != "16.0" or not hasattr(connect, "process_redirect"):
        raise FeedDenied("UNVERIFIED_WEBSOCKET_VERSION")
    class NoRedirect(connect):
        def process_redirect(self, exc):
            return exc

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    try:
        context.load_verify_locations(cafile="/etc/ssl/certs/ca-certificates.crt")
    except OSError:
        raise FeedDenied("CA_TRUST_UNAVAILABLE") from None
    logger = logging.Logger("polymarket_paper_transport", level=logging.CRITICAL + 1)
    try:
        async with NoRedirect(ENDPOINT, ssl=context, proxy=None, logger=logger,
                              open_timeout=10, close_timeout=2, max_size=MAX_FRAME, max_queue=16,
                              compression=None, ping_interval=20, ping_timeout=15) as ws:
            yield ws
    except InvalidStatus as e:
        if e.response.status_code == 429:
            raise FeedRateLimited("HANDSHAKE_RATE_LIMITED") from None
        if e.response.status_code < 500:
            raise FeedDenied("HANDSHAKE_REFUSED", e.response.status_code) from None
        raise FeedError("HANDSHAKE_UNAVAILABLE") from None
    except (ssl.SSLError, InvalidHandshake) as e:
        # Cut before an answer is an outage; a bad certificate or answer is not.
        cause = e.__cause__ if isinstance(e, InvalidMessage) else e
        if isinstance(cause, (EOFError, ConnectionError, ssl.SSLEOFError, ssl.SSLZeroReturnError)):
            raise FeedError("HANDSHAKE_INTERRUPTED") from None
        raise FeedDenied("HANDSHAKE_UNVERIFIED") from None
    except ConnectionClosed as e:
        if e.rcvd is not None and (e.rcvd.code == 1008 or 3000 <= e.rcvd.code < 5000):
            raise FeedDenied("CLOSE_DENIED") from None
        raise FeedError("CONNECTION_CLOSED") from None
