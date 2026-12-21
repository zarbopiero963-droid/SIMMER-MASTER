"""Public SX Toronto catalog projection, using the existing GET-only reader."""

from math import isfinite
import re
from secrets import token_urlsafe
from time import monotonic

from .discovery import CatalogPage, CatalogScan, scan_catalog
from .sx_v3_read import SXV3Read, TORONTO

_FILTERS = frozenset({
    "onlyMainLine", "eventId", "leagueId", "sportIds", "liveOnly",
    "betGroup", "type", "pageSize", "gameTime",
})
_TEXT = ("status", "sportXEventId", "outcomeOneName", "outcomeTwoName")
_WHOLE = ("sportId", "leagueId", "type", "gameTime")
_BOOL = ("liveEnabled", "mainLine", "hasVolume")


def _project(record):
    market = {"marketHash": record["marketHash"]}
    for key in _TEXT:
        value = record.get(key)
        if type(value) is str and 0 < len(value) <= 512 and value.isprintable():
            market[key] = value
    for key in _WHOLE:
        value = record.get(key)
        if type(value) is int and 0 <= value <= 2**53 - 1:
            market[key] = value
    for key in _BOOL:
        if type(record.get(key)) is bool:
            market[key] = record[key]
    # Active catalog presence does not prove a usable quote, liquidity or
    # authority to trade. No account data, provider blob or cursor is returned.
    return market


def read_toronto_catalog(reader, *, filters, max_pages=4, max_age_seconds=20):
    if (type(reader) is not SXV3Read or reader.profile != TORONTO
            or type(filters) is not dict or set(filters) - _FILTERS):
        raise ValueError("Invalid Toronto catalog scope or filters")
    params = {name: list(value) if type(value) is list else value for name, value in filters.items()}
    params.setdefault("pageSize", 25)

    def page(cursor):
        query = dict(params)
        if cursor is not None:
            query["paginationKey"] = cursor
        data = reader.read("getActiveMarkets", **query)["data"]
        # The provider's nextKey, not page length, controls continuation.
        next_key = data.get("nextKey")
        return CatalogPage(tuple(_project(row) for row in data["markets"]), next_key)

    return scan_catalog(page, lambda row: row["marketHash"],
                        max_pages=max_pages, max_age_seconds=max_age_seconds)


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


def _context_text(value):
    return type(value) is str and 0 < len(value) <= 512 and value.isprintable()


def _context_row(raw, *, key, texts, numbers, parents):
    if type(raw) is not dict:
        raise ValueError("Invalid catalog row")
    clean = {}
    for prop in texts + ((key,) if key == "eventId" else ()):
        if _context_text(raw.get(prop)):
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
