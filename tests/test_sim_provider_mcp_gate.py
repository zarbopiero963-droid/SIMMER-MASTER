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
