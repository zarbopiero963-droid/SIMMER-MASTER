import unittest

from simmer_master.financial_policy import deny_path, deny_tool
from simmer_master.wallet.profiles import ManagedSIMProfile, WalletProfileError, documented_registration_lane


def ref(kind, n):
    return f"{kind}_{n:032x}"


class WalletProfileTest(unittest.TestCase):
    def test_default_and_target_plan(self):
        agents = frozenset(ref("agent", i) for i in range(10))
        profile = ManagedSIMProfile(ref("tenant", 1), ref("ledger", 1), agents)
        self.assertEqual((profile.plan_target, profile.mode, profile.wallet_type,
                          profile.provider_entitlement), ("pro", "sim", "managed", "UNVERIFIED"))
        for index in range(10):
            profile.require_agent(ref("agent", index))
        for roster, plan in ((agents, "free"), (agents | {ref("agent", 10)}, "pro"),
                             (set(agents), "pro"), (frozenset({"untrusted"}), "elite")):
            with self.assertRaises(WalletProfileError):
                ManagedSIMProfile(ref("tenant", 1), ref("ledger", 1), roster, plan)
        with self.assertRaises(WalletProfileError):
            profile.require_agent(ref("agent", 11))

    def test_legacy_and_reserved_routes(self):
        for entitlement in (None, False, True):
            self.assertEqual(documented_registration_lane(wallet_source="ows", entitlement=entitlement),
                             "NOT_SUPPORTED")
        self.assertEqual(documented_registration_lane(wallet_source="external", entitlement=False),
                         "BLOCKED_PLAN")
        self.assertEqual(documented_registration_lane(wallet_source="external", entitlement=True),
                         "BLOCKED_AUTHORIZATION")
        with self.assertRaises(WalletProfileError):
            documented_registration_lane(wallet_source="external", entitlement=1)
        for route in ("/api/sdk/agent-wallet/register", "/api/sdk/agent-wallets"):
            self.assertTrue(deny_path(route))
        for tool in ("sm_agent_wallet_list", "sm_agent_wallet_register"):
            self.assertTrue(deny_tool(tool))
