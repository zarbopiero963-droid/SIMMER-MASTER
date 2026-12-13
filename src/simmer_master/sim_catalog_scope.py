"""One page of explicitly SIM-scoped provider catalogue data; no writes or fallback."""
from decimal import Decimal
import math
import re

from .catalog import ident
from .rest_reads import ProviderError, SimmerRestReads

MAX_PAGE = 500
MAX_WINDOW = 1000
MAX_LOOKUP_IDS = 50
_SORTS = frozenset({"volume", "recent", "created"})
_EMPTY_REASONS = frozenset({"filtered_untradeable", "filtered_expired", "no_matches"})
_TEXT = re.compile(r"[^\x00-\x1f\x7f]{1,500}\Z")
_METADATA = ("event_id", "event_name", "event_ref", "outcome_name", "resolves_at", "resolved_at",
             "import_source")
_BOOL_METADATA = ("sim_tradeable", "has_fresh_venue_price", "outcome")


def _fail(code="SCHEMA_MISMATCH"):
    raise ProviderError(code, "SIM catalogue page could not be verified.")


def _text(value, *, nullable=False, code="SCHEMA_MISMATCH"):
    if value is None and nullable:
        return value
    if type(value) is not str or _TEXT.fullmatch(value) is None:
        _fail(code)
    return value


def _optional_bool(data, key):
    if key in data and type(data[key]) is not bool:
        _fail()
    return data.get(key)


def _optional_number(value, *, minimum=None, maximum=None):
    if value is None:
        return None
    if type(value) not in (int, Decimal) or type(value) is Decimal and not value.is_finite():
        _fail()
    if (minimum is not None and value < minimum) or (maximum is not None and value > maximum):
        _fail()
    try:
        wire_value = float(value)
    except (OverflowError, ValueError):
        _fail()
    if not math.isfinite(wire_value) or wire_value == 0 and value != 0:
        _fail()
    return value if type(value) is int else wire_value


def _indicative_probability(value):
    projected = _optional_number(value, minimum=0, maximum=1)
    # Preserve genuine endpoints, but do not publish a rounded interior
    # probability as a literal 0% or 100% in the numeric JSON contract.
    if projected in (0, 1) and projected != value:
        _fail()
    return projected


def _row(raw):
    if type(raw) is not dict:
        _fail()
    result = {key: _text(raw.get(key)) for key in ("id", "question", "status")}
    p = _indicative_probability(raw.get("current_probability"))
    if p is None:
        _fail()
    result["current_probability"] = float(p)
    # An explicit execution venue contradicting this GET's scope cannot be presented
    # as SIM. import_source is retained separately as upstream provenance.
    if "venue" in raw and raw["venue"] not in (None, "sim"):
        _fail("SCOPE_DENIED")
    for key in _METADATA:
        if key in raw:
            # Provider sends an empty label for some binary markets. It is not
            # an unnamed outcome to invent; retain the market with unavailable metadata.
            value = None if key == "outcome_name" and raw[key] == "" else raw[key]
            result[key] = _text(value, nullable=True)
    for key in _BOOL_METADATA:
        if key in raw:
            result[key] = None if raw[key] is None else _optional_bool(raw, key)
    # Observation metadata only: no inferred currency, executable book price,
    # liquidity, or locally computed countdown. Absent is distinct from null.
    if "external_price_yes" in raw:
        result["external_price_yes"] = _indicative_probability(raw["external_price_yes"])
    for key, bounds in (("volume_24h", {"minimum": 0}), ("seconds_to_resolution", {})):
        if key in raw:
            result[key] = _optional_number(raw[key], **bounds)
    if "tags" in raw:
        values = raw["tags"]
        if values is not None and type(values) is not list:
            _fail()
        result["tags"] = None if values is None else [_text(tag) for tag in values]
    return result


def _optional_count(data, key, *, maximum=None):
    value = data.get(key)
    if key in data and (type(value) is not int or value < 0 or maximum is not None and value > maximum):
        _fail()
    return value


