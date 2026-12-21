"""One Toronto book subscription boundary; no sockets, tokens or provider writes."""
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import json
import re
from threading import RLock

from .sx_v3_read import SXV3Read, TORONTO

_TEXT = re.compile(r"[A-Za-z0-9._:-]{1,256}")
_DEC = re.compile(r"[0-9]{1,96}(?:\.[0-9]{1,96})?")


def _text(x):
    if type(x) is not str or not _TEXT.fullmatch(x):
        raise ValueError("Invalid SX identifier")
    return x


def _integer(x):
    if type(x) is not int or not 0 <= x < 2**63:
        raise ValueError("Invalid SX timestamp or cursor")
    return x


@dataclass(frozen=True)
class Fence:
    market: str
    event: str
    account: str
    version: str
    digest: str


@dataclass(frozen=True)
class Lease:
    account: str
    expires_ms: int


@dataclass(frozen=True)
class Book:
    version: str
    sides: tuple
    digest: str


def _book(payload, market, event):
    if (type(payload) is not dict or payload.get("marketHash") != market
            or payload.get("eventId", event) != event):
        raise ValueError("SX book outside subscription")
    version = _text(payload.get("version"))
    sides = []
    for side in ("outcomeOne", "outcomeTwo"):
        rows = payload.get(side)
        if type(rows) is not list or len(rows) > 1024:
            raise ValueError("Invalid SX levels")
        out = []
        seen = set()
        for row in rows:
            if type(row) is not dict:
                raise ValueError("Invalid SX level")
            odds, size = row.get("percentageOdds"), row.get("size")
            if any(type(x) is not str or not _DEC.fullmatch(x) for x in (odds, size)):
                raise ValueError("Invalid SX level units")
            price = Decimal(odds)
            if not 0 < price < 10**20 or Decimal(size) <= 0 or price in seen:
                raise ValueError("Invalid maker level order")
            seen.add(price)
            stamp = row.get("newestOrderCreatedAtMs")
            if stamp is not None:
                _integer(stamp)
            out.append((odds, size, stamp))
        sides.append(tuple(out))
    canonical = [[(format(Decimal(p), "f").rstrip("0").rstrip(".") if "." in p else str(int(p)),
                   format(Decimal(q), "f").rstrip("0").rstrip(".") if "." in q else str(int(q)))
                  for p,q,_ in side] for side in sides]
    digest = hashlib.sha256(json.dumps(canonical, separators=(",", ":")).encode()).hexdigest()
    return Book(version, tuple(sides), digest)


