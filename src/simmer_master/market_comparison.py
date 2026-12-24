"""Field-by-field comparison of two caller-supplied neutral market records (P1).

Pure and offline. It reports what two records state, never whether two markets
are the same event, compatible or tradable, and it changes no draft.
"""
from datetime import timezone

from .multiprovider.core import Market
from .strategy_portability import _PROFILES

EQUAL, DIFFERENT, UNKNOWN = "EQUAL", "DIFFERENT", "UNKNOWN"
_UNAVAILABLE = ("fees", "liquidity_and_book", "order_minimum_and_maximum",
                "account_wallet_and_authentication", "rules_and_actions", "risk_and_protections")


<<<<<<< HEAD
_PRESENT_NOT_COMPARED = ("title", "outcome_native_ids")
_MAX_DIGITS = 64  # Per side of the decimal point; keeps the report small and serializable.


=======
>>>>>>> origin/main
def _decimal(value):
    # Exact: no context rounding, and 0.10 reads the same as 0.1.
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


<<<<<<< HEAD
def _utc(value):
    try:
        return value.astimezone(timezone.utc).isoformat()
    except OverflowError:
        raise ValueError("Market expiry out of range") from None


def _fields(market):
    """Stated values only. None means the record does not say."""
    expiry, tick = market.expires_at, market.tick
    if tick is not None and (tick.adjusted() >= _MAX_DIGITS or tick.as_tuple().exponent < -_MAX_DIGITS):
        raise ValueError("Market tick out of range")
    if market.precision is not None and market.precision > _MAX_DIGITS:
        raise ValueError("Market precision out of range")
    return {
        "currency": market.currency,
        "tick": None if tick is None else _decimal(tick),
        "precision": market.precision,
        "expires_at": None if expiry is None else _utc(expiry),
=======
def _fields(market):
    """Stated values only. None means the record does not say."""
    expiry = market.expires_at
    return {
        "currency": market.currency,
        "tick": None if market.tick is None else _decimal(market.tick),
        "precision": market.precision,
        "expires_at": None if expiry is None else expiry.astimezone(timezone.utc).isoformat(),
>>>>>>> origin/main
        "resolution_rules": market.resolution_rules,
        "outcome_labels": sorted(o.label for o in market.outcomes) or None,
    }


def _describe(market):
    return {"provider": market.key.profile.provider, "environment": market.key.profile.environment.value,
            "native_id": market.key.native_id, "title": market.title}


def compare_markets(source, target):
    """Compare two records from distinct supported profiles, without any verdict."""
<<<<<<< HEAD
    profiles = []
=======
>>>>>>> origin/main
    for market in (source, target):
        if type(market) is not Market:
            raise ValueError("Neutral market records required")
        profile = market.key.profile
<<<<<<< HEAD
        profiles.append((profile.provider, profile.environment.value))
        if profiles[-1] not in _PROFILES:
            raise ValueError("Unsupported market profile")
    if profiles[0] == profiles[1]:
=======
        if (profile.provider, profile.environment.value) not in _PROFILES:
            raise ValueError("Unsupported market profile")
    if source.key.profile == target.key.profile:
>>>>>>> origin/main
        raise ValueError("Distinct market profiles required")
    left, right = _fields(source), _fields(target)
    return {
        "version": 1, "source": _describe(source), "target": _describe(target),
        "fields": [{"field": name, "source": left[name], "target": right[name],
                    "status": UNKNOWN if left[name] is None or right[name] is None
                    else EQUAL if left[name] == right[name] else DIFFERENT} for name in left],
<<<<<<< HEAD
        "present_not_compared": list(_PRESENT_NOT_COMPARED), "not_compared": list(_UNAVAILABLE),
=======
        "not_compared": list(_UNAVAILABLE),
>>>>>>> origin/main
        "same_event": "NOT_VERIFIED", "compatibility": "NOT_VERIFIED",
        "evidence": "CALLER_SUPPLIED", "executable": False,
    }
