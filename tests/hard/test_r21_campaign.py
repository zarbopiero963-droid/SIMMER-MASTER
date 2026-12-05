"""The campaign can describe prerequisites, but cannot certify itself."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from audit.r21_campaign import HRM, R20, prepare

ROOT = Path(__file__).resolve().parents[2]


class R21CampaignTests(unittest.TestCase):
    @staticmethod
    def pinned_git(_, *args):
        if args == ("rev-parse", "HEAD"):
            return R20["development_merge"]
        if args == ("rev-parse", R20["development_merge"] + "^2"):
            return R20["commit"]
        if args[0] == "rev-parse":
            return R20["tree"]
        return ""

    def test_exact_candidate_has_24_distinct_unrun_cases_and_refuses_bad_archive(self):
        with patch("audit.r21_campaign.git", side_effect=self.pinned_git):
            report = prepare(ROOT)
            self.assertEqual(tuple(report["cases"]), HRM)
            self.assertEqual(report["authentic_pass"], 0)
            self.assertFalse(report["promotion_authorized"])
            self.assertEqual({row["status"] for row in report["cases"].values()}, {"NOT_RUN"})
            self.assertIn("same request_id", report["cases"]["HRM-05"]["additional_acceptance"])
            self.assertEqual(report["byte_verification"], {"zip":"NOT_READ", "wheel":"NOT_READ"})
            with TemporaryDirectory() as work:
                blob = Path(work) / "untrusted.zip"
                blob.write_text(json.dumps({"authentic_pass":24}))
                with self.assertRaisesRegex(ValueError, "Artifact bytes differ"):
                    prepare(ROOT, archive=blob)

    def test_candidate_with_runtime_drift_cannot_inherit_r20_evidence(self):
        def changed_git(*args):
            if args[1] == "diff":
                return "src/simmer_master/mcp/http.py"
            return self.pinned_git(*args)
        with patch("audit.r21_campaign.git", side_effect=changed_git):
            with self.assertRaisesRegex(ValueError, "runtime"):
                prepare(ROOT)
