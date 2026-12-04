"""Non-executing wallet lane classification; no wallet client or signing code."""
from dataclasses import dataclass, field

from .profiles import WalletProfileError

OPERATIONS = frozenset({
    "link_challenge", "link", "unlink", "credential_check", "credential_refresh",
    "import_wallet", "deposit_activation", "deposit_wrap",
})


@dataclass(frozen=True)
class ReviewDecision:
    status: str
    executable: bool = field(default=False, init=False)


def classify(operation, *, fixture=False, scope="account", plan_evidence=None):
    """Report blockers, never treat caller-supplied data as a grant."""
    if (type(operation) is not str or operation not in OPERATIONS or
            type(scope) is not str or scope not in ("account", "per_agent") or
            type(fixture) is not bool or
            (plan_evidence is not None and type(plan_evidence) is not bool)):
        raise WalletProfileError("Unsupported wallet review request")
    if scope == "per_agent":
        # No per-agent route substitution from an account-wide contract.
        if operation not in ("credential_refresh", "deposit_activation"):
            return ReviewDecision("BLOCKED_PROVIDER_CONTRACT")
        if plan_evidence is False:
            return ReviewDecision("BLOCKED_PLAN")
    if fixture:
        return ReviewDecision("FIXTURE_ONLY")
    return ReviewDecision("BLOCKED_AUTHORIZATION")
