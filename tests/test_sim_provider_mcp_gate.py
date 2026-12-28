"""Provider transport must remain unregistered at the MCP boundary."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from simmer_master.execution.sim_order import ProviderSimPost, SimOrders
from simmer_master.mcp_stdio import EvidenceStore, build_server
from simmer_master.rest_reads import ProviderError, SimmerRestReads
from simmer_master.storage.journal import Journal


class ProviderMCPGate(unittest.TestCase):
    def test_scoped_gateway_denies_provider_adapter_before_registration_or_network(self):
        with TemporaryDirectory() as root:
            journal = Journal(root, "fixture-owner", create=True)
            evidence = EvidenceStore(Path(root), "1" * 40)
            adapter = SimOrders(journal=journal, pin="fixture-owner", api_key="fixture-bearer",
                                identity=lambda: {"agent_id": "fixture-owner"},
                                permit=None, post=ProviderSimPost())
            reads = SimmerRestReads("fixture-bearer", authorised_sim_agent_id="fixture-owner",
                                    portfolio_enabled=True)
            with patch.object(SimmerRestReads, "_get", side_effect=AssertionError("unexpected read")), \
                 patch("httpx.HTTPTransport", side_effect=AssertionError("unexpected preflight network")), \
                 patch("httpx.AsyncHTTPTransport", side_effect=AssertionError("unexpected write")):
                with self.assertRaises(ProviderError) as denied:
                    build_server(reads, evidence=evidence, journal=journal, sim_orders=adapter)
                self.assertEqual((denied.exception.code, denied.exception.phase, denied.exception.status),
                                 ("BLOCKED_AUTHORIZATION", "local_preflight", None))
                with self.assertRaisesRegex(ValueError, "scoped local owner profile"):
                    build_server(reads, evidence=evidence, journal=journal, sim_orders=adapter,
                                 gateway_transport="streamable-http")
                reads_other = SimmerRestReads("other-fixture", authorised_sim_agent_id="fixture-owner",
                                              portfolio_enabled=True)
                with self.assertRaisesRegex(ValueError, "read identities must match"):
                    build_server(reads_other, evidence=evidence, journal=journal, sim_orders=adapter)
                adapter.journal = None
                with self.assertRaisesRegex(ValueError, "dedicated durable journal"):
                    build_server(reads, evidence=evidence, sim_orders=adapter)


class ProviderMCPStartup(unittest.TestCase):
    def test_explicit_intent_wires_real_adapters_without_sending_orders(self):
        import json
        import os
        import sys
        from simmer_master.mcp_stdio import main

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            jdir, edir = root / "journal", root / "evidence"
            jdir.mkdir(mode=0o700)
            edir.mkdir(mode=0o700)
            Journal(jdir, "fixture-owner", create=True)
            file = root / "intent.json"
            payload = {"schema_version": "1", "agent_id": "fixture-owner",
                       "profile": {"mode": "SIM", "venue": "sim",
                                   "limits": {"max_buy_sim": "7", "max_sell_shares": "3"}},
                       "intent": {"venue": "sim", "market_id": "market-a", "action": "sell",
                                  "side": "no", "shares": "1.25", "dry_run": False,
                                  "idempotency_key": "test-key-00000001"}}
            file.write_text(json.dumps(payload))
            file.chmod(0o600)
            argv = ["sim", "--evidence-dir", str(edir), "--build-sha", "1" * 40,
                    "--journal-dir", str(jdir), "--sim-provider-intent-file", str(file),
                    "--sim-provider-accounting"]
            env = {"SIMMER_MASTER_READ_AGENT_ID": "fixture-owner",
                   "SIMMER_MASTER_READ_API_KEY": "fixture-key",
                   "SIMMER_MASTER_ENABLE_PORTFOLIO": "1"}
            with patch.object(sys, "argv", argv), patch.dict(os.environ, env, clear=True), \
                 patch("simmer_master.execution.sim_order._verify_provider_sim_scope") as preflight, \
                 patch("simmer_master.mcp_stdio.anyio.run") as run, \
                 patch("simmer_master.mcp_stdio.build_server", wraps=build_server) as build, \
                 patch("httpx.AsyncHTTPTransport", side_effect=AssertionError("unexpected write")):
                main()
            (args, kwargs) = build.call_args
            self.assertTrue(kwargs["sim_accounting_enabled"])
            orders = kwargs["sim_orders"]
            self.assertIs(type(orders.post), ProviderSimPost)
            self.assertIs(kwargs["sim_close"].orders, orders)
            self.assertEqual((orders.permit.side, orders.permit.quantity), ("no", "1.25"))
            self.assertEqual(preflight.call_count, 1)
            run.assert_called_once()

            file.chmod(0o644)
            with patch.object(sys, "argv", argv), patch.dict(os.environ, env, clear=True), \
                 patch("simmer_master.mcp_stdio.build_server") as build, self.assertRaises(SystemExit) as exc:
                main()
            self.assertEqual(exc.exception.code, 2)
            build.assert_not_called()


    def test_strategy_grant_cli_binds_the_private_journal_scope(self):
        import os
        import sys
        from time import time
        from simmer_master.mcp_stdio import main

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            evidence = root / "evidence"
            evidence.mkdir(mode=0o700)
            journal = Journal(root, "fixture-owner", create=True)
            now = int(time())
            grant_id = journal.issue_sim_strategy_grant(
                agent="fixture-owner", strategy="strategy-a", market="market-a", side="no",
                max_sell_shares="2.5", starts_at=now - 10, expires_at=now + 60,
            )
            argv = ["sim", "--evidence-dir", str(evidence), "--build-sha", "1" * 40,
                    "--journal-dir", str(root), "--journal-scope", "fixture-owner",
                    "--sim-provider-strategy-grant", grant_id, "--sim-provider-accounting",
                    "--sim-automation-kill-switch-file", str(root / "kill-switch.json"),
                    "--sim-operational-admin-db", str(root / "admin.sqlite"),
                    "--sim-operational-admin-client", "fixture-client",
                    "--sim-operational-admin-account", "fixture-owner"]
            from simmer_master.execution.sim_kill_switch import AutomationKillSwitch
            AutomationKillSwitch(root / "kill-switch.json").set(False)  # owner initialization
            env = {"SIMMER_MASTER_READ_AGENT_ID": "fixture-owner",
                   "SIMMER_MASTER_READ_API_KEY": "fixture-key",
                   "SIMMER_MASTER_ENABLE_PORTFOLIO": "1"}
            with patch.object(sys, "argv", argv), patch.dict(os.environ, env, clear=True), \
                 patch("simmer_master.execution.sim_order._verify_provider_sim_scope") as preflight, \
                 patch("simmer_master.mcp_stdio.anyio.run"), \
                 patch("simmer_master.mcp_stdio.build_server", wraps=build_server) as build, \
                 patch("httpx.AsyncHTTPTransport", side_effect=AssertionError("unexpected write")):
                main()
            with patch.object(sys, "argv", argv[:-6]), patch.dict(os.environ, env, clear=True), \
                 patch("simmer_master.execution.sim_order._verify_provider_sim_scope") as denied_preflight, \
                 patch("simmer_master.mcp_stdio.build_server") as denied_build, \
                 self.assertRaises(SystemExit) as exc:
                main()
            self.assertEqual(exc.exception.code, 2)
            denied_preflight.assert_not_called()
            denied_build.assert_not_called()
            orders = build.call_args.kwargs["sim_orders"]
            self.assertEqual(orders.strategy_grant, ("strategy-a", grant_id))
            self.assertIsNone(orders.permit)
            self.assertIs(build.call_args.kwargs["sim_close"].orders, orders)
            preflight.assert_called_once_with("fixture-owner", "fixture-key")
            # The switch path is bound and re-read on every automated order.
            self.assertEqual(orders.kill_switch.path, root / "kill-switch.json")
            self.assertEqual(orders.kill_switch.state(), "RUNNING")

    def test_strategy_grant_cli_refuses_an_uninitialized_or_invalid_kill_switch(self):
        # An absent (never initialized or lost) or invalid switch file is
        # refused at startup, before preflight, server, journal or network.
        import contextlib
        import io
        import os
        import sys
        from simmer_master.execution.sim_kill_switch import AutomationKillSwitch
        from simmer_master.mcp_stdio import main

        for case in ("absent", "deleted", "corrupt", "group_readable", "symlink", "directory"):
            with self.subTest(case), TemporaryDirectory() as tmp:
                root = Path(tmp)
                evidence = root / "evidence"
                evidence.mkdir(mode=0o700)
                Journal(root, "fixture-owner", create=True)
                switch = root / "switch" / "kill-switch.json"
                if case == "deleted":
                    AutomationKillSwitch(switch).set(True)
                    switch.unlink()
                elif case == "corrupt":
                    AutomationKillSwitch(switch).set(False)
                    switch.write_text("{")
                elif case == "group_readable":
                    AutomationKillSwitch(switch).set(False)
                    os.chmod(switch, 0o640)
                elif case == "symlink":
                    target = root / "switch" / "target.json"
                    AutomationKillSwitch(target).set(False)
                    switch.symlink_to(target)
                elif case == "directory":
                    switch.mkdir(parents=True)
                argv = ["sim", "--evidence-dir", str(evidence), "--build-sha", "1" * 40,
                        "--journal-dir", str(root), "--journal-scope", "fixture-owner",
                        "--sim-provider-strategy-grant", "grant_" + "1" * 32,
                        "--sim-provider-accounting", "--sim-automation-kill-switch-file", str(switch)]
                env = {"SIMMER_MASTER_READ_AGENT_ID": "fixture-owner",
                       "SIMMER_MASTER_READ_API_KEY": "fixture-key",
                       "SIMMER_MASTER_ENABLE_PORTFOLIO": "1"}
                stderr = io.StringIO()
                with patch.object(sys, "argv", argv), patch.dict(os.environ, env, clear=True), \
                     patch("simmer_master.execution.sim_order._verify_provider_sim_scope") as preflight, \
                     patch("simmer_master.mcp_stdio.build_server") as build, \
                     patch("httpx.HTTPTransport", side_effect=AssertionError("unexpected network")), \
                     patch("httpx.AsyncHTTPTransport", side_effect=AssertionError("unexpected network")), \
                     contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as exit_:
                    main()
                self.assertEqual(exit_.exception.code, 2)
                self.assertIn("kill switch is not initialized or invalid", stderr.getvalue())
                preflight.assert_not_called()
                build.assert_not_called()
                if case in ("absent", "deleted"):
                    self.assertFalse(switch.exists())  # startup never creates the state file

    def test_strategy_grant_cli_requires_a_kill_switch_path(self):
        # Behaviour change (PR-A): strategy automation without a local kill
        # switch path is refused before any server, journal write or network.
        import contextlib
        import io
        import os
        import sys
        from time import time
        from simmer_master.mcp_stdio import main

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            evidence = root / "evidence"
            evidence.mkdir(mode=0o700)
            journal = Journal(root, "fixture-owner", create=True)
            now = int(time())
            grant_id = journal.issue_sim_strategy_grant(
                agent="fixture-owner", strategy="strategy-a", market="market-a", side="no",
                max_sell_shares="2.5", starts_at=now - 10, expires_at=now + 60,
            )
            argv = ["sim", "--evidence-dir", str(evidence), "--build-sha", "1" * 40,
                    "--journal-dir", str(root), "--journal-scope", "fixture-owner",
                    "--sim-provider-strategy-grant", grant_id, "--sim-provider-accounting"]
            env = {"SIMMER_MASTER_READ_AGENT_ID": "fixture-owner",
                   "SIMMER_MASTER_READ_API_KEY": "fixture-key",
                   "SIMMER_MASTER_ENABLE_PORTFOLIO": "1"}
            stderr = io.StringIO()
            with patch.object(sys, "argv", argv), patch.dict(os.environ, env, clear=True), \
                 patch("simmer_master.execution.sim_order._verify_provider_sim_scope") as preflight, \
                 patch("simmer_master.mcp_stdio.build_server") as build, \
                 patch("httpx.HTTPTransport", side_effect=AssertionError("unexpected network")), \
                 patch("httpx.AsyncHTTPTransport", side_effect=AssertionError("unexpected network")), \
                 contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as exit_:
                main()
            self.assertEqual(exit_.exception.code, 2)
            self.assertIn("require --sim-automation-kill-switch-file", stderr.getvalue())
            preflight.assert_not_called()
            build.assert_not_called()


class ProviderAcknowledgementStorage(unittest.TestCase):
    def test_duplicate_trade_reference_quarantines_both_attempts_across_directories(self):
        from concurrent.futures import ThreadPoolExecutor

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            journal = Journal(root, "fixture-owner", create=True)
            receipt = "sha256:" + "f" * 64
            attempts = []
            for key, digest in (("fixture-order-1234", "a" * 64), ("fixture-order-1235", "b" * 64)):
                op = journal.prepare(key, digest, venue="sim")
                self.assertTrue(journal.claim_sim_attempt(op, digest))
                store = EvidenceStore(root / key, "1" * 40)
                attempts.append((store, dict(operation=op, intent_sha=digest, journal=journal)))

            def publish(attempt):
                store, args = attempt
                try:
                    store.record_sim_acknowledgement(receipt_ref=receipt, **args)
                except (OSError, ValueError):
                    return False
                return True

            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertLessEqual(sum(pool.map(publish, attempts)), 1)
            reopened = Journal(root, "fixture-owner")
            for store, args in attempts:
                args["journal"] = reopened
                self.assertFalse(reopened.sim_acknowledgement_consistent(args["operation"], receipt[7:]))
                self.assertEqual(reopened.operation_status(args["operation"])["status"], "AMBIGUOUS")
                with self.assertRaises(OSError):
                    store.record_sim_acknowledgement(receipt_ref="sha256:" + "d" * 64, **args)
                with self.assertRaises((FileNotFoundError, ValueError)):
                    store.read_sim_acknowledgement(**args)
                self.assertFalse(reopened.claim_sim_attempt(args["operation"], args["intent_sha"]))

    def test_conflicting_second_receipt_cannot_be_assigned_to_another_attempt(self):
        with TemporaryDirectory() as tmp:
            journal = Journal(tmp, "fixture-owner", create=True)
            first_digest, second_digest = "a" * 64, "b" * 64
            first = journal.prepare("fixture-order-1234", first_digest, venue="sim")
            second = journal.prepare("fixture-order-1235", second_digest, venue="sim")
            self.assertTrue(journal.claim_sim_attempt(first, first_digest))
            self.assertTrue(journal.claim_sim_attempt(second, second_digest))
            self.assertTrue(journal.bind_sim_acknowledgement(first, first_digest, "c" * 64))
            self.assertFalse(journal.bind_sim_acknowledgement(first, first_digest, "d" * 64))
            reopened = Journal(tmp, "fixture-owner")
            self.assertFalse(reopened.bind_sim_acknowledgement(second, second_digest, "d" * 64))
            self.assertFalse(reopened.sim_acknowledgement_consistent(first, "c" * 64))
            self.assertFalse(reopened.sim_acknowledgement_consistent(second, "d" * 64))

    def test_inspection_restore_cannot_revalidate_quarantined_receipts(self):
        from simmer_master.storage.portable_journal import capture_sqlite, restore_sqlite_inspection

        with TemporaryDirectory() as tmp, TemporaryDirectory() as restored:
            journal = Journal(tmp, "fixture-owner", create=True)
            intent = "a" * 64
            operation = journal.prepare("fixture-order-1234", intent, venue="sim")
            self.assertTrue(journal.claim_sim_attempt(operation, intent))
            store = EvidenceStore(Path(tmp) / "evidence", "1" * 40)
            args = dict(operation=operation, intent_sha=intent)
            store.record_sim_acknowledgement(receipt_ref="sha256:" + "b" * 64, journal=journal, **args)
            with self.assertRaises(OSError):
                store.record_sim_acknowledgement(receipt_ref="sha256:" + "c" * 64, journal=journal, **args)
            snapshot, digest = capture_sqlite(journal)
            inspection = restore_sqlite_inspection(snapshot, digest, Path(restored), "fixture-owner")
            with self.assertRaises(ValueError):
                store.read_sim_acknowledgement(journal=inspection, **args)
            self.assertEqual(inspection.operation_status(operation)["status"], "AMBIGUOUS")

    def test_receipt_survives_restart_without_certifying_or_retrying(self):
        import hashlib
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            evidence = EvidenceStore(root / "evidence", "1" * 40)
            journal = Journal(root, "fixture-owner", create=True)
            intent = "a" * 64
            trade_ref = "sha256:" + "b" * 64
            op = journal.prepare("fixture-order-1234", intent, venue="sim")
            args = dict(operation=op, intent_sha=intent, journal=journal)
            with self.assertRaises(ValueError):
                evidence.record_sim_acknowledgement(receipt_ref=trade_ref, **args)
            self.assertTrue(journal.claim_sim_attempt(op, intent))
            first = evidence.record_sim_acknowledgement(receipt_ref=trade_ref, **args)
            self.assertEqual(evidence.record_sim_acknowledgement(receipt_ref=trade_ref, **args), first)
            stored = root / "evidence" / ("sim-ack-" + op + ".json")
            self.assertEqual(first, "sha256:" + hashlib.sha256(stored.read_bytes()).hexdigest())
            reopen = EvidenceStore(root / "evidence", "2" * 40, create=False)
            journal = Journal(root, "fixture-owner")
            entry = reopen.read_sim_acknowledgement(operation=op, intent_sha=intent, journal=journal)
            self.assertEqual(entry["provider_receipt_ref"], trade_ref)
            self.assertEqual(entry["build_sha"], "1" * 40)
            self.assertEqual(journal.operation_status(op)["status"], "AMBIGUOUS")
            self.assertFalse(journal.claim_sim_attempt(op, intent))
            with self.assertRaises(ValueError):
                reopen.read_sim_acknowledgement(operation=op, intent_sha=intent,
                                                journal=Journal(root, "foreign-scope"))
            stored.write_bytes(stored.read_bytes() + b" ")
            with self.assertRaises(ValueError):
                reopen.read_sim_acknowledgement(operation=op, intent_sha=intent, journal=journal)

    def test_interrupted_publication_never_blocks_redacted_lookup_or_enables_retry(self):
        import os
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            evidence = EvidenceStore(root / "evidence", "1" * 40)
            journal = Journal(root, "fixture-owner", create=True)
            intent = "a" * 64
            ref = "sha256:" + "b" * 64
            op = journal.prepare("fixture-order-2345", intent, venue="sim")
            self.assertTrue(journal.claim_sim_attempt(op, intent))
            args = dict(operation=op, intent_sha=intent, journal=journal)
            replace = os.replace
            def interrupted_after_publish(temp, target):
                replace(temp, target)
                raise InterruptedError("simulated interruption after rename")
            with patch("simmer_master.mcp_stdio.os.replace", interrupted_after_publish), \
                 self.assertRaises(InterruptedError):
                evidence.record_sim_acknowledgement(receipt_ref=ref, **args)
            stored = root / "evidence" / ("sim-ack-" + op + ".json")
            self.assertEqual(stored.stat().st_nlink, 1)
            reopened = EvidenceStore(root / "evidence", "1" * 40, create=False)
            self.assertEqual(reopened.read_sim_acknowledgement(**args)["provider_receipt_ref"], ref)
            self.assertEqual(journal.operation_status(op)["status"], "AMBIGUOUS")
            self.assertFalse(journal.claim_sim_attempt(op, intent))

    def test_stdio_acknowledgement_is_persisted_after_one_mocked_post(self):
        import json
        import os
        import sys

        import anyio
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from test_provider_sim_transport import order

        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            address = "agent-a"
            journal = Journal(directory, address, create=True)
            script = """
