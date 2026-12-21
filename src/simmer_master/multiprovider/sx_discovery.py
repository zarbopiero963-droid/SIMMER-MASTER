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
