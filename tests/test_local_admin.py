from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from simmer_master.mcp.admin import AdminDenied, AdminStore, Principal
from simmer_master.mcp.admin_stdio import LocalProfile


def confirm_displayed(store, owner, proposal):
    preview = store.confirmation_preview(owner, proposal)
    return store.confirm(owner, proposal,
                         displayed_peers=tuple(x["grant_id"] for x in preview.get("affected_grants", [])))


class LocalAdminTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.now = 20
        self.store = AdminStore(Path(self.temp.name) / "admin.sqlite", clock=lambda: self.now)
        self.owner = Principal("local-owner", "owner")
        self.admin = Principal("mcp-admin", "admin")
        self.client = Principal("mcp-reader", "operator")
        self.scope = dict(account="account1", agent="agent1", strategy="strategy1", venue="sim",
                          mode="SIM", tool="sm_admin_dashboard", client=self.client.client)

    def test_operational_scope_serializes_reissue_across_expiry_and_pending(self):
        scope = dict(self.scope, tool="sm_sim_order")
        def proposal():
            return self.store.propose(self.owner, "issue", scope=scope, expires=self.now + 60)
        first = self.store.propose(self.owner, "issue", scope=scope, expires=self.now + 1)
        confirm_displayed(self.store, self.owner, first)
        other = proposal()
        with self.assertRaises(AdminDenied):
            confirm_displayed(self.store, self.owner, other)
        with self.store.admit(self.client, scope, first, lambda: None, operation="original"):
            self.now += 2
            with self.assertRaises(AdminDenied):
                confirm_displayed(self.store, self.owner, other)
            rev = self.store.propose(self.owner, "revoke", grant_id=first)
            self.assertEqual(confirm_displayed(self.store, self.owner, rev)["state"], "PENDING")
        again = AdminStore(self.store.path, clock=self.store.clock)
        self.assertEqual(again.confirmation_preview(self.owner, rev)["scope"], scope)
        self.assertEqual(again.confirmation_preview(self.owner, rev)["state"], "PENDING")
        with self.assertRaises(AdminDenied):
            confirm_displayed(again, self.owner, other)
        again.confirm(self.owner, rev)
        confirm_displayed(again, self.owner, other)
        self.assertEqual(again.pin(self.client, scope), other)
        with self.assertRaises(AdminDenied), again.admit(self.client, scope, first, lambda: None):
            self.fail("stale pin")

    def test_legacy_pending_requires_preview_then_survives_deadline(self):
        import sqlite3
        scope = dict(self.scope, tool="sm_sim_order")
        grant = confirm_displayed(self.store, self.owner, self.store.propose(
            self.owner, "issue", scope=scope, expires=self.now + 180))
        revoke = self.store.propose(self.owner, "revoke", grant_id=grant)
        with sqlite3.connect(self.store.path) as db:
            db.execute("INSERT INTO pending_revokes VALUES (?,?)", (grant, revoke))
        self.now += 121
        reopened = AdminStore(self.store.path, clock=self.store.clock)
        with self.assertRaisesRegex(AdminDenied, "impact changed"):
            reopened.confirm(self.owner, revoke)
        with reopened._effect_lock(grant) as held:
            self.assertTrue(held)
            self.assertEqual(confirm_displayed(reopened, self.owner, revoke)["state"], "PENDING")
        reopened = AdminStore(self.store.path, clock=self.store.clock)
        self.assertEqual(reopened.confirm(self.owner, revoke), grant)
        self.assertFalse(reopened.authorized(self.client, scope))

    def test_stale_revoke_preview_does_not_retire_unseen_successor(self):
        scope = dict(self.scope, tool="sm_sim_order")
        old = confirm_displayed(self.store, self.owner, self.store.propose(
            self.owner, "issue", scope=scope, expires=self.now + 1))
        rev = self.store.propose(self.owner, "revoke", grant_id=old)
        preview = self.store.confirmation_preview(self.owner, rev)
        displayed = tuple(row["grant_id"] for row in preview["affected_grants"])
        self.assertEqual(displayed, (old,))
        self.now += 2
        successor = confirm_displayed(self.store, self.owner, self.store.propose(
            self.owner, "issue", scope=scope, expires=self.now + 30))
        with self.assertRaisesRegex(AdminDenied, "impact changed"):
            self.store.confirm(self.owner, rev, displayed_peers=displayed)
        self.assertEqual(self.store.pin(self.client, scope), successor)
        self.assertNotIn("revoke_pending", {r["action"] for r in self.store.audit(self.owner)})
        self.assertEqual(confirm_displayed(self.store, self.owner, rev), old)
        self.assertFalse(self.store.authorized(self.client, scope))

    def test_legacy_overlapping_grants_fail_closed(self):
        import sqlite3
        from simmer_master.mcp.admin import exact_scope
        scope = dict(self.scope, tool="sm_sim_order")
        with sqlite3.connect(self.store.path) as db:
            db.executemany("INSERT INTO grants VALUES (?,?,?,NULL)",
                           [(key, exact_scope(scope), self.now + 60) for key in ("old-a", "old-b")])
        preview = self.store.propose(self.owner, "revoke", grant_id="old-a")
        self.assertEqual(self.store.confirmation_preview(self.owner, preview)["state"], "AMBIGUOUS")
        self.assertEqual([x["grant_id"] for x in self.store.confirmation_preview(
            self.owner, preview)["affected_grants"]], ["old-a", "old-b"])
        with self.assertRaises(AdminDenied):
            self.store.confirmation_preview(self.client, preview)
        self.assertFalse(self.store.authorized(self.client, scope))
        with self.assertRaises(AdminDenied):
            self.store.pin(self.client, scope)
        for key in ("old-a", "old-b"):
            with self.assertRaises(AdminDenied), self.store.admit(self.client, scope, key, lambda: None):
                self.fail("ambiguous legacy grant admitted")
        with sqlite3.connect(self.store.path) as db:
            db.execute("UPDATE grants SET expires=? WHERE id='old-a'", (self.now - 1,))
        self.assertEqual(self.store.confirmation_preview(self.owner, preview)["state"], "EXPIRED")
        with self.store._effect_lock("old-a") as locked:
            self.assertTrue(locked)
            with self.assertRaises(AdminDenied), self.store.admit(self.client, scope, "old-b", lambda: None):
                self.fail("equivalent expired operation still in flight")
            proposal = self.store.propose(self.owner, "revoke", grant_id="old-b")
            before = self.store.confirmation_preview(self.owner, proposal)
            self.assertEqual(before["state"], "ACTIVE")
            self.assertIn("in-flight", before["admission_note"])
            self.assertEqual(confirm_displayed(self.store, self.owner, proposal)["state"], "PENDING")
        sibling = self.store.confirmation_preview(self.owner, preview)
        self.assertEqual((sibling["state"], sibling["row_state"]), ("PENDING", "EXPIRED"))
        self.assertEqual([x["state"] for x in sibling["affected_grants"]], ["PENDING", "PENDING"])
        self.assertEqual(confirm_displayed(self.store, self.owner, proposal), "old-b")
        final = self.store.confirmation_preview(self.owner, preview)
        self.assertEqual((final["state"], final["affected_grants"]), ("REVOKED", []))
        for key in ("old-a", "old-b"):
            with self.assertRaises(AdminDenied), self.store.admit(self.client, scope, key, lambda: None):
                self.fail("equivalent grant survived completed revocation")

    def test_only_successful_claim_authorizes_recovery_for_one_client(self):
        op = "shared-op"
        other = Principal("loser", "operator")
        def setup(client):
            scope = dict(self.scope, tool="sm_sim_order", client=client.client)
            grant = confirm_displayed(self.store, self.owner, self.store.propose(
                self.owner, "issue", scope=scope, expires=self.now + 60))
            confirm_displayed(self.store, self.owner, self.store.propose(
                self.owner, "issue", scope=dict(scope, mode="READ_ONLY", tool="sm_operation_status"),
                expires=self.now + 60))
            return scope, grant
        good, won = setup(self.client)
        bad, lost = setup(other)
        with self.store.admit(self.client, good, won, lambda: None, operation=op):
            pass
        def rejected():
            raise RuntimeError("Journal rejected competing claim")
        with self.assertRaises(RuntimeError), self.store.admit(other, bad, lost, rejected, operation=op):
            self.fail("losing claim reached transport")
        self.assertTrue(self.store.recovery_allowed(self.client, good, op))
        self.assertFalse(self.store.recovery_allowed(other, bad, op))
        by_client = {row["client"]: row["claim_recorded"] for row in self.store.audit(self.owner)
                     if row.get("operation") == op}
        self.assertEqual(by_client, {self.client.client: True, other.client: False})

    def test_pending_revoke_blocks_new_effects_and_can_finish_after_reopen(self):
        from simmer_master.mcp.admin import OperationalGate
        gate = OperationalGate(self.store, Principal("client", "operator"),
                               account="agent", agent="agent", strategy="strategy")
        scope = dict(gate.scope, tool="sm_sim_order")
        grant = confirm_displayed(self.store, self.owner, self.store.propose(
            self.owner, "issue", scope=scope, expires=int(self.store.clock()) + 90))
        authorize = gate.pin("sm_sim_order")
        seen = []
        with authorize(lambda: seen.append("first"), "op-one"):
            reopened = AdminStore(self.store.path, clock=self.store.clock)
            proposal = reopened.propose(self.owner, "revoke", grant_id=grant)
            self.assertEqual(confirm_displayed(reopened, self.owner, proposal),
                             {"state": "PENDING", "grant_id": grant})
            self.assertFalse(gate.allows("sm_sim_order"))
            with self.assertRaises(AdminDenied), authorize(lambda: seen.append("second"), "op-two"):
                self.fail("revocation pending unexpectedly admitted an effect")
        self.assertEqual(confirm_displayed(reopened, self.owner, proposal), grant)
        self.assertEqual(seen, ["first"])
        self.assertEqual([x.get("operation") for x in reopened.audit(self.owner) if x["action"] == "admit"], ["op-one"])
        self.assertFalse(gate.recovery_allowed("op-one"))
        recovery_scope = dict(gate.scope, mode="READ_ONLY", tool="sm_operation_status")
        confirm_displayed(reopened, self.owner, reopened.propose(self.owner, "issue", scope=recovery_scope,
                                                      expires=int(self.store.clock()) + 90))
        self.assertTrue(gate.recovery_allowed("op-one"))
        self.assertFalse(gate.recovery_allowed("op-two"))

    def test_operational_lock_is_shared_and_released_after_process_exit(self):
        import select
        import subprocess
        import sys
        from simmer_master.mcp.admin import OperationalGate
        gate = OperationalGate(self.store, Principal("client", "operator"),
                               account="agent", agent="agent", strategy="strategy")
        scope = dict(gate.scope, tool="sm_sim_order")
        grant = confirm_displayed(self.store, self.owner, self.store.propose(
            self.owner, "issue", scope=scope, expires=self.now + 90))
        code = ("from simmer_master.mcp.admin import AdminStore; import sys; "
                "s=AdminStore(sys.argv[1]); "
                "with_lock=s._effect_lock(sys.argv[2]); "
                "print(with_lock.__enter__(), flush=True); sys.stdin.read()")
        proc = subprocess.Popen([sys.executable, "-c", code, str(self.store.path), grant],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            self.assertTrue(select.select([proc.stdout], [], [], 5)[0])
            self.assertEqual(proc.stdout.readline().strip(), "True")
            proposal = self.store.propose(self.owner, "revoke", grant_id=grant)
            self.assertEqual(confirm_displayed(self.store, self.owner, proposal)["state"], "PENDING")
            self.assertFalse(gate.allows("sm_sim_order"))
            proc.kill()
            proc.wait(timeout=5)
            self.assertEqual(confirm_displayed(self.store, self.owner, proposal), grant)
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.communicate(timeout=5)

    def test_exact_revocation_on_open_session_and_idempotent_confirmation(self):
        p = self.store.propose(self.admin, "issue", scope=self.scope, expires=60)
        profile = LocalProfile(self.store, self.client)
        with self.assertRaises(AdminDenied):
            profile.dispatch(self.scope, self.scope["tool"])
        self.assertEqual(self.store.confirmation_preview(self.owner, p)["scope"], self.scope)
        with self.assertRaises(AdminDenied):
            confirm_displayed(self.store, self.admin, p)
        self.assertEqual(confirm_displayed(self.store, self.owner, p), p)
        self.assertFalse(profile.dispatch(self.scope, self.scope["tool"])["live"])
        for dimension in self.scope:
            different = {**self.scope, dimension: "PAPER" if dimension == "mode" else "other"}
            with self.assertRaises(AdminDenied):
                profile.dispatch(different, self.scope["tool"])
        q = self.store.propose(self.admin, "revoke", grant_id=p)
        confirm_displayed(self.store, self.owner, q)
        with self.assertRaises(AdminDenied):
            profile.dispatch(self.scope, self.scope["tool"])
        with self.assertRaises(AdminDenied):
            confirm_displayed(self.store, self.owner, q)
        self.assertEqual([x["action"] for x in self.store.audit(self.owner)],
                         ["revoke", "revoke_pending", "propose_revoke", "issue", "propose_issue"])

    def test_concurrent_confirmation_only_one_grant(self):
        p = self.store.propose(self.admin, "issue", scope=self.scope, expires=60)
        def confirm(_):
            try:
                return confirm_displayed(self.store, self.owner, p)
            except AdminDenied:
                return None
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(list(pool.map(confirm, range(8))).count(p), 1)

    def test_expiry_roles_and_live(self):
        with self.assertRaises(AdminDenied):
            self.store.propose(self.admin, "issue", scope={**self.scope, "mode": "LIVE"}, expires=500)
        with self.assertRaises(AdminDenied):
            self.store.propose(self.client, "issue", scope=self.scope, expires=500)
        with self.assertRaises(AdminDenied):
            self.store.propose(self.admin, "issue", scope={**self.scope, "tool": "sm_sim_order", "mode": "PAPER"}, expires=500)
        p = self.store.propose(self.admin, "issue", scope=self.scope, expires=500)
        self.now += 120
        with self.assertRaises(AdminDenied):
            confirm_displayed(self.store, self.owner, p)
        p = self.store.propose(self.admin, "issue", scope=self.scope, expires=500)
        confirm_displayed(self.store, self.owner, p)
        self.now = 500
        self.assertFalse(self.store.authorized(self.client, self.scope))

    def test_exact_ledger_report_and_mcp_wire(self):
        import asyncio
        import json
        import os
        import sys
        from time import time
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from simmer_master.multiprovider.core import Environment, Profile
        from simmer_master.multiprovider.ledger import Account, Ledger
        account = Account(Profile("sim", Environment.SIM), "account1", "wallet1", "SIM")
        ledger_path = Path(self.temp.name) / "ledger.sqlite"
        ledger = Ledger(ledger_path)
        ledger.open(account, scale=2, units=100)
        ledger.reserve(account, "r1", 25)
        scope = dict(self.scope, agent="account-level", strategy="account-level", tool="sm_admin_ledger_export")
        params = StdioServerParameters(command=sys.executable, args=[
            "-m", "simmer_master.mcp.admin_stdio", "--db", str(self.store.path),
            "--client", self.client.client, "mcp", "--role", "operator",
            "--ledger", str(ledger_path), "--account-key", account.key()],
            env={"PYTHONPATH": os.environ.get("PYTHONPATH", "")})

        async def run():
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = {t.name for t in (await session.list_tools()).tools}
                    self.assertNotIn("sm_admin_propose_grant", tools)
                    self.assertNotIn("sm_admin_confirm", tools)
                    denied = await session.call_tool(scope["tool"], {"scope": scope})
                    self.assertTrue(denied.is_error)
                    self.now = int(time())
                    grant = self.store.propose(self.admin, "issue", scope=scope, expires=self.now+60)
                    confirm_displayed(self.store, self.owner, grant)
                    allowed = await session.call_tool(scope["tool"], {"scope": scope})
                    self.assertFalse(allowed.is_error)
                    report = allowed.structured_content or json.loads(allowed.content[0].text)
                    self.assertEqual(report["total"], 100)
                    self.assertEqual(report["held"], 25)
                    self.assertEqual(report["available"], 75)
                    revoke = self.store.propose(self.admin, "revoke", grant_id=grant)
                    confirm_displayed(self.store, self.owner, revoke)
                    self.assertTrue((await session.call_tool(scope["tool"], {"scope": scope})).is_error)
        asyncio.run(run())

    def test_dashboard_bound_to_scope_and_observation_age(self):
        import json
        from time import time
        from simmer_master.mcp.admin_stdio import LocalObservation

        path = Path(self.temp.name) / "health.json"
        now = int(time())
        scope = {k: v for k, v in self.scope.items() if k not in ("tool", "client")}
        data = {"scope": scope, "service_health": "UP", "observed_at": now,
                "last_feed_at": now-2, "restarts": 3, "unused_secret": "fixture-only"}

        def write():
            path.write_text(json.dumps(data))
            path.chmod(0o600)
        write()
        reader = LocalObservation(path)
        view = reader(self.scope)
        self.assertEqual(view["service_health"], "UP")
        self.assertGreaterEqual(view["feed_freshness"], 2)
        self.assertEqual(view["restarts"], 3)
        self.assertNotIn("unused_secret", view)
        self.assertEqual(reader({**self.scope, "strategy": "other"})["status"], "UNOBSERVED")
        data["observed_at"] = now - 61
        data["last_feed_at"] = now - 100
        write()
        self.assertEqual(reader(self.scope)["status"], "STALE")
        self.assertIsNone(reader(self.scope)["service_health"])
        path.chmod(0o644)
        self.assertEqual(reader(self.scope)["status"], "UNOBSERVED")

    def test_mcp_admin_proposal_has_no_direct_effect(self):
        import asyncio
        import os
        import sys
        from time import time
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        params = StdioServerParameters(command=sys.executable, args=[
            "-m", "simmer_master.mcp.admin_stdio", "--db", str(self.store.path),
            "--client", self.admin.client, "mcp", "--role", "admin"],
            env={"PYTHONPATH": os.environ.get("PYTHONPATH", "")})

        async def run():
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    test_scope = dict(self.scope)
                    self.now = int(time())
                    reply = await session.call_tool("sm_admin_propose_grant", {
                        "scope": test_scope, "expires": self.now+60})
                    self.assertFalse(reply.is_error)
                    request_id = self.store.audit(self.owner)[0]["id"]
                    self.assertFalse(self.store.authorized(self.client, test_scope))
                    confirm_displayed(self.store, self.owner, request_id)
                    self.assertTrue(self.store.authorized(self.client, test_scope))
                    reply = await session.call_tool("sm_admin_propose_revoke", {"grant_id": request_id})
                    self.assertFalse(reply.is_error)
                    revoke_id = self.store.audit(self.owner)[0]["id"]
                    self.assertTrue(self.store.authorized(self.client, test_scope))
                    confirm_displayed(self.store, self.owner, revoke_id)
                    self.assertFalse(self.store.authorized(self.client, test_scope))
        asyncio.run(run())

    def test_existing_gateway_checks_offline_scope_before_dispatch(self):
        import asyncio
        import os
        import sys
        from time import time
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        scope = dict(self.scope, mode="OFFLINE", tool="sm_sdk_adapter_status")
        params = StdioServerParameters(command=sys.executable, args=[
            "-m", "simmer_master.mcp.admin_stdio", "--db", str(self.store.path),
            "--client", self.client.client, "diagnostics", "--account", scope["account"],
            "--agent", scope["agent"], "--strategy", scope["strategy"], "--venue", scope["venue"]],
            env={"PYTHONPATH": os.environ.get("PYTHONPATH", "")})

        async def run():
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    self.assertFalse((await session.list_tools()).tools)
                    self.assertTrue((await session.call_tool(scope["tool"], {})).is_error)
                    self.now = int(time())
                    grant = self.store.propose(self.admin, "issue", scope=scope, expires=self.now+60)
                    confirm_displayed(self.store, self.owner, grant)
                    self.assertEqual([x.name for x in (await session.list_tools()).tools], [scope["tool"]])
                    self.assertFalse((await session.call_tool(scope["tool"], {})).is_error)
                    self.assertTrue((await session.call_tool("sm_get_health", {})).is_error)
                    q = self.store.propose(self.admin, "revoke", grant_id=grant)
                    confirm_displayed(self.store, self.owner, q)
                    self.assertFalse((await session.list_tools()).tools)
                    self.assertTrue((await session.call_tool(scope["tool"], {})).is_error)
        asyncio.run(run())
