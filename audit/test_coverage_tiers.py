import unittest
from coverage_tiers import classify, D, P, U

class PlanTests(unittest.TestCase):
    def row(self,name,integration=""):
        return dict(id=name,integration=integration)

    def test_exact_key_only(self):
        row=self.row("REST-GET/api/sdk/markets/unknown")
        self.assertEqual(classify(row)[:4],[U,U,U,""])

    def test_no_entitlement_from_local_tools_list(self):
        row=self.row("sm_unknown","TOOLS_LIST:fixture")
        self.assertEqual(classify(row)[:3],[U]*3)
        self.assertEqual(classify(row)[-2],"LOCAL_DISCOVERY_NO_FUNDS_ONLY")

    def test_documented_tier_does_not_certify(self):
        values=classify(self.row("MCP-backtest_experiment"))
        self.assertEqual(values[:3],[P,D,D])
        self.assertEqual(values[-4:-2],["OFF","NOT_RUN_FOR_THIS_PLAN_AUDIT"])

if __name__=="__main__":
    unittest.main()
