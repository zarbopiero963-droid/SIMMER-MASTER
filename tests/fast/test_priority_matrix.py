import copy
import csv
import io
import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"audit"))
from operational_matrix import build


class PriorityMatrixTest(unittest.TestCase):
    def records(self):
        return json.loads((ROOT/"audit/parity/priority-01.json").read_text())

    def test_explicit_census_static_review_preserves_two_denominators(self):
        result=io.StringIO()
        stats=build(ROOT,result)
        self.assertEqual(stats["counts"],{"INVENTORY":{"reviewed_static":21,"total":367},
                                         "CONTRACT":{"reviewed_static":21,"total":137}})
        self.assertEqual(stats["authentic_verified"],0)
        rows=list(csv.DictReader(io.StringIO(result.getvalue())))
        waiting=[r for r in rows if r["review_status"]=="TO_REVIEW"]
        self.assertEqual(len(waiting),462)
        self.assertTrue(all(not r["implementation_status"] and not r["source_file"]
                            and r["authentic_test"]=="NOT_RUN" for r in waiting))
        batch=next(r for r in rows if r["id"]=="sm_sim_batch")
        self.assertEqual(batch["implementation_status"],"FIXTURE_ONLY")
        self.assertIn("atomic documented, not certified",batch["elite"])

    def test_duplicate_cross_tool_and_fabricated_source_fail(self):
        for kind in ("duplicate","cross_tool","false_authentic","source_hash","unknown_symbol","production"):
            records=copy.deepcopy(self.records())
            if kind=="duplicate":
                records.append(records[0])
            elif kind=="cross_tool":
                records[0]["keys"][-1]=records[1]["keys"].pop()
            elif kind=="false_authentic":
                records[0]["authentic_test"]="VERIFIED_AUTHENTIC"
            elif kind=="source_hash":
                records[0]["official_sha256"]="0"*64
            elif kind=="unknown_symbol":
                records[0]["symbol"]="SimmerRestReads.no_such_method"
            else:
                records[0]["live"]="ON"
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                build(ROOT,io.StringIO(),records=records)
