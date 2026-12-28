"""Controlled local SIM accounting; never exercises provider funds or identities."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from simmer_master.agents import AgentViews
from simmer_master.provider_http import ProviderError
from simmer_master.risk.policy import ReserveBook, RiskRefusal
from simmer_master.strategy_jobs import StrategyJobs, _select_accounting_rows
from simmer_master.wallet.profiles import ManagedSIMProfile, WalletProfileError
from simmer_master.wallet.registry import ManagedWalletRegistry

A = "agent_" + "a"*32
B = "agent_" + "b"*32
C = "agent_" + "c"*32
PROFILE = ManagedSIMProfile("tenant_"+"1"*32, "ledger_"+"2"*32, frozenset({A,B}))
BODY = "d"*64


class ManagedAccounting(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.registry = ManagedWalletRegistry(self.root, PROFILE, create=True)
        self.registry.bind(A, request_ref="req_"+"1"*32)
        self.book = ReserveBook(self.root/"sim.sqlite", 1000)
        self.jobs = self.init(self.registry)
        for agent in (A, B):
            self.book.set_budget(agent, 1000)
            for strategy in ("s1", "s2"):
                self.book.set_budget(agent, 700, strategy=strategy)
        self.book.halt(False)
        self.jobs.enable_actor(A, True)

    def init(self, registry):
        return StrategyJobs(self.book, wallet_rpm=48, agent_rpm=24, strategy_rpm=12,
                            managed_registry=registry)

    def enable_b(self):
        self.registry.bind(B, request_ref="req_"+"2"*32)
        self.jobs.enable_actor(B, True)

    def schedule(self, agent, request, *, amount=125, strategy="s1", venue="sim"):
        return self.jobs.schedule(principal=agent,strategy=strategy,request=request,venue=venue,
                                  amount=amount,body_digest=BODY,epoch=1000)

    def test_unbound_agent_and_tenant_scope_denied_without_aliases(self):
        with self.assertRaises(RiskRefusal):
            self.jobs.enable_actor(B, True)
        with self.assertRaises(RiskRefusal):
            self.schedule(B, "foreign")
        with self.assertRaises(RiskRefusal):
            self.jobs.agent_report(tenant_ref="tenant_"+"9"*32, principal=A)
        with self.assertRaises(RiskRefusal):
            self.schedule(A, "real-venue", venue="live")
        with self.assertRaises(RiskRefusal):
            self.init(None)
        with self.assertRaises(RiskRefusal):
            self.init(ManagedWalletRegistry(self.root, replace(PROFILE, tenant_ref="tenant_"+"3"*32)))
        with self.assertRaises(ProviderError):
            AgentViews(self.book.path).accounting()

    def test_pro_target_roster_is_not_provider_entitlement(self):
        self.enable_b()
        self.assertEqual(len(self.registry.list_local()),2)
        self.assertEqual(PROFILE.provider_entitlement,"UNVERIFIED")
        self.assertEqual(PROFILE.offline_wallet_rpm_ceiling, 180)
        with self.assertRaises(RiskRefusal):
            StrategyJobs(self.book, wallet_rpm=181, agent_rpm=40, strategy_rpm=20, managed_registry=self.registry)
        with self.assertRaises(WalletProfileError):
            replace(PROFILE, plan_target="free")
        with self.assertRaises(RiskRefusal):
            self.init(ManagedWalletRegistry(self.root, replace(PROFILE, agents=frozenset({A,B,C}))))
        self.assertEqual(self.jobs.agent_report(tenant_ref=PROFILE.tenant_ref,principal=A)["entitlement"],
                         "UNVERIFIED")

    def test_integer_reconciliation_and_exact_per_agent_projection(self):
        self.enable_b()
        x,_ = self.schedule(A,"a",amount=127)
        y,_ = self.schedule(B,"b",amount=221)
        self.book.record(x,"ambiguous")
        self.book.record(x,"debited")
        self.assertTrue(self.jobs.record_fixture_settlement(principal=A,strategy="s1",request="a",
                            receipt_digest="e"*64,returned=143))
        cap, used, unknown, rows = self.jobs.owner_report()
        self.assertEqual((cap, used, unknown), ((1000,0), 127+221, 0))
        report = self.jobs.agent_report(tenant_ref=PROFILE.tenant_ref,principal=A)
        self.assertFalse(report["separate_wallet"])
        self.assertNotIn(B,str(report))
        self.assertNotIn("global_cap",report)
        by_name = {r["strategy_ref"]:r for r in report["scopes"]}
        self.assertEqual(by_name["s1"]["realized_pnl_cents"],143-127)
        self.assertEqual(by_name[None]["realized_pnl_cents"],143-127)
        self.assertEqual(by_name["s1"]["reserved_cents"],0)
        br=self.jobs.agent_report(tenant_ref=PROFILE.tenant_ref,principal=B)
        self.assertEqual(sum(r["reserved_cents"] for r in br["scopes"] if r["strategy_ref"]),221)
        self.assertTrue(self.jobs.reconcile_fixture(observed_cash=1000-127+143)["matched"])
        self.book.record(y,"ambiguous")
        self.assertFalse(self.jobs.reconcile_fixture(observed_cash=1000-127+143)["matched"])
        with self.assertRaises(RiskRefusal):
            self.schedule(A,"after-halt")

    def test_saved_reports_isolate_agent_totals_with_shared_strategy_names(self):
        self.enable_b()
        close_a, _ = self.schedule(A, "same-ref", amount=127)
        self.schedule(B, "same-ref", amount=221)
        self.schedule(A, "other-ref", amount=53, strategy="s2")
        open_b, _ = self.schedule(B, "other-ref", amount=89, strategy="s2")
        self.book.record(close_a, "ambiguous")
        self.book.record(close_a, "debited")
        self.assertTrue(self.jobs.record_fixture_settlement(
            principal=A, strategy="s1", request="same-ref", receipt_digest="e"*64, returned=143))
        self.book.record(open_b, "ambiguous")
        self.book.record(open_b, "debited")

        # New service objects, same private local fixture files and trusted profile.
        registry = ManagedWalletRegistry(self.root, PROFILE)
        book = ReserveBook(self.book.path, 1000)
        jobs = StrategyJobs(book, wallet_rpm=48, agent_rpm=24, strategy_rpm=12,
                            managed_registry=registry)
        for principal, expected in (
            (A, [(None, 1000, 53, 0, 16), ("s1", 700, 0, 0, 16), ("s2", 700, 53, 0, 0)]),
            (B, [(None, 1000, 221, 89, 0), ("s1", 700, 221, 0, 0), ("s2", 700, 0, 89, 0)]),
        ):
            with self.subTest(principal=principal):
                expected_scopes = [
                    dict(strategy_ref=s, budget_cents=b, reserved_cents=r,
                         open_cost_basis_cents=o, realized_pnl_cents=p)
                    for s, b, r, o, p in expected
                ]
                self.assertEqual(jobs.agent_report(tenant_ref=PROFILE.tenant_ref, principal=principal),
                                 {"provenance": "local_fixture", "entitlement": "UNVERIFIED",
                                  "separate_wallet": False, "scopes": expected_scopes})
        with self.assertRaises(RiskRefusal):
            jobs.agent_report(tenant_ref=PROFILE.tenant_ref, principal=C)
        with self.assertRaises(RiskRefusal):
            jobs.agent_report(tenant_ref="tenant_"+"9"*32, principal=A)

    def test_strategy_report_isolates_shared_names_and_omits_agent_totals(self):
        self.enable_b()
        self.schedule(A, "same-ref", amount=37)
        self.schedule(B, "same-ref", amount=79)
        unrelated, _ = self.schedule(A, "other-ref", amount=53, strategy="s2")
        self.book.record(unrelated, "ambiguous")
        self.book.record(unrelated, "debited")
        jobs = self.init(ManagedWalletRegistry(self.root, PROFILE))
        for principal, amount in ((A, 37), (B, 79)):
            with self.subTest(principal=principal):
                self.assertEqual(
                    jobs.strategy_report(tenant_ref=PROFILE.tenant_ref, principal=principal,
                                         allowed_strategies=frozenset({"s1"})),
                    {"provenance": "local_fixture", "entitlement": "UNVERIFIED",
                     "separate_wallet": False,
                     "scopes": [dict(strategy_ref="s1", budget_cents=700, reserved_cents=amount,
                                     open_cost_basis_cents=0, realized_pnl_cents=0)]},
                )
        both = jobs.strategy_report(tenant_ref=PROFILE.tenant_ref, principal=A,
                                    allowed_strategies=frozenset({"s2", "s1"}))["scopes"]
        self.assertEqual([(row["strategy_ref"], row["open_cost_basis_cents"]) for row in both],
                         [("s1", 0), ("s2", 53)])

    def test_strategy_report_membership_is_independent_of_row_order(self):
        def reversed_rows(*args, **kwargs):
            return list(reversed(_select_accounting_rows(*args, **kwargs)))

        with patch("simmer_master.strategy_jobs._select_accounting_rows", side_effect=reversed_rows):
            rows = self.jobs.strategy_report(tenant_ref=PROFILE.tenant_ref, principal=A,
                                             allowed_strategies=frozenset({"s1", "s2"}))["scopes"]
        self.assertEqual([row["strategy_ref"] for row in rows], ["s1", "s2"])

    def test_strategy_report_rejects_invalid_mixed_and_foreign_partitions(self):
        self.enable_b()
        self.book.set_budget(B, 90, strategy="private-b")
        cases = [
            (PROFILE.tenant_ref, A, None),
            (PROFILE.tenant_ref, A, {"s1"}),
            (PROFILE.tenant_ref, A, frozenset()),
            (PROFILE.tenant_ref, A, frozenset({""})),
            (PROFILE.tenant_ref, A, frozenset({"s1", 8})),
            (PROFILE.tenant_ref, A, frozenset(f"s{i}" for i in range(200))),
            (PROFILE.tenant_ref, A, frozenset({"unknown"})),
            (PROFILE.tenant_ref, A, frozenset({"s1", "private-b"})),
            (PROFILE.tenant_ref, C, frozenset({"s1"})),
            ("tenant_"+"9"*32, A, frozenset({"s1"})),
        ]
        for tenant, principal, allowed in cases:
            with self.subTest(tenant=tenant, principal=principal, allowed=allowed):
                with self.assertRaises(RiskRefusal):
                    self.jobs.strategy_report(tenant_ref=tenant, principal=principal,
                                              allowed_strategies=allowed)
        self.assertEqual(self.jobs.strategy_report(tenant_ref=PROFILE.tenant_ref, principal=B,
                            allowed_strategies=frozenset({"private-b"}))["scopes"][0]["budget_cents"], 90)

    def test_concurrent_sim_holds_never_overcommit_shared_cap(self):
        self.enable_b()
        def allocate(i):
            try:
                return self.schedule(A if i%2 else B, f"hold-{i}", amount=199,
                                     strategy="s1" if i%3 else "s2")[0]
            except RiskRefusal:
                return None
        with ThreadPoolExecutor(max_workers=8) as pool:
            refs = [r for r in pool.map(allocate,range(40)) if r is not None]
        self.assertEqual(len(refs),5)
        self.assertEqual(len(set(refs)),5)
        _, used, unknown, _ = self.init(self.registry).owner_report()
        self.assertEqual((used,unknown),(995,0))

    def test_outside_roster_or_preexisting_unscoped_history_is_not_adopted(self):
        self.book.set_budget(C,1000)
        with self.assertRaises(RiskRefusal):
            self.schedule(A,"after-contamination")
        other = ReserveBook(self.root/"old.sqlite",1000)
        old = StrategyJobs(other,wallet_rpm=48,agent_rpm=24,strategy_rpm=12)
        other.set_budget(A,1000)
        old.enable_actor(A,True)
        with self.assertRaises(RiskRefusal):
            StrategyJobs(other,wallet_rpm=48,agent_rpm=24,strategy_rpm=12,managed_registry=self.registry)