import anyio,httpx,sys
from pathlib import Path
from unittest.mock import patch
from simmer_master.execution.sim_order import ProviderSimPost, SimOrders
from simmer_master.mcp_stdio import EvidenceStore,build_server,serve
from simmer_master.rest_reads import SimmerRestReads
from simmer_master.storage.journal import Journal
from test_provider_sim_transport import order
p=Path(sys.argv[1])
j=Journal(p, "agent-a")
r=SimmerRestReads(api_key="fixture-bearer", authorised_sim_agent_id="agent-a", portfolio_enabled=True)
o=SimOrders(journal=j, pin="agent-a", api_key="fixture-bearer", permit=order(),
            identity=lambda: {"agent_id":"agent-a"}, post=ProviderSimPost())
def ack(req):
    assert req.method == "POST"
    return httpx.Response(200, json={"success":True,"venue":"sim","action":"buy","side":"yes",
       "market_id":"market-a","dry_run":False,"trade_id":"mocked-trade","cost":1.25,
       "shares_bought":2,"new_price":0.6,"fill_status":"filled"})
with patch("simmer_master.execution.sim_order._verify_provider_sim_scope"), \\
     patch("httpx.AsyncHTTPTransport",return_value=httpx.MockTransport(ack)) as transporter:
    anyio.run(serve,build_server(r, journal=j, evidence=EvidenceStore(p, "1"*40), sim_orders=o))
    assert transporter.call_count == 1
