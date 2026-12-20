"""Provider-neutral identity and explicit dependency wiring, without I/O."""
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Protocol


class Environment(Enum):
    OFFLINE = "OFFLINE"
    FIXTURE = "FIXTURE"
    PREVIEW = "PREVIEW"
    PAPER = "PAPER"
    TORONTO = "TORONTO"
    SIM = "SIM"
    DEMO = "DEMO"
    LIVE = "LIVE"


class Capability(Enum):
    MARKET_DATA = "market_data"
    EXECUTION = "execution"
    PORTFOLIO = "portfolio"
    RECONCILIATION = "reconciliation"
    SIMULATION = "simulation"


def _identifier(value: str) -> None:
    if type(value) is not str or not value.strip() or value != value.strip():
        raise ValueError("An explicit nonblank identifier is required.")


@dataclass(frozen=True, slots=True)
class Profile:
    provider: str
    environment: Environment

    def __post_init__(self) -> None:
        _identifier(self.provider)
        if not isinstance(self.environment, Environment):
            raise ValueError("An explicit environment is required.")


@dataclass(frozen=True, slots=True)
class MarketKey:
    profile: Profile
    native_id: str

    def __post_init__(self) -> None:
        if not isinstance(self.profile, Profile):
            raise ValueError("Provider and environment are required.")
        _identifier(self.native_id)


@dataclass(frozen=True, slots=True)
class Outcome:
    native_id: str
    label: str

    def __post_init__(self) -> None:
        _identifier(self.native_id)
        _identifier(self.label)


@dataclass(frozen=True, slots=True)
class Market:
    key: MarketKey
    title: str
    currency: str | None = None
    tick: Decimal | None = None
    precision: int | None = None
    expires_at: datetime | None = None
    resolution_rules: str | None = None
    outcomes: tuple[Outcome, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.key, MarketKey):
            raise ValueError("A scoped market key is required.")
        _identifier(self.title)
        for field in (self.currency, self.resolution_rules):
            if field is not None and (type(field) is not str or not field.strip()):
                raise ValueError("A supplied currency or rule cannot be blank.")
        if self.tick is not None and (
            type(self.tick) is not Decimal or not self.tick.is_finite() or self.tick <= 0
        ):
            raise ValueError("Tick must be a positive finite Decimal.")
        if self.precision is not None and (type(self.precision) is not int or self.precision < 0):
            raise ValueError("Precision must be a nonnegative integer.")
        if self.tick is not None and self.precision is not None:
            _, digits, exponent = self.tick.as_tuple()
            trailing_zeros = 0
            for digit in reversed(digits):
                if digit != 0:
                    break
                trailing_zeros += 1
            if exponent + trailing_zeros < -self.precision:
                raise ValueError("Tick cannot be represented at the stated precision.")
        if self.expires_at is not None and (
            not isinstance(self.expires_at, datetime) or self.expires_at.utcoffset() is None
        ):
            raise ValueError("Expiry must have an explicit timezone.")
        if type(self.outcomes) is not tuple or not all(isinstance(item, Outcome) for item in self.outcomes):
            raise ValueError("Outcomes must be immutable and retain native IDs.")
        if len({item.native_id for item in self.outcomes}) != len(self.outcomes):
            raise ValueError("Outcome identifiers must not repeat within a market.")

    @classmethod
    def from_record(cls, record: Mapping[str, object]) -> "Market":
        """Normalize an adapter's neutral record, not a provider API payload."""
        required = {"provider", "environment", "native_id", "title"}
        optional = {"currency", "tick", "precision", "expires_at", "resolution_rules", "outcomes"}
        if not isinstance(record, Mapping) or not required <= record.keys() <= required | optional:
            raise ValueError("Missing or unknown neutral market record fields.")
        tick, expiry, outcomes = record.get("tick"), record.get("expires_at"), record.get("outcomes")
        if tick is not None and type(tick) is not str:
            raise ValueError("Record tick must be a decimal string.")
        if expiry is not None and type(expiry) is not str:
            raise ValueError("Record expiry must be an ISO datetime string.")
        if outcomes is not None and (
            type(outcomes) is not list
            or any(not isinstance(item, Mapping) or item.keys() != {"native_id", "label"} for item in outcomes)
        ):
            raise ValueError("Record outcomes must contain only native_id and label.")
        try:
            profile = Profile(record["provider"], Environment(record["environment"]))
            return cls(
                MarketKey(profile, record["native_id"]),
                record["title"],
                currency=record.get("currency"),
                tick=None if tick is None else Decimal(tick),
                precision=record.get("precision"),
                expires_at=None if expiry is None else datetime.fromisoformat(expiry),
                resolution_rules=record.get("resolution_rules"),
                outcomes=tuple(Outcome(o["native_id"], o["label"]) for o in (outcomes or [])),
            )
        except InvalidOperation as exc:
            raise ValueError("Record tick is not a decimal string.") from exc

    def to_record(self) -> dict[str, object]:
        """Emit the neutral record, omitting unknown fields and empty outcomes."""
        record: dict[str, object] = {
            "provider": self.key.profile.provider,
            "environment": self.key.profile.environment.value,
            "native_id": self.key.native_id,
            "title": self.title,
        }
        optional = {
            "currency": self.currency,
            "tick": None if self.tick is None else str(self.tick),
            "precision": self.precision,
            "expires_at": None if self.expires_at is None else self.expires_at.isoformat(),
            "resolution_rules": self.resolution_rules,
        }
        record.update({k: v for k, v in optional.items() if v is not None})
        if self.outcomes:
            record["outcomes"] = [{"native_id": o.native_id, "label": o.label} for o in self.outcomes]
        return record

    def can_compare(self, other: "Market") -> bool:
        """Conservative comparison: only the same scoped market with known matching rules."""
        return (
            self.key == other.key
            and self.resolution_rules is not None
            and self.resolution_rules == other.resolution_rules
            and self.expires_at == other.expires_at
            and self.currency == other.currency
            and self.tick == other.tick
            and self.precision == other.precision
            and self.outcomes == other.outcomes
        )


