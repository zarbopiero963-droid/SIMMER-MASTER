import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

from qa.pr07_fixture.reconcile import InvalidFixture, parse, reconcile

ROOT=Path(__file__).resolve().parents[1]
FIXTURE=(ROOT/"qa/pr07_fixture/portfolio.v1.json").read_bytes()


class ReconcileFixture(unittest.TestCase):
    def setUp(self):
        self.data=json.loads(FIXTURE)

    def test_partial_full_and_settlement_fixture(self):
        out=reconcile(self.data)
        self.assertEqual((out["receipt_count"],out["open_before"],out["open_after"]),(3,3,1))
        self.assertEqual(out["status"],"PASS_FIXTURE")
        self.assertEqual(out["provider_status"],"NOT_RUN")
        self.assertEqual(out["execution"],"NOT_AVAILABLE")
        self.assertNotIn("fixture-account",json.dumps(out))
        self.assertEqual(out,reconcile(copy.deepcopy(self.data)))

    def test_one_quantum_of_balance_or_quantity_is_not_rounded_away(self):
        for key,val in (("balance","13.85000002"),("positions",[{"position_ref":"fixture-a","quantity":"2.87500000"}])):
            case=copy.deepcopy(self.data)
            case["after"][key]=val
            with self.subTest(key=key),self.assertRaises(InvalidFixture):
                reconcile(case)

    def test_duplicate_and_overfill_fail_closed(self):
        for mutate in (lambda d:d["evidence"].append(copy.deepcopy(d["evidence"][0])),
                       lambda d:d["evidence"][0].update(quantity="4.00000001"),
                       lambda d:d["evidence"][1].update(gross_sim="2.74999999"),
                       lambda d:d["evidence"][1].update(outcome="void")):
            case=copy.deepcopy(self.data);mutate(case)
            with self.assertRaises(InvalidFixture):reconcile(case)

    def test_forbidden_source_scope_precision_and_extra_fields(self):
        for mutate in (lambda d:d.update(source="simmer_rest"),
                       lambda d:d.update(currency="USD"),
                       lambda d:d["after"].update(account_ref="fixture-other"),
                       lambda d:d["before"].update(balance=10),
                       lambda d:d["before"].update(balance="10.000000001"),
                       lambda d:d.update(auth_token="do-not-render")):
            case=copy.deepcopy(self.data);mutate(case)
            with self.assertRaises(InvalidFixture):reconcile(case)

    def test_absent_evidence_and_duplicate_json_keys(self):
        self.data["after"]=copy.deepcopy(self.data["before"])
        self.data["evidence"]=[]
        with self.assertRaises(InvalidFixture):reconcile(self.data)
        with self.assertRaises(InvalidFixture):parse(b'{"source":"fixture","source":"provider"}')

    def test_cli_executes_local_verifier_only(self):
        cmd=[sys.executable,"-m","qa.pr07_fixture.reconcile"]
        passed=subprocess.run(cmd,input=FIXTURE,capture_output=True,cwd=ROOT)
        self.assertEqual(passed.returncode,0,passed.stderr)
        self.assertEqual(json.loads(passed.stdout)["status"],"PASS_FIXTURE")
        failed=subprocess.run(cmd,input=b'{"account":"do-not-render"}',capture_output=True,cwd=ROOT)
        self.assertEqual(failed.returncode,2)
        self.assertNotIn(b"do-not-render",failed.stdout)


if __name__=="__main__":
    unittest.main()
