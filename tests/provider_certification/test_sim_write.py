from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import simmer_master.execution as execution_pkg

from provider_certification.cert_read_only import Context
from provider_certification.cert_sim_write import run_sim_write
from provider_certification.evidence import EvidenceLog
from provider_certification.fakes import KEY, MARKET, PIN, FakeProviderError, FakeReads, World, fake_deps
from provider_certification.provider import ReadOnlyProvider
from provider_certification.safety import CertificationRefused, Pacer, Redactor, SimWriteAuthorization

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)
ALL = ["SW-KILL-01", "SW-LIFE-01", "SW-KILL-02", "SW-PAUSE-01", "SW-IDEM-01", "SW-LIFE-02",
       "SW-LIFE-03", "SW-RECON-01", "SW-RECON-02", "SW-FREE-01"]


def authorization(**changes):
    doc = {"schema_version": "1", "run_id": "run-2026-12-17", "agent_id": PIN, "market_id": MARKET,
           "side": "yes", "buy_amount_sim": "1.5", "max_buys": 1, "expires_at": "2026-12-18T00:00:00Z",
           "cases": ALL}
    doc.update(changes)
    return SimWriteAuthorization.parse(json.dumps(doc), now=NOW)


class SimWriteTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.world = World()
        self.log = EvidenceLog(self.root / "evidence", redactor=Redactor([KEY]), meta={"mode": "sim-write"})
        self.ctx = Context(provider=ReadOnlyProvider(KEY, transport=self.world.transport()),
                           reads=FakeReads(self.world), pin=PIN, api_key=KEY, log=self.log,
                           identity=lambda: {"agent_id": PIN})
        self.now, self.sleeps = [0.0], []
        self.pacer = Pacer(clock=lambda: self.now[0],
                           sleep=lambda s: (self.sleeps.append(s), self.now.__setitem__(0, self.now[0] + s)))

    def run_suite(self, auth=None, **deps):
        return run_sim_write(self.ctx, auth or authorization(), journal_dir=self.root / "journal",
                             kill_switch_path=self.root / "switch.json", pacer=self.pacer,
                             deps=fake_deps(self.world, **deps), now=NOW)

    def test_full_lifecycle_passes_and_only_sim_orders_are_sent(self):
        results = self.run_suite()
        for case_id in ALL:
            self.assertEqual(results[case_id], "PASS", case_id)
        self.assertEqual([(p["action"], p["venue"]) for p in self.world.posts],
                         [("buy", "sim"), ("sell", "sim"), ("sell", "sim")])
        self.assertEqual(sum(1 for p in self.world.posts if p["action"] == "buy"), 1)
        self.assertEqual(self.world.positions.get((MARKET, "yes")), 0)
        self.assertEqual(self.sleeps, [125.0, 125.0], "every write after the first waits the SIM cooldown")
        lines = (self.root / "evidence" / "evidence.jsonl").read_text()
        self.assertNotIn(KEY, lines)
        self.assertIn("t-new-1", lines)

    def test_pause_case_is_not_verifiable_when_the_account_is_not_paused(self):
        self.world = World(paused=False)
        self.ctx.provider = ReadOnlyProvider(KEY, transport=self.world.transport())
        self.ctx.reads = FakeReads(self.world)
        self.assertEqual(self.run_suite()["SW-PAUSE-01"], "NOT_VERIFIABLE")
        self.assertNotIn("PATCH", json.dumps(self.world.gets))

    def test_live_flag_true_at_gate_sends_nothing(self):
        self.world.settings["sdk_real_trading_enabled"] = True
        results = self.run_suite()
        self.assertEqual(self.world.posts, [])
        self.assertTrue(all(results[c] == "BLOCKED" for c in ALL))

    def test_live_flag_flipping_mid_run_stops_before_the_next_write(self):
        world = self.world
        original = world.execute

        def execute_then_flip(args):
            trade = original(args)
            world.settings["sdk_real_trading_enabled"] = None  # becomes unprovable after the BUY
            return trade
        world.execute = execute_then_flip
        results = self.run_suite()
        self.assertEqual(len(world.posts), 1)
        self.assertEqual(results["SW-LIFE-01"], "PASS")
        self.assertEqual(results["SW-IDEM-01"], "BLOCKED")
        self.assertNotIn("SW-LIFE-02", results)

    def test_kill_switch_not_honoured_is_a_fail_and_stops_the_run(self):
        results = self.run_suite(ignore_kill_switch=True)
        self.assertEqual(results["SW-KILL-01"], "FAIL")
        self.assertEqual(len(self.world.posts), 1)  # the leaked automated order, nothing after it
        self.assertNotIn("SW-LIFE-01", results)

    def test_ambiguous_write_is_blocked_reconciled_and_never_retried(self):
        results = self.run_suite(fail_with=FakeProviderError("AMBIGUOUS_COMMIT", status=500))
        self.assertEqual(results["SW-LIFE-01"], "BLOCKED")
        self.assertEqual(self.world.posts, [])
        self.assertNotIn("SW-LIFE-02", results)

    def test_zero_buy_budget_sends_no_buy(self):
        results = self.run_suite(authorization(max_buys=0))
        self.assertEqual(results["SW-KILL-01"], "PASS")
        self.assertEqual(results["SW-LIFE-01"], "BLOCKED")
        self.assertEqual(self.world.posts, [])

    def test_authorization_is_checked_before_anything(self):
        auth = authorization(agent_id="another-agent")
        with self.assertRaises(CertificationRefused):
            self.run_suite(auth)
        self.assertEqual((self.world.gets, self.world.posts), ([], []))

    def test_missing_pr99_controls_block_every_case(self):
        with patch.object(execution_pkg, "sim_order", SimpleNamespace(), create=True):
            results = run_sim_write(self.ctx, authorization(), journal_dir=self.root / "j",
                                    kill_switch_path=self.root / "k.json", pacer=self.pacer, now=NOW)
        self.assertTrue(all(results[c] == "BLOCKED" for c in ALL))
        self.assertEqual((self.world.gets, self.world.posts), ([], []))


if __name__ == "__main__":
    unittest.main()
