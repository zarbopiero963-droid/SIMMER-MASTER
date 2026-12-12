"""Review a closed, synthetic domain envelope. This is not an EIP-712 encoder.

There is no path from a review result to a signature, approval, or submission.
"""
from dataclasses import dataclass, field
import hashlib
import hmac
import json
import re
from types import MappingProxyType

from .approval_policy import review_calls
from .profiles import WalletProfileError, local_ref

CHAIN = 31337
DOMAINS = MappingProxyType({
    "approval": ("SIMMER MASTER QA Approval", "1", CHAIN, "fixture-approval-verifier"),
    "order": ("SIMMER MASTER QA Order", "1", CHAIN, "fixture-order-verifier"),
})
DOMAIN_FIELDS = ("name", "version", "chain_id", "verifier")
ENVELOPE = frozenset({"domain", "operation", "owner_ref", "request_ref", "issued_at", "deadline", "intent"})
PRICE = re.compile(r"(?:0\.\d{1,6})", flags=re.ASCII)
TICKS = frozenset({"0.1", "0.01", "0.001", "0.0001"})
MAX_EPOCH = 4102444800
TTL = 300


@dataclass(frozen=True)
class LocalTypedReview:
    operation: str
    digest: str
    deadline: int
    effect_count: int
    executable: bool = field(default=False, init=False)
    provenance: str = field(default="local_fixture", init=False)


def _order(intent):
    if type(intent) is not dict or set(intent) != {"side", "price", "tick", "quantity"}:
        raise WalletProfileError("Invalid fixture order shape")
    side, price, tick, quantity = (intent[k] for k in ("side", "price", "tick", "quantity"))
    if (type(side) is not str or side not in ("yes", "no") or type(price) is not str or
            not PRICE.fullmatch(price) or type(tick) is not str or tick not in TICKS or
            type(quantity) is not int or not 1 <= quantity <= 10000):
        raise WalletProfileError("Invalid fixture order fields")
    # Integer scale avoids caller-dependent Decimal precision and float conversion.
    scaled_price = int(price.split(".")[1].ljust(6, "0"))
    scaled_tick = int(tick.split(".")[1].ljust(6, "0"))
    if not 0 < scaled_price < 1_000_000 or scaled_price % scaled_tick:
        raise WalletProfileError("Fixture order price is off tick")
    return side, scaled_price, scaled_tick, quantity


def review_envelope(envelope, *, tenant_ref, expected_owner, expected_request, now):
    local_ref("tenant_ref", tenant_ref)
    local_ref("agent_ref", expected_owner)
    local_ref("request_ref", expected_request)
    if type(envelope) is not dict or set(envelope) != ENVELOPE:
        raise WalletProfileError("Invalid local typed fixture")
    operation, domain = envelope["operation"], envelope["domain"]
    if (type(operation) is not str or operation not in DOMAINS or type(domain) is not dict or
            set(domain) != set(DOMAIN_FIELDS) or type(domain["chain_id"]) is not int or
            any(type(domain[k]) is not str for k in ("name", "version", "verifier")) or
            tuple(domain[k] for k in DOMAIN_FIELDS) != DOMAINS[operation]):
        raise WalletProfileError("Unexpected local fixture chain, domain or operation")
    actual_owner = local_ref("agent_ref", envelope["owner_ref"])
    actual_request = local_ref("request_ref", envelope["request_ref"])
    if not hmac.compare_digest(actual_owner, expected_owner) or not hmac.compare_digest(actual_request, expected_request):
        raise WalletProfileError("Unexpected local fixture scope")
    issued, deadline = envelope["issued_at"], envelope["deadline"]
    if (any(type(x) is not int for x in (now, issued, deadline)) or
            not 0 <= issued <= now < deadline <= MAX_EPOCH or deadline - issued > TTL):
        raise WalletProfileError("Fixture envelope is stale or outside its time window")
    effects = review_calls(envelope["intent"]) if operation == "approval" else (_order(envelope["intent"]),)
    # SHA-256 is an audit identifier over local normalized data, not a signing hash.
    binding = ("local-fixture-review-v1", tenant_ref, operation, DOMAINS[operation],
               actual_owner, actual_request, issued, deadline, effects)
    digest = hashlib.sha256(json.dumps(binding, separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()
    return LocalTypedReview(operation, digest, deadline, len(effects))


def reconcile_review_receipts(review, receipts):
    """Reconcile complete local fixture receipts only; never act on receipt data."""
    if (type(review) is not LocalTypedReview or type(receipts) is not list or
            type(review.effect_count) is not int or type(review.digest) is not str or
            not re.fullmatch(r"[a-f0-9]{64}", review.digest) or
            len(receipts) != review.effect_count or not 1 <= len(receipts) <= 2):
        raise WalletProfileError("Incomplete fixture receipt set")
    seen = set()
    for receipt in receipts:
        if type(receipt) is not dict or set(receipt) != {"review_digest", "index", "status"}:
            raise WalletProfileError("Invalid fixture receipt")
        digest, index, state = (receipt[k] for k in ("review_digest", "index", "status"))
        if (type(digest) is not str or not re.fullmatch(r"[a-f0-9]{64}", digest) or
                not hmac.compare_digest(digest, review.digest) or type(index) is not int or
                not 0 <= index < review.effect_count or index in seen or
                type(state) is not str or state != "observed_fixture"):
            raise WalletProfileError("Unbound or duplicate fixture receipt")
        seen.add(index)
    return len(seen)
