"""Pure arithmetic on one explicitly attested binary-claim book side.

No provider access, price discovery, fills, fees, positions, or instructions
to trade. The caller must independently verify provenance and instrument IDs.
"""
from fractions import Fraction
import re

_DECIMAL = re.compile(r"(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,18})?\Z")
_LABEL = re.compile(r"[A-Za-z0-9_.:-]{1,128}\Z")


def _number(value):
    if type(value) is not str or _DECIMAL.fullmatch(value) is None:
        raise ValueError("Expected bounded unsigned decimal text")
    return Fraction(value)


def _ident(value):
    if type(value) is not str or _LABEL.fullmatch(value) is None:
        raise ValueError("Expected explicit bounded identifier")
    return value


def _time(value):
    if type(value) is not int or not 0 <= value <= 2**53-1:
        raise ValueError("Expected bounded integer UTC epoch milliseconds")
    return value


def _exact(value):
    return {"numerator": str(value.numerator), "denominator": str(value.denominator)}


def project_book(*, venue, market_id, outcome_id, book_side, price_unit, size_unit,
                 notional_unit, levels, observed_at_ms, as_of_ms, max_age_ms,
                 source_attested, stake_unit, stake):
    """Describe hypothetical weighted allocation; exact results as rationals.

    'notional' means units of the provided denomination, not risk or deposit;
    asks consume a notional budget, bids model a notional target. Share and
    notional units are never silently exchanged. No fees or added liquidity.
    """
    for label in (venue, market_id, outcome_id, notional_unit):
        _ident(label)
    if book_side not in ("asks", "bids") or price_unit != "unit_claim_fraction" or size_unit != "shares":
        raise ValueError("Expected explicit book side with unit price and shares")
    if stake_unit not in ("shares", "notional") or type(source_attested) is not bool:
        raise ValueError("Expected explicit stake unit and provenance flag")
    target = _number(stake)
    observed_at_ms, as_of_ms, max_age_ms = map(_time, (observed_at_ms, as_of_ms, max_age_ms))
    age = as_of_ms - observed_at_ms
    if target <= 0 or age < 0:
        raise ValueError("Expected positive stake and no future observation")
    common = {"venue": venue, "market_id": market_id, "outcome_id": outcome_id,
              "book_side": book_side, "notional_unit": notional_unit, "stake_unit": stake_unit,
              "requested_stake": _exact(target), "observation_age_ms": age,
              "hypothetical_only": True}
    if not source_attested or age > max_age_ms:
        return {**common, "status": "UNATTESTED" if not source_attested else "STALE",
                "modelled_shares": None, "modelled_notional": None, "unfilled_stake": None,
                "reference_price": None, "weighted_price": None, "adverse_price_difference": None,
                "adverse_price_percent": None, "visible_shares_total": None, "visible_notional_total": None,
                "commission_included": False, "levels_used": 0}
    if type(levels) is not list or len(levels) > 500:
        raise ValueError("Expected bounded ordered levels from a single book side")
    ordered = []
    for row in levels:
        if type(row) is not dict or set(row) != {"price", "shares"}:
            raise ValueError("Invalid book level")
        p, q = _number(row["price"]), _number(row["shares"])
        if not (0 < p <= 1 and q > 0):
            raise ValueError("Expected positive price and size, price <= 1")
        if ordered and (p <= ordered[-1][0] if book_side == "asks" else p >= ordered[-1][0]):
            raise ValueError("Levels must be unique and ordered best to worst")
        ordered.append((p, q))
    shares = notional = Fraction()
    left, count = target, 0
    for p, q in ordered:
        take = min(q, left if stake_unit == "shares" else left / p)
        shares += take
        notional += take * p
        left -= take if stake_unit == "shares" else take * p
        count += 1
        if not left:
            break
    best = ordered[0][0] if ordered else None
    weighted = notional / shares if shares else None
    impact = ((weighted-best) if book_side == "asks" else (best-weighted)) if shares else None
    return {**common, "status": "MODELLED_FULL" if not left else "MODELLED_PARTIAL" if shares else "EMPTY_BOOK",
            "modelled_shares": _exact(shares), "modelled_notional": _exact(notional),
            "unfilled_stake": _exact(left), "reference_price": _exact(best) if ordered else None,
            "weighted_price": _exact(weighted) if shares else None,
            "adverse_price_difference": _exact(impact) if shares else None,
            "adverse_price_percent": _exact(impact / best * 100) if shares else None,
            "visible_shares_total": _exact(sum((size for _,size in ordered), Fraction())),
            "visible_notional_total": _exact(sum((price*size for price,size in ordered), Fraction())),
            "commission_included": False, "levels_used": count}