"""
            spec = StdioServerParameters(command=sys.executable, args=["-c", script, str(directory)],
                                         env={"PYTHONPATH": os.environ.get("PYTHONPATH", "")})
            args = dict(market_id="market-a", side="yes", action="buy", venue="sim",
                        dry_run=False, idempotency_key="test-key-00000001", amount="1.25")

            async def check():
                with anyio.fail_after(10):
                    async with stdio_client(spec) as (read, write):
                        async with ClientSession(read, write) as client:
                            await client.initialize()
                            first = await client.call_tool("sm_sim_order", args)
                            self.assertFalse(first.is_error, first.structured_content)
                            out = first.structured_content
                            self.assertEqual((out["status"], out["complete"]), ("pending", False))
                            self.assertIn("evidence_ref", out)
                            op = out["data"]["legs"][0]["leg_ref"]
                            repeated = await client.call_tool("sm_sim_order", args)
                            self.assertTrue(repeated.is_error)
                            self.assertEqual(repeated.structured_content["error"]["code"], "AMBIGUOUS_COMMIT")
                            self.assertEqual(journal.operation_status(op)["status"], "AMBIGUOUS")
                            stored = json.loads((directory / ("sim-ack-" + op + ".json")).read_bytes())
                            self.assertEqual(stored["provider_receipt_ref"], out["data"]["receipt_ref"])
                            self.assertNotIn("mocked-trade", json.dumps(stored))
            self.assertEqual(order().market, args["market_id"])
            anyio.run(check)


    def test_stdio_accounting_is_opt_in_and_brackets_only_one_attempt(self):
        import json
        import os
        import sys

        import anyio
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        script = """
import anyio,httpx,json,sys
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from simmer_master.execution.sim_order import Order, ProviderSimPost, SimOrders
from simmer_master.mcp_stdio import EvidenceStore,build_server,serve
from simmer_master.portfolio import PortfolioReads
from simmer_master.rest_reads import ProviderError, SimmerRestReads
from simmer_master.settlement_sim import SimClose
from simmer_master.storage.journal import Journal
p=Path(sys.argv[1])
case=sys.argv[2].removeprefix("strategy-")
grant_id=sys.argv[4]
record=json.loads(sys.argv[3])
intent=Order.parse(record)
pin="agent-a"
j=Journal(p, pin)
r=SimmerRestReads(api_key="fixture-bearer", authorised_sim_agent_id=pin, portfolio_enabled=True)
portfolio=PortfolioReads(r)
dependencies=dict(journal=j, pin=pin, api_key="fixture-bearer",
                  identity=lambda: {"agent_id":pin}, post=ProviderSimPost())
