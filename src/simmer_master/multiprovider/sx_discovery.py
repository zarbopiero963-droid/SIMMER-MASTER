"""Public SX Toronto catalog projection, using the existing GET-only reader."""

from copy import deepcopy
from decimal import Decimal
from math import isfinite
import re
from secrets import token_urlsafe
from time import monotonic

from .discovery import CatalogPage, CatalogScan, scan_catalog
from .sx_production_projection import NAMES, without_breaks
from .sx_v3_read import ReadError, SXV3Read, TORONTO

_FILTERS = frozenset({
    "onlyMainLine", "eventId", "leagueId", "sportIds", "liveOnly",
    "betGroup", "type", "pageSize", "gameTime",
})
_TEXT = ("status", "outcomeOneName", "outcomeTwoName", "outcomeVoidName",
         "group1", "leagueLabel", "sportLabel")
_WHOLE = ("sportId", "leagueId", "type", "gameTime")
_BOOL = ("liveEnabled", "mainLine", "hasVolume")


def _market_event_identity(record):
    # SX's documented V3 Market row uses sportXeventId (lowercase e).
    # D1 has historically exposed the normalized sportXEventId field. Retain
    # that existing output and accept its historical upstream spelling only
    # when unambiguous. Never choose between conflicting or invalid aliases.
    event_ids = [record[k] for k in ("sportXeventId", "sportXEventId") if k in record]
    if not event_ids:
        return None
    if (any(type(v) is not str or not 1 <= len(v) <= 512
            or not v.isprintable() or v != v.strip() for v in event_ids)
            or len(set(event_ids)) != 1):
        raise ValueError("Invalid Toronto market event identity")
    return event_ids[0]


def _project(record):
    market = {"marketHash": record["marketHash"]}
    event = _market_event_identity(record)
    if event is not None:
        market["sportXEventId"] = event
    for key in _TEXT:
        value = record.get(key)
        if _context_text(key, value):
            market[key] = value
    for key in _WHOLE:
        value = record.get(key)
        if type(value) is int and 0 <= value <= 2**53 - 1:
            market[key] = value
    for key in _BOOL:
        if type(record.get(key)) is bool:
            market[key] = record[key]
    if "line" in record:
        line = record["line"]
        if line is None or type(line) is int or (type(line) is Decimal and line.is_finite()):
            market["line"] = line
    # Active catalog presence does not prove a usable quote, liquidity or
    # authority to trade. No account data, provider blob or cursor is returned.
    return market


def _market_params(reader, filters):
    if (type(reader) is not SXV3Read or reader.profile != TORONTO
            or type(filters) is not dict or set(filters) - _FILTERS
            or {"type", "betGroup"} <= filters.keys()):
        raise ValueError("Invalid Toronto catalog scope or filters")
    params = {name: list(value) if type(value) is list else value for name, value in filters.items()}
    params.setdefault("pageSize", 25)
    if type(params["pageSize"]) is not int or not 1 <= params["pageSize"] <= 100:
        raise ValueError("Invalid Toronto market page size")
    return params


def _read_market_page(reader, params, cursor):
    query = dict(params)
    if cursor is not None:
        query["paginationKey"] = cursor
    data = reader.read("getActiveMarkets", **query)["data"]
    rows = tuple(_project(row) for row in data["markets"])
    key = data.get("nextKey")
    if len(rows) > params["pageSize"] or (key is not None and (not key or len(key) > 4096)):
        raise ValueError("Invalid Toronto market page")
    for row in rows:
        if (("eventId" in params and row.get("sportXEventId") != params["eventId"])
                or ("leagueId" in params and row.get("leagueId") != params["leagueId"])
                or ("sportIds" in params and row.get("sportId") not in params["sportIds"])):
            raise ValueError("Market outside requested parent")
    return CatalogPage(rows, key)


def read_toronto_catalog(reader, *, filters, max_pages=4, max_age_seconds=20):
    """Single bounded view when no continuation state is retained."""
    params = _market_params(reader, filters)
    return scan_catalog(lambda cursor: _read_market_page(reader, params, cursor),
                        lambda row: row["marketHash"].lower(),
                        max_pages=max_pages, max_age_seconds=max_age_seconds)


