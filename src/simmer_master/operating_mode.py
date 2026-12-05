"""Pure profile selector. A profile identifies a namespace, never a grant."""
from enum import Enum
from typing import NamedTuple


class OperatingMode(Enum):
    SIM = "SIM"
    LIVE = "LIVE"


class OperatingProfile(NamedTuple):
    mode: OperatingMode
    venue: str


def select_profile(mode: str = "SIM", *, venue: str) -> OperatingProfile:
    """Accept only explicit canonical venues; never infer or fall back."""
    if type(mode) is not str or type(venue) is not str:
        raise ValueError("An exact operating mode and venue are required.")
    if mode == "SIM" and venue == "sim":
        return OperatingProfile(OperatingMode.SIM, venue)
    if mode == "LIVE" and venue in {"polymarket", "kalshi"}:
        return OperatingProfile(OperatingMode.LIVE, venue)
    raise ValueError("Operating mode and venue do not match.")


def require_current_sim_read(venue: str) -> OperatingProfile:
    """Current scoped portfolio runtime is SIM-only; no LIVE switch here."""
    return select_profile("SIM", venue=venue)
