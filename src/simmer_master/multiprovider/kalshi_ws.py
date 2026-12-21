"""One-market Kalshi WS fixture boundary; no dialing, credentials or signing."""
from dataclasses import dataclass
import re
from threading import RLock
from types import MappingProxyType

from .core import MarketKey, Profile
from .kalshi_public import DEMO_PUBLIC, PRODUCTION_PUBLIC, _ticker


ASYNCAPI_SHA256 = "0e23f347fb50a477a6a4efe8eeac8640caa8a02a89bc2a15f677b8c59647ba39"
ROOTS = MappingProxyType({
    PRODUCTION_PUBLIC: "wss://external-api-ws.kalshi.com/trade-api/ws/v2",
    DEMO_PUBLIC: "wss://external-api-ws.demo.kalshi.co/trade-api/ws/v2",
})
CHANNEL = "orderbook_delta"
SOURCE = "KALSHI_WS_FIXTURE"
_MAX = 2**63 - 1
_PRICE_SCALE = 1_000_000
_PRICE = re.compile(r"(0|1)(?:\.([0-9]{1,6}))?")
_COUNT = re.compile(r"(-?)([0-9]{1,17})\.([0-9]{2})")
_MARKET_ID = re.compile(r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}")
_CONTEXT = re.compile(r"[A-Za-z0-9_.-]{1,128}")
_MAX_LEVELS = 100_000


def _integer(value, minimum=0):
    if type(value) is not int or not minimum <= value <= _MAX:
        raise ValueError("Invalid fixture integer")
    return value


def _price(value):
    match = _PRICE.fullmatch(value) if type(value) is str else None
    if not match:
        raise ValueError("Invalid fixed-point price")
    whole, fraction = match.groups()
    units = int(whole) * _PRICE_SCALE + int((fraction or "").ljust(6, "0"))
    if not 0 < units < _PRICE_SCALE:
        raise ValueError("Invalid fixed-point price")
    return units


def _count(value):
    match = _COUNT.fullmatch(value) if type(value) is str else None
    if not match:
        raise ValueError("Invalid fixed-point count")
    sign, whole, cents = match.groups()
    units = _integer(int(whole) * 100 + int(cents))
    return -units if sign else units


def _render(n, scale, places):
    return f"{n // scale}.{n % scale:0{places}d}"


def _market_id(value):
    if type(value) is not str or not _MARKET_ID.fullmatch(value):
        raise ValueError("Invalid market UUID")
    return value.lower()


def _levels(payload, name, *, no=False):
    rows = payload.get(name, [])
    if type(rows) is not list or len(rows) > _MAX_LEVELS:
        raise ValueError("Invalid snapshot levels")
    result = {}
    for entry in rows:
        if type(entry) is not list or len(entry) != 2:
            raise ValueError("Invalid snapshot level")
        p, q = _price(entry[0]), _count(entry[1])
        p = _PRICE_SCALE - p if no else p
        if p in result or q <= 0:
            raise ValueError("Duplicate or invalid snapshot level")
        result[p] = q
    return tuple(sorted(result.items()))


@dataclass(frozen=True, slots=True)
class Scope:
    """Trusted, non-secret fixture identity, not proof of provider entitlement."""
    market: MarketKey
    auth_context: str
    permission: str

    def __post_init__(self):
        if (type(self.market) is not MarketKey or type(self.market.profile) is not Profile
                or self.market.profile not in ROOTS
                or type(self.auth_context) is not str or not _CONTEXT.fullmatch(self.auth_context)
                or self.permission != "market_data"):
            raise ValueError("Explicit scoped fixture market data required")
        _ticker(self.market.native_id)


@dataclass(frozen=True, slots=True)
class Fence:
    """Host-stored positive exchange floor and identity only; no quote or SID."""
    scope: Scope
    clock: int
    market_id: str

    def __post_init__(self):
        if type(self.scope) is not Scope:
            raise ValueError("Invalid fence scope")
        _integer(self.clock, 1)
        if _market_id(self.market_id) != self.market_id:
            raise ValueError("Noncanonical fence market ID")


@dataclass(frozen=True, slots=True)
class View:
    state: str
    market: MarketKey
    source: str = SOURCE
    yes_bids: tuple = ()
    no_bids: tuple = ()
    derived_best_yes_ask: str | None = None
    derived_best_no_ask: str | None = None
    exchange_clock: int | None = None
    received_ms: int | None = None