MARKET_CURSOR = r"^[A-Za-z0-9_-]{24}$"


class TorontoMarketPager:
    """One bounded batch per call, preserving native pagination privately."""
    def __init__(self, reader, *, clock=monotonic):
        self._reader = reader
        self._clock = clock
        self._walks = {}

    def _time(self):
        now = self._clock()
        for token, state in tuple(self._walks.items()):
            if not 0 <= now - state["time"] < 120:
                del self._walks[token]
        return now

    def open(self, filters, max_pages):
        params = _market_params(self._reader, filters)
        if type(max_pages) is not int or not 1 <= max_pages <= 4:
            raise ValueError("Invalid Toronto market batch size")
        now = self._time()
        active = {id(v) for v in self._walks.values() if v["active"] is not None}
        if len(active) >= 2:
            return self._result([], False, "TRAVERSAL_CAPACITY", 0.0, None)
        completed = [(token, prior) for token, prior in self._walks.items() if prior["active"] is None]
        if len(completed) >= 2:
            del self._walks[min(completed, key=lambda pair: pair[1]["time"])[0]]
        state = dict(params=params, pages=max_pages, time=now, upstream=None, keys=set(), ids=set(),
                     active=None, previous=None, last=None)
        return self._batch(state, now)

    @staticmethod
    def _result(rows, complete, reason, age, cursor):
        return {"markets": rows, "complete": complete, "reason": reason, "age_seconds": age,
                "nextCursor": cursor, "dataMode": "PROVIDER_PAGE_BATCH",
                "coverage": "NON_ATOMIC_PROVIDER_TRAVERSAL",
                "freshness": ("UNAVAILABLE" if not rows and not complete else "WITHIN_READ_WINDOW")}

    def _batch(self, state, start):
        old = state["active"]
        cursor = state["upstream"]
        keys, ids, rows = set(), set(), []
        reason, complete, retryable = None, False, False
        for _ in range(state["pages"]):
            try:
                page = _read_market_page(self._reader, state["params"], cursor)
            except ReadError as exc:
                reason, retryable = "UPSTREAM_READ_FAILED", exc.code in {
                    "TRANSPORT_FAILED", "PROVIDER_RATE_LIMIT", "PROVIDER_UNAVAILABLE"}
                break
            except ValueError:
                reason = "INVALID_PAGE"
                break
            age = self._clock() - start
            if not isfinite(age) or age < 0 or age >= 20:
                # The batch was not committed. Keep a previous cursor usable.
                return self._result([], False, "STALE_SCAN" if age >= 20 else "CLOCK_UNCERTAIN",
                                    max(0.0, age) if isfinite(age) else 0.0, old)
            staged = {row["marketHash"].lower() for row in page.rows}
            if len(staged) != len(page.rows) or staged & ids or staged & state["ids"]:
                reason = "PAGINATION_DRIFT"
                break
            if page.next_page is not None and (page.next_page in keys or page.next_page in state["keys"]):
                reason = "CURSOR_REPEATED"
                break
            # Explicit, conservative resource boundary, never mark coverage complete.
            if len(ids) + len(staged) + len(state["ids"]) > 100_000 or len(state["keys"]) + len(keys) >= 10_000:
                reason = "TRAVERSAL_RESOURCE_LIMIT_NARROW_FILTERS"
                break
            ids.update(staged)
            rows.extend(page.rows)
            cursor = page.next_page
            if cursor is None:
                complete = True
                break
            keys.add(cursor)
        if not complete and reason is None:
            reason = "PAGE_BUDGET"
        age = self._clock() - start
        if not isfinite(age) or age < 0 or age >= 20:
            return self._result([], False, "STALE_SCAN" if age >= 20 else "CLOCK_UNCERTAIN",
                                max(0.0, age) if isfinite(age) else 0.0, old)
        if retryable and not rows and old is not None:
            return self._result([], False, reason, age, old)
        next_cursor = token_urlsafe(18) if cursor is not None and (reason == "PAGE_BUDGET" or retryable) else None
        result = self._result(rows, complete, reason, age, next_cursor)
        # Keep at most the last emitted chunk for a lost response and one current
        # continuation. Retrying an older cursor will never silently restart.
        previous = state["previous"]
        if previous is not None:
            del self._walks[previous]
        state.update(active=next_cursor, previous=old, last=deepcopy(result), upstream=cursor,
                     time=start + age)
        state["ids"].update(ids)
        state["keys"].update(keys)
        if old is not None:
            self._walks[old] = state
        if next_cursor is not None:
            self._walks[next_cursor] = state
        return result

    def resume(self, cursor):
        if type(cursor) is not str or not re.fullmatch(MARKET_CURSOR, cursor):
            raise ValueError("SX_MARKET_CURSOR_UNAVAILABLE")
        now = self._time()
        state = self._walks.get(cursor)
        if state is None:
            raise ValueError("SX_MARKET_CURSOR_UNAVAILABLE")
        if cursor == state["previous"]:
            replay = deepcopy(state["last"])
            replay["dataMode"] = "LOCAL_REPLAY"
            replay["age_seconds"] += now - state["time"]
            if replay["age_seconds"] >= 20 and replay["freshness"] != "UNAVAILABLE":
                replay["freshness"] = "HISTORICAL_BATCH"
            return replay
        return self._batch(state, now)


