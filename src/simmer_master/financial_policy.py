"""Financial boundary for the SIM build. This module cannot authorize execution."""
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
import json
import re
from types import MappingProxyType

_SCOPE = re.compile(r"sm_[a-z0-9_]{1,100}")
_OWNER = re.compile(r"PR(?:19|2[0-6])")

# Names only. Never read or incorporate a supplied secret into an error or log.
FORBIDDEN_ENV = frozenset({
    "WALLET_PRIVATE_KEY", "SIMMER_PRIVATE_KEY", "SIMMER_WALLET_PRIVATE_KEY",
    "SOLANA_PRIVATE_KEY", "POLYMARKET_PRIVATE_KEY", "OWS_WALLET",
    "SIMMER_MASTER_ENABLE_LIVE", "SIMMER_MASTER_ENABLE_REAL_TRADING",
    "SIMMER_MASTER_ENABLE_EXTERNAL_WALLET", "SIMMER_MASTER_ENABLE_AGENT_WALLET",
    "SIMMER_MASTER_ENABLE_WALLET_SIGNER", "SIMMER_MASTER_ENABLE_BROADCAST",
})
_FINANCIAL_PREFIXES = (
    "/api/sdk/wallet", "/api/sdk/agent-wallet", "/api/sdk/dw-redeem",
    "/api/sdk/redeem", "/api/sdk/trade/kalshi", "/api/sdk/copytrading",
    "/api/user/wallet", "/api/user/agent", "/api/rpc/polygon",
)


class FinancialBoundaryError(ValueError):
    """Fixed diagnostic. No raw flags, credentials, paths or caller values."""


@dataclass(frozen=True)
class Review:
    code: str
    executable: bool = False


@lru_cache(maxsize=1)
def registered_financial_names():
    """Frozen release-specific binding; prospective PRs do not imply grants."""
    try:
        by_tool=json.loads(files("simmer_master").joinpath("financial-deny-v1.json").read_text(encoding="utf-8"))
        if (type(by_tool) is not dict or len(by_tool)!=40
                or any(not _SCOPE.fullmatch(k) or type(v) is not str or not _OWNER.fullmatch(v)
                       for k,v in by_tool.items())):
            raise FinancialBoundaryError("Invalid financial deny registry")
        return MappingProxyType(by_tool)
    except (OSError,ValueError,TypeError):
        raise FinancialBoundaryError("Financial deny registry unavailable or invalid") from None


def enforce_discovery(names):
    if any(n in registered_financial_names() for n in names):
        raise FinancialBoundaryError("Financial tools are not publishable in the SIM runtime")


def deny_tool(name):
    return type(name) is str and name in registered_financial_names()


def deny_path(path):
    if type(path) is not str:
        return True
    # Outbound route code uses a literal whitelist. This independent guard
    # prevents new grants under these namespaces, even for authenticated reads.
    return any(path==prefix or path.startswith(prefix+"/") for prefix in _FINANCIAL_PREFIXES) or path=="/api/sdk/agent-wallets"


def require_sim_process(environ):
    # Presence alone is rejected for reserved activation switches. No string
    # truthiness, implicit false/true conversion, or future opt-in via env.
    if any(key in environ for key in FORBIDDEN_ENV):
        raise FinancialBoundaryError("SIM runtime refused financial configuration")


def review_fixture(*, tool, owner_verified=False, plan_verified=None, contract_verified=False):
    """Pure synthetic review. Caller-supplied flags can never yield permission.

    False plan means an independently ruled-out entitlement in the fixture;
    None means unknown. A document, a price tier, or a successful review is
    never a grant. This helper has no network, signing or journal side effect.
    """
    if not deny_tool(tool):
        return Review("POLICY_DENIED")
    if type(owner_verified) is not bool or type(contract_verified) is not bool or (
            plan_verified is not None and type(plan_verified) is not bool):
        return Review("VALIDATION_ERROR")
    if not owner_verified:
        return Review("BLOCKED_AUTHORIZATION")
    if plan_verified is False:
        return Review("BLOCKED_PLAN")
    if plan_verified is None:
        return Review("BLOCKED_AUTHORIZATION")
    if not contract_verified:
        return Review("BLOCKED_PROVIDER_CONTRACT")
    return Review("POLICY_DENIED")