def _frame(frame, ticker):
    if type(frame) is not dict or type(frame.get("msg")) is not dict:
        raise ValueError("Invalid frame")
    msg = frame["msg"]
    if msg.get("market_ticker") != ticker:
        raise ValueError("Wrong market ticker")
    sid, seq = (_integer(frame.get(field), 1) for field in ("sid", "seq"))
    kind = frame.get("type")
    ex = _integer(msg.get("clock"), int(kind == "orderbook_delta"))
    native_id = msg.get("market_id")
    if kind == "orderbook_snapshot":
        yes = _levels(msg, "yes_dollars_fp")
        no = _levels(msg, "no_dollars_fp", no=True)
        if native_id == "" and ex == 0 and not (yes or no):
            return sid, seq, kind, ex, None, (yes, no)
        if ex == 0 and (yes or no):
            raise ValueError("Unversioned snapshot levels")
        payload = yes, no
    elif kind == "orderbook_delta":
        side = msg.get("side")
        if side not in ("yes", "no"):
            raise ValueError("Wrong side")
        px, q = _price(msg.get("price_dollars")), _count(msg.get("delta_fp"))
        if q == 0:
            raise ValueError("Zero delta")
        payload = side, px if side == "yes" else _PRICE_SCALE - px, q
    else:
        raise ValueError("Unsupported channel frame")
    return sid, seq, kind, ex, _market_id(native_id), payload


