"""Validate explicitly scoped synthetic observations; never redeem a position."""
from dataclasses import dataclass, field
import hashlib
import json
import re

from simmer_master.provider_http import ProviderError
from simmer_master.settlement.accounting import SettlementObservation, reconcile_settlement
from simmer_master.wallet.profiles import ManagedSIMProfile, WalletProfileError, local_ref

POSITION = re.compile(r"position_[0-9a-f]{32}")
RECEIPT = re.compile(r"receipt_[0-9a-f]{32}")
RECEIPT_FIELDS = frozenset({"tenant_ref", "ledger_ref", "agent_ref", "position_ref", "receipt_ref",
                            "venue", "provenance", "observation"})
_SNAPSHOT = frozenset({"side", "resolved_outcome", "position_before", "position_after",
                       "balance_before", "balance_after", "payout", "void_basis"})


def _identity(rule, value):
    if type(value) is not str or not rule.fullmatch(value):
        raise WalletProfileError("Invalid local settlement reference")
    return value


def position_ref(value):
    return _identity(POSITION, value)


def _hash(value):
    return hashlib.sha256(json.dumps(value, separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()


@dataclass(frozen=True)
class SettlementReceipt:
    position_ref: str
    receipt_ref: str
    state: str
    evidence_sha256: str
    provenance: str = field(default="local_fixture", init=False)
    executable: bool = field(default=False, init=False)


def classify_receipt(profile, expected_agent, envelope):
    """An incomplete result is ambiguous; malformed evidence is a refusal."""
    if type(profile) is not ManagedSIMProfile:
        raise WalletProfileError("Trusted managed SIM profile required")
    profile.require_agent(expected_agent)
    if type(envelope) is not dict or set(envelope) != RECEIPT_FIELDS:
        raise WalletProfileError("Invalid local settlement receipt")
    for key, expected in (("tenant_ref", profile.tenant_ref), ("ledger_ref", profile.ledger_ref),
                          ("agent_ref", expected_agent)):
        if local_ref(key, envelope[key]) != expected:
            raise WalletProfileError("Local settlement scope mismatch")
    if (type(envelope["venue"]) is not str or envelope["venue"] != "sim" or
            type(envelope["provenance"]) is not str or envelope["provenance"] != "local_fixture"):
        raise WalletProfileError("Only isolated SIM settlement evidence is allowed")
    position = position_ref(envelope["position_ref"])
    receipt = _identity(RECEIPT, envelope["receipt_ref"])
    scope = _hash(("local-settlement-v1", profile.tenant_ref, profile.ledger_ref, expected_agent, position))
    observation = envelope["observation"]
    if observation is None:
        return SettlementReceipt(position, receipt, "AMBIGUOUS", _hash((scope, receipt, "AMBIGUOUS")))
    if type(observation) is not dict or set(observation) != _SNAPSHOT:
        raise WalletProfileError("Incomplete paired settlement observation")
    if any(type(observation[k]) is not str for k in _SNAPSHOT - {"void_basis"}) or (
            observation["void_basis"] is not None and type(observation["void_basis"]) is not str):
        raise WalletProfileError("Unexpected local settlement quantities")
    try:
        # Reuse the independently tested PR07 settlement math. Duplicate receipts
        # are enforced transactionally in the durable review store.
        validation = reconcile_settlement(SettlementObservation(scope, receipt, **observation),
                                          expected_scope=scope, observed_receipts=())
    except ProviderError:
        raise WalletProfileError("Paired local settlement observation does not reconcile") from None
    state = "VOID" if observation["resolved_outcome"] == "void" else "RESOLVED"
    return SettlementReceipt(position, receipt, state, _hash((scope, receipt, state, validation)))
