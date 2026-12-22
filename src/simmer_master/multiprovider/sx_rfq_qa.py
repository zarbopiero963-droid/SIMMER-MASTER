"""Isolated QA-only SX Toronto parlay fixture observations; no operations."""

from simmer_master.mcp import sdk_compat
from dataclasses import dataclass
from decimal import Decimal
import re

from ..mcp.registry import Registry
from .core import Environment, Profile
from .ledger import Account
from .sx_v3_read import TORONTO
from .sx_safe import TORONTO_CHAIN_ID


QA = Profile("sx_bet", Environment.FIXTURE)
CHANNEL = "parlay_markets:global"
_HASH = r"0x[0-9a-fA-F]{64}"
_ADDRESS = r"0x[0-9a-fA-F]{40}"
_DIGITS = r"[0-9]+"
_FRACTION = r"(?:0(?:\.[0-9]+)?|1(?:\.0+)?)"
_ROLE = {"maker": ("rfq_qa_maker", ("GTC",), "makerParlayPayoutFee"),
         "taker": ("rfq_qa_taker", ("IOC", "FOK"), "takerParlayPayoutFee")}


def _hex(value, pattern):
    if type(value) is not str or re.fullmatch(pattern, value) is None:
        raise ValueError("Invalid fixture identifier")
    return value.lower()


def _string(value):
    if type(value) is not str or not value.strip() or value != value.strip():
        raise ValueError("Invalid fixture text")
    return value


def _timestamp(value):
    if type(value) is not int or value <= 0:
        raise ValueError("Expected positive Unix seconds")
    return value


def _uint(value):
    if type(value) is not str or re.fullmatch(_DIGITS, value) is None:
        raise ValueError("Expected a base-unit integer string")
    return value


def _legs(rows):
    if type(rows) not in (tuple, list):
        raise ValueError("Invalid fixture legs")
    out = []
    for row in rows:
        if type(row) is not dict or type(row.get("bettingOutcomeOne")) is not bool:
            raise ValueError("Invalid fixture leg")
        out.append((_hex(row.get("marketHash"), _HASH), row["bettingOutcomeOne"]))
    if not out:
        raise ValueError("Empty fixture legs")
    return tuple(out)


@dataclass(frozen=True, slots=True)
class Feed:
    parent: str
    legs: tuple
    token: str
    pseudonym: str
    request_size: str | None
    chain_version: str | None

    @classmethod
    def parse(cls, channel, data):
        if channel != CHANNEL or type(data) is not dict:
            raise ValueError("Unexpected RFQ fixture channel")
        return cls(
            _hex(data.get("marketHash"), _HASH), _legs(data.get("legs")),
            _hex(data.get("baseToken"), _ADDRESS), _string(data.get("requestorId")),
            _uint(data["requestSize"]) if "requestSize" in data else None,
            _string(data["chainVersion"]) if "chainVersion" in data else None,
        )


@dataclass(frozen=True, slots=True)
class ParentSnapshot:
    account: Account
    chain_id: int
    parent: str
    legs: tuple
    token: str
    observed: int
    expires: int
    quote_count: int

    @classmethod
    def parse(cls, *, account, chain_id, parent, legs, token, observed, expires, quote_count):
        if type(quote_count) is not int or quote_count < 0:
            raise ValueError("Invalid observed quote count")
        return cls(account, chain_id, _hex(parent, _HASH), _legs(legs), _hex(token, _ADDRESS),
                   _timestamp(observed), _timestamp(expires), quote_count)


def _object(properties):
    return {"type": "object", "properties": properties, "required": list(properties),
            "additionalProperties": False}


def _text():
    return {"type": "string"}


def _contract(role):
    scope, tif, _ = _ROLE[role]
    name = "sm_sx_" + scope
    return {
        "name": name,
        "description": "Observe a synthetic Toronto RFQ parent in an isolated offline QA fixture.",
        "inputSchema": _object({"market_hash": {"type": "string", "pattern": "^" + _HASH + "$"}}),
        "outputSchema": _object({
            "environment": {"const": "FIXTURE"}, "reference_environment": {"const": "TORONTO"},
            "role": {"const": role}, "market_hash": _text(), "leg_count": {"type": "integer"},
            "request_size": {"type": ["string", "null"]},
            "chain_version": {"type": ["string", "null"]},
            "expires_at": {"type": "integer"}, "observed_quote_count": {"type": "integer"},
            "allowed_tif": {"const": list(tif)}, "payout_profit_fee": {"type": ["string", "null"]},
            "settlement_void_push": {"const": "UNRESOLVED"}, "authentic": {"const": "NOT_RUN"},
        }),
    }


