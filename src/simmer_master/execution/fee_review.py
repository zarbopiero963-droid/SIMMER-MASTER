"""Offline fee components from pinned documents, not account or order pricing."""
from dataclasses import dataclass
from fractions import Fraction
import re

_VALUE=re.compile(r"(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,8})?\Z",re.ASCII)
_MARKET=re.compile(r"[A-Za-z0-9_-]{1,128}\Z",re.ASCII)


@dataclass(frozen=True)
class FeeComponent:
    venue: str
    market_ref: str
    currency: str
    exact_model_fee: Fraction
    billed_fee: None = None  # runtime or receipt proof not available
    provenance: str = "document_model_only"


def number(value, lower=0, upper=10**8):
    if type(value) is not str or not _VALUE.fullmatch(value):
        raise ValueError("Explicit nonnegative decimal required.")
    ans=Fraction(value)
    if not lower<=ans<=upper:
        raise ValueError("Value outside the offline model.")
    return ans


def venue_fee_component(*, venue, market_ref, maker_taker, shares, price, market_rate):
    """Model the base component alone; never default an unknown rate to zero.

    For Kalshi market_rate is the resolved coefficient including multiplier,
    not a generic schedule lookup. No rounding/rebate/net is implied.
    """
    if type(market_ref) is not str or not _MARKET.fullmatch(market_ref):
        raise ValueError("An explicit scoped market reference is required.")
    c=number(shares,lower=Fraction(1,10**8))
    p=number(price,upper=1)
    if venue=="offline_sim" and maker_taker=="lmsr" and market_rate is None:
        return FeeComponent(venue,market_ref,"SIM",Fraction(0))
    if venue not in ("polymarket","kalshi") or maker_taker not in ("maker","taker"):
        raise ValueError("Unrecognized venue or liquidity role.")
    if venue=="polymarket" and maker_taker=="maker":
        if market_rate!="0":
            raise ValueError("The documented maker component must explicitly be zero.")
        return FeeComponent(venue,market_ref,"USDC",Fraction(0))
    coefficient=number(market_rate,upper=1)
    currency="USDC" if venue=="polymarket" else "USD"
    return FeeComponent(venue,market_ref,currency,c*coefficient*p*(1-p))


@dataclass(frozen=True)
class AlignedFill:
    trade_fee: Fraction
    rounding_adjustment: Fraction
    before_rebate_balance_change: Fraction
    net_after_rebate: None = None


def kalshi_fill_before_rebate(*, component, signed_gross, member_precision):
    """Offline direct/non-direct rounding steps, not the order's rebate state."""
    if type(component) is not FeeComponent or component.venue!="kalshi" or component.currency!="USD":
        raise ValueError("Kalshi component required.")
    if type(signed_gross) is not Fraction or (signed_gross*10**6).denominator!=1:
        raise ValueError("Gross must be an exact signed whole number of dollar millionths.")
    if type(member_precision) is not str or member_precision not in ("direct_1e4_usd","non_direct_cent"):
        raise ValueError("Account precision must be supplied, never inferred.")
    raw=component.exact_model_fee
    if type(raw) is not Fraction or not 0<=raw<=10**8:
        raise ValueError("Invalid explicit model fee.")
    q=raw*10**6
    fee=Fraction((q.numerator+q.denominator-1)//q.denominator,10**6)
    quantum=10000 if member_precision=="direct_1e4_usd" else 100
    aligned=Fraction((signed_gross-fee)*quantum//1,quantum)
    return AlignedFill(fee,signed_gross-fee-aligned,aligned)
