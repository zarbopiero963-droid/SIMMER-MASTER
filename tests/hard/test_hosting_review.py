import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest

PATH = Path(__file__).resolve().parents[2] / "ops/hosting/review_plan.py"
SPEC = importlib.util.spec_from_file_location("hosting_review", PATH)
plan = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plan)
COMMIT = "a" * 40
WHEELHOUSE = "b" * 64


class HostingReview(unittest.TestCase):
    def test_plans_never_become_deployments(self):
        for profile in plan.PROFILES:
            with self.subTest(profile=profile):
                row = plan.review(profile, COMMIT, WHEELHOUSE)
                for key in ("deployable", "public_ingress", "live_enabled", "cost_approved",
                            "provider_credentials", "operational_state_transfer"):
                    self.assertIs(row[key], False)
                for key in ("provider_calls", "running_services", "replicas_requested"):
                    self.assertEqual(row[key], 0)
                self.assertEqual(row["writers_max_in_future_qualification"], 1)

    def test_cloud_cannot_drop_billing_or_claim_a_pass(self):
        doc = json.loads(plan.PROFILE_FILE.read_bytes())
        doc["profiles"]["render"]["needs"].remove("residual_billing_check")
        with self.assertRaisesRegex(ValueError, "approval"):
            plan.load(json.dumps(doc).encode())
        doc = json.loads(plan.PROFILE_FILE.read_bytes())
        doc["profiles"]["render"]["qualification"] = "R26_LOCAL_ONLY"
        with self.assertRaisesRegex(ValueError, "no qualifying"):
            plan.load(json.dumps(doc).encode())

    def test_rejects_untrusted_reference_extra_fields_and_unknown_sha(self):
        doc = json.loads(plan.PROFILE_FILE.read_bytes())
        doc["profiles"]["fly"]["reference"] = "https://fly.io.evil.example/docs"
        with self.assertRaisesRegex(ValueError, "official"):
            plan.load(json.dumps(doc).encode())
        doc = json.loads(plan.PROFILE_FILE.read_bytes())
        doc["profiles"]["fly"]["public_ingress"] = True
        with self.assertRaisesRegex(ValueError, "Unsupported profile"):
            plan.load(json.dumps(doc).encode())
        with self.assertRaisesRegex(ValueError, "exact"):
            plan.review("fly", "branch", WHEELHOUSE)

    def test_command_is_local_and_names_unmet_prerequisites(self):
        stdout = subprocess.check_output([sys.executable, "-I", str(PATH), "--profile", "railway",
                                         "--candidate-sha", COMMIT, "--wheelhouse-sha256", WHEELHOUSE])
        row = json.loads(stdout)
        self.assertIn("no_public_route", row["unmet_prerequisites"])
        self.assertIn("residual_billing_check", row["unmet_prerequisites"])
        self.assertEqual(row["qualification"], "DOCUMENTED_NOT_DEPLOYED")
