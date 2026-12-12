"""Intent-only approval fixture: no calldata, addresses, signer, or transport."""
from types import MappingProxyType

from .profiles import WalletProfileError

# Synthetic labels and integer caps are project constraints, not provider constants.
LIMITS = MappingProxyType({
    ("allowance", "fictional-collateral", "fictional-exchange"): 1_000_000,
    ("operator", "fictional-positions", "fictional-exchange"): 1,
})
FIELDS = frozenset({"kind", "asset", "delegate", "units", "native_value"})


def review_calls(batch):
    """Validate all calls; return an immutable canonical set, or reject all."""
    if type(batch) is not list or not 1 <= len(batch) <= len(LIMITS):
        raise WalletProfileError("Invalid fixture approval batch")
    accepted = []
    observed = set()
    for call in batch:
        if type(call) is not dict or set(call) != FIELDS:
            raise WalletProfileError("Invalid fixture approval shape")
        pair = tuple(call[k] for k in ("kind", "asset", "delegate"))
        if any(type(x) is not str for x in pair) or pair not in LIMITS or pair in observed:
            raise WalletProfileError("Invalid or repeated fixture approval target")
        amount = call["units"]
        if (type(call["native_value"]) is not int or call["native_value"] != 0 or
                type(amount) is not int or not 0 < amount <= LIMITS[pair]):
            raise WalletProfileError("Invalid fixture approval amount")
        observed.add(pair)
        accepted.append((*pair, amount))
    return tuple(sorted(accepted))
