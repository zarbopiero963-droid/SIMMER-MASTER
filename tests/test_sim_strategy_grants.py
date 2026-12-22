"""Offline qualification of the private, durable strategy order grant."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from time import time
import unittest
from unittest.mock import patch

import httpx

from simmer_master.execution.sim_order import AmbiguousOrder, Order, SimOrders, SimPost
from simmer_master.rest_reads import ProviderError
from simmer_master.storage.journal import Journal, JournalDenied
from simmer_master.storage.portable_journal import capture_sqlite, restore_sqlite_inspection


AGENT = "fixture-agent"
STRATEGY = "fixture-strategy"
MARKET = "fixture-market"
BASE = dict(market_id=MARKET, side="yes", action="buy", amount="2.1250001",
            venue="sim", dry_run=False, idempotency_key="fixture-strategy-order-01")


def confirm_displayed(store, owner, proposal):
    preview = store.confirmation_preview(owner, proposal)
    return store.confirm(owner, proposal,
                         displayed_peers=tuple(x["grant_id"] for x in preview.get("affected_grants", [])))


class StrategyAuthorizationTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.journal = Journal(self.root, AGENT, create=True)
        self.calls = []
        self.now = int(time())

    def issue(self, **overrides):
        policy = dict(agent=AGENT, strategy=STRATEGY, market=MARKET, side="yes", max_buy_sim="2.1250001",
                      max_sell_shares="3", starts_at=self.now - 10, expires_at=self.now + 300)
        return self.journal.issue_sim_strategy_grant(**(policy | overrides))

    def orders(self, grant, *, journal=None, agent=AGENT, strategy=STRATEGY, timeout=False):
        def submit(request):
            order = json.loads(request.content)
            self.calls.append(order)
            if timeout:
                raise httpx.ReadTimeout("fixture")
            response = {field: order[field] for field in ("market_id", "side", "action", "venue", "dry_run")}
            response.update(success=True, trade_id=f"trade-{len(self.calls)}", new_price=0.5,
                            fill_status="filled")
            if order["action"] == "buy":
                response.update(shares_bought=4, cost=order["amount"])
            else:
                response.update(shares_sold=order["shares"])
            return httpx.Response(200, json=response)

        return SimOrders.for_strategy(
            journal=journal or self.journal, pin=agent, api_key="fixture-auth",
            identity=lambda: dict(agent_id=agent, real_trading_enabled=False),
            post=SimPost(transport=httpx.MockTransport(submit)), strategy=strategy, grant_id=grant,
        )

    def assert_denied(self, orders, **request):
        with self.assertRaises(ProviderError) as error:
            orders.call(**request)
        self.assertIn(error.exception.code, ("BLOCKED_AUTHORIZATION", "POLICY_DENIED"))

    def test_exact_buy_and_sell_survive_reopen_and_are_auditable(self):
        grant = self.issue()
        reopened = Journal(self.root, AGENT)
        orders = self.orders(grant, journal=reopened)
        buy = orders.call(**BASE)
        sell_args = {key: value for key, value in BASE.items() if key != "amount"}
        sell_args.update(action="sell", shares="3", idempotency_key="fixture-strategy-order-02")
        sell = orders.call(**sell_args)
        for result, action, quantity in ((buy, "buy", "2.1250001"), (sell, "sell", "3")):
            operation = result["legs"][0]["leg_ref"]
            audit = reopened.sim_strategy_claim(operation)
            self.assertEqual((audit["grant_id"], audit["action"], audit["quantity"]), (grant, action, quantity))
            self.assertEqual(reopened.operation_status(operation)["status"], "AMBIGUOUS")
        self.assertEqual([call["venue"] for call in self.calls], ["sim", "sim"])
        self.assertEqual(reopened.sim_strategy_grant_status(grant)["max_buy_sim"], "2.1250001")

    def test_strategy_scope_time_units_and_live_fail_closed(self):
        grant = self.issue(max_sell_shares=None)
        orders = self.orders(grant)
        for fields in ({"market_id": "wrong"}, {"side": "no"}, {"amount": "2.1250002"},
                       {"dry_run": True}, {"venue": "live"}):
            with self.subTest(fields=fields):
                self.assert_denied(orders, **(BASE | fields))
        sell = {key: value for key, value in BASE.items() if key != "amount"}
        self.assert_denied(orders, **(sell | dict(action="sell", shares="0.1")))
        self.assert_denied(self.orders(grant, strategy="other-strategy"), **BASE)
        self.assert_denied(self.orders(self.issue(starts_at=self.now + 60)), **BASE)
        self.assert_denied(self.orders(self.issue(expires_at=self.now - 1)), **BASE)
        with self.assertRaises(JournalDenied):
            self.orders(grant, agent="other-agent")
        with self.assertRaises(JournalDenied):
            self.issue(agent="other-agent")
        self.assertFalse(self.calls)

    def test_revocation_between_prepare_and_claim_survives_restart(self):
        grant = self.issue()
        reopened = Journal(self.root, AGENT)
        reported = []

        def revoke(operation, _request):
            self.assertTrue(reopened.revoke_sim_strategy_grant(grant))
            self.assertFalse(reopened.revoke_sim_strategy_grant(grant))
            reported.append(operation)

        with self.assertRaises(ProviderError) as error:
            self.orders(grant)._call(BASE, before_claim=revoke)
        self.assertEqual(error.exception.code, "BLOCKED_AUTHORIZATION")
        operation, = reported
        digest = sha256(Order.parse(BASE).wire()).hexdigest()
        self.assertIsNone(reopened.sim_strategy_claim(operation))
        self.assertEqual(reopened.operation_status(operation)["status"], "PREPARED")
        self.assertIsNotNone(reopened.sim_strategy_grant_status(grant)["revoked_at"])
        with self.assertRaises(JournalDenied):
            reopened.claim_sim_attempt(operation, digest)
        with self.assertRaises(JournalDenied):
            reopened.prepare(BASE["idempotency_key"], digest, venue="sim")
        self.assert_denied(self.orders(grant, journal=reopened), **BASE)
        self.assertFalse(self.calls)

    def test_admin_revocation_during_async_entry_preserves_prepared_intent(self):
        from simmer_master.mcp.admin import AdminDenied, AdminStore, OperationalGate, Principal
        store = AdminStore(self.root / "admin.sqlite")
        owner, client = Principal("owner", "owner"), Principal("client", "operator")
        gate = OperationalGate(store, client, account=AGENT, agent=AGENT, strategy=STRATEGY)
        scope = dict(gate.scope, tool="sm_sim_order")
        grant = confirm_displayed(store, owner, store.propose(owner, "issue", scope=scope, expires=self.now + 90))
        pinned = gate.pin("sm_sim_order")
        strategy = self.issue()
        prepared = []
        original_enter = httpx.AsyncClient.__aenter__

        async def revoke_inside_enter(instance):
            result = await original_enter(instance)
            restarted = AdminStore(self.root / "admin.sqlite")
            confirm_displayed(restarted, owner, restarted.propose(owner, "revoke", grant_id=grant))
            confirm_displayed(restarted, owner, restarted.propose(owner, "issue", scope=scope, expires=self.now + 90))
            return result

        with patch.object(httpx.AsyncClient, "__aenter__", revoke_inside_enter):
            with self.assertRaises(AdminDenied):
                self.orders(strategy)._call(BASE, admit=pinned,
                    before_claim=lambda op, _: prepared.append(op))
        self.assertEqual(self.journal.operation_status(prepared[0])["status"], "PREPARED")
        self.assertFalse(self.calls)
        self.assertIn("revoke", [x["action"] for x in store.audit(owner)])
        self.assertTrue(gate.allows("sm_sim_order"))
        self.assertFalse(gate.allows("sm_sim_close_position"))

    def test_admin_expiry_is_checked_after_async_preparation(self):
        from simmer_master.mcp.admin import AdminDenied, AdminStore, OperationalGate, Principal
        now = [self.now]
        store = AdminStore(self.root / "expiry.sqlite", clock=lambda: now[0])
        owner, client = Principal("owner", "owner"), Principal("client", "operator")
        gate = OperationalGate(store, client, account=AGENT, agent=AGENT, strategy=STRATEGY)
        confirm_displayed(store, owner, store.propose(owner, "issue", scope=dict(gate.scope, tool="sm_sim_order"),
                                         expires=now[0] + 1))
        pinned = gate.pin("sm_sim_order")
        original_enter = httpx.AsyncClient.__aenter__
        async def expire_inside_enter(instance):
            result = await original_enter(instance)
            now[0] += 1
            return result
        with patch.object(httpx.AsyncClient, "__aenter__", expire_inside_enter):
            with self.assertRaises(AdminDenied):
                self.orders(self.issue())._call(BASE, admit=pinned)
        self.assertFalse(self.calls)
        self.assertNotIn("admit", [x["action"] for x in store.audit(owner)])

    def test_revocation_is_pending_until_transport_exits(self):
        from contextlib import asynccontextmanager
        from simmer_master.mcp.admin import AdminStore, OperationalGate, Principal
        store = AdminStore(self.root / "drain.sqlite")
        owner, client = Principal("owner", "owner"), Principal("client", "operator")
        gate = OperationalGate(store, client, account=AGENT, agent=AGENT, strategy=STRATEGY)
        grant = confirm_displayed(store, owner, store.propose(owner, "issue",
            scope=dict(gate.scope, tool="sm_sim_order"), expires=self.now + 90))
        proposal = store.propose(owner, "revoke", grant_id=grant)
        pinned = gate.pin("sm_sim_order")
        stream = httpx.AsyncClient.stream
        @asynccontextmanager
        async def revoke_between_admission_and_stream(instance, *args, **kwargs):
            self.assertFalse(self.calls)
            self.assertEqual(confirm_displayed(store, owner, proposal)["state"], "PENDING")
            self.assertFalse(gate.allows("sm_sim_order"))
            async with stream(instance, *args, **kwargs) as result:
                yield result
        with patch.object(httpx.AsyncClient, "stream", revoke_between_admission_and_stream):
            self.orders(self.issue())._call(BASE, admit=pinned)
        self.assertEqual(confirm_displayed(store, owner, proposal), grant)
        self.assertEqual(len(self.calls), 1)
        self.assertFalse(gate.allows("sm_sim_order"))

    def test_operational_mcp_denies_after_revocation_on_open_clients(self):
        import json
        import anyio
        from mcp_wire_clients import create_connected_server_and_client_session
        from simmer_master.mcp.admin import AdminStore, OperationalGate, Principal
        from simmer_master.mcp_stdio import build_server, EvidenceStore
        from simmer_master.rest_reads import SimmerRestReads

        store = AdminStore(self.root / "admin.sqlite")
        owner = Principal("owner", "owner")
        client_a, client_b = Principal("client-a", "operator"), Principal("client-b", "operator")
        executor = self.orders(self.issue())

        def server(client):
            gate = OperationalGate(store, client, account=AGENT, agent=AGENT, strategy=STRATEGY)
            evidence = EvidenceStore(self.root / "evidence", "a" * 40)
            return gate, build_server(
                SimmerRestReads(transport=lambda *_: self.fail("unexpected read")),
                evidence=evidence, journal=self.journal, sim_orders=executor, local_admin_gate=gate)

        async def run():
            gate_a, server_a = server(client_a)
            gate_b, server_b = server(client_b)
            name = "sm_sim_order"
            scope = dict(gate_a.scope, tool=name)
            grant = confirm_displayed(store, owner, store.propose(owner, "issue", scope=scope, expires=self.now + 90))
            async with create_connected_server_and_client_session(server_a) as a:
                async with create_connected_server_and_client_session(server_b) as b:
                    self.assertEqual([x.name for x in (await a.list_tools()).tools], [name])
                    self.assertEqual((await b.list_tools()).tools, [])
                    self.assertTrue((await b.call_tool(name, BASE)).is_error)
                    self.assertFalse((await a.call_tool(name, BASE)).is_error)
                    store.confirm(owner, store.propose(owner, "issue", expires=self.now + 90,
                                                     scope=dict(gate_b.scope, tool=name)))
                    confirm_displayed(store, owner, store.propose(owner, "revoke", grant_id=grant))
                    self.assertEqual((await a.list_tools()).tools, [])
                    self.assertTrue((await a.call_tool(name, BASE)).is_error)
                    fresh_intent = BASE | {"idempotency_key": "fixture-strategy-revoked-fresh-01"}
                    for session in (a,):
                        reply = await session.call_tool(name, fresh_intent)
                        self.assertTrue(reply.is_error)
                        denial = reply.structured_content or json.loads(reply.content[0].text)
                        self.assertEqual(denial["error"]["code"], "SCOPE_DENIED")
                    op = next(x["operation"] for x in store.audit(owner) if x["action"] == "admit")
                    status_tool = "sm_operation_status"
                    recovery = dict(gate_a.scope, mode="READ_ONLY", tool=status_tool)
                    self.assertTrue((await a.call_tool(status_tool, {"operation_id": op})).is_error)
                    confirm_displayed(store, owner, store.propose(owner, "issue", scope=recovery, expires=self.now + 90))
                    self.assertEqual([x.name for x in (await a.list_tools()).tools], [status_tool])
                    self.assertFalse((await a.call_tool(status_tool, {"operation_id": op})).is_error)
                    self.assertTrue((await b.call_tool(status_tool, {"operation_id": op})).is_error)
                    self.assertEqual([x.name for x in (await b.list_tools()).tools], [name])
                    self.assertFalse((await b.call_tool(name, fresh_intent)).is_error)
            self.assertEqual(len(self.calls), 2)
            self.assertEqual([x["client"] for x in reversed(store.audit(owner))
                              if x["action"] == "admit"], [client_a.client, client_b.client])
        anyio.run(run)

    def test_two_authorized_mcp_clients_share_real_journal_claim(self):
        import anyio
        from contextlib import AsyncExitStack
        from mcp_wire_clients import create_connected_server_and_client_session
        from simmer_master.mcp.admin import AdminStore, OperationalGate, Principal
        from simmer_master.mcp_stdio import build_server, EvidenceStore
        from simmer_master.rest_reads import SimmerRestReads

        store = AdminStore(self.root / "shared.sqlite")
        owner = Principal("owner", "owner")
        strategy = self.issue()
        servers = []
        for name in ("first", "second"):
            gate = OperationalGate(store, Principal(name, "operator"),
                                   account=AGENT, agent=AGENT, strategy=STRATEGY)
            for mode, tool in (("SIM", "sm_sim_order"), ("READ_ONLY", "sm_operation_status")):
                confirm_displayed(store, owner, store.propose(owner, "issue", expires=self.now + 90,
                              scope=dict(gate.scope, mode=mode, tool=tool)))
            journal = Journal(self.root, AGENT)
            servers.append(build_server(
                SimmerRestReads(transport=lambda *_: self.fail("unexpected read")),
                evidence=EvidenceStore(self.root / name, "a" * 40), journal=journal,
                sim_orders=self.orders(strategy, journal=journal), local_admin_gate=gate))

        barrier = Barrier(2, timeout=4)
        enter = httpx.AsyncClient.__aenter__

        async def wait_for_peer(instance):
            result = await enter(instance)
            # Both workers have passed the early replay check. The real Journal
            # now serializes the competing claims, not our fixture transport.
            barrier.wait()
            return result

        async def run():
            async with AsyncExitStack() as stack:
                sessions = [await stack.enter_async_context(create_connected_server_and_client_session(server))
                            for server in servers]
                results = [None, None]
                async def submit(index):
                    results[index] = await sessions[index].call_tool("sm_sim_order", BASE)
                with patch.object(httpx.AsyncClient, "__aenter__", wait_for_peer):
                    async with anyio.create_task_group() as group:
                        for index in range(2):
                            group.start_soon(submit, index)
                self.assertEqual(sum(not reply.is_error for reply in results), 1)
                audit = [row for row in store.audit(owner) if row.get("operation")]
                self.assertEqual(len(audit), 2)
                self.assertEqual(len({row["operation"] for row in audit}), 1)
                for index, (session, result) in enumerate(zip(sessions, results)):
                    status = await session.call_tool("sm_operation_status", {"operation_id": audit[0]["operation"]})
                    self.assertEqual(status.is_error, result.is_error)
                    self.assertEqual(next(row["claim_recorded"] for row in audit
                                          if row["client"] == ("first", "second")[index]), not result.is_error)
                self.assertEqual(len(self.calls), 1)
        anyio.run(run)

    def test_claim_marker_failure_persists_without_resend_or_recovery_grant(self):
        import sqlite3
        from simmer_master.mcp.admin import AdminStore, OperationalGate, Principal
        path = self.root / "fault.sqlite"
        store = AdminStore(path)
        owner, client = Principal("owner", "owner"), Principal("operator", "operator")
        def gate_for(admin):
            return OperationalGate(admin, client, account=AGENT, agent=AGENT, strategy=STRATEGY)
        gate = gate_for(store)
        for mode, tool in (("SIM", "sm_sim_order"), ("READ_ONLY", "sm_operation_status")):
            confirm_displayed(store, owner, store.propose(owner, "issue", expires=self.now + 90,
                          scope=dict(gate.scope, mode=mode, tool=tool)))
        with sqlite3.connect(path) as db:
            db.execute("CREATE TRIGGER marker_fault BEFORE INSERT ON claimed_attempts "
                       "BEGIN SELECT RAISE(ABORT, 'fixture marker failure'); END")
        strategy = self.issue()
        with self.assertRaises(AmbiguousOrder):
            self.orders(strategy)._call(BASE, admit=gate.pin("sm_sim_order"))
        self.assertFalse(self.calls)
        reopened = AdminStore(path)
        journal = Journal(self.root, AGENT)
        audit, = [row for row in reopened.audit(owner) if row.get("operation")]
        self.assertFalse(audit["claim_recorded"])
        self.assertEqual(journal.operation_status(audit["operation"])["status"], "AMBIGUOUS")
        self.assertFalse(gate_for(reopened).recovery_allowed(audit["operation"]))
        with sqlite3.connect(path) as db:
            db.execute("DROP TRIGGER marker_fault")
        with self.assertRaises(AmbiguousOrder):
            self.orders(strategy, journal=journal)._call(BASE, admit=gate_for(reopened).pin("sm_sim_order"))
        self.assertFalse(self.calls)
        self.assertFalse(gate_for(reopened).recovery_allowed(audit["operation"]))

    def test_strategy_cashout_grant_revocation_and_kill_switch_leave_manual_independent(self):
        from pr07_portfolio_runtime_test import Fixture, KEY
        from simmer_master.execution.sim_kill_switch import AutomationKillSwitch
        from simmer_master.mcp.admin import AdminDenied, AdminStore, OperationalGate, Principal
        from simmer_master.settlement_sim import SimClose, safe_position_ref

        fixture = Fixture()
        switch = AutomationKillSwitch(self.root / "switch.json")
        switch.set(False)
        orders = self.orders(self.issue(market="market-a"))
        orders.api_key, orders.kill_switch = KEY, switch
        close = SimClose(fixture.portfolio, orders)
        store = AdminStore(self.root / "sell-admin.sqlite")
        owner, client = Principal("owner", "owner"), Principal("operator", "operator")
        gate = OperationalGate(store, client, account=AGENT, agent=AGENT, strategy=STRATEGY)
        def grant(tool):
            return confirm_displayed(store, owner, store.propose(owner, "issue", expires=self.now + 90,
                                                      scope=dict(gate.scope, tool=tool)))
        grant("sm_sim_order")
        close_grant = grant("sm_sim_close_position")
        args = dict(position_ref=safe_position_ref(AGENT, "market-a", "yes"), venue="sim",
                    dry_run=False, close_all=False, shares="1", idempotency_key="fixture-close-strategy-first")
        close._call(args, admit=gate.pin("sm_sim_close_position"))
        pinned = gate.pin("sm_sim_close_position")
        confirm_displayed(store, owner, store.propose(owner, "revoke", grant_id=close_grant))
        fresh = args | {"idempotency_key": "fixture-close-strategy-second"}
        with self.assertRaises(AdminDenied):
            close._call(fresh, admit=pinned)
        self.assertTrue(gate.allows("sm_sim_order"))
        self.assertFalse(gate.allows("sm_sim_close_position"))
        self.assertEqual(len(self.calls), 1)
        grant("sm_sim_close_position")
        switch.set(True)
        reads_before = list(fixture.calls)
        with self.assertRaises(ProviderError) as denied:
            close._call(fresh, admit=gate.pin("sm_sim_close_position"))
        self.assertEqual((denied.exception.code, denied.exception.phase),
                         ("POLICY_DENIED", "local_kill_switch"))
        self.assertEqual(fixture.calls, reads_before)
        manual_args = args | {"idempotency_key": "fixture-close-manual-third"}
        manual_permit = Order.parse(dict(market_id="market-a", side="yes", action="sell", shares="1",
                                        venue="sim", dry_run=False, idempotency_key=manual_args["idempotency_key"]))
        manual = SimOrders(journal=self.journal, pin=AGENT, api_key=KEY, identity=orders.identity,
                           post=orders.post, permit=manual_permit, kill_switch=switch)
        SimClose(fixture.portfolio, manual).call(**manual_args)
        self.assertEqual([(x["action"], x["venue"]) for x in self.calls], [("sell", "sim"), ("sell", "sim")])
        self.assertEqual(sum(1 for x in store.audit(owner) if x.get("claim_recorded")), 1)

    def test_expiry_is_checked_at_claim_after_observation(self):
        grant = self.issue(expires_at=self.now + 1)
        with patch("simmer_master.storage.journal.time_ns", side_effect=[
            self.now * 1_000_000_000, self.now * 1_000_000_000, (self.now + 1) * 1_000_000_000,
        ]):
            self.assert_denied(self.orders(grant), **BASE)
        self.assertFalse(self.calls)

    def test_concurrent_duplicate_and_timeout_cannot_retry(self):
        grant = self.issue()
        ready = Barrier(2)

        def attempt(_):
            orders = self.orders(grant, journal=Journal(self.root, AGENT), timeout=True)
            ready.wait(timeout=5)
            with self.assertRaises(AmbiguousOrder):
                orders.call(**BASE)

        with ThreadPoolExecutor(2) as pool:
            list(pool.map(attempt, range(2)))
        self.assertEqual(len(self.calls), 1)
        with self.assertRaises(AmbiguousOrder):
            self.orders(grant, journal=Journal(self.root, AGENT)).call(**BASE)
        self.assertEqual(len(self.calls), 1)

    def test_portable_inspection_does_not_restore_dispatch_authority(self):
        grant = self.issue()
        result = self.orders(grant).call(**BASE)
        snapshot, digest = capture_sqlite(self.journal)
        with TemporaryDirectory() as restored:
            journal = restore_sqlite_inspection(snapshot, digest, Path(restored), AGENT)
            self.assertIsNone(journal.sim_strategy_grant_status(grant))
            operation = result["legs"][0]["leg_ref"]
            self.assertEqual(journal.operation_status(operation)["status"], "AMBIGUOUS")
            self.assert_denied(self.orders(grant, journal=journal), **BASE)
        self.assertEqual(len(self.calls), 1)

    def test_exact_cumulative_limits_and_denominations_survive_restart(self):
        grant = self.issue(total_buy_sim="0.3", total_sell_shares="0.7")
        for index, amount in enumerate(("0.1", "0.2"), start=10):
            orders = self.orders(grant, journal=Journal(self.root, AGENT))
            orders.call(**(BASE | dict(amount=amount, idempotency_key=f"fixture-strategy-order-{index}")))
        self.assert_denied(self.orders(grant), **(BASE | dict(
            amount="0.00000000000000000001", idempotency_key="fixture-strategy-order-12")))
        sell = {key: value for key, value in BASE.items() if key != "amount"}
        sell.update(action="sell", shares="0.7", idempotency_key="fixture-strategy-order-13")
        self.orders(grant).call(**sell)
        self.assert_denied(self.orders(grant), **(sell | dict(
            shares="0.1", idempotency_key="fixture-strategy-order-14")))
        reopened = Journal(self.root, AGENT)
        policy = reopened.sim_strategy_grant_status(grant)
        self.assertEqual((policy["total_buy_sim"], policy["total_sell_shares"]), ("0.3", "0.7"))
        self.assertEqual([call["action"] for call in self.calls], ["buy", "buy", "sell"])

    def test_distinct_concurrent_intents_compete_for_single_budget(self):
        grant = self.issue(total_buy_sim="0.3")
        ready = Barrier(2)

        def attempt(index):
            orders = self.orders(grant, journal=Journal(self.root, AGENT), timeout=True)
            args = BASE | dict(amount="0.2", idempotency_key=f"fixture-strategy-order-{index}")
            try:
                orders._call(args, before_claim=lambda *_: ready.wait(timeout=5))
            except ProviderError as error:
                return error.code
            self.fail("Fixture order or denied claim unexpectedly returned success")

        with ThreadPoolExecutor(2) as pool:
            codes = list(pool.map(attempt, range(20, 22)))
        self.assertCountEqual(codes, ["BLOCKED_AUTHORIZATION", "AMBIGUOUS_COMMIT"])
        self.assertEqual(len(self.calls), 1)
        self.assert_denied(self.orders(grant), **(BASE | dict(
            amount="0.11", idempotency_key="fixture-strategy-order-22")))
        self.assertEqual(len(self.calls), 1)

    def test_legacy_grant_and_new_budget_grant_coexist(self):
        legacy = self.issue()
        self.assertIsNone(self.journal.sim_strategy_grant_status(legacy)["total_buy_sim"])
        with self.assertRaises(JournalDenied):
            self.issue(total_sell_shares="1", max_sell_shares=None)
        with self.assertRaises(JournalDenied):
            self.issue(total_buy_sim="0")
        budgeted = self.issue(total_buy_sim="1")
        reopened = Journal(self.root, AGENT)
        self.assertEqual(reopened.sim_strategy_grant_status(budgeted)["total_buy_sim"], "1")
        self.assertIsNone(reopened.sim_strategy_grant_status(legacy)["total_sell_shares"])
        orders = self.orders(legacy, journal=reopened)
        for index in range(30, 32):
            orders.call(**(BASE | dict(idempotency_key=f"fixture-strategy-order-{index}")))
        self.assertEqual(len(self.calls), 2)

    def test_budget_requires_aware_reader_and_all_authorized_limits(self):
        legacy = r"^grant_[a-f0-9]{32}$"
        self.assertRegex(self.issue(), legacy)
        for buy, sell in (("2", None), (None, "1"), ("2", "1")):
            grant = self.issue(total_buy_sim=buy, total_sell_shares=sell)
            self.assertNotRegex(grant, legacy)
            with self.journal.connect() as conn:
                if buy and sell:
                    conn.execute("UPDATE sim_strategy_budgets SET total_buy_sim=NULL WHERE grant_id=?", (grant,))
                else:
                    conn.execute("DELETE FROM sim_strategy_budgets WHERE grant_id=?", (grant,))
            with self.assertRaisesRegex(JournalDenied, "inconsistent"):
                self.journal.sim_strategy_grant_status(grant)