# Each listing has its own identity and native parent key. An event ID
# is not a market hash; preserve both in their respective projections.
CONTEXT_DOMAINS = {
    "sports": ("getSports", "sportId", (), ("label",), (), ()),
    "leagues": ("getActiveLeagues", "leagueId", ("sportId",), ("label",), ("sportId",), ()),
    "events": ("getActiveFixtures", "eventId", ("leagueId",),
               ("participantOneName", "participantTwoName", "leagueLabel", "startDate"),
               ("leagueId", "sportId", "status"), ("leagueId",)),
}


def _context_number(value):
    return type(value) is int and 0 <= value <= 2**53 - 1


def _context_text(prop, value):
    # A tab or line break does not hide a display name: it is returned as published.
    checked = without_breaks(value) if prop in NAMES else value
    return type(value) is str and 0 < len(value) <= 512 and checked.isprintable()


def _context_row(raw, *, key, texts, numbers, parents):
    if type(raw) is not dict:
        raise ValueError("Invalid catalog row")
    clean = {}
    for prop in texts + ((key,) if key == "eventId" else ()):
        if _context_text(prop, raw.get(prop)):
            clean[prop] = raw[prop]
    for prop in numbers + ((key,) if key != "eventId" else ()):
        if _context_number(raw.get(prop)):
            clean[prop] = raw[prop]
    if key not in clean or any(clean.get(prop) != expected for prop, expected in parents.items()):
        raise ValueError("Catalog identity or parent mismatch")
    return clean


def _read_context_snapshot(reader, kind, filters, max_age_seconds, clock=monotonic):
    """Project and validate the entire flat response before any page is returned."""
    if (type(reader) is not SXV3Read or reader.profile != TORONTO
            or type(kind) is not str or kind not in CONTEXT_DOMAINS or type(filters) is not dict):
        raise ValueError("Invalid catalog context")
    operation, key, allowed, texts, numbers, required = CONTEXT_DOMAINS[kind]
    if (set(filters) - set(allowed) or set(required) - filters.keys()
            or any(not _context_number(value) for value in filters.values())):
        raise ValueError("Invalid catalog listing filters")
    params = dict(filters)
    start = clock()
    try:
        # The reader already limits response bytes. No fake upstream page parameter.
        raw = reader.read(operation, **params)["data"]
    except Exception:
        return CatalogScan((), False, "UPSTREAM_READ_FAILED", 0.0)
    try:
        rows = tuple(_context_row(row, key=key, texts=texts, numbers=numbers, parents=params)
                     for row in raw)
    except ValueError:
        return CatalogScan((), False, "INVALID_PAGE", 0.0)
    end = clock()
    age = end - start
    if not isfinite(age) or age < 0:
        return CatalogScan((), False, "CLOCK_UNCERTAIN", 0.0)
    if age >= max_age_seconds:
        return CatalogScan((), False, "STALE_SCAN", age)
    if len({row[key] for row in rows}) != len(rows):
        return CatalogScan((), False, "PAGINATION_DRIFT", age)
    return CatalogScan(rows, True, None, age)


