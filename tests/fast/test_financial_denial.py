import csv
from pathlib import Path
import unittest

from simmer_master.financial_policy import (
    FinancialBoundaryError, FORBIDDEN_ENV, enforce_discovery,
    registered_financial_names, require_sim_process, review_fixture,
)
from simmer_master.policy import require_read,PolicyViolation


ROOT=Path(__file__).resolve().parents[2]


class FinancialDenialFast(unittest.TestCase):
    def test_exact_frozen_registry_and_ownership(self):
        with (ROOT/"FUTURE_CAPABILITY_ASSIGNMENTS.csv").open(newline="",encoding="utf-8") as f:
            rows=list(csv.DictReader(f))
        self.assertEqual(len({x["id"] for x in rows}),115)
        expected=registered_financial_names()
        self.assertEqual(len(expected),40)
        self.assertEqual(set(expected.values()),{f"PR{i}" for i in range(19,27)})
        for row in rows:
            self.assertEqual(expected[row["tool"]],row["pr"])
        with self.assertRaises(TypeError):
            expected["sm_wallet_link"]="PR19"

    def test_review_states_cannot_be_grants(self):
        for tool in registered_financial_names():
            for auth,plan,contract,status in (
                (False,True,True,"BLOCKED_AUTHORIZATION"),(True,False,True,"BLOCKED_PLAN"),
                (True,None,True,"BLOCKED_AUTHORIZATION"),(True,True,False,"BLOCKED_PROVIDER_CONTRACT"),
                (True,True,True,"POLICY_DENIED"),("true",True,True,"VALIDATION_ERROR"),
            ):
                r=review_fixture(tool=tool,owner_verified=auth,plan_verified=plan,contract_verified=contract)
                self.assertEqual((r.code,r.executable),(status,False))

    def test_unknown_and_reserved_not_a_grant(self):
        enforce_discovery(["sm_get_health","sm_sim_order"])
        for name in registered_financial_names():
            with self.assertRaises(FinancialBoundaryError):
                enforce_discovery(["sm_get_health",name])
        self.assertFalse(review_fixture(tool="x",owner_verified=True,plan_verified=True,
                                        contract_verified=True).executable)

    def test_env_presence_fails_without_reading_values(self):
        for name in FORBIDDEN_ENV:
            for value in ("true","0","","fixture-redacted"):
                with self.assertRaises(FinancialBoundaryError) as err:
                    require_sim_process({name:value})
                self.assertNotIn("fixture-redacted",str(err.exception))
        require_sim_process({"SIMMER_MASTER_READ_API_KEY":"fixture"})

    def test_all_financial_rest_inventory_routes_denied(self):
        with (ROOT/"FUTURE_CAPABILITY_ASSIGNMENTS.csv").open(newline="",encoding="utf-8") as f:
            rows=list(csv.DictReader(f))
        remote=0
        import re
        for row in rows:
            if row["id"].startswith("REST-"):
                verb,path=row["id"][5:].split("/",1)
                path="/"+re.sub(r"\{[^}]+\}","fixture",path)
                for method in set((verb,"GET","HEAD")):
                    with self.assertRaises(PolicyViolation):
                        require_read(method,path,{},catalog=True,portfolio=True,risk=True,events=True)
                remote+=1
        self.assertEqual(remote,16)
        self.assertFalse(require_read("GET","/api/sdk/health",{}).authenticated)
