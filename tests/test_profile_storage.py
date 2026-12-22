"""Private state separation through the actual MCP STDIO entrypoint, no provider."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from simmer_master import mcp_stdio
from simmer_master.storage.journal import Journal, JournalDenied
from simmer_master.storage.profile import open_profile_journal, select_namespace


BASE = Path(__file__).resolve().parents[1]
OP_KEY, INTENT = "fixture-profile-key", "2" * 64


class ProfileStorageTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        self.root = Path(self.home.name)

    def prepare_state(self, agent):
        ns = select_namespace(mode="SIM", venue="sim", agent=agent)
        parent = self.root / ("profile-v1-" + ns.identifier)
        parent.mkdir(mode=0o700)
        for name in ("journal", "evidence"):
            (parent / name).mkdir(mode=0o700)
        j = Journal(parent / "journal", agent, create=True)
        return ns, parent / "evidence", j

    def stdio_args(self, agent, evidence):
        return ["-m", "simmer_master.mcp_stdio", "--build-sha", "1"*40,
                "--evidence-dir", str(evidence), "--journal-root", str(self.root),
                "--journal-scope", agent, "--operating-mode", "SIM", "--operating-venue", "sim"]

    def test_namespace_matrix_is_exact_and_denies_live_before_storage(self):
        triples = [("SIM","sim","fixture-a"), ("SIM","sim","fixture-b"),
                   ("LIVE","polymarket","fixture-a"), ("LIVE","kalshi","fixture-a")]
        ids = {select_namespace(mode=m, venue=v, agent=a).identifier for m,v,a in triples}
        self.assertEqual(len(ids), 4)
        for mode, venue, agent in ((None,"sim","fixture-a"), ("SIM","SIM","fixture-a"),
            ("LIVE","sim","fixture-a"), ("SIM","kalshi","fixture-a"), ("SIM","sim","../fixture")):
            with self.subTest(mode=mode, venue=venue, agent=agent), self.assertRaises(ValueError):
                select_namespace(mode=mode, venue=venue, agent=agent)
        for venue in ("polymarket", "kalshi"):
            live = select_namespace(mode="LIVE", venue=venue, agent="fixture-a")
            with self.assertRaisesRegex(JournalDenied, "LIVE has no storage"):
                open_profile_journal(self.root / "not-present", live, evidence=self.root)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_copied_foreign_journal_and_evidence_are_refused(self):
        _, evidence_a, ja = self.prepare_state("fixture-a")
        b, eb, jb = self.prepare_state("fixture-b")
        ja.prepare(OP_KEY, INTENT, venue="sim")
        with self.assertRaisesRegex(JournalDenied, "Evidence directory"):
            open_profile_journal(self.root, b, evidence=evidence_a)
        shutil.copyfile(ja.path, jb.path)
        with self.assertRaisesRegex(JournalDenied, "another agent"):
            open_profile_journal(self.root, b, evidence=eb)

    def test_aliased_evidence_is_refused(self):
        a, ea, _ = self.prepare_state("fixture-a")
        _, eb, _ = self.prepare_state("fixture-b")
        ea.rmdir()
        ea.symlink_to(eb, target_is_directory=True)
        with self.assertRaises(JournalDenied):
            open_profile_journal(self.root, a, evidence=ea)

    def test_stdio_startup_rejects_missing_selection_and_live_without_output_state(self):
        bad = ((["--operating-venue","sim"], "exact operating mode"),
               (["--operating-mode","LIVE","--operating-venue","polymarket"], "LIVE has no storage"))
        for args, message in bad:
            with self.subTest(args=args):
                run = subprocess.run([sys.executable,*self.stdio_args("fixture-a",self.root/"absent")[:-4],
                                      *args], env={"PYTHONPATH":os.environ["PYTHONPATH"]},
                                     capture_output=True, text=True, timeout=10)
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertIn(message, run.stderr)
                self.assertEqual(list(self.root.iterdir()), [])

    def test_stdio_profile_pin_rejects_mismatch_and_incomplete_auth_before_transport(self):
        _, evidence, _ = self.prepare_state("fixture-a")
        cli = self.stdio_args("fixture-a", evidence)[2:]
        for key, pin in (("fixture-key", "fixture-b"), ("fixture-key", ""), ("", "fixture-a")):
            fixture_env = {"SIMMER_MASTER_READ_API_KEY":key, "SIMMER_MASTER_READ_AGENT_ID":pin,
                           "SIMMER_MASTER_ENABLE_PORTFOLIO":"1"}
            with self.subTest(key_present=bool(key), pin=pin), patch.dict(
                os.environ, fixture_env, clear=True
            ), patch.object(sys, "argv", ["simmer-master-mcp", *cli]), patch.object(
                mcp_stdio, "SimmerRestReads"
            ) as transport, patch.object(mcp_stdio, "open_profile_journal") as opened, patch.object(
                mcp_stdio, "build_server"
            ) as server, self.assertRaises(SystemExit) as failure:
                mcp_stdio.main()
            self.assertEqual(failure.exception.code, 2)
            opened.assert_not_called()
            transport.assert_not_called()
            server.assert_not_called()
        self.assertEqual(list(evidence.iterdir()), [])

    def test_stdio_namespaced_provider_authority_cannot_reset_legacy_idempotency(self):
        _, evidence, _ = self.prepare_state("fixture-a")
        # PR-A: strategy grants need an initialized local kill switch, checked
        # first; with it in place the namespaced-journal refusal still applies.
        from simmer_master.execution.sim_kill_switch import AutomationKillSwitch
        with tempfile.TemporaryDirectory() as switch_dir:
            switch = Path(switch_dir) / "sim-automation.json"
            AutomationKillSwitch(switch).set(False)
            run = subprocess.run([sys.executable,*self.stdio_args("fixture-a",evidence),
                                  "--sim-provider-strategy-grant","grant_" + "1"*32,
                                  "--sim-automation-kill-switch-file",str(switch)],
                                 env={"PYTHONPATH":os.environ["PYTHONPATH"]},
                                 capture_output=True, text=True, timeout=10)
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertIn("qualified journal cutover", run.stderr)
        self.assertEqual(list(evidence.iterdir()), [])

    def test_stdio_baseline_and_restart_observe_only_own_attempts(self):
        _, ea, ja = self.prepare_state("fixture-a")
        _, eb, jb = self.prepare_state("fixture-b")
        op_a = ja.prepare(OP_KEY, INTENT, venue="sim")
        op_b = jb.prepare(OP_KEY, INTENT, venue="sim")
        ja.mark_ambiguous(op_a, INTENT)

        async def status(agent, evidence, op):
            runtime = StdioServerParameters(command=sys.executable,
                args=self.stdio_args(agent,evidence), env={"PYTHONPATH":os.environ["PYTHONPATH"]})
            with anyio.fail_after(10):
                async with stdio_client(runtime) as (read, write):
                    async with ClientSession(read,write) as client:
                        await client.initialize()
                        self.assertNotIn("sm_sim_order", {x.name for x in (await client.list_tools()).tools})
                        result = await client.call_tool("sm_operation_status", {"operation_id":op})
                        self.assertFalse(result.is_error, result.structured_content)
                        values = result.structured_content["data"]["records"][0]["fields"]
                        return {v["field_id"]:v["value"] for v in values}

        first = anyio.run(status,"fixture-a",ea,op_a)
        self.assertEqual(first, ja.operation_status(op_a))
        self.assertEqual(anyio.run(status,"fixture-a",ea,op_a), first)
        self.assertEqual(anyio.run(status,"fixture-b",eb,op_b), jb.operation_status(op_b))
        self.assertIn("NOT_FOUND", anyio.run(status,"fixture-b",eb,op_a).values())
