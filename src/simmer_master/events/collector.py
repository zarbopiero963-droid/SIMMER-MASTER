"""One process, explicit subscriptions, no transport or execution dependencies."""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from threading import RLock

from ..multiprovider.core import MarketKey


class Transport(Enum):
    WEBSOCKET = "websocket"
    WEBHOOK = "webhook"
    POLL = "poll"


def _text(x):
    return type(x) is str and 0 < len(x) <= 256 and x.isprintable() and x == x.strip()


def _utc(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Explicit timestamp and timezone required")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True, slots=True)
class Stream:
    market: MarketKey
    feed: str
    transport: Transport

    def __post_init__(self):
        if not isinstance(self.market, MarketKey) or not _text(self.feed) or not isinstance(self.transport, Transport):
            raise ValueError("Explicit scoped stream required")


@dataclass(frozen=True, slots=True)
class Frame:
    stream: Stream
    sequence: int
    snapshot: bool
    source_at: datetime
    fields: tuple[tuple[str, str | None], ...]

    def __post_init__(self):
        if (not isinstance(self.stream, Stream) or type(self.sequence) is not int or
                self.sequence < 0 or type(self.snapshot) is not bool or type(self.fields) is not tuple):
            raise ValueError("Invalid normalized frame")
        if (len(self.fields) > 4096 or not all(type(pair) is tuple and len(pair) == 2 and
                _text(pair[0]) and (_text(pair[1]) or (pair[1] is None and not self.snapshot)) for pair in self.fields)
                or len(dict(self.fields)) != len(self.fields)):
            raise ValueError("Invalid frame fields")
        object.__setattr__(self, "source_at", _utc(self.source_at))
        object.__setattr__(self, "fields", tuple(sorted(self.fields)))


@dataclass(frozen=True, slots=True)
class View:
    stream: Stream
    status: str
    sequence: int | None
    source_at: datetime | None
    received_at: datetime | None
    values: tuple[tuple[str, str], ...] = ()
    oldest_source_at: datetime | None = None
    field_source_at: tuple[tuple[str, datetime], ...] = ()


@dataclass
class _State:
    generation: object = field(default_factory=object)
    status: str = "awaiting_snapshot"
    last: Frame | None = None
    watermark: int = -1
    received: datetime | None = None
    values: dict[str, tuple[str, datetime]] = field(default_factory=dict)
    content_at: datetime | None = None
    read_high: datetime | None = None
    clock_floor: datetime | None = None


class Collector:
    """Trusted adapters supply normalized frames; consumers only receive atomic views.

    Cursors are per-stream integer sequences for one subscription generation.
    Deltas must be contiguous. A gap requires an authoritative snapshot at or
    beyond the watermark; no fallback, automatic reconnect or replay is provided.
    """
    def __init__(self, *, max_age: timedelta, capacity: int = 256):
        if not isinstance(max_age, timedelta) or max_age <= timedelta(0) or type(capacity) is not int or capacity <= 0:
            raise ValueError("Positive age and capacity required")
        self._max_age = max_age
        self._capacity = capacity
        self._streams: dict[Stream, _State] = {}
        self._lock = RLock()

    def subscribe(self, stream: Stream) -> object:
        """Return the opaque token to bind at adapter subscription, before delivery."""
        if not isinstance(stream, Stream):
            raise ValueError("Explicit scoped stream required")
        with self._lock:
            if stream not in self._streams:
                if len(self._streams) >= self._capacity:
                    raise ValueError("Collector subscription capacity reached")
                self._streams[stream] = _State()
            return self._streams[stream].generation

    def unsubscribe(self, stream: Stream):
        with self._lock:
            self._state(stream)
            del self._streams[stream]

    def _state(self, stream: Stream):
        if not isinstance(stream, Stream) or stream not in self._streams:
            raise ValueError("Stream not subscribed")
        return self._streams[stream]

    def disconnect(self, stream: Stream):
        with self._lock:
            self._state(stream).status = "disconnected"

    def ingest(self, frame: Frame, *, generation: object, received_at: datetime) -> str:
        received_at = _utc(received_at)
        if not isinstance(frame, Frame):
            raise ValueError("Invalid frame provenance")
        with self._lock:
            state = self._state(frame.stream)
            if generation is not state.generation:
                return "wrong_subscription"
            last = state.last
            if frame.sequence < state.watermark:
                return "older" if frame.snapshot or state.status != "gap" else "gap"
            if last is not None and frame.sequence == last.sequence:
                if frame == last:
                    return "duplicate"
                state.status = "conflict"
                return "conflict"
            if not frame.snapshot:
                if state.status != "ready":
                    state.watermark = max(state.watermark, frame.sequence)
                    return state.status
                if frame.sequence != last.sequence + 1:
                    state.status = "gap"
                    state.watermark = frame.sequence
                    return state.status
            if (frame.source_at > received_at
                    or last is not None and (frame.source_at < last.source_at or received_at < state.received)
                    or state.clock_floor is not None and frame.source_at < state.clock_floor):
                state.watermark = max(state.watermark, frame.sequence)
                if state.status != "gap":
                    state.status = "clock_error"
                return state.status
            values = {} if frame.snapshot else state.values.copy()
            for k, v in frame.fields:
                if v is None:
                    values.pop(k, None)
                else:
                    values[k] = (v, frame.source_at)
            if len(values) > 4096:
                state.status = "overflow"
                state.watermark = frame.sequence
                return state.status
            state.clock_floor = None
            state.status, state.last, state.received, state.values = "ready", frame, received_at, values
            if frame.snapshot or frame.fields:
                state.content_at = frame.source_at
            state.watermark = frame.sequence
            return "accepted"

    def read(self, stream: Stream, *, now: datetime) -> View:
        now = _utc(now)
        with self._lock:
            state = self._state(stream)
            status = state.status
            last = state.last
            if ((state.read_high is not None and now < state.read_high)
                    or (state.received is not None and now < state.received)):
                # Do not let a wall-clock correction resurrect an expired view.
                # Preserve stronger gap/overflow/disconnect diagnostics.
                state.clock_floor = max(t for t in (state.clock_floor, state.read_high, state.received) if t is not None)
                if status in {"ready", "clock_error"}:
                    state.status = status = "clock_error"
            else:
                state.read_high = now
            oldest = min((ts for _, ts in state.values.values()), default=state.content_at)
            if status == "ready":
                status = "stale" if now - oldest >= self._max_age else "fresh"
            return View(
                stream, status, last.sequence if last else None, last.source_at if last else None,
                state.received,
                tuple(sorted((k, v) for k, (v, _) in state.values.items())) if status == "fresh" else (),
                oldest,
                tuple(sorted((k, ts) for k, (_, ts) in state.values.items())) if status == "fresh" else (),
            )
