"""Descriptive support boundaries. Classification never grants network access."""
from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True)
class Surface:
    lane: str
    upstream: str
    state: str


SURFACES = MappingProxyType({
    ("polymarket", "READ", "combo_catalog"): Surface(
        "public_read", "GET /v1/rfq/combo-markets", "IMPLEMENTED_PROVIDER"),
    ("polymarket", "SIM", "combo_model"): Surface("offline_fixture", "", "IMPLEMENTED_LOCAL"),
    ("polymarket", "READ", "combo_rfq"): Surface("denied", "", "BLOCKED_PROVIDER_CONTRACT"),
    ("polymarket", "LIVE", "combo_submit"): Surface("denied", "", "BLOCKED_AUTHORIZATION"),
    ("kalshi", "READ", "quote"): Surface("offline_fixture", "POST /api/sdk/trade/kalshi/quote", "BLOCKED_AUTHORIZATION"),
    ("kalshi", "SIM", "submit"): Surface("denied", "POST /api/sdk/trade/kalshi/submit", "NOT_SUPPORTED"),
    ("kalshi", "LIVE", "submit"): Surface("denied", "POST /api/sdk/trade/kalshi/submit", "BLOCKED_AUTHORIZATION"),
    ("hyperliquid", "READ", "order_book"): Surface("public_read", "POST /info l2Book", "IMPLEMENTED_PROVIDER"),
    **{("hyperliquid", "READ", k): Surface("denied", "POST /info " + kind, "BLOCKED_AUTHORIZATION")
       for k, kind in (("positions", "clearinghouseState"), ("balances", "clearinghouseState"),
                       ("open_orders", "openOrders"))},
    **{("hyperliquid", mode, operation): Surface("denied", "POST /exchange", status)
       for mode, status in (("SIM", "NOT_SUPPORTED"), ("LIVE", "BLOCKED_AUTHORIZATION"))
       for operation in ("order", "cancel", "approve")},
})


def classify(venue, mode, action):
    if any(type(x) is not str for x in (venue, mode, action)):
        raise ValueError("Explicit venue, mode and operation are required.")
    return SURFACES.get((venue, mode, action), Surface("denied", "", "BLOCKED_PROVIDER_CONTRACT"))
