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
                                identity=None, permit=None, post=ProviderSimPost())
            reads = SimmerRestReads("fixture-bearer", authorised_sim_agent_id="fixture-owner",
                                    portfolio_enabled=True)
            with patch.object(SimmerRestReads, "_get", side_effect=AssertionError("unexpected read")), \
                 patch("httpx.AsyncHTTPTransport", side_effect=AssertionError("unexpected write")):
                with self.assertRaises(ProviderError) as denied:
                    build_server(reads, evidence=evidence, journal=journal, sim_orders=adapter)
                self.assertEqual(denied.exception.code, "BLOCKED_AUTHORIZATION")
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
                    "--journal-dir", str(jdir), "--sim-provider-intent-file", str(file)]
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
            orders = kwargs["sim_orders"]
            self.assertIs(type(orders.post), ProviderSimPost)
            self.assertIs(kwargs["sim_close"].orders, orders)
            self.assertEqual((orders.permit.side, orders.permit.quantity), ("no", "1.25"))
            self.assertEqual(preflight.call_count, 2)
            run.assert_called_once()

            file.chmod(0o644)
            with patch.object(sys, "argv", argv), patch.dict(os.environ, env, clear=True), \
                 patch("simmer_master.mcp_stdio.build_server") as build, self.assertRaises(SystemExit) as exc:
                main()
            self.assertEqual(exc.exception.code, 2)
            build.assert_not_called()
