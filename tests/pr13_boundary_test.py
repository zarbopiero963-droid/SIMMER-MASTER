"""Financial boundary runtime tests; local only with synthetic names."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import anyio
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from unittest.mock import patch

from simmer_master.financial_policy import FinancialBoundaryError,registered_financial_names
from simmer_master.mcp_stdio import build_server
from simmer_master.rest_reads import ProviderError,SimmerRestReads


class FinanceRuntime(unittest.TestCase):
    def test_configuration_refuses_before_creating_evidence(self):
        for flag in ("WALLET_PRIVATE_KEY","SIMMER_MASTER_ENABLE_LIVE","SIMMER_MASTER_ENABLE_BROADCAST"):
            with self.subTest(flag=flag),tempfile.TemporaryDirectory() as work:
                ev=Path(work)/"must-not-be-created"
                env={k:v for k,v in os.environ.items() if k in {"PYTHONPATH","PATH"}}
                env[flag]="fixture-do-not-render"
                result=subprocess.run([sys.executable,"-m","simmer_master.mcp_stdio",
                    "--evidence-dir",str(ev),"--build-sha","1"*40],env=env,
                    capture_output=True,timeout=10)
                self.assertEqual(result.returncode,2)
                self.assertIn(b"SIM runtime refused financial configuration",result.stderr)
                self.assertNotIn(b"fixture-do-not-render",result.stderr)
                self.assertFalse(ev.exists())

    def test_reserved_names_refused_even_when_builder_is_misconfigured(self):
        import simmer_master.mcp_stdio as mcp
        reads=SimmerRestReads(transport=lambda *args: self.fail("unexpected egress"))
        for tool in registered_financial_names():
            with patch.dict(mcp.DISPATCH,{tool:"health"}):
                with self.assertRaises(FinancialBoundaryError):
                    build_server(reads)

    def test_provider_eligibility_cannot_make_financial_route_an_egress(self):
        reads=SimmerRestReads(api_key="fixture",authorised_sim_agent_id="fixture",
                              catalog_enabled=True, portfolio_enabled=True, risk_enabled=True,
                              events_enabled=True,transport=lambda *args: self.fail("unexpected egress"))
        for path in ("/api/sdk/wallet/link/challenge","/api/sdk/agent-wallets",
                     "/api/sdk/wallet/ignored","/api/sdk/trade/kalshi/quote",
                     "/api/sdk/dw-redeem/prepare","/api/sdk/copytrading/execute"):
            with self.assertRaises(ProviderError) as err:
                reads._get(path)
            self.assertEqual(err.exception.code,"POLICY_DENIED")

    def test_local_stdio_hides_all_future_names_and_rejects_writes(self):
        with tempfile.TemporaryDirectory() as d:
            config=StdioServerParameters(command=sys.executable,args=["-m","simmer_master.mcp_stdio",
                    "--evidence-dir",str(Path(d)/"evidence"),"--build-sha","1"*40],
                    env={k:v for k,v in os.environ.items() if k in {"PATH","PYTHONPATH"}})
            async def go():
                with anyio.fail_after(10):
                    async with stdio_client(config) as (read,write):
                        async with ClientSession(read,write) as c:
                            await c.initialize()
                            got={x.name for x in (await c.list_tools()).tools}
                            self.assertIn("sm_get_health",got)
                            self.assertFalse(got & set(registered_financial_names()))
                            for name in ("sm_wallet_link","sm_redemption_request","sm_kalshi_order_receipt",
                                         "sm_confirmed_write_receipt"):
                                denied=await c.call_tool(name,{"review_ref":"fixture"})
                                self.assertTrue(denied.is_error)
                                self.assertEqual(denied.structured_content["error"]["code"],"POLICY_DENIED")
            anyio.run(go)