o=(SimOrders.for_strategy(**dependencies, strategy="fixture-strategy", grant_id=grant_id)
   if grant_id else SimOrders(**dependencies, permit=intent))
operations=p/"sequence.log"
def note(event):
    with operations.open("a") as f: f.write(event+"\\n")
def proj(self,path,venue):
    assert self is r and venue=="sim"
    after=bool(list(p.glob("sim-ack-*.json")))
    phase="after" if after else "before"
    note(phase+":"+path.rsplit("/",1)[1])
    if case==phase:
        raise ProviderError("UPSTREAM_UNAVAILABLE","fixture")
    pos=2 if after and case!="sell" else 2 if not after and case=="sell" else 0
    return pin, ({"sim":{"balance":10 if not after else Decimal("8.75")}} if path.endswith("portfolio")
                 else {"positions":[{"venue":"sim","market_id":intent.market,"agent_id":pin,
                                     "shares_yes":pos,"shares_no":0,
                                     "resolves_at":"2029-02-13T23:30:00"}]})
def history(self, **filters):
    assert self is r and filters["venue"]=="sim" and filters["market_id"]==intent.market
    note("history")
    return pin, {"trades":[dict(venue="sim",agent_id=pin,id="mocked-trade",
        market_id=intent.market,side="yes",action=intent.action,shares=2 if case=="buy" else Decimal("1.25"),
        cost=Decimal("1.25"),created_at=stamp)],"total_count":1}
def ack(req):
    global stamp
    from datetime import datetime, timezone
    stamp=datetime.now(timezone.utc).isoformat().replace("+00:00","Z")
    assert req.method=="POST"
    wire=json.loads(req.content)
    assert wire["venue"]=="sim" and wire["action"]==intent.action
    assert len(list(p.glob("*-before-provider.json"))) == 1
    assert not list(p.glob("sim-ack-*.json"))
    note("post")
    if case=="timeout":
        raise httpx.ReadTimeout("fixture timeout private body", request=req)
    if case in ("post-403", "post-429"):
        return httpx.Response(int(case[5:]), headers={"Retry-After":"17"},
                              json={"detail":"fixture private response"})
    qty={"shares_bought":2,"cost":1.25} if intent.action=="buy" else {"shares_sold":1.25}
    scope={} if case in ("buy", "sell") else {"venue":"sim","action":intent.action,"dry_run":False}
    return httpx.Response(200,json={"success":True,"side":"yes",
       "market_id":intent.market,"trade_id":"mocked-trade","new_price":0.6,
       "fill_status":None,**scope,**qty})
with patch("simmer_master.execution.sim_order._verify_provider_sim_scope") as preflight, \\
     patch.object(SimmerRestReads,"_read_explicit_sim_trades",history), \\
     patch.object(SimmerRestReads,"_read_explicit_sim_projection",proj), \\
     patch("httpx.AsyncHTTPTransport",return_value=httpx.MockTransport(ack)):
    closing=SimClose(portfolio,o) if case=="sell" else None
    if case=="paused":
        preflight.side_effect=[None,ProviderError("BLOCKED_AUTHORIZATION","pause",phase="local_preflight")]
    gate = None
    if grant_id:
        from time import time
        from simmer_master.mcp.admin import AdminStore, OperationalGate, Principal
        store = AdminStore(p/"admin.sqlite")
        owner, client = Principal("fixture-owner", "owner"), Principal("fixture-client", "operator")
        gate = OperationalGate(store, client, account=pin, agent=pin, strategy="fixture-strategy")
        tool = "sm_sim_order" if case == "buy" else "sm_sim_close_position"
        store.confirm(owner, store.propose(owner, "issue", scope=dict(gate.scope, tool=tool), expires=int(time())+90))
    anyio.run(serve,build_server(r, journal=j, evidence=EvidenceStore(p, "1"*40), sim_orders=o,
                                portfolio=portfolio,sim_close=closing,sim_accounting_enabled=True,local_admin_gate=gate))
