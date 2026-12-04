import unittest

from simmer_master.financial_policy import deny_path, registered_financial_names, enforce_discovery, FinancialBoundaryError
from simmer_master.wallet.import_review import classify, OPERATIONS
from simmer_master.wallet.profiles import WalletProfileError


class PR20WalletPolicy(unittest.TestCase):
    def test_operations_never_grant_execution(self):
        for op in OPERATIONS:
            for fixture in (False, True):
                for plan in (None, False, True):
                    for scope in ("account", "per_agent"):
                        self.assertFalse(classify(op, fixture=fixture, plan_evidence=plan, scope=scope).executable)
            self.assertEqual(classify(op).status, "BLOCKED_AUTHORIZATION")
            self.assertEqual(classify(op, fixture=True).status, "FIXTURE_ONLY")
        self.assertEqual(classify("deposit_activation", scope="per_agent", plan_evidence=False).status,
                         "BLOCKED_PLAN")
        self.assertEqual(classify("deposit_wrap", scope="per_agent").status, "BLOCKED_PROVIDER_CONTRACT")

    def test_only_closed_categories_are_accepted(self):
        for args in (
            {"operation": "live"}, {"operation": "link", "fixture": "true"},
            {"operation": "link", "plan_evidence": 1}, {"operation": "link", "scope": "unknown"},
        ):
            with self.assertRaises(WalletProfileError):
                classify(**args)

    def test_pr13_tool_boundary_and_provider_namespaces(self):
        names = [name for name, owner in registered_financial_names().items() if owner == "PR20"]
        self.assertEqual(len(names), 10)
        for tool in names:
            with self.assertRaises(FinancialBoundaryError):
                enforce_discovery([tool])
        for path in ("/api/sdk/wallet/link/challenge", "/api/sdk/wallet/unlink",
                     "/api/sdk/agent-wallet/update-creds",
                     "/api/user/wallet/external-upgrade-to-deposit-wallet",
                     "/api/user/wallet/wrap-on-dw/external/prepare",
                     "/api/user/wallet/wrap-on-dw/external/submit",
                     "/api/user/agent/fixture/wallet/external/dw-approvals/prepare"):
            self.assertTrue(deny_path(path))
        self.assertFalse(deny_path("/api/sdk/health"))