class MarketData(Protocol):
    def get_market(self, key: MarketKey) -> Market: ...


class Execution(Protocol):
    def submit(self, profile: Profile, intent: object) -> object: ...


class Portfolio(Protocol):
    def snapshot(self, profile: Profile, account_id: str) -> object: ...


class Reconciliation(Protocol):
    def reconcile(self, profile: Profile, account_id: str, receipt: object) -> object: ...


class Simulation(Protocol):
    def evaluate(self, key: MarketKey, scenario: object) -> object: ...


class UnboundCapability(LookupError):
    """No binding exists for this exact provider, environment and capability."""


class Registry:
    """Explicit bootstrap bindings only, not a grant or availability check."""

    def __init__(self) -> None:
        self._bindings: dict[tuple[Profile, Capability], object] = {}

    @property
    def bindings(self) -> tuple[tuple[Profile, Capability], ...]:
        return tuple(self._bindings)

    def bind(self, profile: Profile, capability: Capability, adapter: object) -> None:
        if not isinstance(profile, Profile) or not isinstance(capability, Capability) or adapter is None:
            raise ValueError("A scoped capability and explicit adapter are required.")
        if profile.environment is Environment.LIVE and capability is Capability.EXECUTION:
            raise ValueError("LIVE execution is disabled.")
        key = (profile, capability)
        if key in self._bindings:
            raise ValueError("Capability is already bound for this profile.")
        self._bindings[key] = adapter

    def require(self, profile: Profile, capability: Capability) -> object:
        try:
            return self._bindings[(profile, capability)]
        except KeyError:
            raise UnboundCapability("No adapter for the requested profile and capability.") from None