class KalshiFixtureBook:
    """Injected session must prove exact fixture scope before one subscription.

    Session API: authenticated_scope, send(command), close(). Host opener gets
    (canonical_url, scope, receive, disconnected); it is trusted and fixture-only.
    Neither session payloads nor the market view can choose an endpoint.
    """

    def __init__(self, scope, *, open_fixture, clock_ms, max_age_ms, fence=None):
        if type(scope) is not Scope or not callable(open_fixture) or not callable(clock_ms):
            raise ValueError("Explicit fixture and local clock required")
        if fence is not None and (type(fence) is not Fence or fence.scope != scope):
            raise ValueError("Fence scope mismatch")
        self._scope = scope
        self._open, self._clock = open_fixture, clock_ms
        self._max_age = _integer(max_age_ms, 1)
        self._lock = RLock()
        self._epoch, self._session = None, None
        self._floor = fence
        self._market_id_seen = fence.market_id if fence is not None else None
        self._local_high = None
        self._state = "DISCONNECTED"
        self._clear()

    @property
    def scope(self):
        return self._scope

    def _clear(self):
        self._sid = self._seq = self._last_frame = self._last_clock = self._snapshot_clock = None
        self._levels, self._received = None, None

    @staticmethod
    def _close(session):
        if session is not None:
            close = getattr(session, "close", None)
            if callable(close):
                try:
                    close()
                except (OSError, ValueError):
                    # The generation has already retired; a failed teardown
                    # cannot give this fixture authority over another epoch.
                    pass

    def _drop(self, epoch, state):
        with self._lock:
            if self._epoch is not epoch:
                return None
            previous = self._session
            self._session, self._epoch, self._state = None, None, state
            self._clear()
            return previous

    def _retire(self, epoch, state):
        self._close(self._drop(epoch, state))

    def close(self):
        with self._lock:
            current = self._drop(self._epoch, "DISCONNECTED")
        self._close(current)

    def start(self):
        """Start/recover with a fresh connection rather than repeated subscribe."""
        epoch = object()
        with self._lock:
            previous = self._drop(self._epoch, "CONNECTING")
            self._epoch = epoch
        self._close(previous)
        session = None
        try:
            session = self._open(ROOTS[self.scope.market.profile], self.scope,
                                 lambda payload: self._receive(epoch, payload),
                                 lambda: self._retire(epoch, "DISCONNECTED"))
            identity = getattr(session, "authenticated_scope", None)
            bound = (type(identity) is Scope and identity == self.scope
                     and callable(getattr(session, "send", None))
                     and callable(getattr(session, "close", None)))
            with self._lock:
                active = self._epoch is epoch
                if bound and active:
                    self._session = session
                    self._state = "WAIT_ACK"
                    installed = session
                    session = None
                else:
                    installed = None
            if installed is None:
                if active:
                    self._retire(epoch, "AUTH_SCOPE_DENIED")
                self._close(session)
                return "AUTH_SCOPE_DENIED" if active else "SUPERSEDED"
            installed.send({"id": 1, "cmd": "subscribe", "params": {
                "channels": [CHANNEL], "market_ticker": self.scope.market.native_id,
                "update_interval_ms": 0, "use_yes_price": True,
            }})
        except (OSError, ValueError, TypeError, AttributeError):
            self._retire(epoch, "TRANSPORT_UNAVAILABLE")
            return "TRANSPORT_UNAVAILABLE"
        with self._lock:
            return self._state if self._epoch is epoch else "SUPERSEDED"

    def _now(self):
        ms = _integer(self._clock())
        if self._local_high is not None and ms < self._local_high:
            raise ValueError("Local clock regression")
        self._local_high = ms
        return ms

    def _accept(self, frame, now):
        if type(frame) is not dict:
            raise ValueError("Invalid frame")
        if frame.get("type") == "subscribed":
            msg = frame.get("msg")
            if (self._state != "WAIT_ACK" or _integer(frame.get("id"), 1) != 1
                    or type(msg) is not dict or msg.get("channel") != CHANNEL):
                raise ValueError("Uncorrelated subscription acknowledgement")
            self._sid = _integer(msg.get("sid"), 1)
            self._state = "WAIT_SNAPSHOT"
            return "ACK"
        parsed = _frame(frame, self.scope.market.native_id)
        sid, seq, kind, exchange, market_id, payload = parsed
        if sid != self._sid:
            raise ValueError("Wrong subscription")
        if self._seq is not None:
            if seq < self._seq:
                return "REPLAY_OLD"
            if seq == self._seq:
                if parsed != self._last_frame:
                    return "SEQ_CONFLICT"
                return "REPLAY"
            if seq != self._seq + 1:
                return "SEQ_GAP"
        if ((self._floor is not None and exchange < self._floor.clock)
                or (self._market_id_seen is not None and market_id != self._market_id_seen)):
            return "EXCHANGE_FENCE"
        if kind == "orderbook_snapshot":
            if self._levels is not None and exchange == self._last_clock and payload != self._book_tuple():
                return "SNAPSHOT_CONFLICT"
            next_book = tuple(dict(side) for side in payload)
            self._snapshot_clock = exchange
        else:
            if self._levels is None:
                return "SNAPSHOT_REQUIRED"
            # Action clocks may repeat for distinct deltas, but not for a delta
            # already included by the most recent authoritative snapshot.
            if exchange <= self._snapshot_clock or exchange < self._last_clock:
                return "EXCHANGE_FENCE"
            side, price, delta = payload
            target = 0 if side == "yes" else 1
            next_book = tuple(dict(levels) for levels in self._levels)
            quantity = next_book[target].get(price, 0) + delta
            _integer(quantity)
            if quantity:
                next_book[target][price] = quantity
                if len(next_book[target]) > _MAX_LEVELS:
                    raise ValueError("Fixture book capacity exceeded")
            else:
                next_book[target].pop(price, None)
        if market_id is not None:
            self._market_id_seen = market_id
        if exchange:
            self._floor = Fence(self.scope, exchange, market_id)
        self._levels, self._seq, self._last_frame = next_book, seq, parsed
        self._last_clock, self._received, self._state = exchange, now, "CURRENT"
        return "APPLIED"

    def _book_tuple(self):
        return tuple(tuple(sorted(side.items())) for side in self._levels)

    def _receive(self, epoch, frame):
        with self._lock:
            if self._epoch is not epoch:
                return "SUPERSEDED"
            try:
                now = self._now()
            except (OSError, ValueError, TypeError):
                reason = "LOCAL_CLOCK_INVALID"
            else:
                try:
                    reason = self._accept(frame, now)
                except (ValueError, TypeError):
                    reason = "INVALID_FRAME"
            if reason in {"ACK", "APPLIED", "REPLAY_OLD", "REPLAY"}:
                return reason
            previous = self._drop(epoch, reason)
        self._close(previous)
        return reason

    def checkpoint(self):
        """Return the trusted exchange fence, never the source of a fresh view."""
        with self._lock:
            return self._floor

    def view(self):
        with self._lock:
            try:
                now = self._now()
            except (OSError, ValueError, TypeError):
                pending = self._drop(self._epoch, "LOCAL_CLOCK_INVALID")
            else:
                pending = None
            state = self._state
            market = self.scope.market
            if self._levels is not None:
                if now - self._received >= self._max_age:
                    return View("STALE", market)
                yes, no = self._book_tuple()
                def render(side):
                    return tuple((_render(p, _PRICE_SCALE, 6), _render(q, 100, 2)) for p, q in side)
                return View(state if yes or no else "EMPTY_UNCONFIRMED", market, SOURCE,
                            render(yes), render(no),
                            _render(_PRICE_SCALE - no[-1][0], _PRICE_SCALE, 6) if no else None,
                            _render(_PRICE_SCALE - yes[-1][0], _PRICE_SCALE, 6) if yes else None,
                            self._last_clock, self._received)
        self._close(pending)
        return View(state, market)
