"""An explicit closure and its payout must match exactly; nothing is inferred or counted twice."""
from dataclasses import replace
import unittest

from simmer_master.provider_http import ProviderError
from simmer_master.settlement.accounting import SettlementObservation, reconcile_settlement


class SettlementAccounting(unittest.TestCase):
    def test_settlement_win_loss_void_and_no_double_or_inferred_credit(self):
        obs=SettlementObservation("scoped","fixture-1","yes","yes","2","0","100","102","2")
        for item in (obs,replace(obs,resolved_outcome="no",balance_after="100",payout="0"),
                     replace(obs,resolved_outcome="void",void_basis="1.25",balance_after="101.25",payout="1.25")):
            self.assertRegex(reconcile_settlement(item,expected_scope="scoped",observed_receipts=set()),r"^[a-f0-9]{64}$")
        for item,seen in [(obs,{"fixture-1"}),(replace(obs,position_after="1"),set()),
                          (replace(obs,resolved_outcome="void"),set()),(replace(obs,payout="3"),set())]:
            with self.assertRaises(ProviderError):
                reconcile_settlement(item,expected_scope="scoped",observed_receipts=seen)

    def test_each_field_is_checked(self):
        obs = SettlementObservation("scoped", "fixture-1", "yes", "yes", "2", "0", "100", "102", "2")
        digest = reconcile_settlement(obs, expected_scope="scoped", observed_receipts=set())
        self.assertNotEqual(digest, reconcile_settlement(
            replace(obs, receipt="fixture-2"), expected_scope="scoped", observed_receipts={"fixture-1"}))
        for change in (dict(scope="other"), dict(void_basis="2"), dict(receipt="bad receipt"), dict(receipt=1),
                       dict(side="both"), dict(resolved_outcome="unknown"), dict(position_before="0", payout="0",
                       balance_after="100"), dict(balance_after="103"),
                       dict(payout="3", balance_after="103"), dict(payout=2), dict(payout="2e0")):
            with self.subTest(change), self.assertRaises(ProviderError) as caught:
                reconcile_settlement(replace(obs, **change), expected_scope="scoped", observed_receipts=set())
            self.assertEqual(caught.exception.code, "BLOCKED_PROVIDER_CONTRACT")
        with self.assertRaises(ProviderError):
            reconcile_settlement(vars(obs), expected_scope="scoped", observed_receipts=set())


if __name__ == "__main__":
    unittest.main()
