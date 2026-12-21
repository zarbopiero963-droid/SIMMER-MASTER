"""Small read-only Toronto observation. No eligibility or routing decisions."""
from datetime import datetime, timezone
from math import isfinite
import re
from time import monotonic

from .sx_v3_read import ReadError, SXV3Read, TORONTO

MARKET_STATES = ("FOUND", "SUSPENDED", "NOT_RETURNED", "DENIED", "UNAVAILABLE", "INVALID", "STALE")
BOOK_STATES = ("NOT_CHECKED", "SCOPE_MISSING", "EMPTY", "HAS_LEVELS", "NOT_RETURNED", "DENIED",
               "UNAVAILABLE", "INVALID", "STALE")

_HASH = re.compile(r"0x[0-9a-fA-F]{64}\Z")
_WINDOW = 20


def _elapsed(clock, start):
    age = clock() - start
    return age if isfinite(age) and 0 <= age < _WINDOW else None


def _error_state(error):
    if error.code == "INVALID_RESPONSE":
        return "INVALID"
    if error.code in {"PROVIDER_DENIED", "PROVIDER_UNAUTHENTICATED", "SCOPED_READ_DENIED"}:
        return "DENIED"
    return "UNAVAILABLE"


def observe_toronto_market(reader, market_hash, *, book_permitted, bound_book=None,
                           request_clock=monotonic):
    """Report only observations, never orderability. A recent GET does not prove a live book."""
    if (type(reader) is not SXV3Read or reader.profile != TORONTO or type(market_hash) is not str
            or not _HASH.fullmatch(market_hash) or type(book_permitted) is not bool):
        raise ValueError("Invalid Toronto market observation")
    start = request_clock()
    checked = datetime.now(timezone.utc).isoformat()
    result = {"marketHash": market_hash, "marketState": "UNAVAILABLE",
              "providerStatus": None, "bookState": "NOT_CHECKED", "bookSource": "NONE",
              "observedAt": checked, "orderability": "NOT_ASSESSED"}
    try:
        rows = reader.read("findMarkets", marketHashes=[market_hash])["data"]
    except ReadError as exc:
        result["marketState"] = _error_state(exc)
        return result
    if _elapsed(request_clock, start) is None:
        result["marketState"] = "STALE"
        return result
    if not rows:
        result["marketState"] = "NOT_RETURNED"
        return result
    if len(rows) != 1 or rows[0]["marketHash"].lower() != market_hash.lower():
        result["marketState"] = "INVALID"
        return result
    kind = rows[0].get("status")
    if type(kind) is str and 0 < len(kind) <= 64 and kind.isprintable():
        result["providerStatus"] = kind
    result["marketState"] = "SUSPENDED" if kind == "SUSPENDED" else "FOUND"
    if result["marketState"] == "SUSPENDED":
        return result
    if not book_permitted:
        result["bookState"] = "SCOPE_MISSING"
        return result
    if bound_book is not None:
        # Trusted host supplied an already bound collector read. A stale
        # view never triggers a hidden network refresh or provider fallback.
        result["bookSource"] = "BOUND_VIEW"
        try:
            state, data = bound_book()
            if state == "STALE":
                result["bookState"] = "STALE"
            elif state in {"REST_SEED", "STREAM"} and data is not None:
                result["bookState"] = "HAS_LEVELS" if any(data.sides) else "EMPTY"
            else:
                result["bookState"] = "UNAVAILABLE"
        except Exception:
            result["bookState"] = "UNAVAILABLE"
        return result
    result["bookSource"] = "REST_RESPONSE"
    try:
        book = reader.read("getMarketOrderbookSnapshotV3", account=reader.account,
                           marketHash=market_hash)["data"]
    except ReadError as exc:
        # A book GET can be 404 even when the immediately preceding catalogue
        # lookup found the market. Preserve that observation independently.
        result["bookState"] = "NOT_RETURNED" if exc.code == "PROVIDER_NOT_FOUND" else _error_state(exc)
        return result
    if _elapsed(request_clock, start) is None:
        result["bookState"] = "STALE"
    elif book["marketHash"].lower() != market_hash.lower():
        result["bookState"] = "INVALID"
    else:
        result["bookState"] = "HAS_LEVELS" if book["outcomeOne"] or book["outcomeTwo"] else "EMPTY"
    return result