class TorontoBook:
    """Trusted serial fixture boundary. Proof clock is caller-supplied monotonic ms.

    Only monotone version fences restore; a restart never restores visible book,
    transport cursor, or lease. Install a new explicitly scoped session to seed.
    """
    def __init__(self, *, profile, account, market, event, freshness_ms, checkpoint=None):
        if profile != TORONTO:
            raise ValueError("Toronto required")
        self.account, self.market, self.event = map(_text, (account, market, event))
        self.freshness = _integer(freshness_ms)
        if not self.freshness:
            raise ValueError("Freshness required")
        if checkpoint is not None:
            if (type(checkpoint) is not Fence or (checkpoint.account, checkpoint.market, checkpoint.event)
                    != (self.account, self.market, self.event)
                    or not re.fullmatch(r"[a-f0-9]{64}", checkpoint.digest)):
                raise ValueError("Wrong checkpoint scope")
            _text(checkpoint.version)
        self._lock = RLock()
        self._fence = checkpoint
        self._book = self._gen = self._epoch = self._offset = None
        self._expires = self._at = self._clock = 0
        self._status = "DISCONNECTED"

    def _time(self, now):
        now = _integer(now)
        if now < self._clock:
            self._book, self._gen, self._status = None, None, "CLOCK_REGRESSION"
            raise ValueError("SX clock regression")
        self._clock = now
        if self._gen is not None and now >= self._expires:
            self._book, self._gen, self._status = None, None, "EXPIRED"
        return now

    def start(self, lease, *, now):
        """Install explicit lease metadata (never a token), rotate generation."""
        with self._lock:
            self._time(now)
            if (type(lease) is not Lease or lease.account != self.account
                    or _integer(lease.expires_ms) <= now):
                raise ValueError("Invalid SX lease")
            self._gen, self._book = object(), None
            self._epoch = self._offset = None
            self._expires, self._status = lease.expires_ms, "NEED_SEED"
            return self._gen

    def disconnect(self, generation):
        with self._lock:
            if generation is not None and generation is self._gen:
                self._gen, self._book, self._status = None, None, "DISCONNECTED"

    def _accept(self, book, now, source):
        f = self._fence
        if f is not None and book.version < f.version:
            return "OLDER"
        if f is not None and book.version == f.version:
            if book.digest != f.digest:
                self._book, self._gen, self._status = None, None, "CONFLICT"
                return "CONFLICT"
            if self._book is not None:
                return "DUPLICATE"
        self._fence = Fence(self.market, self.event, self.account, book.version, book.digest)
        self._book, self._at, self._status = book, now, source
        return source

    def publication(self, payload, *, generation, epoch, offset, now):
        with self._lock:
            if generation is None or generation is not self._gen:
                return "INACTIVE"
            self._time(now)
            if generation is not self._gen:
                return "INACTIVE"
            epoch, offset = _text(epoch), _integer(offset)
            try:
                if type(payload) is not dict or payload.get("eventId") != self.event:
                    raise ValueError("Invalid SX event")
                book = _book(payload, self.market, self.event)
            except ValueError:
                self._book, self._gen, self._status = None, None, "INVALID_FRAME"
                raise
            if self._epoch is not None and (epoch != self._epoch or offset > self._offset + 1):
                self._book, self._gen, self._status = None, None, "GAP"
                return "GAP"
            if self._offset is not None and offset <= self._offset:
                f = self._fence
                if f is not None and f.version == book.version and f.digest != book.digest:
                    self._book, self._gen, self._status = None, None, "CONFLICT"
                    return "CONFLICT"
                return "CURSOR_REPLAY"
            self._epoch, self._offset = epoch, offset
            return self._accept(book, now, "STREAM")

    def snapshot(self, reader, *, generation, requested_ms, clock):
        """Same-account, pinned Toronto market reader only; never restores a cursor."""
        if type(reader) is not SXV3Read or reader.profile != TORONTO or reader.account != self.account:
            raise ValueError("Wrong SX read profile")
        with self._lock:
            if generation is None or generation is not self._gen:
                return "INACTIVE"
            self._time(requested_ms)
            if generation is not self._gen:
                return "INACTIVE"
        data = reader.read("getMarketOrderbookSnapshotV3", account=self.account,
                           marketHash=self.market, showTakerPerspective=False)["data"]
        book = _book(data, self.market, self.event)
        with self._lock:
            if generation is not self._gen:
                return "INACTIVE"
            now = self._time(clock())
            if generation is not self._gen:
                return "INACTIVE"
            if now - requested_ms >= self.freshness:
                return "STALE_SNAPSHOT"
            return self._accept(book, requested_ms, "REST_SEED")

    def view(self, *, now):
        with self._lock:
            self._time(now)
            if self._book is not None and now - self._at >= self.freshness:
                return "STALE", None
            return self._status, self._book

    def checkpoint(self):
        with self._lock:
            return self._fence


class TorontoFixtureSubscription:
    """Injected subscriber lifecycle; connect must return a local fixture session.

    Session.subscribe(channel, callback) must return after installing callback.
    Session.close() must stop callbacks; the generation independently fences
    callbacks already in flight. One explicit seed attempt per connection;
    recovery never claims a cursor the single-market cache cannot replay.
    """
    def __init__(self, book, reader, *, connect, clock):
        if (type(book) is not TorontoBook or type(reader) is not SXV3Read
                or reader.profile != TORONTO or reader.account != book.account
                or not callable(connect) or not callable(clock)):
            raise ValueError("Wrong SX fixture subscription profile")
        self._book, self._reader = book, reader
        self._connect, self._clock = connect, clock
        self._session = self._gen = None

    def close(self):
        session, generation = self._session, self._gen
        self._session = self._gen = None
        self._book.disconnect(generation)
        if session is not None:
            session.close()

    def connect_and_seed(self, lease):
        """One reconnect/renewal attempt; no retries, history, or token issuance."""
        self.close()
        generation = self._book.start(lease, now=self._clock())
        self._gen = generation

        def receive(payload, epoch, offset):
            return self._book.publication(payload, generation=generation,
                                          epoch=epoch, offset=offset, now=self._clock())

        try:
            self._session = self._connect(TORONTO, self._book.account)
            self._session.subscribe(f"orderbook_v3:{self._book.market}", receive)
            return self._book.snapshot(self._reader, generation=generation,
                                       requested_ms=self._clock(), clock=self._clock)
        except Exception:
            self.close()
            raise
