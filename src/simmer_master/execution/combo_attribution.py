"""Attribute an independent-legs model to exact catalog selections, not fills."""
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction
import re

from .combo_review import preview
from ..markets.combos import Catalog, Leg


@dataclass(frozen=True)
class LegReference:
    condition: str
    token: str
    side: str
    listed_probability: Decimal


@dataclass(frozen=True)
class AttributedCombo:
    legs: tuple[LegReference, ...]
    catalog_source: str
    independent_price: Fraction
    stake_micros: int
    modeled_fee_micros: int
    modeled_debit_micros: int
    modeled_net_if_all_win_micros: Fraction
    modeled_net_otherwise_micros: int
    monetary_unit: str = field(default="virtual_SIM_micros", init=False)
    provider_combo_price: None = field(default=None, init=False)
    verified_live_fee: None = field(default=None, init=False)
    executed: bool = field(default=False, init=False)


def attribute_combo(catalog, selectors, *, stake_sim, fee_bps, fee_fixed_micros):
    """Use explicit SIM model fees only; never infer a tariff from a venue."""
    if (type(catalog) is not Catalog or type(catalog.source) is not str
            or catalog.source not in ("polymarket_rfq_public", "local_fixture")
            or type(catalog.legs) is not tuple or not 1 <= len(catalog.legs) <= 100):
        raise ValueError("Invalid projected combo catalog.")
    if (type(fee_bps) is not int or not 0 <= fee_bps <= 10_000
            or type(fee_fixed_micros) is not int or not 0 <= fee_fixed_micros <= 10**12):
        raise ValueError("Explicit local fee rate and fixed cost are required.")
    index = {}
    seen_tokens = set()
    for leg in catalog.legs:
        if (type(leg) is not Leg or type(leg.condition) is not str
                or not re.fullmatch(r"0x[0-9a-f]{64}", leg.condition)
                or leg.condition in index or type(leg.tokens) is not tuple or len(leg.tokens) != 2
                or type(leg.prices) is not tuple or len(leg.prices) != 2):
            raise ValueError("Invalid or duplicate catalog condition.")
        for token in leg.tokens:
            if (type(token) is not str or not re.fullmatch(r"[1-9][0-9]{0,77}", token)
                    or int(token) >= 2**256 or token in seen_tokens):
                raise ValueError("Invalid or duplicate catalog token.")
            seen_tokens.add(token)
        index[leg.condition] = leg
    if type(selectors) not in (list, tuple) or not 2 <= len(selectors) <= 20:
        raise ValueError("Expected 2 to 20 explicit combo selectors.")
    legs = []
    for row in selectors:
        if (type(row) not in (tuple, list) or len(row) != 3 or
                any(type(value) is not str for value in row)):
            raise ValueError("Expected condition, side and token.")
        condition, side, token = row
        if condition not in index or side not in ("YES", "NO"):
            raise ValueError("Unknown selector condition or side.")
        leg = index[condition]
        slot = 0 if side == "YES" else 1
        if token != leg.tokens[slot]:
            raise ValueError("Token does not match the selected condition and side.")
        quote = leg.prices[slot]
        if (type(quote) is not Decimal or not quote.is_finite() or not 0 < quote <= 1
                or not -8 <= quote.as_tuple().exponent <= 0):
            raise ValueError("Unusable projected leg probability.")
        legs.append(LegReference(condition, token, side, quote))
    plan = preview(catalog, [(x.condition, x.side) for x in legs], stake_sim)
    stake = int(plan.stake_sim * 1_000_000)
    fee = (stake * fee_bps + 9_999) // 10_000 + fee_fixed_micros
    debit = stake + fee
    return AttributedCombo(tuple(sorted(legs, key=lambda x: x.condition)), catalog.source,
                           plan.model_price, stake, fee, debit,
                           plan.gross_model_payout_sim * 1_000_000 - debit, -debit)
