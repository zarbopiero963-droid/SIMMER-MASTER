import dataclasses
import unittest

from simmer_master.financial_policy import deny_path, registered_financial_names, enforce_discovery, FinancialBoundaryError
from simmer_master.wallet.profiles import ManagedSIMProfile, WalletProfileError
from simmer_master.wallet.read_views import project_managed_fixture


def ref(kind, n):
    return f"{kind}_{n:032x}"


AGENT = ref("agent", 1)
PROFILE = ManagedSIMProfile(ref("tenant", 1), ref("ledger", 1), frozenset({AGENT, ref("agent", 2)}))


def snapshot():
    return dict(tenant_ref=PROFILE.tenant_ref, ledger_ref=PROFILE.ledger_ref,
                agent_ref=AGENT, venue="sim", unit="SIM_cents", realized=-123, unrealized=None,
                positions=[dict(position_ref=ref("position", 1), side="yes", microshares=1000)])


class PR22WalletViews(unittest.TestCase):
    def test_scoped_projection_preserves_null_units_and_provenance(self):
        view = project_managed_fixture(PROFILE, AGENT, snapshot())
        self.assertEqual((view.realized_pnl_cents, view.unrealized_pnl_cents), (-123, None))
        self.assertEqual((view.money_unit, view.share_unit, view.provenance, view.wallet_kind),
                         ("SIM_cents", "SIM_microshares", "local_fixture", "managed_shared_accounting"))
        self.assertEqual(view.positions, ((ref("position", 1), "yes", 1000),))
        self.assertNotIn(AGENT, repr(dataclasses.asdict(view)))

    def test_mismatch_and_numeric_errors_are_closed(self):
        s = snapshot()
        for delta in ({"agent_ref": ref("agent", 2)}, {"ledger_ref": ref("ledger", 2)},
                      {"tenant_ref": ref("tenant", 2)}, {"venue": "polymarket"},
                      {"unit": "USDC"}, {"realized": True}, {"unrealized": 1.5},
                      {"positions": s["positions"] * 2}, {"raw": "not accepted"}):
            with self.subTest(keys=delta.keys()), self.assertRaises(WalletProfileError):
                project_managed_fixture(PROFILE, AGENT, dict(s, **delta))

    def test_no_wallet_tools_or_arbitrary_wallet_route(self):
        names = [name for name, owner in registered_financial_names().items() if owner == "PR22"]
        self.assertEqual(len(names), 3)
        for tool in names:
            with self.assertRaises(FinancialBoundaryError):
                enforce_discovery([tool])
        self.assertTrue(deny_path("/api/sdk/agent-wallet/synthetic/pnl"))
        self.assertTrue(deny_path("/api/sdk/wallet/synthetic/positions"))
