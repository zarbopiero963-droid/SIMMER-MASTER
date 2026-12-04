"""Non-executing combo review; an independent-legs illustration is not a quote."""
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from math import prod
import re


@dataclass(frozen=True)
class Preview:
    condition_side: tuple[tuple[str, str], ...]
    stake_sim: Fraction
    model_price: Fraction
    gross_model_payout_sim: Fraction
    provenance: str = "independent_legs_hypothesis"
    is_provider_quote: bool = False
    balance_delta: int = 0


def preview(catalog, selection, stake_sim):
    if type(selection) not in (list, tuple) or not 2 <= len(selection) <= 20:
        raise ValueError("Review accepts 2 to 20 distinct legs (local limit).")
    if (type(stake_sim) is not str or not re.fullmatch(r"[1-9][0-9]{0,5}(?:\.[0-9]{1,6})?", stake_sim)):
        raise ValueError("Enter an exact synthetic stake from 1 to 999999.999999 SIM.")
    index = {x.condition: x for x in catalog.legs}
    seen, inputs = set(), []
    for choice in selection:
        if type(choice) not in (list, tuple) or len(choice) != 2:
            raise ValueError("Select exactly one side per condition.")
        ref, side = choice
        if type(ref) is not str or ref not in index or ref in seen or side not in ("YES", "NO"):
            raise ValueError("Unknown, duplicated or invalid leg selection.")
        seen.add(ref)
        price = index[ref].prices[0 if side == "YES" else 1]
        if type(price) is not Decimal or not price.is_finite() or not 0 < price <= 1:
            raise ValueError("Leg price missing or unusable.")
        inputs.append((ref, side, Fraction(price)))
    model = prod(p for _, _, p in inputs)
    stake = Fraction(stake_sim)
    return Preview(tuple(sorted((ref, side) for ref, side, _ in inputs)), stake, model, stake / model)


def compare_fixture_receipt(plan, observations):
    """Match one fixture result per reviewed leg; no wallet delta or state mutation."""
    if type(observations) not in (list, tuple) or len(observations) != len(plan.condition_side):
        raise ValueError("Incomplete or unexpected fixture coverage.")
    seen = {}
    for entry in observations:
        if type(entry) not in (tuple, list) or len(entry) != 3:
            raise ValueError("Invalid fixture observation.")
        ref, side, status = entry
        if (type(ref) is not str or type(side) is not str or (ref, side) not in plan.condition_side
                or ref in seen or status not in ("OBSERVED", "UNAVAILABLE")):
            raise ValueError("Unexpected, mismatched or duplicate fixture leg.")
        seen[ref] = (side, status)
    encoded = repr((plan, sorted(seen.items()))).encode("ascii")
    return {"digest": sha256(encoded).hexdigest(),
            "coverage": "COMPLETE_FIXTURE" if all(v[1] == "OBSERVED" for v in seen.values()) else "INCOMPLETE_FIXTURE",
            "executed": False, "atomic": None, "balance_delta": 0}
