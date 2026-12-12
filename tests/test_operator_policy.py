import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import subprocess
import sys

from residual_r13_experiments_test import BASE, encoded
from test_sim_observation_config import POLICY, SCOPE
from simmer_master.operator_policy import OperatorPolicy
from simmer_master.replay.experiments import compare
from simmer_master.replay.tapes import TapeError
from simmer_master.risk.monitors import SimObservationConfig
from simmer_master.risk.policy import RiskRefusal


def policy(**data):
    return OperatorPolicy(json.dumps({"version": 1, "general": {}, **data}).encode())


class OperatorPolicyTests(unittest.TestCase):
    def test_intersection_all_scopes_and_roundtrip(self):
        k = "observation_age_seconds"
        scope = dict(module="risk", agent="agent-a", strategy="strat", market="market-a",
                     operation="risk.observe")
        names = ("general", "module", "agent", "strategy", "market", "operation")
        layers = {"general": {k: 30}}
        for name, value in zip(names[1:], (25, 20, 15, 4, 50), strict=True):
            layers[name] = {scope[name]: {k: value}}
        p = policy(**layers)
        self.assertEqual(p.ceiling(k, base=60, **scope), 4)
        self.assertEqual(p.ceiling(k, base=3, **scope), 3)
        self.assertEqual(p.ceiling(k, base=60, **(scope | {"market": "different"})), 15)
        self.assertEqual(OperatorPolicy(p.export()), p)

    def test_bad_json_unknown_keys_and_route_controls_refused(self):
        for raw in (b'{"version":1,"version":1,"general":{}}',
                    b'{"version":true,"general":{}}', b'{"version":2,"general":{}}',
                    b'{"version":1,"general":{"mode":"LIVE"}}',
                    b'{"version":1,"general":{"replay_scenarios":true}}',
                    b'{"version":1,"general":{"replay_scenarios":9}}',
                    b'{"version":1,"agent":{"*":{}}}', b'\xff', b'x' * 16385):
            with self.subTest(raw=raw[:80]), self.assertRaises(ValueError):
                OperatorPolicy(raw)

    def test_replay_both_limits_apply_before_tape_and_preserve_receipt(self):
        r = compare(encoded(BASE))
        p = policy(module={"replay": {"replay_scenarios": 3, "replay_window_seconds": 10}})
        self.assertEqual(compare(encoded(BASE), policy=p), r)
        with patch("simmer_master.replay.experiments.load") as load:
            for limit in ({"replay_scenarios": 2}, {"replay_window_seconds": 9}):
                with self.assertRaises(TapeError):
                    compare(encoded(BASE), policy=policy(operation={"replay.compare": limit}))
            load.assert_not_called()

    def test_risk_scope_freshness_changes_decision_availability_only(self):
        config = SimObservationConfig.from_mapping(POLICY)
        p = policy(strategy={"st": {"observation_age_seconds": 4}})
        with self.assertRaisesRegex(RiskRefusal, "Stale"):
            config.evaluate(**SCOPE, pnl_ratio="-0.21", policy=p, strategy="st")
        observed = config.evaluate(**SCOPE, pnl_ratio="-0.21", policy=p, strategy="other")
        self.assertEqual(observed, {"trigger": "stop_loss", "filled": False, "dispatched": False})

    def test_cli_profiles_used_outside_replay_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "policy.json"
            f.write_bytes(policy(general={"replay_scenarios": 2}).export())
            out = subprocess.run([sys.executable, "-m", "simmer_master.replay.experiments",
                                  "--operator-policy", str(f)], input=encoded(BASE),
                                  capture_output=True, check=False)
            self.assertEqual(out.returncode, 2)
            self.assertIn(b"scenario count", out.stderr)
            f.write_bytes(policy(general={"replay_scenarios": 3}).export())
            out = subprocess.run([sys.executable, "-m", "simmer_master.replay.experiments",
                                  "--operator-policy", str(f)], input=encoded(BASE),
                                  capture_output=True, check=True)
            self.assertEqual(json.loads(out.stdout)["comparison_sha256"],
                             compare(encoded(BASE))["comparison_sha256"])
