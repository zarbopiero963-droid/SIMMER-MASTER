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
        root = Path(directory.name)
        self.out = str(root / "run")
        private = root / "config"
        private.mkdir(mode=0o700)
        self.credentials = private / "simmer_credenziali.txt"
        self.credentials.write_text("Simmer key: fixture-key\n\nAgent ID: cert-agent\n")
        self.credentials.chmod(0o600)
        self.env = {"SIMMER_CREDENTIALS_FILE": str(self.credentials)}

    def test_refusals(self):
        base = ["--agent-id", "cert-agent", "--out", self.out]
        env = self.env
        cases = (
            (["--mode", "read-only", *base], {**env, "GITHUB_ACTIONS": "true"}, "AUTHENTIC_MODE_IN_AUTOMATION"),
            (["--mode", "sim-write", *base], {**env, "CI": "1"}, "AUTHENTIC_MODE_IN_AUTOMATION"),
            (["--mode", "read-only", *base], {"SIMMER_CREDENTIALS_FILE": self.out + "-missing"},
             "CREDENTIALS_MISSING"),
            # The key in the environment is no longer a credential source.
            (["--mode", "read-only", *base], {"SIMMER_API_KEY": "fixture-key",
                                              "SIMMER_CREDENTIALS_FILE": self.out + "-missing"},
             "CREDENTIALS_MISSING"),
            (["--mode", "read-only", "--agent-id", "other-agent", "--out", self.out], env, "AGENT_ID_MISMATCH"),
            (["--mode", "read-only", "--agent-id", "cert-agent"], env, "ARGUMENTS"),
            (["--mode", "read-only", "--agent-id", "cert-agent", "--out", str(REPO / "evidence-x")], env,
             "EVIDENCE_INSIDE_REPOSITORY"),
            (["--mode", "sim-write", *base], env, "AUTHORIZATION_REQUIRED"),
        )
        for argv, case_env, code in cases:
            with self.subTest(code=code, argv=argv[1]):
                status, printed = self.call(argv, case_env)
                self.assertEqual((status, printed["refused"]), (2, code))
                self.assertNotIn("fixture-key", json.dumps(printed))

    def test_unsafe_credential_file_is_refused(self):
        self.credentials.chmod(0o640)
        status, printed = self.call(["--mode", "read-only", "--out", self.out], self.env)
        self.assertEqual((status, printed["refused"]), (2, "CREDENTIALS_UNSAFE"))

    def test_key_comes_from_the_file_never_from_the_environment(self):
        seen = []

        def context(args, api_key, log):
            seen.append(api_key)
            raise run.CertificationRefused("TEST_STOP")
        out = io.StringIO()
        env = {**self.env, "SIMMER_API_KEY": "environment-key"}
        with contextlib.redirect_stdout(out), patch("provider_certification.run._context", side_effect=context):
            run.main(["--mode", "read-only", "--out", self.out], env=env)
        self.assertEqual(seen, ["fixture-key"])
        self.assertNotIn("fixture-key", out.getvalue())

    def test_run_id_must_be_confirmed(self):
        auth = Path(self.out).parent / "auth.json"
        auth.write_text(json.dumps({
            "schema_version": "1", "run_id": "run-2099-01-01", "agent_id": "cert-agent",
            "market_id": "11111111-2222-4333-8444-555555555555", "side": "yes", "buy_amount_sim": "1",
            "max_buys": 1, "expires_at": "2099-01-01T00:00:00Z", "cases": ["SW-LIFE-01"]}))
        status, printed = self.call(["--mode", "sim-write", "--agent-id", "cert-agent", "--out", self.out,
                                     "--authorization", str(auth), "--confirm-run-id", "other-run-id"],
                                    self.env)
        self.assertEqual((status, printed["refused"]), (2, "AUTHORIZATION_RUN_ID_MISMATCH"))

if __name__ == "__main__":
    unittest.main()
