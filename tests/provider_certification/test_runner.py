import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from provider_certification import run

REPO = Path(__file__).resolve().parents[2]


class RunnerRefusalTests(unittest.TestCase):
    """Authentic modes refuse before any network access."""

    def call(self, argv, env):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), \
             patch("provider_certification.run._context", side_effect=AssertionError("no context expected")):
            code = run.main(argv, env=env)
        return code, json.loads(out.getvalue())

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.out = str(Path(directory.name) / "run")

    def test_refusals(self):
        base = ["--agent-id", "cert-agent", "--out", self.out]
        key = {"SIMMER_API_KEY": "fixture-key"}
        cases = (
            (["--mode", "read-only", *base], {**key, "GITHUB_ACTIONS": "true"}, "AUTHENTIC_MODE_IN_AUTOMATION"),
            (["--mode", "sim-write", *base], {**key, "CI": "1"}, "AUTHENTIC_MODE_IN_AUTOMATION"),
            (["--mode", "read-only", *base], {}, "API_KEY_MISSING"),
            (["--mode", "read-only", "--agent-id", "bad agent!", "--out", self.out], key, "ARGUMENTS"),
            (["--mode", "read-only", "--agent-id", "cert-agent", "--out", str(REPO / "evidence-x")], key,
             "EVIDENCE_INSIDE_REPOSITORY"),
            (["--mode", "sim-write", *base], key, "AUTHORIZATION_REQUIRED"),
        )
        for argv, env, code in cases:
            with self.subTest(code=code, argv=argv[1]):
                status, printed = self.call(argv, env)
                self.assertEqual((status, printed["refused"]), (2, code))
                self.assertNotIn("fixture-key", json.dumps(printed))

    def test_run_id_must_be_confirmed(self):
        auth = Path(self.out).parent / "auth.json"
        auth.write_text(json.dumps({
            "schema_version": "1", "run_id": "run-2099-01-01", "agent_id": "cert-agent",
            "market_id": "11111111-2222-4333-8444-555555555555", "side": "yes", "buy_amount_sim": "1",
            "max_buys": 1, "expires_at": "2099-01-01T00:00:00Z", "cases": ["SW-LIFE-01"]}))
        status, printed = self.call(["--mode", "sim-write", "--agent-id", "cert-agent", "--out", self.out,
                                     "--authorization", str(auth), "--confirm-run-id", "other-run-id"],
                                    {"SIMMER_API_KEY": "fixture-key"})
        self.assertEqual((status, printed["refused"]), (2, "AUTHORIZATION_RUN_ID_MISMATCH"))


if __name__ == "__main__":
    unittest.main()
