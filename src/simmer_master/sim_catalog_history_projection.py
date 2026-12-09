"""Pure projection of externally observed history of an already admitted market.

No route, credentials, admission cache, fallback, orders, or settlement inference.
The gateway owns market membership and read authorization.
"""
from datetime import datetime
from decimal import Decimal
import re

MAX_PROVIDER_POINTS = 2200
MAX_OUTPUT_POINTS = 200
SOURCE = "provider_external_price_history"
_NAIVE_WIRE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}\Z")


def _observed_price(value, *, fail, probability):
    if value is None:
        return None
    if type(value) is Decimal and not value.is_finite():
        fail()
    projected = probability(value)
    if projected == 0 and value != 0:
        fail()
    return projected


def project_history(data, *, market_id, allow_offset_unattested=False):
    """Reuse catalogue's wire validators, preserving proven origin and omissions.

    Missing fields are schema failures rather than empty observations. Individual
    null prices remain null, and no price or time point is inferred. The provider
    interval is an observation, not an assertion of gap-free sample spacing.
    """
    from .catalog import _timestamp, fail, ident, page, probability, rows

    market_id = ident(market_id)
    if type(data) is not dict or data.get("market_id") != market_id:
        fail()
    interval = data.get("interval_minutes")
    if type(interval) is not int or not 5 <= interval <= 1440:
        fail()
    entries = []
    last = None
    basis = None
    for item in rows(data, "points", max_items=MAX_PROVIDER_POINTS):
        try:
            stamp = item["timestamp"]
            if allow_offset_unattested and type(stamp) is str and _NAIVE_WIRE.fullmatch(stamp):
                incoming_basis = "provider_offset_not_attested"
            else:
                stamp = _timestamp(stamp)
                incoming_basis = "offset_attested"
            instant = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            if basis is not None and (incoming_basis != basis or instant <= last):
                fail()
            basis = incoming_basis
            last = instant
            entries.append({"timestamp": stamp, **{
                key: _observed_price(item[key], fail=fail, probability=probability)
                for key in ("price_yes", "price_no")}})
        except (ValueError, KeyError, OverflowError):
            fail()
    truncated = len(entries) > MAX_OUTPUT_POINTS
    status = "output_truncated" if truncated else "observed" if entries else "empty"
    return {
        "market_id": market_id,
        "interval_minutes": interval,
        "price_origin": SOURCE,
        "timestamp_basis": basis or "empty",
        "observation_status": status,
        "provider_points_received": len(entries),
        "points": entries[:MAX_OUTPUT_POINTS],
        "page": page(MAX_OUTPUT_POINTS, truncated=truncated),
    }

