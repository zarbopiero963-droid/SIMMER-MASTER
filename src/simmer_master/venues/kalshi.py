"""Inert BYOW quote contract review, not transaction decoding or signing."""
from dataclasses import dataclass
from decimal import Decimal
import re


@dataclass(frozen=True)
class QuoteFixtureReview:
    action: str
    side: str
    input_reported: Decimal
    output_reported: Decimal
    price_reported: Decimal
    units: str = "provider_units_unverified"
    provenance: str = "local_fixture"
    executed: bool = False


def _decimal(value):
    if type(value) is not str or not re.fullmatch(r"[0-9]{1,14}(?:\.[0-9]{1,10})?", value):
        raise ValueError("Expected bounded exact decimal string.")
    return Decimal(value)


def review_quote_fixture(request, observed):
    if (type(request) is not dict or set(request) != {"side", "action", "amount", "shares"}
            or request["side"] not in ("yes", "no") or request["action"] not in ("buy", "sell")):
        raise ValueError("Unexpected local fixture request.")
    amount, shares = _decimal(request["amount"]), _decimal(request["shares"])
    if not ((request["action"] == "buy" and amount > 0 and shares == 0)
            or (request["action"] == "sell" and shares > 0 and amount == 0)):
        raise ValueError("Only one applicable positive notional or share amount is accepted.")
    if (type(observed) is not dict or set(observed) != {"success", "in_amount", "out_amount", "price"}
            or observed["success"] is not True):
        raise ValueError("Expected sanitized synthetic evidence only.")
    incoming, outgoing, price = (_decimal(observed[k]) for k in ("in_amount", "out_amount", "price"))
    if not (incoming > 0 and outgoing > 0 and 0 < price <= 1):
        raise ValueError("Unusable synthetic quote.")
    return QuoteFixtureReview(request["action"], request["side"], incoming, outgoing, price)