"""
        from simmer_master.portfolio import safe_position_ref
        market = "210bc615-3469-492a-be72-234d2ea660db"
        from time import time
        for variant in ("buy", "sell", "before", "after", "paused", "timeout",
                        "post-403", "post-429", "strategy-buy", "strategy-sell"):
            with self.subTest(case=variant), TemporaryDirectory() as tmp:
                directory = Path(tmp)
                journal = Journal(directory, "agent-a", create=True)
                case = variant.removeprefix("strategy-")
                buy = case != "sell"
                grant_id = ""
                if variant != case:
                    now = int(time())
                    grant_id = journal.issue_sim_strategy_grant(
                        agent="agent-a", strategy="fixture-strategy", market=market, side="yes",
                        max_buy_sim="2" if buy else None, max_sell_shares=None if buy else "2",
                        starts_at=now - 10, expires_at=now + 60,
                    )
                args = dict(market_id=market, side="yes", action="buy" if buy else "sell", venue="sim",
                            dry_run=False, idempotency_key="test-key-00000001",
                            **({"amount":"1.25"} if buy else {"shares":"1.25"}))
                tool = "sm_sim_order" if buy else "sm_sim_close_position"
                params = args if buy else dict(position_ref=safe_position_ref("agent-a", market, "yes"),
                    venue="sim", dry_run=False, idempotency_key=args["idempotency_key"],
                    close_all=False, shares="1.25")
                spec = StdioServerParameters(command=sys.executable,
                    args=["-c", script, str(directory), variant, json.dumps(args), grant_id],
                    env={"PYTHONPATH": os.environ.get("PYTHONPATH", "")})

                async def check():
                    with anyio.fail_after(10):
                        async with stdio_client(spec) as (read, write):
                            async with ClientSession(read, write) as client:
                                await client.initialize()
                                first = await client.call_tool(tool, params)
                                if case in ("before", "paused", "timeout", "post-403", "post-429"):
                                    self.assertTrue(first.is_error, first.structured_content)
                                    if case in ("timeout", "post-403", "post-429"):
                                        error = first.structured_content["error"]
                                        self.assertEqual(error["code"], "AMBIGUOUS_COMMIT")
                                        self.assertNotIn("retry_after_ms", error)
                                        self.assertNotIn("fixture private response", first.model_dump_json())
                                        self.assertNotIn("fixture timeout private body", first.model_dump_json())
                                        expected_http = (f"Provider HTTP status: {case[5:]}."
                                                         if case.startswith("post-") else None)
                                        if expected_http is None:
                                            self.assertNotIn("Provider HTTP status", error["message"])
                                        else:
                                            self.assertIn(expected_http, error["message"])
                                else:
                                    self.assertFalse(first.is_error, first.structured_content)
                                    self.assertEqual(first.structured_content["status"], "pending")
                                    self.assertIn("evidence_ref", first.structured_content)
                                    self.assertNotIn("mocked-trade", first.model_dump_json())
                                    if case in ("buy", "sell"):
                                        expected_status = "matched" if buy else "mismatch"
                                        self.assertIn("SIM ledger position: " + expected_status,
                                                      first.structured_content["warnings"])
                                if grant_id and buy:
                                    self.assertTrue(journal.revoke_sim_strategy_grant(grant_id))
                                    second = await client.call_tool(
                                        tool, dict(params, idempotency_key="test-key-00000002"))
                                    self.assertEqual(second.structured_content["error"]["code"], "BLOCKED_AUTHORIZATION")
                                elif case in ("buy", "after", "timeout", "post-403", "post-429"):
                                    repeat = await client.call_tool(tool, params)
                                    self.assertEqual(repeat.structured_content["error"]["code"], "AMBIGUOUS_COMMIT")
                                    self.assertNotIn("Provider HTTP status",
                                                     repeat.structured_content["error"]["message"])
                                    self.assertNotIn("retry_after_ms", repeat.structured_content["error"])
                anyio.run(check)
                seq = directory / "sequence.log"
                observed = seq.read_text().splitlines() if seq.exists() else []
                expected = {
                    "paused": [],
                    "before": ["before:portfolio"],
                    "timeout": ["before:portfolio", "before:positions", "post"],
                    "post-403": ["before:portfolio", "before:positions", "post"],
                    "post-429": ["before:portfolio", "before:positions", "post"],
                    "after": ["before:portfolio", "before:positions", "post", "after:portfolio"],
                }.get(case, (["before:positions"] if case=="sell" else []) +
                    ["before:portfolio", "before:positions", "post", "after:portfolio", "after:positions", "history"])
                self.assertEqual(observed, expected)
                self.assertEqual(len(list(directory.glob("sim-ack-*.json"))), int(case in ("buy", "sell", "after")))
                self.assertEqual(len(list(directory.glob("*-after-provider.json"))), int(case in ("buy", "sell")))
                paired = list(directory.glob("sim-accounting-index-*-provider.json"))
                self.assertEqual(len(paired), int(case in ("buy", "sell")))
                if paired:
                    from simmer_master.execution.sim_order import Order
                    from stat import S_IMODE
                    index = json.loads(paired[0].read_bytes())
                    self.assertEqual(S_IMODE(paired[0].stat().st_mode), 0o600)
                    self.assertEqual(set(index), {"schema", "operation", "intent_sha256",
                        "journal_scope_sha256", "fixture", "ack_ref", "before_ref", "after_ref"})
                    recovery = EvidenceStore(directory, "2" * 40, create=False)
                    custody = dict(operation=index["operation"], intent=Order.parse(args),
                                   journal=Journal(directory, "agent-a"), pin="agent-a", fixture=False)
                    pair = recovery.reopen_indexed_sim_accounting(**custody)
                    self.assertEqual(len(pair), 2)
                    # 102-B: the pre-claim observation is bound in the journal.
                    self.assertEqual(Journal(directory, "agent-a").sim_reconciliation_inputs(
                        index["operation"], index["intent_sha256"])["before_ref"], index["before_ref"])
                    with self.assertRaises(FileNotFoundError):
                        recovery.reopen_indexed_sim_accounting(**dict(custody, fixture=True))
                    from simmer_master.mcp.registry import canonical
                    original = paired[0].read_bytes()
                    for changed in (dict(index, ack_ref="sha256:" + "f"*64), dict(index, fixture=0)):
                        paired[0].write_bytes((canonical(changed) + "\n").encode())
                        with self.assertRaisesRegex(ValueError, "index binding mismatch"):
                            recovery.reopen_indexed_sim_accounting(**custody)
                    paired[0].write_bytes(original)
                    before = directory / ("sim-accounting-" + index["operation"] + "-before-provider.json")
                    before.write_bytes(before.read_bytes() + b" ")
                    with self.assertRaisesRegex(ValueError, "hash mismatch"):
                        recovery.reopen_indexed_sim_accounting(**custody)



class ProviderHistoryCorrelation(unittest.TestCase):
    def setUp(self):
        import hashlib
        from pr07_portfolio_runtime_test import Fixture, PIN, TRADE
        from simmer_master.execution.sim_order import Order, ref

        root = Path(self.enterContext(TemporaryDirectory()))
        self.evidence = EvidenceStore(root / "evidence", "1" * 40)
        self.journal = Journal(root, PIN, create=True)
        self.market = "210bc615-3469-492a-be72-234d2ea660db"
        self.intent = Order(self.market, "yes", "sell", "2.5", "fixture-key-0001", False)
        intent_sha = hashlib.sha256(self.intent.wire()).hexdigest()
        self.op = self.journal.prepare(self.intent.key, intent_sha, venue="sim")
        self.journal.claim_sim_attempt(self.op, intent_sha)
        self.evidence.record_sim_acknowledgement(operation=self.op, intent_sha=intent_sha,
            receipt_ref=ref(b"simmer-sim-trade:trade-1"), journal=self.journal)
        self.f = Fixture()
        self.row = dict(TRADE, market_id=self.market)
        self.ledger([self.row])
        self.window = {"since": "2025-12-31T23:59:00Z", "until": "2026-01-01T00:01:00Z"}

    def ledger(self, rows, total=None):
        self.f.payloads["/api/sdk/trades"] = {"trades": rows, "total_count": len(rows) if total is None else total}

    def observe(self, **overrides):
        args = dict(operation=self.op, intent=self.intent, journal=self.journal,
                    portfolio=self.f.portfolio, **self.window)
        args.update(overrides)
        return self.evidence.observe_sim_trade_reference(**args)

    def test_exact_hash_uses_only_two_scoped_gets_and_does_not_promote(self):
        before = self.journal.operation_status(self.op)
        self.assertEqual(self.observe(), "matching_trade_reference")
        self.assertEqual(before, self.journal.operation_status(self.op))
        self.assertEqual(self.f.calls, [("/api/sdk/agents/me", {}), ("/api/sdk/trades",
            {"agent_id": [self.row["agent_id"]], "venue": ["sim"], "limit": ["50"], "offset": ["0"],
             "market_id": [self.market], **{k:[v] for k,v in self.window.items()}})])

    def test_identical_trade_details_do_not_substitute_for_reference(self):
        self.ledger([dict(self.row, id="unrelated-trade")])
        self.assertEqual(self.observe(), "not_observed_in_window")
        self.ledger([], total=51)
        self.assertEqual(self.observe(), "history_page_incomplete")

    def test_wrong_side_action_or_quantity_and_missing_quantity(self):
        for changes in ({"side": "no"}, {"action": "buy"}, {"shares": 2.500001}, {"shares": 0}):
            self.ledger([dict(self.row, **changes)])
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.observe()
        self.ledger([dict(self.row, shares=None)])
        self.assertEqual(self.observe(), "insufficient_history_quantity")

    def test_agent_venue_window_and_duplicate_rows_are_refused(self):
        for rows in ([dict(self.row, agent_id="other-agent")], [dict(self.row, venue="polymarket")],
                     [dict(self.row, created_at="2026-01-01T00:01:00.000000001Z")], [self.row, self.row]):
            self.ledger(rows)
            with self.subTest(rows=rows), self.assertRaises(ProviderError):
                self.observe()

    def test_missing_receipt_bad_scope_and_open_window_make_no_requests(self):
        from dataclasses import replace
        for changes, error in (({"since": None, "until": None}, ValueError),
                               ({"intent": replace(self.intent, dry_run=True)}, ValueError),
                               ({"intent": replace(self.intent, side="no")}, ValueError),
                               ({"operation": "op_" + "a" * 32}, OSError)):
            with self.subTest(changes=changes), self.assertRaises(error):
                self.observe(**changes)
        self.f.reads._sim_pin = "other-agent"
        with self.assertRaises(ValueError):
            self.observe()
        self.assertEqual(self.f.calls, [])


class ProviderAccountingArithmetic(unittest.TestCase):
    def setUp(self):
        from simmer_master.settlement_sim import SimAccountingSnapshot, SimExecutionAmounts
        from simmer_master.sim_monetary_units import Amount, Denomination, Unit

        self.scope = "a" * 64
        self.position = "simpos_" + "b" * 64
        self.sim = lambda x: Amount.from_decimal(x, Denomination(Unit.SIM))
        self.shares = lambda x: Amount.from_decimal(x, Denomination(Unit.OUTCOME_SHARES, self.position))
        self.snapshot = lambda balance, holding: SimAccountingSnapshot(self.scope, self.position,
            None if balance is None else self.sim(balance), None if holding is None else self.shares(holding))
        self.fill = lambda action, fee: SimExecutionAmounts(self.scope, self.position, action,
            self.shares("2.5"), self.sim("1.234567890123456789"), None if fee is None else self.sim(fee))

    def test_exact_buy_under_reduced_decimal_precision(self):
        from decimal import localcontext
        from simmer_master.settlement_sim import SimAccountingCheck, compare_sim_accounting

        with localcontext() as ctx:
            ctx.prec = 3
            actual = compare_sim_accounting(self.snapshot("10000", "0"),
                self.snapshot("9988.765432109876543211", "2.5"), self.fill("buy", "10"))
        self.assertEqual(actual, SimAccountingCheck(True, True))

    def test_partial_sell_and_subsequent_zero_holding(self):
        from simmer_master.settlement_sim import SimAccountingCheck, compare_sim_accounting

        fill = self.fill("sell", "0.234567890123456789")
        self.assertEqual(compare_sim_accounting(self.snapshot("10000", "5"), self.snapshot("10001", "2.5"), fill),
                         SimAccountingCheck(True, True))
        self.assertEqual(compare_sim_accounting(self.snapshot("10001", "2.5"), self.snapshot("10002", "0"), fill),
                         SimAccountingCheck(True, True))

    def test_unknown_fee_and_missing_position_are_not_zero(self):
        from simmer_master.settlement_sim import SimAccountingCheck, compare_sim_accounting

        self.assertEqual(compare_sim_accounting(self.snapshot("10", "2.5"),
            self.snapshot("11.234567890123456789", None), self.fill("sell", None)),
            SimAccountingCheck(None, None))
        self.assertEqual(compare_sim_accounting(self.snapshot("10", "2.5"),
            self.snapshot("11.234567890123456789", "0"), self.fill("sell", "0")),
            SimAccountingCheck(True, True))

    def test_mismatch_and_cross_denomination_do_not_pass(self):
        from dataclasses import replace
        from simmer_master.settlement_sim import SimAccountingCheck, compare_sim_accounting
        from simmer_master.sim_monetary_units import Amount, Denomination, Unit

        before, after = self.snapshot("10", "2.5"), self.snapshot("11.1", "0.1")
        fill = self.fill("sell", "0")
        self.assertEqual(compare_sim_accounting(before, after, fill), SimAccountingCheck(False, False))
        for wrong in (replace(fill, scope_sha256="b" * 64),
                      replace(fill, gross=Amount.from_decimal("1", Denomination(Unit.PUSD))),
                      replace(fill, quantity=Amount.from_decimal("2.5", Denomination(Unit.OUTCOME_SHARES, "other")))):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                compare_sim_accounting(before, after, wrong)


class ProviderAccountingObservation(unittest.TestCase):
    def setUp(self):
        from datetime import datetime, timedelta, timezone
        from pr07_portfolio_runtime_test import Fixture, PIN
        from simmer_master.execution.sim_order import Order

        self.f = Fixture()
        self.market = "210bc615-3469-492a-be72-234d2ea660db"
        self.intent = Order(self.market, "no", "buy", "2.5", "fixture-key-0001", False)
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.journal = Journal(self.root, PIN, create=True)
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.clock = iter(self.now + timedelta(seconds=i) for i in range(10))
        self.f.portfolio.clock = lambda: next(self.clock)
        self.pos = dict(market_id=self.market, venue="sim", shares_yes=4.5, shares_no=0, agent_id=PIN)
        self.f.payloads["/api/sdk/positions"] = {"positions": [self.pos]}

    def observe(self):
        from simmer_master.settlement_sim import observe_sim_accounting
        return observe_sim_accounting(self.f.portfolio, intent=self.intent, journal=self.journal)

    def test_scoped_non_atomic_observation_is_redacted_and_preserves_explicit_zero(self):
        import hashlib
        r = self.observe()
        self.assertTrue(r.fixture)
        self.assertEqual(r.intent_sha256, hashlib.sha256(self.intent.wire()).hexdigest())
        self.assertEqual(r.snapshot.holding.wire()["numerator"], "0")
        self.assertEqual(r.snapshot.balance.wire()["unit"], "SIM")
        self.assertLess(r.started_utc, r.balance_read_utc)
        self.assertLess(r.balance_read_utc, r.position_read_utc)
        self.assertEqual(self.f.calls, [("/api/sdk/agents/me", {}), ("/api/sdk/portfolio", {"venue": ["sim"]}),
            ("/api/sdk/agents/me", {}), ("/api/sdk/positions", {"venue": ["sim"], "status": ["active"]})])

    def test_an_expiry_without_offset_does_not_hide_the_holding(self):
        self.f.payloads["/api/sdk/positions"] = {"positions": [dict(self.pos, resolves_at="2029-02-13T23:30:00")]}
        self.intent = type(self.intent)(self.market, "yes", "buy", "2.5", "fixture-key-0001", False)
        self.assertEqual(str(self.observe().snapshot.holding.value), "9/2")

    def test_no_position_or_balance_are_unknown(self):
        self.f.payloads["/api/sdk/positions"] = {"positions": []}
        self.f.payloads["/api/sdk/portfolio"] = {"sim": {}}
        r = self.observe()
        self.assertIsNone(r.snapshot.holding)
        self.assertIsNone(r.snapshot.balance)

    def test_mixed_or_unknown_owner_not_accepted(self):
        for row in (dict(self.pos, agent_id="other"), dict(self.pos, agent_id=None),
                    dict(self.pos, venue="polymarket")):
            with self.subTest(row=row), self.assertRaises(ProviderError):
                self.f.payloads["/api/sdk/positions"] = {"positions": [row]}
                self.observe()

    def test_other_scope_or_naive_clock_does_not_read_network(self):
        from datetime import datetime
        self.f.reads._sim_pin = "other"
        with self.assertRaises(ValueError):
            self.observe()
        self.assertEqual(self.f.calls, [])
        self.f.reads._sim_pin = self.pos["agent_id"]
        self.f.portfolio.clock = lambda: datetime(2026, 1, 1)
        with self.assertRaises(ValueError):
            self.observe()
        self.assertEqual(self.f.calls, [])

    def test_accounting_phase_separates_prepared_and_acknowledged_attempt(self):
        import hashlib
        import json

        digest = hashlib.sha256(self.intent.wire()).hexdigest()
        op = self.journal.prepare(self.intent.key, digest, venue="sim")
        store = EvidenceStore(self.root, "1" * 40)

        def capture(phase):
            return store.capture_sim_accounting(phase=phase, operation=op, intent=self.intent,
                                                journal=self.journal, portfolio=self.f.portfolio)
        for kwargs in ({"phase":"after"}, {"phase":"unknown"}):
            with self.assertRaises(ValueError):
                capture(**kwargs)
        before, before_ref = capture("before")
        self.assertTrue(before.fixture)
        self.assertTrue(self.journal.claim_sim_attempt(op, digest))
        with self.assertRaises(ValueError):
            capture("before")
        with self.assertRaises(FileNotFoundError):
            capture("after")
        store.record_sim_acknowledgement(operation=op, intent_sha=digest,
                                         receipt_ref="sha256:" + "a" * 64, journal=self.journal)
        after, after_ref = capture("after")
        self.assertLess(before.position_read_utc, after.started_utc)
        self.assertNotEqual(before_ref, after_ref)
        reopened = EvidenceStore(self.root, "2" * 40, create=False)

        def read(reference, phase="after", fixture=True):
            return reopened.read_sim_accounting(phase=phase, operation=op, intent=self.intent,
                journal=Journal(self.root, self.pos["agent_id"]), fixture=fixture, receipt_ref=reference)
        def pair(first=before_ref, second=after_ref, **changes):
            kwargs = dict(operation=op, intent=self.intent, journal=self.journal,
                pin=self.pos["agent_id"], fixture=True, before_ref=first, after_ref=second)
            kwargs.update(changes)
            return reopened.read_sim_accounting_pair(**kwargs)
        self.assertEqual(pair(), (before, after))
        for args in ((after_ref, before_ref), (before_ref, before_ref)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                pair(*args)
        with self.assertRaises(ValueError):
            pair(pin="different-agent")
        record = read(after_ref)
        self.assertEqual(record["evidence_class"], "local_sim_accounting_fixture")
        self.assertEqual(record["build_sha"], "1" * 40)
        self.assertEqual(record["balance"], after.snapshot.balance.wire())
        self.assertEqual(record["holding"], after.snapshot.holding.wire())
        self.assertEqual(read(before_ref, "before")["holding"], before.snapshot.holding.wire())
        file = self.root / f"sim-accounting-{op}-after-fixture.json"
        self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileNotFoundError):
            read(after_ref, fixture=False)
        with self.assertRaises(ValueError):
            read(before_ref)
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            capture("after")
        self.assertEqual(read(after_ref), record)
        record["holding"] = None
        file.write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            read(after_ref)
        self.assertEqual(self.journal.operation_status(op)["status"], "AMBIGUOUS")

    def test_accounting_rejects_attempt_consumed_during_reads(self):
        import hashlib
        from simmer_master.settlement_sim import observe_sim_accounting

        digest = hashlib.sha256(self.intent.wire()).hexdigest()
        op = self.journal.prepare(self.intent.key, digest, venue="sim")

        def during(*args, **kwargs):
            result = observe_sim_accounting(*args, **kwargs)
            self.assertTrue(self.journal.claim_sim_attempt(op, digest))
            return result
        store = EvidenceStore(self.root, "1" * 40)
        with patch("simmer_master.mcp_stdio.observe_sim_accounting", side_effect=during):
            with self.assertRaises(ValueError):
                store.capture_sim_accounting(phase="before", operation=op, intent=self.intent,
                                             journal=self.journal, portfolio=self.f.portfolio)
        self.assertFalse(list(self.root.glob("*.json")))

    def test_accounting_rejects_wrong_durable_intent_before_provider(self):
        op = self.journal.prepare(self.intent.key, "b" * 64, venue="sim")
        store = EvidenceStore(self.root, "1" * 40)
        with self.assertRaises(ValueError):
            store.capture_sim_accounting(phase="before", operation=op, intent=self.intent,
                                         journal=self.journal, portfolio=self.f.portfolio)
        self.assertEqual(self.f.calls, [])

    def test_accounting_reopens_in_fresh_process_and_refuses_symlink(self):
        import hashlib
        import os
        import subprocess
        import sys

        digest = hashlib.sha256(self.intent.wire()).hexdigest()
        op = self.journal.prepare(self.intent.key, digest, venue="sim")
        store = EvidenceStore(self.root, "1" * 40)
        _, ref = store.capture_sim_accounting(phase="before", operation=op, intent=self.intent,
            journal=self.journal, portfolio=self.f.portfolio)
        script = """
