import copy
import unittest

from simmer_master.financial_policy import deny_path, registered_financial_names, enforce_discovery, FinancialBoundaryError
from simmer_master.settlement.receipts import classify_receipt
from simmer_master.wallet.profiles import ManagedSIMProfile, WalletProfileError


def ref(kind, n):
    return f"{kind}_{n:032x}"


AGENT = ref("agent", 1)
PROFILE = ManagedSIMProfile(ref("tenant", 1), ref("ledger", 1), frozenset({AGENT, ref("agent", 2)}))


def envelope(outcome=None, *, pos=1, receipt=1):
    status = None
    if outcome is not None:
        payout = {"yes": "2.12345678", "no": "0", "void": "1.25"}[outcome]
        status = dict(side="yes", resolved_outcome=outcome, position_before="2.12345678",
                      position_after="0", balance_before="0", balance_after=payout, payout=payout,
                      void_basis="1.25" if outcome == "void" else None)
    return dict(tenant_ref=PROFILE.tenant_ref, ledger_ref=PROFILE.ledger_ref,
                agent_ref=AGENT, position_ref=ref("position", pos), receipt_ref=ref("receipt", receipt),
                venue="sim", provenance="local_fixture", observation=status)


class PR23ReceiptPolicy(unittest.TestCase):
    def test_explicit_resolved_void_and_ambiguous(self):
        for case, state in ((None, "AMBIGUOUS"), ("yes", "RESOLVED"), ("no", "RESOLVED"), ("void", "VOID")):
            with self.subTest(case=case):
                e = envelope(case)
                result = classify_receipt(PROFILE, AGENT, e)
                self.assertEqual(result.state, state)
                self.assertEqual(result, classify_receipt(PROFILE, AGENT, copy.deepcopy(e)))
                self.assertFalse(result.executable)

    def test_withheld_on_scope_forged_evidence_and_unbalanced_amounts(self):
        for patch in (dict(venue="polymarket"), dict(agent_ref=ref("agent", 2)),
                      dict(tenant_ref=ref("tenant", 2)), dict(provenance="provider"),
                      dict(ledger_ref=ref("ledger", 2)), dict(receipt_ref="not-local")):
            with self.assertRaises(WalletProfileError):
                classify_receipt(PROFILE, AGENT, dict(envelope("yes"), **patch))
        for delta in (dict(void_basis=None), dict(balance_after="0"), dict(position_after="1"),
                      dict(payout=True), dict(resolved_outcome="unknown"), dict(payout="1.250000001")):
            e = envelope("void")
            e["observation"].update(delta)
            with self.assertRaises(WalletProfileError):
                classify_receipt(PROFILE, AGENT, e)

    def test_redemption_surfaces_stay_inert(self):
        names = [name for name, owner in registered_financial_names().items() if owner == "PR23"]
        self.assertEqual(len(names), 5)
        for tool in names:
            with self.assertRaises(FinancialBoundaryError):
                enforce_discovery([tool])
        for route in ("/api/sdk/redeem", "/api/sdk/redeem/report", "/api/sdk/dw-redeem/prepare",
                      "/api/sdk/dw-redeem/submit", "/api/user/wallet/external/dw-redeem/submit"):
            self.assertTrue(deny_path(route))
