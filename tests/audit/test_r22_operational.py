"""Checks on the offline overlay produced in the R22 workflow."""
import csv
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from audit.r22_operational import COLS, build, route_observation


class OperationalMatrixTests(unittest.TestCase):
    def test_denials_are_not_readiness(self):
        for route in ("/api/sdk/briefing","/api/sdk/context"):
            self.assertEqual(route_observation("GET",route,"SCOPED_CLI_PROVIDER_READ"),"EFFECTFUL_GET_DENIED")
        self.assertEqual(route_observation("POST","/api/sdk/trade","PRESENT"),"MOCK_TRANSPORT_ONLY_R07")
        self.assertEqual(route_observation("GET","/api/sdk/health","NO_REVIEWED_EXACT_HANDLER"),
                         "POLICY_MATCH_IS_NOT_DISPATCH")

    def test_sdk_pin_is_required(self):
        with tempfile.TemporaryDirectory() as work:
            sdk = Path(work)/"fake.tar.gz"
            sdk.write_bytes(b"not provider software")
            # R22 is immutable historical evidence; its original SDK pin is
            # still mandatory. Test both independent refusals.
            with patch("audit.r22_operational.version", return_value="2.4.0"):
                with self.assertRaisesRegex(ValueError,"pinned MCP client"):
                    build(sdk,{})
            with patch("audit.r22_operational.version", return_value="1.29.0"):
                with self.assertRaisesRegex(ValueError,"SHA-256"):
                    build(sdk,{})

    @unittest.skipUnless(os.environ.get("SIMMER_R22_OUTPUT"),"requires the dedicated offline R22 campaign")
    def test_exact_key_overlay_never_promotes_local_evidence(self):
        out = Path(os.environ["SIMMER_R22_OUTPUT"])
        summary = json.loads((out/"summary.json").read_bytes())
        with (out/"MASTER_OPERATIONAL_R22.csv").open(newline="",encoding="utf-8") as file:
            csv_rows = csv.DictReader(file)
            self.assertEqual(csv_rows.fieldnames,["audited_sha",*COLS])
            rows = list(csv_rows)
        index = {(r["kind"],r["id"]):r for r in rows}
        self.assertEqual((len(rows),len(index)),(505,505))
        self.assertEqual(summary["keys"],{"INVENTORY":367,"CANONICAL_MCP":137,"OPERATIONAL_SUPPLEMENT":1})
        self.assertEqual(summary["sdk_optional_exact_query_shapes"],9)
        self.assertEqual(summary["announced_canonical"]+summary["not_announced"],137)
        self.assertEqual(summary["profiles"]["http_private_health_fixture"],1)
        self.assertEqual(summary["hrm05"],"OPEN_NOT_RUN")
        self.assertEqual({r["authentic_evidence"] for r in rows},{"NOT_RUN"})
        self.assertEqual({r["audited_sha"] for r in rows},{summary["audited_sha"]})
        self.assertEqual(index["INVENTORY","WS-PROVIDER"]["implementation"],"BLOCKED_PROVIDER_CONTRACT")
        self.assertEqual(index["INVENTORY","REST-POST/api/sdk/trade"]["integration"],"MOCK_TRANSPORT_ONLY_R07")
        self.assertEqual(index["CANONICAL_MCP","sm_get_health"]["software_evidence"],"LOCAL_DISCOVERY_ONLY")
        self.assertIn("http_private_health_fixture",index["CANONICAL_MCP","sm_get_health"]["integration"])
        self.assertNotIn("http_private_health_fixture",index["CANONICAL_MCP","sm_briefing"]["integration"])