def _page_size(value):
    if type(value) is not int or not 1 <= value <= 1000:
        raise ValueError("Invalid catalog context page size")


def read_toronto_context(reader, *, kind, filters, max_rows=100, max_age_seconds=20):
    """Single bounded view for callers that do not retain a snapshot."""
    _page_size(max_rows)
    result = _read_context_snapshot(reader, kind, filters, max_age_seconds)
    if len(result.rows) > max_rows:
        return CatalogScan(result.rows[:max_rows], False, "ROW_BUDGET", result.age_seconds)
    return result


_CONTEXT_FRESH_SECONDS = 20
CONTEXT_CURSOR = r"^[A-Za-z0-9_-]{24}\.[1-9][0-9]{0,7}$"


class TorontoContextPager:
    """Process-local public snapshots. Continuations never call the provider.

    Pages stay replayable within the short lifetime; no live refresh under
    an existing cursor. This is a private STDIO registry, not shared HTTP.
    """
    def __init__(self, reader, *, clock=monotonic):
        self._reader = reader
        self._clock = clock
        self._latest = None
        self._snapshots = {}
        self._ttl_seconds = 120
        self._max_snapshots = 2

    def _time(self):
        value = self._clock()
        if (type(value) not in (int, float) or not isfinite(value)
                or self._latest is not None and value < self._latest):
            self._snapshots.clear()
            raise ValueError("SX_CONTEXT_CURSOR_UNAVAILABLE")
        self._latest = value
        for key, (_, _, _, start, _) in tuple(self._snapshots.items()):
            if value - start >= self._ttl_seconds:
                del self._snapshots[key]
        return value

    def _response(self, key, kind, rows, per_page, start, now, offset):
        end = min(offset + per_page, len(rows))
        more = end < len(rows)
        return {"kind": kind, "rows": [dict(row) for row in rows[offset:end]], "complete": not more,
                "reason": "ROW_BUDGET" if more else None, "age_seconds": now - start,
                "dataMode": "LOCAL_SNAPSHOT" if offset else "PROVIDER_RESPONSE",
                "freshness": "HISTORICAL_SNAPSHOT" if now - start >= _CONTEXT_FRESH_SECONDS
                             else "WITHIN_READ_WINDOW",
                "totalRows": len(rows), "nextCursor": f"{key}.{end}" if more else None}

    def open(self, kind, filters, max_rows):
        _page_size(max_rows)
        start = self._time()
        if len(self._snapshots) >= self._max_snapshots:
            return {"kind": kind, "rows": [], "complete": False, "reason": "SNAPSHOT_CAPACITY",
                    "age_seconds": 0.0, "totalRows": None, "nextCursor": None,
                    "dataMode": "NO_DATA", "freshness": "UNAVAILABLE"}
        result = _read_context_snapshot(self._reader, kind, filters, _CONTEXT_FRESH_SECONDS, self._time)
        now = self._time()
        if not result.complete:
            return {"kind": kind, "rows": [], "complete": False, "reason": result.reason,
                    "age_seconds": result.age_seconds, "totalRows": None, "nextCursor": None,
                    "dataMode": "NO_DATA", "freshness": "UNAVAILABLE"}
        key = None
        if len(result.rows) > max_rows:
            key = token_urlsafe(18)
            self._snapshots[key] = (kind, result.rows, max_rows, start, max_rows)
        return self._response(key, kind, result.rows, max_rows, start, now, 0)

    def resume(self, cursor):
        if type(cursor) is not str or not re.fullmatch(CONTEXT_CURSOR, cursor):
            raise ValueError("SX_CONTEXT_CURSOR_UNAVAILABLE")
        now = self._time()
        key, index = cursor.split(".")
        offset = int(index)
        state = self._snapshots.get(key)
        if state is None:
            raise ValueError("SX_CONTEXT_CURSOR_UNAVAILABLE")
        kind, rows, per_page, start, issued = state
        if offset >= len(rows) or offset > issued or offset % per_page:
            raise ValueError("SX_CONTEXT_CURSOR_UNAVAILABLE")
        following = offset + per_page
        if issued < following < len(rows):
            self._snapshots[key] = (kind, rows, per_page, start, following)
        return self._response(key, kind, rows, per_page, start, now, offset)
