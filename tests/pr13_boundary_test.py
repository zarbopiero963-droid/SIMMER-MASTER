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
from simmer_master.replay.tools import ReplayTools


class FinanceRuntime(unittest.TestCase):
    def test_configuration_refuses_before_creating_files(self):
        for flag in ("WALLET_PRIVATE_KEY","SIMMER_MASTER_ENABLE_LIVE","SIMMER_MASTER_ENABLE_BROADCAST"):
            with self.subTest(flag=flag),tempfile.TemporaryDirectory() as work:
                ev=Path(work)/"must-not-be-created"
                env={k:v for k,v in os.environ.items() if k in {"PYTHONPATH","PATH"}}
                env[flag]="fixture-do-not-render"
                result=subprocess.run([sys.executable,"-m","simmer_master.mcp_stdio",
                    "--event-feed-dir",str(ev)],env=env|{"SIMMER_MASTER_ENABLE_EVENTS":"1"},
                    capture_output=True,timeout=10)
                self.assertEqual(result.returncode,2)
                self.assertIn(b"SIM runtime refused financial configuration",result.stderr)
                self.assertNotIn(b"fixture-do-not-render",result.stderr)
                self.assertFalse(ev.exists())

    def test_reserved_names_refused_even_when_builder_is_misconfigured(self):
        import simmer_master.mcp_stdio as mcp
        for tool in registered_financial_names():
            with patch.dict(mcp.REPLAY_DISPATCH,{tool:"capabilities"}):
                with self.assertRaises(FinancialBoundaryError):
                    build_server(replay=ReplayTools())

    def test_local_stdio_hides_all_future_names_and_rejects_writes(self):
        config=StdioServerParameters(command=sys.executable,args=["-m","simmer_master.mcp_stdio"],
                env={k:v for k,v in os.environ.items() if k in {"PATH","PYTHONPATH"}})
        async def go():
            with anyio.fail_after(10):
                async with stdio_client(config) as (read,write):
                    async with ClientSession(read,write) as c:
                        await c.initialize()
                        got={x.name for x in (await c.list_tools()).tools}
                        self.assertIn("sm_capabilities",got)
                        self.assertFalse(got & set(registered_financial_names()))
                        for name in ("sm_wallet_link","sm_redemption_request","sm_kalshi_order_receipt",
                                     "sm_confirmed_write_receipt"):
                            denied=await c.call_tool(name,{"review_ref":"fixture"})
                            self.assertTrue(denied.is_error)
                            self.assertEqual(denied.structured_content["error"]["code"],"POLICY_DENIED")
        anyio.run(go)