import sys
from pathlib import Path
from simmer_master.execution.sim_order import Order
from simmer_master.mcp_stdio import EvidenceStore
from simmer_master.storage.journal import Journal
root, pin, market, op, ref = sys.argv[1:]
intent = Order(market, "no", "buy", "2.5", "fixture-key-0001", False)
record = EvidenceStore(Path(root), "2" * 40, create=False).read_sim_accounting(
    phase="before", operation=op, intent=intent, journal=Journal(root, pin),
    fixture=True, receipt_ref=ref)
assert record["holding"]["numerator"] == "0"
assert record["balance"]["unit"] == "SIM"
assert record["build_sha"] == "1" * 40
"""
        result = subprocess.run([sys.executable, "-B", "-c", script, str(self.root),
            self.pos["agent_id"], self.market, op, ref],
            env=os.environ.copy(), capture_output=True, timeout=12, check=False)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        file = self.root / f"sim-accounting-{op}-before-fixture.json"
        moved = self.root / "moved.json"
        file.rename(moved)
        file.symlink_to(moved.name)
        with self.assertRaises(OSError):
            store.read_sim_accounting(phase="before", operation=op, intent=self.intent,
                journal=self.journal, fixture=True, receipt_ref=ref)


    def test_pair_rejects_wrong_scope_amount_and_chronology_even_with_matching_hash(self):
        import hashlib
        import json
        from simmer_master.mcp.registry import canonical

        digest = hashlib.sha256(self.intent.wire()).hexdigest()
        op = self.journal.prepare(self.intent.key, digest, venue="sim")
        store = EvidenceStore(self.root, "1" * 40)
        def capture(phase):
            return store.capture_sim_accounting(phase=phase, operation=op, intent=self.intent,
                journal=self.journal, portfolio=self.f.portfolio)
        _, before_ref = capture("before")
        self.assertTrue(self.journal.claim_sim_attempt(op, digest))
        store.record_sim_acknowledgement(operation=op, intent_sha=digest,
            receipt_ref="sha256:" + "a" * 64, journal=self.journal)
        _, after_ref = capture("after")
        path = self.root / f"sim-accounting-{op}-after-fixture.json"
        original = json.loads(path.read_bytes())
        for data in (
            dict(original, position_ref="simpos_" + "0" * 64),
            dict(original, holding=dict(original["holding"], unit="SIM", scope=None)),
            dict(original, balance=dict(original["balance"], numerator="2", denominator="3")),
            dict(original, bounds_utc=[self.now.isoformat()] * 3),
            dict(original, bounds_utc=list(reversed(original["bounds_utc"]))),
        ):
            with self.subTest(fields=[key for key in data if data[key] != original[key]]):
                wire = (canonical(data) + "\n").encode()
                path.write_bytes(wire)
                ref = "sha256:" + hashlib.sha256(wire).hexdigest()
                with self.assertRaises(ValueError):
                    store.read_sim_accounting_pair(operation=op, intent=self.intent, journal=self.journal,
                        pin=self.pos["agent_id"], fixture=True, before_ref=before_ref, after_ref=ref)
        self.assertEqual(self.journal.operation_status(op)["status"], "AMBIGUOUS")

    def test_sell_distinguishes_residual_explicit_zero_and_missing_position(self):
        from datetime import timedelta
        import hashlib
        from pr07_portfolio_runtime_test import TRADE
        from simmer_master.execution.sim_order import Order, ref

        from simmer_master.mcp_stdio import _sim_accounting_warning

        for final, sold, expected_match, expected_zero, warning in (
            (0.000000000001, 4.499999999999, True, False,
             "matched (nonzero residual in post-SELL position snapshot)"),
            (0, 4.5, True, True, "matched (explicit zero in post-SELL position snapshot)"),
            (None, 4.5, None, None, "not_comparable"),
            (0, 4.499999999999, False, None, "mismatch"),
            (0, None, None, None, "not_comparable"),
        ):
            with self.subTest(final=final, sold=sold):
                f = type(self.f)()
                ticks = iter(self.now + timedelta(seconds=i) for i in range(6))
                f.portfolio.clock = lambda: next(ticks)
                f.payloads["/api/sdk/positions"] = {"positions": [dict(self.pos)]}
                with TemporaryDirectory() as directory:
                    root = Path(directory)
                    journal = Journal(root, self.pos["agent_id"], create=True)
                    store = EvidenceStore(root, "1" * 40)
                    intent = Order(self.market, "yes", "sell", "4.5", "fixture-close-0001", False)
                    digest = hashlib.sha256(intent.wire()).hexdigest()
                    op = journal.prepare(intent.key, digest, venue="sim")
                    context = dict(operation=op, intent=intent, journal=journal,
                                   portfolio=f.portfolio)
                    _, before = store.capture_sim_accounting(phase="before", **context)
                    self.assertTrue(journal.claim_sim_attempt(op, digest))
                    store.record_sim_acknowledgement(operation=op, intent_sha=digest,
                        receipt_ref=ref(b"simmer-sim-trade:trade-1"), journal=journal)
                    positions = [] if final is None else [dict(self.pos, shares_yes=final)]
                    f.payloads["/api/sdk/positions"] = {"positions": positions}
                    _, after = store.capture_sim_accounting(phase="after", **context)
                    f.payloads["/api/sdk/trades"] = {"total_count":1, "trades":[
                        dict(TRADE, market_id=self.market, shares=sold, cost=1.5, fee_rate_bps=0,
                             created_at="2026-01-01T00:00:02.500000001Z")]}
                    f.calls.clear()
                    result = store.compare_sim_trade_observations(**context, fixture=True,
                        before_ref=before, after_ref=after,
                        since="2026-01-01T00:00:00Z", until="2026-01-01T00:00:10Z")
                    self.assertIs(result["position_matches"], expected_match)
                    self.assertIs(result["position_zero_observed"], expected_zero)
                    self.assertEqual(_sim_accounting_warning(result), "SIM ledger position: " + warning)
                    self.assertIsNone(result["balance_matches"])
                    self.assertEqual([x[0] for x in f.calls], ["/api/sdk/agents/me", "/api/sdk/trades"])
                    self.assertEqual(journal.operation_status(op)["status"], "AMBIGUOUS")

    def test_comparison_uses_correlated_shares_but_does_not_infer_cost_or_fees(self):
        import hashlib
        from pr07_portfolio_runtime_test import TRADE
        from simmer_master.execution.sim_order import ref

        digest = hashlib.sha256(self.intent.wire()).hexdigest()
        op = self.journal.prepare(self.intent.key, digest, venue="sim")
        store = EvidenceStore(self.root, "1" * 40)

        def capture(phase):
            return store.capture_sim_accounting(phase=phase, operation=op, intent=self.intent,
                journal=self.journal, portfolio=self.f.portfolio)
        _, before_ref = capture("before")
        self.assertTrue(self.journal.claim_sim_attempt(op, digest))
        store.record_sim_acknowledgement(operation=op, intent_sha=digest,
            receipt_ref=ref(b"simmer-sim-trade:trade-1"), journal=self.journal)
        self.pos["shares_no"] = 2.5
        _, after_ref = capture("after")
        self.f.calls.clear()
        history = dict(TRADE, market_id=self.market, side="no", action="buy",
                       shares=2.5, cost=80, fee_rate_bps=0,
                       created_at="2026-01-01T00:00:02.500000001Z")

        reopened = EvidenceStore(self.root, "2" * 40, create=False)

        def compare(indexed=False, **changes):
            opts = dict(operation=op, intent=self.intent, journal=self.journal, portfolio=self.f.portfolio,
                        fixture=True, since="2026-01-01T00:00:00Z", until="2026-01-01T00:00:10Z")
            opts.update(changes)
            if indexed:
                return reopened.compare_indexed_sim_trade_observations(**opts)
            return store.compare_sim_trade_observations(
                before_ref=before_ref, after_ref=after_ref, **opts)

        with self.assertRaises(FileNotFoundError):
            compare(indexed=True)
        store.index_sim_accounting_pair(operation=op, intent=self.intent, journal=self.journal,
            pin=self.pos["agent_id"], fixture=True, before_ref=before_ref, after_ref=after_ref)
        for indexed in (False, True):
            for changes in ({"fixture": False}, {"since": "2026-01-01T00:00:03Z"},
                            {"until": "2026-01-01T00:00:03Z"},
                            {"since": "2026-01-01T00:00:02Z"}):
                with self.assertRaises(ValueError):
                    compare(indexed=indexed, **changes)
        self.assertEqual(self.f.calls, [])
        for changes, history_status, between, position in (
            ({}, "matching_trade_reference", True, True),
            ({"shares": 1.5}, "matching_trade_reference", True, False),
            ({"shares": None}, "insufficient_history_quantity", True, None),
            ({"id": "unrelated"}, "not_observed_in_window", None, None),
            ({"created_at": "2026-01-01T00:00:01.999999999Z"}, "matching_trade_reference", False, None),
            ({"created_at": "2026-01-01T00:00:03.000000001Z"}, "matching_trade_reference", False, None),
        ):
            with self.subTest(changes=changes):
                self.f.calls.clear()
                self.f.payloads["/api/sdk/trades"] = {"trades":[dict(history, **changes)], "total_count":1}
                for indexed in (False, True):
                    self.f.calls.clear()
                    self.assertEqual(compare(indexed=indexed), {"history_status":history_status,
                        "timestamp_between_local_reads":between, "position_matches":position,
                        "position_comparison_status":"compared" if position is not None else "not_comparable",
                        "position_zero_observed":None, "balance_matches":None, "fixture":True})
                    self.assertEqual([x[0] for x in self.f.calls], ["/api/sdk/agents/me", "/api/sdk/trades"])
                    self.assertEqual(self.journal.operation_status(op)["status"], "AMBIGUOUS")
        for records, total, expected in (
            ([history, dict(history, id="another-trade", action="sell")],
             2, "competing_position_trades"),
            ([history, dict(history, id="after-start", action="sell",
                            created_at="2026-01-01T00:00:03.000000001Z")],
             2, "competing_position_trades"),
            ([history, dict(history, id="before-read-completed", action="sell",
                            created_at="2026-01-01T00:00:01.999999999Z")],
             2, "competing_position_trades"),
            ([history], 2, "history_page_incomplete"),
        ):
            self.f.payloads["/api/sdk/trades"] = {"trades": records, "total_count": total}
            self.f.calls.clear()
            # Each scenario is a separate observation window for the fixture's budget.
            from collections import defaultdict, deque
            with patch.object(self.f.portfolio.client, "_requests", defaultdict(deque)):
                got = compare(indexed=True)
            self.assertEqual(got["history_status"], "history_page_incomplete"
                             if expected == "history_page_incomplete"
                             else "matching_trade_reference")
            self.assertIsNone(got["position_matches"])
            self.assertEqual(got["position_comparison_status"], expected)
            self.assertIsNone(got["balance_matches"])
            self.assertEqual([x[0] for x in self.f.calls], ["/api/sdk/agents/me", "/api/sdk/trades"])
            self.assertEqual(self.journal.operation_status(op)["status"], "AMBIGUOUS")
        self.f.calls.clear()
        before = self.root / f"sim-accounting-{op}-before-fixture.json"
        before.write_bytes(before.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            compare(indexed=True)
        self.assertEqual(self.f.calls, [])
        self.assertEqual(self.journal.operation_status(op)["status"], "AMBIGUOUS")
