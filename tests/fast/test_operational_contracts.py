import csv
import io
import json
from pathlib import Path
import sys
import unittest

from jsonschema import Draft202012Validator

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"audit"))
from operational_matrix_seed import write
from verify_operational_contracts import verify


class OperationalConsolidation(unittest.TestCase):
    def test_exact_frozen_review_queue_not_claimed_complete(self):
        target=io.StringIO()
        write(ROOT,target)
        rows=list(csv.DictReader(io.StringIO(target.getvalue())))
        keys={(r["kind"],r["id"]) for r in rows}
        self.assertEqual(len(keys),len(rows))
        self.assertEqual(sum(r["kind"]=="INVENTORY" for r in rows),367)
        self.assertEqual(sum(r["kind"]=="CONTRACT" for r in rows),137)
        self.assertTrue(all(r["review_status"]=="TO_REVIEW" and r["authentic_test"]=="NOT_RUN" for r in rows))

    def test_overlay_tracks_effective_schemas_and_has_no_unmapped_name(self):
        result=verify(ROOT)
        self.assertEqual(result["unmapped_packaged"],0)
        self.assertEqual(result["reviewed_local_supplements"],1)
        self.assertEqual(result["authentic_certification"],"NOT_RUN")
        overlay=json.loads((ROOT/"contracts/mcp/operational/atlas-v32.json").read_text())
        st=Draft202012Validator(overlay["sm_operation_status"]["canonical_input"])
        self.assertTrue(st.is_valid({"operation_id":"op_"+"1"*32}))
        for invalid in ("x","op_"+"1"*31,"op_"+"1"*33,"op_"+"A"*32):
            with self.subTest(id=invalid):
                self.assertFalse(st.is_valid({"operation_id":invalid}))
        self.assertEqual(overlay["sm_sim_fleet_accounting"]["provenance"],"local_fixture")
