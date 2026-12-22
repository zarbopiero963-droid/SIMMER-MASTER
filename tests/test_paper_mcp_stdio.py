"""Private PAPER STDIO CLI: real MCP handshake against a persistent local ledger."""
import asyncio
from hashlib import sha256
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from simmer_master.execution.paper import PaperLedger, Snapshot


class PaperStdioTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.policy = {"mode": "PAPER", "opening_cash": "10", "fee_rate": "0.1", "freshness_ms": 50}
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.root),
                    "SIMMER_API_KEY": "fixture-not-a-credential", "SIMMER_MCP_ALLOW_LIVE": "true"}
        if "PYTHONPATH" in os.environ:
            self.env["PYTHONPATH"] = os.environ["PYTHONPATH"]
        self.args = ["-B", "-m", "simmer_master.paper_mcp_stdio", "--operating-mode", "PAPER",
                     "--paper-root", str(self.root), "--paper-account", "alpha",
                     "--opening-cash", "10", "--modeled-fee-rate", "0.1", "--freshness-ms", "50"]

    def _ledger(self, account="alpha"):
        ledger = PaperLedger(self.root, account, **self.policy)
        bd, ak = (("0.4", "5"),), (("0.5", "2"),)
        snap = Snapshot("T", 10_000, "a" * 40, "a" * 40, 10_000, bd, ak, bd, ak, "OPEN")
        ledger.execute(key="never-export-this-key", token="T", side="BUY", quantity="1", limit_price="0.5",
                       snapshot=snap, now_ms=10_001)
        return ledger

    def _files(self):
        return {str(p.relative_to(self.root)): sha256(p.read_bytes()).hexdigest()
                for p in self.root.rglob("*") if p.is_file()}

    def _runtime(self):
        return StdioServerParameters(command=sys.executable, args=self.args, env=self.env)

    def test_stdio_tools_and_receipt_reconciliation_are_real_and_readonly(self):
        self._ledger()
        before = self._files()

        async def run():
            async with stdio_client(self._runtime()) as (reader, writer):
                async with ClientSession(reader, writer) as session:
                    handshake = await session.initialize()
                    self.assertEqual(handshake.server_info.name, "simmer-master-paper-inspection")
                    listed = (await session.list_tools()).tools
                    self.assertEqual({t.name for t in listed}, {"paper_state", "paper_audit", "paper_receipt"})
                    self.assertTrue(all(t.annotations.read_only_hint and not t.annotations.open_world_hint for t in listed))
                    for tool in listed:
                        self.assertEqual(tool.input_schema["properties"]["mode"]["const"], "PAPER")
                    state = await session.call_tool("paper_state", {"mode": "PAPER"})
                    audit = await session.call_tool("paper_audit", {"mode": "PAPER"})
                    receipt = await session.call_tool("paper_receipt", {"mode": "PAPER", "sequence": 1})
                    for result in (state, audit, receipt):
                        self.assertFalse(result.is_error, result)
                        self.assertEqual(result.structured_content["source"], "LOCAL_PAPER_NOT_PROVIDER")
                        self.assertNotIn("never-export-this-key", result.model_dump_json())
                        self.assertNotIn("fixture-not-a-credential", result.model_dump_json())
                    wallet, proof, order = [r.structured_content["data"] for r in (state, audit, receipt)]
                    self.assertEqual(wallet["cash"], proof["cash"])
                    self.assertEqual(proof["cash"], order["cash"])
                    self.assertEqual(wallet["positions"], {"T": {"basis": "21/40", "quantity": "1"}})
                    self.assertEqual(wallet["cash"], "379/40")
                    self.assertEqual(proof["receipt_count"], 1)
                    self.assertEqual((order["mode"], order["fee"], order["status"]), ("PAPER", "1/40", "FILLED"))
                    invalid = [("paper_state", {}), ("paper_state", {"mode": "SIM"}),
                               ("paper_state", {"mode": "LIVE"}), ("paper_state", {"mode": "PAPER", "account": "beta"}),
                               ("paper_receipt", {"mode": "PAPER", "sequence": True}),
                               ("paper_receipt", {"mode": "PAPER", "sequence": 2}),
                               ("paper_receipt", {"mode": "PAPER", "sequence": 1.0}),
                               ("paper_execute", {"mode": "PAPER"}),
                               ("sm_sim_trade", {"mode": "SIM"}),
                               ("paper_state", {"mode": "PAPER", "path": str(self.root)})]
                    for name, args in invalid:
                        with self.subTest(name=name, args=args):
                            self.assertTrue((await session.call_tool(name, args)).is_error)
        asyncio.run(run())
        self.assertEqual(self._files(), before)

    def test_runtime_requires_existing_profile_and_never_adopts_ledger(self):
        for args in (self.args, self.args[:4] + ["SIM"] + self.args[5:]):
            proc = subprocess.run([sys.executable] + args, env=self.env,
                                  input="", text=True, capture_output=True, timeout=15)
            self.assertEqual(proc.returncode, 2)
            self.assertFalse(proc.stdout)
            self.assertFalse(list(self.root.iterdir()))

    def test_same_process_denies_other_account_after_path_restore(self):
        alpha, beta = self._ledger(), self._ledger("beta")

        async def run():
            async with stdio_client(self._runtime()) as (reader, writer):
                async with ClientSession(reader, writer) as session:
                    await session.initialize()
                    self.assertFalse((await session.call_tool("paper_state", {"mode": "PAPER"})).is_error)
                    replacement = alpha.path / "paper.sqlite3"
                    shutil.copyfile(beta.path / "paper.sqlite3", replacement)
                    for name, args in (("paper_state", {}), ("paper_audit", {}), ("paper_receipt", {"sequence": 1})):
                        outcome = await session.call_tool(name, {"mode": "PAPER", **args})
                        self.assertEqual((outcome.is_error, outcome.content[0].text), (True, "PAPER_INSPECTION_FAILED"))
        asyncio.run(run())
        self.assertEqual((alpha.path / "paper.sqlite3").read_bytes(),
                         (beta.path / "paper.sqlite3").read_bytes())

    def test_wal_header_without_sidecars_is_refused_without_creating_files(self):
        ledger = self._ledger()
        inspection = PaperLedger.open_existing(self.root, "alpha", **self.policy)
        db = ledger.path / "paper.sqlite3"
        conn = sqlite3.connect(db)
        try:
            self.assertEqual(conn.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
        finally:
            conn.close()
        self.assertEqual(db.read_bytes()[18:20], b"\x02\x02")
        self.assertEqual(list(ledger.path.iterdir()), [db])
        before = self._files()
        with self.assertRaisesRegex(ValueError, "rollback journal"):
            inspection.state()
        failed = subprocess.run([sys.executable] + self.args, env=self.env, input="", text=True,
                                capture_output=True, timeout=15)
        self.assertEqual(failed.returncode, 2)
        self.assertFalse(failed.stdout)
        self.assertIn("existing matching private PAPER ledger", failed.stderr)
        self.assertEqual(self._files(), before)
        self.assertEqual(list(ledger.path.iterdir()), [db])

    def test_inspection_handle_has_no_execute_path(self):
        self._ledger()
        inspection = PaperLedger.open_existing(self.root, "alpha", **self.policy)
        before = self._files()
        with self.assertRaisesRegex(ValueError, "cannot execute"):
            inspection.execute(key="not-an-inspection-write", token="T", side="SELL", quantity="1",
                               limit_price="0.4", snapshot=None, now_ms=10_001)
        self.assertEqual(self._files(), before)


if __name__ == "__main__":
    unittest.main()
