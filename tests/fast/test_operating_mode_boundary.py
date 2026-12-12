import unittest

from simmer_master.operating_mode import (
    OperatingMode,
    require_current_sim_read,
    select_profile,
)


class OperatingModeBoundary(unittest.TestCase):
    def test_exact_profiles_are_separate_and_mode_is_required(self):
        with self.assertRaises(TypeError):
            select_profile(venue="sim")
        sim = select_profile("SIM", venue="sim")
        poly = select_profile("LIVE", venue="polymarket")
        kalshi = select_profile("LIVE", venue="kalshi")
        self.assertIs(sim.mode, OperatingMode.SIM)
        self.assertIs(poly.mode, OperatingMode.LIVE)
        self.assertEqual(len({sim, poly, kalshi}), 3)
        self.assertEqual(require_current_sim_read("sim"), sim)

    def test_ambiguity_and_cross_venue_requests_never_fall_back(self):
        for mode, venue in (
            (None, "sim"), (True, "polymarket"), ("live", "polymarket"),
            ("SIM", "polymarket"), ("LIVE", "sim"), ("LIVE", "all"),
            ("LIVE", "hyperliquid"), ("SIM", "sandbox"), ("SIM", None),
        ):
            with self.subTest(mode=mode, venue=venue), self.assertRaises(ValueError):
                select_profile(mode, venue=venue)

    def test_live_profiles_do_not_authorize_sensitive_reads(self):
        for venue in ("polymarket", "kalshi"):
            self.assertIs(select_profile("LIVE", venue=venue).mode, OperatingMode.LIVE)
            with self.assertRaises(ValueError):
                require_current_sim_read(venue)
