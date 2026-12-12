"""Bounded offline SIM views. No arbitrary wallet lookup or financial transport."""
from dataclasses import dataclass, field
import re

from .profiles import ManagedSIMProfile, WalletProfileError, local_ref

_MAX = 10**12
_POSITION = re.compile(r"position_[0-9a-f]{32}")


def _units(value, *, signed=False, nullable=False):
    if value is None and nullable:
        return None
    if type(value) is not int or not (-_MAX if signed else 0) <= value <= _MAX:
        raise WalletProfileError("Invalid fixture SIM units")
    return value


@dataclass(frozen=True)
class ManagedSIMView:
    realized_pnl_cents: int
    unrealized_pnl_cents: int | None
    positions: tuple
    money_unit: str = field(default="SIM_cents", init=False)
    share_unit: str = field(default="SIM_microshares", init=False)
    provenance: str = field(default="local_fixture", init=False)
    wallet_kind: str = field(default="managed_shared_accounting", init=False)


def project_managed_fixture(profile, expected_agent, snapshot):
    """Project a normalized local fixture, never a provider wallet response."""
    if type(profile) is not ManagedSIMProfile:
        raise WalletProfileError("Trusted managed SIM profile required")
    profile.require_agent(expected_agent)
    if type(snapshot) is not dict or set(snapshot) != {
        "tenant_ref", "ledger_ref", "agent_ref", "venue", "unit", "realized", "unrealized", "positions",
    }:
        raise WalletProfileError("Invalid SIM wallet fixture shape")
    for kind, expected in (("tenant_ref", profile.tenant_ref), ("ledger_ref", profile.ledger_ref),
                           ("agent_ref", expected_agent)):
        if local_ref(kind, snapshot[kind]) != expected:
            raise WalletProfileError("SIM wallet fixture scope mismatch")
    if (type(snapshot["venue"]) is not str or snapshot["venue"] != "sim" or
            type(snapshot["unit"]) is not str or snapshot["unit"] != "SIM_cents"):
        raise WalletProfileError("Non-SIM or unknown monetary unit refused")
    positions = snapshot["positions"]
    if type(positions) is not list or len(positions) > 200:
        raise WalletProfileError("SIM positions exceed projection limits")
    rows = {}
    for row in positions:
        if type(row) is not dict or set(row) != {"position_ref", "side", "microshares"}:
            raise WalletProfileError("Invalid SIM position fixture")
        ref, side = row["position_ref"], row["side"]
        if (type(ref) is not str or not _POSITION.fullmatch(ref) or ref in rows or
                type(side) is not str or side not in ("yes", "no")):
            raise WalletProfileError("Invalid or duplicate SIM position")
        rows[ref] = (ref, side, _units(row["microshares"]))
    return ManagedSIMView(_units(snapshot["realized"], signed=True),
                          _units(snapshot["unrealized"], signed=True, nullable=True),
                          tuple(rows[k] for k in sorted(rows)))
