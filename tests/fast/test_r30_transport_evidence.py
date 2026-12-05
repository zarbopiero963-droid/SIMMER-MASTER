"""Reconciliation does not promote evidence across transports or certify samples."""
import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from audit import r30_transport_evidence as r30


class R30TransportEvidence(unittest.TestCase):
    def test_artifacts_match_exact_source_and_baseline_counts(self):
        for name,value in r30.outputs().items():
            self.assertEqual(value.encode(),(ROOT/r30.OUT/name).read_bytes())
        rest,mcp,summary = r30.make()
        self.assertEqual((len(rest),len(mcp)),(88,138))
        self.assertEqual(summary["rest"]["observed_owner_distinct"],14)
        self.assertEqual(summary["rest"]["owner_schema_sample_pass"],1)
        self.assertEqual(summary["mcp"]["owner_direct_observed_tools"],2)
        self.assertEqual(summary["mcp"]["explicit_archive_links"],88)
        self.assertEqual(sum(summary["rest"]["historical_block_reasons"].values()),60)
        self.assertEqual(summary["hrm"],{"pass":0,"not_run":24})
        self.assertFalse(summary["live_enabled"] or summary["sim_mutations_enabled"])

    def test_linked_http_success_does_not_promote_mcp_or_sdk(self):
        _,mcp,_ = r30.make()
        board = next(x for x in mcp if "GET /api/leaderboard/{venue}" in x["rest_links"].split("; "))
        self.assertIn("OWNER_SCHEMA_SAMPLE_PASS",board["linked_rest_observations"].split("; "))
        self.assertEqual(board["direct_mcp"],"NOT_OBSERVED")
        self.assertEqual(board["sdk_parity"],"NOT_PROVEN")
        self.assertEqual(board["hrm"],"NOT_PROMOTED")

    def changed(self,path,mutation):
        original=r30.read
        def read(root,p):
            d = original(root,p)
            if str(p)==path:
                d=copy.deepcopy(d)
                mutation(d)
            return d
        return patch.object(r30,"read",side_effect=read)

    def test_mismatch_and_unreviewed_mcp_claim_fail_closed(self):
        with self.changed(r30.FIRST,lambda d:d.update(inventory_sha256="a"*64)):
            with self.assertRaisesRegex(ValueError,"inventory/runner mismatch"):
                r30.make()
        with self.changed(r30.MCP,lambda d:d["observed_tools"].append("sm_sim_order")):
            with self.assertRaisesRegex(ValueError,"Unexpected MCP scope"):
                r30.make()

    def test_absence_or_untype_cannot_be_promoted_on_input(self):
        def fake(d):
            row=next(x for x in d["operations"] if x["path_template"]=="/api/sdk/markets/importable")
            row.update(prior_status="PASS",prior_reason="OFFICIAL_RESPONSE_SCHEMA_VALIDATED")
            row["samples"][0].update(status="PASS",reason="OFFICIAL_RESPONSE_SCHEMA_VALIDATED",http_status=200)
        with self.changed(r30.SECOND,fake):
            with self.assertRaisesRegex(ValueError,"empty official schema"):
                r30.make()

    def test_orphan_route_edge_fails_closed(self):
        def fake(d):
            x=next(x for x in d if x["upstream_contract"])
            x["upstream_contract"][0]["path"]="/unchecked"
        with self.changed("contracts/mcp/tools-01.json",fake):
            with self.assertRaisesRegex(ValueError,"linkage differs"):
                r30.make()
