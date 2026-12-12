"""Private state layout. Namespace selection is not trading authorization."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path

from ..operating_mode import OperatingMode, OperatingProfile, select_profile
from .journal import Journal, JournalDenied, SCOPE, match, private_dir


@dataclass(frozen=True)
class ProfileNamespace:
    profile: OperatingProfile
    agent: str
    identifier: str


def select_namespace(*, mode: str, venue: str, agent: str) -> ProfileNamespace:
    profile = select_profile(mode, venue=venue)
    agent = match(SCOPE, agent)
    encoded = ("simmer-master/profile/v1:" + profile.mode.value + ":" + profile.venue + ":" + agent)
    return ProfileNamespace(profile, agent, sha256(encoded.encode("ascii")).hexdigest())


def _owner_dir(directory):
    path = private_dir(directory)
    if path.lstat().st_uid != os.geteuid() or path.resolve(strict=True) != path:
        raise JournalDenied("Profile storage requires an existing private owner directory")
    return path


def open_profile_journal(root: Path, namespace: ProfileNamespace, *, evidence: Path):
    """Attach existing SIM state only; no automatic creation, migration, or fallback."""
    if type(namespace) is not ProfileNamespace or type(namespace.profile) is not OperatingProfile:
        raise JournalDenied("A verified operating namespace is required")
    mode = namespace.profile.mode
    if type(mode) is not OperatingMode:
        raise JournalDenied("Invalid operating profile")
    expected = select_namespace(mode=mode.value, venue=namespace.profile.venue, agent=namespace.agent)
    if namespace != expected:
        raise JournalDenied("Invalid operating namespace")
    if mode is not OperatingMode.SIM:
        raise JournalDenied("LIVE has no storage or execution runtime in this build")
    parent = _owner_dir(_owner_dir(root) / ("profile-v1-" + expected.identifier))
    if Path(evidence).absolute() != parent / "evidence":
        raise JournalDenied("Evidence directory must match the selected profile namespace")
    _owner_dir(evidence)
    journal = Journal(_owner_dir(parent / "journal"), expected.agent)
    with journal.connect(write=False) as conn:
        foreign = conn.execute("SELECT 1 FROM operations WHERE scope <> ? LIMIT 1", (journal.scope,)).fetchone()
        tables = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sim_strategy_grants'").fetchone()
        foreign_grant = tables and conn.execute(
            "SELECT 1 FROM sim_strategy_grants WHERE scope <> ? LIMIT 1", (journal.scope,)).fetchone()
    if foreign or foreign_grant:
        raise JournalDenied("State contains another agent namespace")
    return journal
