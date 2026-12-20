"""An evidence registry, never an authorization, binding, or routing decision."""
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum

from .core import Capability, Profile


class Availability(Enum):
    AVAILABLE = "AVAILABLE"
    ABSENT = "ABSENT"
    DENIED = "DENIED"
    SUSPENDED = "SUSPENDED"
    TEMPORARILY_UNAVAILABLE = "TEMPORARILY_UNAVAILABLE"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True, slots=True)
class Observation:
    profile: Profile
    capability: Capability
    state: Availability
    observed_at: datetime
    source: str
    version: str | None = None
    permissions: tuple[str, ...] | None = None
    limits: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.profile, Profile) or not isinstance(self.capability, Capability):
            raise ValueError("An exact profile and capability are required.")
        if not isinstance(self.state, Availability):
            raise ValueError("An explicit availability state is required.")
        if not isinstance(self.observed_at, datetime) or self.observed_at.utcoffset() is None:
            raise ValueError("Observation time must include a timezone.")
        # Canonical instants distinguish repeated local times and deduplicate offset aliases.
        object.__setattr__(self, "observed_at", self.observed_at.astimezone(timezone.utc))
        if type(self.source) is not str or not self.source.strip():
            raise ValueError("An evidence source is required.")
        if self.version is not None and (type(self.version) is not str or not self.version.strip()):
            raise ValueError("A supplied version must not be blank.")
        for fields in (self.permissions, self.limits):
            if fields is not None and (
                type(fields) is not tuple
                or any(type(field) is not str or not field.strip() for field in fields)
            ):
                raise ValueError("Permissions and limits must be immutable nonblank descriptions.")


class AvailabilityRegistry:
    """Retain facts by exact key and history; missing is not an observed UNKNOWN."""

    def __init__(self) -> None:
        self._observations: dict[tuple[Profile, Capability], dict[datetime, Observation]] = {}

    def record(self, observation: Observation) -> None:
        if not isinstance(observation, Observation):
            raise ValueError("An availability observation is required.")
        history = self._observations.setdefault((observation.profile, observation.capability), {})
        present = history.get(observation.observed_at)
        if present is not None and present != observation:
            raise ValueError("Conflicting observation at the same instant.")
        history[observation.observed_at] = observation

    def history(self, profile: Profile, capability: Capability) -> tuple[Observation, ...]:
        if not isinstance(profile, Profile) or not isinstance(capability, Capability):
            raise ValueError("An exact profile and capability are required.")
        observations = self._observations.get((profile, capability), {})
        return tuple(observations[instant] for instant in sorted(observations))

    def latest(self, profile: Profile, capability: Capability) -> Observation | None:
        """Latest recorded observation, not a guarantee of current availability."""
        history = self.history(profile, capability)
        return history[-1] if history else None
