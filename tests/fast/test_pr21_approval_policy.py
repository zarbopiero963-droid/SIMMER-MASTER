import unittest

from simmer_master.financial_policy import deny_path, registered_financial_names, enforce_discovery, FinancialBoundaryError
from simmer_master.wallet.approval_policy import review_calls
from simmer_master.wallet.profiles import WalletProfileError


class PR21ApprovalPolicy(unittest.TestCase):
    def setUp(self):
        self.allowance = dict(kind="allowance", asset="fictional-collateral",
                              delegate="fictional-exchange", units=100, native_value=0)
        self.operator = dict(kind="operator", asset="fictional-positions",
                             delegate="fictional-exchange", units=1, native_value=0)

    def test_batch_is_canonical_and_complete(self):
        self.assertEqual(review_calls([self.allowance, self.operator]),
                         review_calls([self.operator, self.allowance]))
        self.assertEqual(len(review_calls([self.allowance, self.operator])), 2)

    def test_strict_targets_amounts_and_no_raw_transactions(self):
        for batch in ([], [self.operator, self.operator],
                      [dict(self.allowance, units=2**256-1)], [dict(self.allowance, units=True)],
                      [dict(self.allowance, native_value=1)], [dict(self.operator, units=2)],
                      [dict(self.allowance, signature="fixture")],
                      [dict(self.allowance, delegate="unknown")]):
            with self.subTest(n=len(batch)), self.assertRaises(WalletProfileError):
                review_calls(batch)

    def test_pr13_discovery_and_rpc_boundary(self):
        names = [name for name, owner in registered_financial_names().items() if owner == "PR21"]
        self.assertEqual(len(names), 4)
        for name in names:
            with self.assertRaises(FinancialBoundaryError):
                enforce_discovery([name])
        self.assertTrue(deny_path("/api/rpc/polygon"))
        self.assertTrue(deny_path("/api/sdk/wallet/broadcast-tx"))
        self.assertFalse(deny_path("/api/sdk/health"))
