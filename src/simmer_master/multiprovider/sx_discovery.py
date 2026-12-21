"""Public SX Toronto catalog projection, using the existing GET-only reader."""

from .discovery import CatalogPage, scan_catalog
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


def read_toronto_context(reader, *, kind, filters, max_rows=100, max_age_seconds=20):
    """Read one existing nonpaginated listing; never assume a hidden cursor."""
    if (type(reader) is not SXV3Read or reader.profile != TORONTO
            or type(kind) is not str or kind not in CONTEXT_DOMAINS or type(filters) is not dict
            or type(max_rows) is not int or not 1 <= max_rows <= 1000):
        raise ValueError("Invalid catalog context")
    operation, key, allowed, texts, numbers, required = CONTEXT_DOMAINS[kind]
    if (set(filters) - set(allowed) or set(required) - filters.keys()
            or any(not _context_number(value) for value in filters.values())):
        raise ValueError("Invalid catalog listing filters")
    params = dict(filters)
    clipped = False

    def page(_):
        nonlocal clipped
        raw = reader.read(operation, **params)["data"]
        # These routes return a flat array, not the market continuation protocol.
        clipped = len(raw) > max_rows
        return CatalogPage(tuple(raw[:max_rows]), None)

    result = scan_catalog(page, lambda raw: str(_context_row(
        raw, key=key, texts=texts, numbers=numbers, parents=params)[key]),
        max_pages=1, max_age_seconds=max_age_seconds)
    projected = tuple(_context_row(raw, key=key, texts=texts, numbers=numbers, parents=params)
                      for raw in result.rows)
    if result.complete and clipped:
        return type(result)(projected, False, "ROW_BUDGET", result.age_seconds)
    return type(result)(projected, result.complete, result.reason, result.age_seconds)
