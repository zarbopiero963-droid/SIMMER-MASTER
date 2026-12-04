"""Local SIM profiles; documenting a plan does not grant entitlement."""
from dataclasses import dataclass
import re

_LOCAL = {
    "tenant_ref": re.compile(r"tenant_[0-9a-f]{32}"),
    "agent_ref": re.compile(r"agent_[0-9a-f]{32}"),
    "ledger_ref": re.compile(r"ledger_[0-9a-f]{32}"),
    "request_ref": re.compile(r"req_[0-9a-f]{32}"),
}


class WalletProfileError(ValueError):
    """Fixed diagnostic that never reflects supplied data."""


def local_ref(kind, value):
    if type(value) is not str or not _LOCAL[kind].fullmatch(value):
        raise WalletProfileError("Invalid local wallet reference")
    return value


@dataclass(frozen=True)
class ManagedSIMProfile:
    """Trusted local configuration, never a provider identity or API input."""

    tenant_ref: str
    ledger_ref: str
    agents: frozenset[str]
    plan_target: str = "pro"

    def __post_init__(self):
        local_ref("tenant_ref", self.tenant_ref)
        local_ref("ledger_ref", self.ledger_ref)
        if type(self.plan_target) is not str or self.plan_target not in ("free", "pro", "elite"):
            raise WalletProfileError("Invalid target plan")
        limits = {"free": 1, "pro": 10, "elite": 20}
        if type(self.agents) is not frozenset or not 1 <= len(self.agents) <= limits[self.plan_target]:
            raise WalletProfileError("Invalid local agent roster")
        for agent in self.agents:
            local_ref("agent_ref", agent)

    def require_agent(self, agent_ref):
        if local_ref("agent_ref", agent_ref) not in self.agents:
            raise WalletProfileError("Agent is outside the configured profile")

    @property
    def mode(self):
        return "sim"

    @property
    def wallet_type(self):
        return "managed"

    @property
    def offline_wallet_rpm_ceiling(self):
        # Archived trade quotas are an upper bound for configured offline
        # scheduling, never evidence of this account's runtime entitlement.
        return {"free": 60, "pro": 180, "elite": 600}[self.plan_target]

    @property
    def provider_entitlement(self):
        return "UNVERIFIED"


def documented_registration_lane(*, wallet_source, entitlement=None):
    """Contract classification only. No option returns execution permission."""
    if type(wallet_source) is not str or wallet_source not in ("ows", "external"):
        raise WalletProfileError("Invalid wallet source")
    if entitlement is not None and type(entitlement) is not bool:
        raise WalletProfileError("Invalid entitlement evidence")
    if wallet_source == "ows":
        return "NOT_SUPPORTED"
    if entitlement is False:
        return "BLOCKED_PLAN"
    return "BLOCKED_AUTHORIZATION"
