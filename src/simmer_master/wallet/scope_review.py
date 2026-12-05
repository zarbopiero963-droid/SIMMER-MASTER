"""Non-routed wallet review; classifies documented lanes, never grants authority."""
from dataclasses import dataclass, field, replace
import hashlib
import json

from .profiles import ManagedSIMProfile, WalletProfileError
from .typed_review import reconcile_review_receipts, review_envelope

_WALLETS = ("managed", "external", "dedicated")
_VENUES = ("sim", "polymarket")


@dataclass(frozen=True)
class WalletLane:
    wallet: str
    venue: str
    status: str
    minimum_documented_plan: str | None
    provider_entitlement: str = field(default="UNVERIFIED", init=False)
    executable: bool = field(default=False, init=False)


def classify_wallet_lane(profile, *, agent, wallet, venue):
    """Use a trusted local profile, not account claims from a request."""
    if type(profile) is not ManagedSIMProfile:
        raise WalletProfileError("Trusted managed SIM profile required")
    profile.require_agent(agent)
    if type(wallet) is not str or wallet not in _WALLETS or type(venue) is not str or venue not in _VENUES:
        raise WalletProfileError("Unknown wallet scope or venue")
    minimum = "elite" if wallet == "dedicated" else None
    if venue == "sim":
        # This is the project's profile boundary, not a provider availability claim.
        status = "FIXTURE_ONLY" if wallet == "managed" else "POLICY_DENIED"
    elif minimum == "elite" and profile.plan_target != "elite":
        # The target configuration is below the documentary threshold. A matching
        # target is never evidence of an actual subscription or authorization.
        status = "BLOCKED_PLAN"
    else:
        status = "BLOCKED_AUTHORIZATION"
    return WalletLane(wallet, venue, status, minimum)


@dataclass(frozen=True)
class ApprovalEvidence:
    digest: str
    observed_fixture_count: int
    expires_utc_seconds: int
    provenance: str = field(default="local_fixture", init=False)
    executable: bool = field(default=False, init=False)
    provider_verified: bool = field(default=False, init=False)


def prepare_approval_review(profile, *, agent, request, wallet, venue, envelope, now):
    """Produce a scoped audit reference for expected synthetic observations."""
    lane = classify_wallet_lane(profile, agent=agent, wallet=wallet, venue=venue)
    if lane.status != "FIXTURE_ONLY":
        raise WalletProfileError("Wallet lane is not an allowed fixture")
    typed = review_envelope(envelope, tenant_ref=profile.tenant_ref, expected_owner=agent,
                            expected_request=request, now=now)
    if typed.operation != "approval":
        raise WalletProfileError("Only fixture approval evidence is accepted")
    # Bind the receipt reference itself to the ledger. A receipt over only the
    # typed envelope would otherwise be reusable in a second ledger.
    binding = ("r14-approval-review-v1", profile.tenant_ref, profile.ledger_ref,
               profile.plan_target, agent, request, wallet, venue,
               typed.digest, typed.deadline, typed.effect_count)
    digest = hashlib.sha256(json.dumps(binding, separators=(",", ":"), ensure_ascii=True)
                            .encode("ascii")).hexdigest()
    return replace(typed, digest=digest)


def review_approval_evidence(profile, *, agent, request, wallet, venue, envelope, receipts, now):
    """Recompute the trusted scope and require every synthetic receipt to match."""
    prepared = prepare_approval_review(profile, agent=agent, request=request, wallet=wallet,
                                       venue=venue, envelope=envelope, now=now)
    observed = reconcile_review_receipts(prepared, receipts)
    return ApprovalEvidence(prepared.digest, observed, prepared.deadline)