def _paging(data, limit, offset, count):
    total = _optional_count(data, "total", maximum=MAX_WINDOW)
    truncated = _optional_bool(data, "truncated")
    capped = _optional_bool(data, "capped_at_limit")
    end = offset + count
    if total is not None and count and end > total:
        _fail()
    is_capped = truncated is True or capped is True or total == MAX_WINDOW
    # An empty/short page inside a reported non-exhausted window is not a
    # reliable continuation. Never silently skip ranks or claim completeness.
    if total is not None and count < limit and end < total:
        state, next_offset = "unstable_window", None
    elif is_capped:
        state = "capped_window"
        next_offset = end if count == limit and end < (MAX_WINDOW if total is None else total) else None
    elif total is None:
        state = "unknown_window"
        next_offset = end if count == limit and end < MAX_WINDOW else None
    elif end >= total:
        state, next_offset = "end_of_window", None
    else:
        state, next_offset = "more_in_window", end
    return {"limit": limit, "offset": offset, "total": total, "next_offset": next_offset,
            "truncated": truncated, "capped_at_limit": capped, "status": state}


class SimCatalogScope:
    def __init__(self, client: SimmerRestReads):
        if type(client) is not SimmerRestReads or not client.catalog_enabled:
            _fail("POLICY_DENIED")
        self._client = client

    def page(self, *, venue, limit=50, offset=0, status=None, q=None, tags=None, sort=None,
             max_hours_to_resolution=None, tradeable_only=None, ids=None):
        """Read one page. Scores, categories and coverage are not inferred."""
        if type(venue) is not str or venue != "sim":
            _fail("SCOPE_DENIED")
        if (type(limit) is not int or type(offset) is not int or not 1 <= limit <= MAX_PAGE
                or not 0 <= offset < MAX_WINDOW or offset + limit > MAX_WINDOW):
            _fail("VALIDATION_ERROR")
        query = {"limit": str(limit), "offset": str(offset)}
        if ids is not None:
            if type(ids) is not list or not 1 <= len(ids) <= MAX_LOOKUP_IDS or offset or limit < len(ids):
                _fail("VALIDATION_ERROR")
            ids = [ident(item) for item in ids]
            if len(set(ids)) != len(ids):
                _fail("VALIDATION_ERROR")
            query["ids"] = ",".join(ids)
        for key, value in (("status", status), ("q", q), ("tags", tags)):
            if value is not None:
                query[key] = _text(value, code="VALIDATION_ERROR")
        if q is not None and len(q.strip()) < 2:
            _fail("VALIDATION_ERROR")
        if tags is not None:
            labels = tags.split(",")
            if any(not label.strip() or label != label.strip() for label in labels) or len(set(labels)) != len(labels):
                _fail("VALIDATION_ERROR")
        if sort is not None:
            if type(sort) is not str or sort not in _SORTS:
                _fail("VALIDATION_ERROR")
            query["sort"] = sort
        if max_hours_to_resolution is not None:
            if type(max_hours_to_resolution) is not int or not 0 <= max_hours_to_resolution <= 2**63 - 1:
                _fail("VALIDATION_ERROR")
            query["max_hours_to_resolution"] = str(max_hours_to_resolution)
        if tradeable_only is not None:
            if type(tradeable_only) is not bool:
                _fail("VALIDATION_ERROR")
            query["tradeable_only"] = "true" if tradeable_only else "false"

        data = self._client._read_explicit_sim_catalog(venue=venue, query=query)
        source_rows = data.get("markets")
        if type(source_rows) is not list or len(source_rows) > limit:
            _fail()
        markets = [_row(record) for record in source_rows]
        returned = {market["id"] for market in markets}
        if len(returned) != len(markets) or ids is not None and not returned <= set(ids):
            _fail()
        reason = data.get("empty_reason")
        if reason is not None and (type(reason) is not str or reason not in _EMPTY_REASONS or markets):
            _fail()
        result = {
            "markets": markets,
            "page": _paging(data, limit, offset, len(markets)),
            "observed_tags": sorted({tag for market in markets for tag in market.get("tags") or ()}),
            "empty_reason": reason,
            "matched_before_tradeable_filter": _optional_count(data, "matched_before_tradeable_filter"),
        }
        if ids is not None:
            page = result["page"]
            if page["total"] is not None and page["total"] > len(ids):
                _fail()
            page["next_offset"] = None
            result["id_lookup"] = {
                "requested_ids": ids,
                "not_returned_ids": [market_id for market_id in ids if market_id not in returned],
            }
        return result
