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

    def recorded(self, scope, grant, seconds):
        """A grant written by the version that still governed the removed tools."""
        import sqlite3
        from simmer_master.mcp.admin import exact_scope
        with sqlite3.connect(self.store.path) as db:
            db.execute("INSERT INTO grants VALUES (?,?,?,NULL)", (grant, exact_scope(scope), self.now + seconds))
        return grant

    def test_removed_provider_tools_get_no_grant_and_recorded_ones_authorize_nothing(self):
        import json
        import sqlite3
        from simmer_master.mcp.admin import exact_scope
        for tool, mode in (("sm_sim_order", "SIM"), ("sm_sim_close_position", "SIM"),
                           ("sm_operation_status", "READ_ONLY"), ("sm_sdk_adapter_status", "OFFLINE")):
            with self.subTest(tool=tool):
                scope = dict(self.scope, tool=tool, mode=mode)
                with self.assertRaises(AdminDenied):
                    self.store.propose(self.owner, "issue", scope=scope, expires=self.now + 60)
                with sqlite3.connect(self.store.path) as db:  # proposed before the update, confirmed after it
                    db.execute("INSERT INTO proposals VALUES (?,?,'issue',?,?,NULL)", (
                        "old-" + tool, "local-owner", json.dumps([exact_scope(scope), self.now + 60]), self.now + 60))
                with self.assertRaises(AdminDenied):
                    confirm_displayed(self.store, self.owner, "old-" + tool)
                grant = self.recorded(scope, "grant-" + tool, 60)
                self.assertFalse(self.store.authorized(self.client, scope))
                with self.assertRaises(AdminDenied):
                    LocalProfile(self.store, self.client).dispatch(scope, tool)
                revoke = self.store.propose(self.owner, "revoke", grant_id=grant)
                self.assertEqual(confirm_displayed(self.store, self.owner, revoke), grant)

    def test_legacy_pending_requires_preview_then_survives_deadline(self):
        import sqlite3
        scope = dict(self.scope, tool="sm_sim_order")
        grant = self.recorded(scope, "old", 180)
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
        old = self.recorded(scope, "old", 1)
        rev = self.store.propose(self.owner, "revoke", grant_id=old)
        preview = self.store.confirmation_preview(self.owner, rev)
        displayed = tuple(row["grant_id"] for row in preview["affected_grants"])
        self.assertEqual(displayed, (old,))
        self.now += 2
        successor = self.recorded(scope, "successor", 30)
        with self.assertRaisesRegex(AdminDenied, "impact changed"):
            self.store.confirm(self.owner, rev, displayed_peers=displayed)
        again = self.store.confirmation_preview(self.owner, rev)
        self.assertEqual([row["grant_id"] for row in again["affected_grants"]], [old, successor])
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
        with sqlite3.connect(self.store.path) as db:
            db.execute("UPDATE grants SET expires=? WHERE id='old-a'", (self.now - 1,))
        self.assertEqual(self.store.confirmation_preview(self.owner, preview)["state"], "EXPIRED")
        with self.store._effect_lock("old-a") as locked:
            self.assertTrue(locked)
            proposal = self.store.propose(self.owner, "revoke", grant_id="old-b")
            before = self.store.confirmation_preview(self.owner, proposal)
            self.assertEqual(before["state"], "ACTIVE")
            self.assertEqual(confirm_displayed(self.store, self.owner, proposal)["state"], "PENDING")
        sibling = self.store.confirmation_preview(self.owner, preview)
        self.assertEqual((sibling["state"], sibling["row_state"]), ("PENDING", "EXPIRED"))
        self.assertEqual([x["state"] for x in sibling["affected_grants"]], ["PENDING", "PENDING"])
        self.assertEqual(confirm_displayed(self.store, self.owner, proposal), "old-b")
        final = self.store.confirmation_preview(self.owner, preview)
        self.assertEqual((final["state"], final["affected_grants"]), ("REVOKED", []))

    def test_operational_lock_is_shared_and_released_after_process_exit(self):
        import select
        import subprocess
        import sys
        scope = dict(self.scope, tool="sm_sim_order")
        grant = self.recorded(scope, "old", 90)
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
            self.assertFalse(self.store.authorized(self.client, scope))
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