def _fee(fees, field):
    if field not in fees:
        return None
    value = fees[field]
    if value is None:
        return "0"
    if type(value) is not str or re.fullmatch(_FRACTION, value) is None:
        raise ValueError("Invalid fixture fee fraction")
    return str(Decimal(value))


@dataclass(frozen=True, slots=True)
class Binding:
    """Trusted bootstrap only. RPC input cannot select account, scope or role."""

    profile: Profile
    reference_profile: Profile
    chain_id: int
    account: Account
    role: str
    scopes: frozenset
    feed: Feed
    parent: ParentSnapshot
    clock: int
    fresh_since: int
    fee: str | None

    @classmethod
    def from_fixture(cls, *, profile, reference_profile, chain_id, account, role,
                     scopes, channel, feed, snapshot, clock, fresh_since, fee_account, fees):
        if (type(profile) is not Profile or profile != QA or
                type(reference_profile) is not Profile or reference_profile != TORONTO or
                type(account) is not Account or account.profile != QA or
                type(chain_id) is not int or chain_id != TORONTO_CHAIN_ID or
                type(role) is not str or role not in _ROLE or
                type(scopes) is not frozenset or scopes != frozenset({_ROLE[role][0]}) or
                type(fee_account) is not Account or fee_account != account or
                type(fees) is not dict or type(snapshot) is not dict):
            raise ValueError("Invalid isolated RFQ bootstrap")
        return cls(profile, reference_profile, chain_id, account, role, scopes,
                   Feed.parse(channel, feed), ParentSnapshot.parse(**snapshot),
                   _timestamp(clock), _timestamp(fresh_since), _fee(fees, _ROLE[role][2]))

    def __post_init__(self):
        if (type(self.profile) is not Profile or self.profile != QA or
                type(self.reference_profile) is not Profile or self.reference_profile != TORONTO or
                type(self.account) is not Account or self.account.profile != QA or
                type(self.chain_id) is not int or self.chain_id != TORONTO_CHAIN_ID or
                type(self.role) is not str or self.role not in _ROLE or
                type(self.scopes) is not frozenset or self.scopes != frozenset({_ROLE[self.role][0]}) or
                type(self.feed) is not Feed or type(self.parent) is not ParentSnapshot or
                type(self.parent.account) is not Account or self.parent.account != self.account or
                type(self.parent.chain_id) is not int or self.parent.chain_id != self.chain_id):
            raise ValueError("Invalid isolated RFQ context")
        _timestamp(self.clock)
        _timestamp(self.fresh_since)

    def registry(self):
        contract = _contract(self.role)
        name = contract["name"]
        return Registry([contract], {name: self._observe}, scopes={name: _ROLE[self.role][0]})

    def _observe(self, market_hash):
        parent, feed = self.parent, self.feed
        if (_hex(market_hash, _HASH) != feed.parent or
                (parent.parent, parent.token, parent.legs) != (feed.parent, feed.token, feed.legs)):
            raise ValueError("Fixture parent does not match")
        if not self.fresh_since <= parent.observed <= self.clock < parent.expires:
            raise ValueError("Fixture parent expired or observation is not fresh")
        return {
            "environment": "FIXTURE", "reference_environment": "TORONTO", "role": self.role,
            "market_hash": parent.parent, "leg_count": len(parent.legs),
            "request_size": feed.request_size, "chain_version": feed.chain_version,
            "expires_at": parent.expires, "observed_quote_count": parent.quote_count,
            "allowed_tif": list(_ROLE[self.role][1]), "payout_profit_fee": self.fee,
            "settlement_void_push": "UNRESOLVED", "authentic": "NOT_RUN",
        }


def build_qa_server(binding):
    """No entry point in production bootstrap; wire only to an explicit QA fixture."""
    if type(binding) is not Binding:
        raise ValueError("No QA binding")
    registry = binding.registry()
    server = sdk_compat.new_server("simmer-master-sx-rfq-qa")

    @sdk_compat.register_list_tools(server)
    async def list_tools():
        return registry.tools()

    @sdk_compat.register_call_tool(server)
    async def call_tool(name, arguments):
        if not registry.accepts(name, "inputSchema", arguments):
            raise ValueError("Unknown QA tool or invalid input")
        result = registry.dispatch[name](**arguments)
        if not registry.accepts(name, "outputSchema", result):
            raise ValueError("Bad QA output")
        return result

    return server
