import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from simmer_master.multiprovider.availability import Availability, AvailabilityRegistry, Observation
from simmer_master.multiprovider.core import Capability, Environment, Profile


class AvailabilityRegistryTests(unittest.TestCase):
    def setUp(self):
        self.profile = Profile("simmer", Environment.SIM)
        self.now = datetime(2026, 12, 20, tzinfo=timezone.utc)
        self.observation = Observation(
            self.profile, Capability.PORTFOLIO, Availability.AVAILABLE, self.now, "fixture:read",
            "v1", ("read",), ("free",),
        )
        self.registry = AvailabilityRegistry()

    def test_exact_key_and_no_fallback(self):
        self.registry.record(self.observation)
        for profile, capability in (
            (Profile("simmer", Environment.LIVE), Capability.PORTFOLIO),
            (Profile("other", Environment.SIM), Capability.PORTFOLIO),
            (self.profile, Capability.EXECUTION),
        ):
            self.assertIsNone(self.registry.latest(profile, capability))
        self.assertEqual(self.registry.latest(self.profile, Capability.PORTFOLIO), self.observation)

    def test_all_states_are_distinct_and_roundtrip(self):
        self.assertEqual(len(Availability), 6)
        for i, state in enumerate(Availability):
            observed = replace(self.observation, state=state, observed_at=self.now + timedelta(seconds=i))
            self.registry.record(observed)
            self.assertIs(self.registry.latest(self.profile, Capability.PORTFOLIO).state, state)
        self.assertEqual(tuple(o.state for o in self.registry.history(self.profile, Capability.PORTFOLIO)),
                         tuple(Availability))

    def test_out_of_order_preserves_versions_and_provenance(self):
        later = replace(self.observation, observed_at=self.now + timedelta(seconds=1),
                        version="v2", source="fixture:later", permissions=None, limits=())
        self.registry.record(later)
        self.registry.record(self.observation)
        self.registry.record(later)
        self.assertEqual(self.registry.history(self.profile, Capability.PORTFOLIO), (self.observation, later))
        self.assertEqual(self.registry.latest(self.profile, Capability.PORTFOLIO), later)

    def test_conflict_at_same_instant_does_not_replace(self):
        self.registry.record(self.observation)
        same_instant = self.now.astimezone(timezone(timedelta(hours=1)))
        with self.assertRaises(ValueError):
            self.registry.record(replace(self.observation, state=Availability.DENIED, observed_at=same_instant))
        self.assertEqual(self.registry.latest(self.profile, Capability.PORTFOLIO), self.observation)

    def test_dst_folds_are_distinct_and_sort_by_instant(self):
        from zoneinfo import ZoneInfo
        zone = ZoneInfo("America/New_York")
        early = datetime(2026, 11, 1, 1, 30, tzinfo=zone, fold=0)
        late = early.replace(fold=1)
        first = replace(self.observation, observed_at=early)
        second = replace(self.observation, observed_at=late, state=Availability.SUSPENDED)
        self.registry.record(second)
        self.registry.record(first)
        self.assertEqual(self.registry.history(self.profile, Capability.PORTFOLIO), (first, second))
        self.assertEqual(first.observed_at, datetime(2026, 11, 1, 5, 30, tzinfo=timezone.utc))
        self.assertEqual(second.observed_at, datetime(2026, 11, 1, 6, 30, tzinfo=timezone.utc))

    def test_fold_instant_and_utc_replay_are_identical(self):
        from zoneinfo import ZoneInfo
        local = datetime(2026, 11, 1, 1, 30, tzinfo=ZoneInfo("America/New_York"), fold=1)
        self.registry.record(replace(self.observation, observed_at=local))
        self.registry.record(replace(self.observation, observed_at=local.astimezone(timezone.utc)))
        self.assertEqual(len(self.registry.history(self.profile, Capability.PORTFOLIO)), 1)

    def test_invalid_facts_rejected(self):
        for kwargs in ({"state": "ABSENT"}, {"observed_at": self.now.replace(tzinfo=None)},
                       {"source": ""}, {"version": ""}, {"limits": (" ",)}, {"permissions": ["read"]}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                replace(self.observation, **kwargs)
